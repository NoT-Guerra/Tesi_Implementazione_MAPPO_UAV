"""Export the actor to a plain-text format read by the C++ ROS 2 controller.

Format::

    swarm-mlp 1
    <n_layers>
    <in> <out>            # for every layer
    <out*in weights, row-major>
    <out biases>

ReLU follows every layer but the last. A fixture of observations and the
expected logits is written next to it, so the C++ unit test can check that
both implementations agree.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import torch

from swarm_marl.core import CoverageCore
from swarm_marl.mappo import load_actor


def export_actor(ckpt: Path, out: Path, fixture: Path | None = None, n_fixture: int = 32) -> None:
    actor, env_cfg = load_actor(ckpt)
    layers = [m for m in actor.net if isinstance(m, torch.nn.Linear)]
    lines = ["swarm-mlp 1", str(len(layers))]
    for layer in layers:
        w = layer.weight.detach().numpy()
        b = layer.bias.detach().numpy()
        lines.append(f"{w.shape[1]} {w.shape[0]}")
        lines.append(" ".join(f"{x:.9g}" for x in w.ravel()))
        lines.append(" ".join(f"{x:.9g}" for x in b))
    out.write_text("\n".join(lines) + "\n")

    if fixture is not None:
        core = CoverageCore(env_cfg)
        rows = []
        rng = np.random.default_rng(1)
        core.reset(7)
        while len(rows) < n_fixture:
            obs = np.stack([core.observation(i) for i in range(env_cfg.n_drones)])
            with torch.no_grad():
                logits = actor.net(torch.as_tensor(obs)).numpy()
            for o, lg in zip(obs, logits, strict=True):
                rows.append((o, lg))
            res = core.step(rng.integers(0, 5, size=env_cfg.n_drones))
            if res.terminated or res.truncated:
                core.reset(int(rng.integers(1000)))
        fx = [f"{len(rows)} {env_cfg.obs_dim} {logits.shape[1]}"]
        for o, lg in rows[:n_fixture]:
            fx.append(" ".join(f"{x:.9g}" for x in o))
            fx.append(" ".join(f"{x:.9g}" for x in lg))
        fixture.write_text("\n".join(fx) + "\n")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ckpt", type=Path, default=Path("models/actor.pt"))
    p.add_argument("--out", type=Path, default=Path("models/actor_mlp.txt"))
    p.add_argument("--fixture", type=Path, default=Path("models/actor_fixture.txt"))
    a = p.parse_args(argv)
    export_actor(a.ckpt, a.out, a.fixture)
    print(f"wrote {a.out} and {a.fixture}")


if __name__ == "__main__":
    main()
