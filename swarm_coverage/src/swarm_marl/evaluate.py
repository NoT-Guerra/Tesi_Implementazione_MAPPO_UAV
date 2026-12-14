"""Compare the trained policy with the baselines on held-out maps.

``python -m swarm_marl.evaluate --ckpt models/actor.pt --episodes 100``
writes ``docs/results.json``, ``docs/results.md``, the coverage plot and the
demo GIF.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np

from swarm_marl.baselines import GreedyFrontierPolicy, RandomPolicy
from swarm_marl.mappo import SwarmPolicy, load_actor, run_episode
from swarm_marl.render import plot_coverage_curves, save_gif

TEST_SEED_OFFSET = 1_000_000  # never used during training or checkpoint selection


def summarise(results: list[dict]) -> dict:
    t100 = [r["steps"] for r in results if r["completed"]]
    return {
        "final_coverage_pct": round(100 * float(np.mean([r["coverage"] for r in results])), 2),
        "completed_pct": round(100 * float(np.mean([r["completed"] for r in results])), 1),
        "steps_to_90_mean": round(float(np.mean([r["steps_to_90"] for r in results])), 2),
        "steps_to_90_std": round(float(np.std([r["steps_to_90"] for r in results])), 2),
        "steps_to_100_mean_completed": round(float(np.mean(t100)), 2) if t100 else None,
        "collisions_mean": round(float(np.mean([r["collisions"] for r in results])), 2),
    }


def fleet_size_table(actor, env_cfg, sizes, episodes, payload) -> list[str]:
    """Run the policy trained with N drones on fleets of other sizes, without retraining."""
    lines = [
        "",
        f"Fleet-size generalisation ({episodes} unseen maps per size; the policy was trained "
        f"with {env_cfg.n_drones} drones only):",
        "",
        "| Drones | MAPPO steps to 90% | Greedy steps to 90% | MAPPO maps fully covered "
        "| Greedy maps fully covered |",
        "|---|---|---|---|---|",
    ]
    payload["fleet_size"] = {}
    seeds = [TEST_SEED_OFFSET + 50_000 + i for i in range(episodes)]
    for n in sizes:
        cfg = replace(env_cfg, n_drones=n)
        ours = summarise([run_episode(SwarmPolicy(actor, cfg), cfg, seed=s) for s in seeds])
        greedy = summarise([run_episode(GreedyFrontierPolicy(seed=s), cfg, seed=s) for s in seeds])
        payload["fleet_size"][n] = {"mappo": ours, "greedy": greedy}
        lines.append(
            f"| {n} | {ours['steps_to_90_mean']:.1f} | {greedy['steps_to_90_mean']:.1f} "
            f"| {ours['completed_pct']:.0f}% | {greedy['completed_pct']:.0f}% |"
        )
    return lines


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ckpt", type=Path, default=Path("models/actor.pt"))
    p.add_argument("--episodes", type=int, default=100)
    p.add_argument("--docs", type=Path, default=Path("docs"))
    p.add_argument("--gif-seed", type=int, default=TEST_SEED_OFFSET + 3)
    p.add_argument("--fleet-sizes", type=int, nargs="*", default=[2, 3, 4, 5, 6])
    p.add_argument("--fleet-episodes", type=int, default=50)
    a = p.parse_args(argv)

    actor, env_cfg = load_actor(a.ckpt)
    policies = {
        "MAPPO (ours)": lambda s: SwarmPolicy(actor, env_cfg, greedy=True),
        "Greedy frontier": lambda s: GreedyFrontierPolicy(seed=s),
        "Random walk": lambda s: RandomPolicy(seed=s),
    }
    seeds = [TEST_SEED_OFFSET + i for i in range(a.episodes)]
    summary, curves = {}, {}
    for name, make in policies.items():
        results = [run_episode(make(s), env_cfg, seed=s) for s in seeds]
        summary[name] = summarise(results)
        length = env_cfg.max_steps + 1
        padded = np.stack([np.pad(r["curve"], (0, length - len(r["curve"])), mode="edge") for r in results])
        curves[name] = padded.mean(axis=0)
        print(name, summary[name])

    a.docs.mkdir(parents=True, exist_ok=True)
    payload = {"episodes": a.episodes, "env": env_cfg.__dict__, "results": summary}

    ours, greedy = summary["MAPPO (ours)"], summary["Greedy frontier"]
    lines = [
        f"Evaluation on {a.episodes} unseen random maps "
        f"({env_cfg.grid_size}x{env_cfg.grid_size}, {env_cfg.n_drones} drones, "
        f"{env_cfg.max_steps}-step budget).",
        "",
        "| Policy | Final coverage | Maps fully covered | Steps to 90% (mean ± std) "
        "| Steps to 100% (completed maps) | Collisions / episode |",
        "|---|---|---|---|---|---|",
    ]
    for name, s in summary.items():
        t100 = (
            "n/a" if s["steps_to_100_mean_completed"] is None else f"{s['steps_to_100_mean_completed']:.1f}"
        )
        lines.append(
            f"| {name} | {s['final_coverage_pct']:.1f}% | {s['completed_pct']:.0f}% "
            f"| {s['steps_to_90_mean']:.1f} ± {s['steps_to_90_std']:.1f} | {t100} "
            f"| {s['collisions_mean']:.2f} |"
        )
    gain = 100 * (1 - ours["steps_to_90_mean"] / greedy["steps_to_90_mean"])
    lines += ["", f"MAPPO reaches 90% coverage {gain:.1f}% faster than the greedy frontier baseline."]
    lines += fleet_size_table(actor, env_cfg, a.fleet_sizes, a.fleet_episodes, payload)
    (a.docs / "results.json").write_text(json.dumps(payload, indent=2) + "\n")
    (a.docs / "results.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))

    plot_coverage_curves(curves, a.docs / "coverage_curves.png")
    episodes = {
        name: run_episode(make(a.gif_seed), env_cfg, seed=a.gif_seed, record=True)["frames"]
        for name, make in policies.items()
    }
    save_gif(episodes, a.docs / "demo.gif")


if __name__ == "__main__":
    main()
