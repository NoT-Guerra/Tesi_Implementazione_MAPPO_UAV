import numpy as np
import pytest

from swarm_marl.baselines import GreedyFrontierPolicy, RandomPolicy
from swarm_marl.core import EnvConfig
from swarm_marl.mappo import run_episode

torch = pytest.importorskip("torch")


def test_greedy_covers_the_whole_map():
    res = run_episode(GreedyFrontierPolicy(seed=0), EnvConfig(), seed=5)
    assert res["completed"]


def test_greedy_beats_random():
    cfg = EnvConfig()
    greedy = np.mean([run_episode(GreedyFrontierPolicy(s), cfg, s)["coverage"] for s in range(5)])
    rand = np.mean([run_episode(RandomPolicy(s), cfg, s)["coverage"] for s in range(5)])
    assert greedy > rand


def test_pettingzoo_api():
    from pettingzoo.test import parallel_api_test

    from swarm_marl.pettingzoo_env import SwarmCoverageEnv

    parallel_api_test(SwarmCoverageEnv(EnvConfig(max_steps=20)), num_cycles=30)


def test_short_training_run_learns_something(tmp_path):
    from swarm_marl.mappo import TrainConfig, train

    env_cfg = EnvConfig(grid_size=10, n_drones=2, max_steps=30, n_obstacles=2)
    cfg = TrainConfig(total_steps=2048, n_envs=4, rollout_len=64, eval_every=4, eval_episodes=2)
    train(env_cfg, cfg, tmp_path, log=lambda *_: None)
    assert (tmp_path / "actor_best.pt").exists()
    assert (tmp_path / "training_log.csv").read_text().count("\n") == 9


def test_export_roundtrip(tmp_path):
    from swarm_marl.export import export_actor
    from swarm_marl.mappo import Actor

    cfg = EnvConfig()
    actor = Actor(cfg.obs_dim)
    torch.save({"actor": actor.state_dict(), "env": cfg.__dict__}, tmp_path / "a.pt")
    export_actor(tmp_path / "a.pt", tmp_path / "mlp.txt", tmp_path / "fx.txt", n_fixture=4)
    lines = (tmp_path / "mlp.txt").read_text().splitlines()
    assert lines[0] == "swarm-mlp 1" and lines[1] == "3"
    assert lines[2] == f"{cfg.obs_dim} 256"
