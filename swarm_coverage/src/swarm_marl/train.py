"""Train the MAPPO swarm policy: ``python -m swarm_marl.train --steps 1000000``."""

from __future__ import annotations

import argparse
from dataclasses import fields
from pathlib import Path

from swarm_marl.core import EnvConfig
from swarm_marl.mappo import TrainConfig, train


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, default=TrainConfig.total_steps)
    parser.add_argument("--drones", type=int, default=EnvConfig.n_drones)
    parser.add_argument("--grid", type=int, default=EnvConfig.grid_size)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=Path("runs/default"))
    parser.add_argument("--eval-every", type=int, default=TrainConfig.eval_every)
    args = parser.parse_args(argv)

    env_cfg = EnvConfig(n_drones=args.drones, grid_size=args.grid)
    cfg = TrainConfig(total_steps=args.steps, seed=args.seed, eval_every=args.eval_every)
    print("env:", {f.name: getattr(env_cfg, f.name) for f in fields(env_cfg)})
    print("train:", {f.name: getattr(cfg, f.name) for f in fields(cfg)})
    train(env_cfg, cfg, args.out)


if __name__ == "__main__":
    main()
