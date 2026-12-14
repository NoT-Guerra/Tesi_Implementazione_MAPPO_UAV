"""PettingZoo ParallelEnv wrapper around :class:`CoverageCore`."""

from __future__ import annotations

import numpy as np
from gymnasium import spaces
from pettingzoo import ParallelEnv

from swarm_marl.core import N_ACTIONS, CoverageCore, EnvConfig


class SwarmCoverageEnv(ParallelEnv):
    """Cooperative coverage task with a shared team reward.

    ``infos[agent]["action_mask"]`` holds the valid moves for each drone and
    ``infos[agent]["state"]`` the global state used by the centralised critic.
    """

    metadata = {"name": "swarm_coverage_v0", "render_modes": ["rgb_array"]}

    def __init__(self, config: EnvConfig | None = None, render_mode: str | None = None):
        self.cfg = config or EnvConfig()
        self.core = CoverageCore(self.cfg)
        self.possible_agents = [f"drone_{i}" for i in range(self.cfg.n_drones)]
        self.agents: list[str] = []
        self.render_mode = render_mode
        self._obs_space = spaces.Box(-1.0, 1.0, shape=(self.cfg.obs_dim,), dtype=np.float32)
        self._act_space = spaces.Discrete(N_ACTIONS)

    def observation_space(self, agent: str) -> spaces.Box:
        return self._obs_space

    def action_space(self, agent: str) -> spaces.Discrete:
        return self._act_space

    def _obs_infos(self):
        state = self.core.state()
        obs = {a: self.core.observation(i) for i, a in enumerate(self.agents)}
        infos = {
            a: {
                "action_mask": self.core.valid_actions(i).astype(np.int8),
                "state": state,
                "coverage": self.core.coverage,
            }
            for i, a in enumerate(self.agents)
        }
        return obs, infos

    def reset(self, seed: int | None = None, options: dict | None = None):
        self.agents = list(self.possible_agents)
        self.core.reset(seed)
        return self._obs_infos()

    def step(self, actions: dict[str, int]):
        acts = np.array([actions[a] for a in self.agents], dtype=np.int64)
        res = self.core.step(acts)
        obs, infos = self._obs_infos()
        rewards = {a: res.reward for a in self.agents}
        terms = {a: res.terminated for a in self.agents}
        truncs = {a: res.truncated for a in self.agents}
        for a in self.agents:
            infos[a]["collisions"] = res.collisions
        if res.terminated or res.truncated:
            self.agents = []
        return obs, rewards, terms, truncs, infos

    def render(self):
        from swarm_marl.render import draw_frame

        return draw_frame(self.core)
