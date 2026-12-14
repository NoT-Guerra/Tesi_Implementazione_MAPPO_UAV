"""Multi-drone area coverage environment (NumPy only, no RL dependencies).

A team of drones flies over a square grid with obstacles. Each drone senses
the 3x3 cells around it; the team must cover every free cell as fast as
possible while avoiding collisions. The coverage map is shared (the drones
broadcast what they have seen), but each drone only observes a local window
plus a coarse summary of the global map, so execution is decentralised.

This module is shared by the PettingZoo wrapper used for training and by the
ROS 2 simulator node, so both always run the same dynamics.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

# Actions: stay, up (-row), down (+row), left (-col), right (+col)
ACTIONS = np.array([[0, 0], [-1, 0], [1, 0], [0, -1], [0, 1]], dtype=np.int64)
N_ACTIONS = len(ACTIONS)


@dataclass(frozen=True)
class EnvConfig:
    grid_size: int = 20
    n_drones: int = 4
    max_steps: int = 100
    view_radius: int = 4
    sensor_radius: int = 1
    n_obstacles: int = 5
    obstacle_max_size: int = 3
    coarse_cells: int = 5
    collision_penalty: float = 0.1
    step_penalty: float = 0.01
    coverage_reward: float = 10.0

    @property
    def view_size(self) -> int:
        return 2 * self.view_radius + 1

    @property
    def obs_dim(self) -> int:
        # 3 local channels + own position (2) + time (1)
        # + attraction vector (2) + coarse uncovered map
        return 3 * self.view_size**2 + 5 + self.coarse_cells**2

    @property
    def state_dim(self) -> int:
        return 3 * self.grid_size**2 + 1


@dataclass
class StepResult:
    reward: float
    new_cells: int
    collisions: int
    terminated: bool
    truncated: bool


class CoverageCore:
    """Grid world shared by training and the ROS 2 simulator."""

    def __init__(self, config: EnvConfig | None = None, seed: int | None = None):
        self.cfg = config or EnvConfig()
        self.rng = np.random.default_rng(seed)
        g = self.cfg.grid_size
        self.obstacles = np.zeros((g, g), dtype=bool)
        self.covered = np.zeros((g, g), dtype=bool)
        self.positions = np.zeros((self.cfg.n_drones, 2), dtype=np.int64)
        self.t = 0
        # Precomputed coordinates for the attraction vector
        rows, cols = np.mgrid[0:g, 0:g]
        self._coords = np.stack([rows, cols], axis=-1).astype(np.float32)

    # ------------------------------------------------------------------ setup
    def reset(self, seed: int | None = None) -> None:
        if seed is not None:
            self.rng = np.random.default_rng(seed)
        g = self.cfg.grid_size
        corner = self.rng.integers(4)
        base_r = 0 if corner in (0, 1) else g - 4
        base_c = 0 if corner in (0, 2) else g - 4
        self.obstacles = self._make_obstacles(base_r, base_c)
        free_base = [
            (r, c)
            for r in range(base_r, base_r + 4)
            for c in range(base_c, base_c + 4)
            if not self.obstacles[r, c]
        ]
        idx = self.rng.choice(len(free_base), size=self.cfg.n_drones, replace=False)
        self.positions = np.array([free_base[i] for i in idx], dtype=np.int64)
        self.covered = np.zeros((g, g), dtype=bool)
        self.t = 0
        self._sense()

    def _make_obstacles(self, base_r: int, base_c: int) -> np.ndarray:
        g = self.cfg.grid_size
        obs = np.zeros((g, g), dtype=bool)
        for _ in range(self.cfg.n_obstacles):
            h, w = self.rng.integers(1, self.cfg.obstacle_max_size + 1, size=2)
            r, c = self.rng.integers(0, g - h + 1), self.rng.integers(0, g - w + 1)
            obs[r : r + h, c : c + w] = True
        obs[base_r : base_r + 4, base_c : base_c + 4] = False
        # Cells unreachable from the base become obstacles so the task is solvable
        reach = np.zeros_like(obs)
        queue = deque([(base_r, base_c)])
        reach[base_r, base_c] = True
        while queue:
            r, c = queue.popleft()
            for dr, dc in ACTIONS[1:]:
                nr, nc = r + dr, c + dc
                if 0 <= nr < g and 0 <= nc < g and not obs[nr, nc] and not reach[nr, nc]:
                    reach[nr, nc] = True
                    queue.append((nr, nc))
        return ~reach

    # --------------------------------------------------------------- dynamics
    @property
    def free_cells(self) -> int:
        return int((~self.obstacles).sum())

    @property
    def coverage(self) -> float:
        return float((self.covered & ~self.obstacles).sum()) / self.free_cells

    def valid_actions(self, i: int) -> np.ndarray:
        g = self.cfg.grid_size
        mask = np.ones(N_ACTIONS, dtype=bool)
        r, c = self.positions[i]
        for a in range(1, N_ACTIONS):
            nr, nc = r + ACTIONS[a, 0], c + ACTIONS[a, 1]
            mask[a] = 0 <= nr < g and 0 <= nc < g and not self.obstacles[nr, nc]
        return mask

    def step(self, actions: np.ndarray) -> StepResult:
        actions = np.asarray(actions, dtype=np.int64)
        n = self.cfg.n_drones
        old = self.positions.copy()
        target = old.copy()
        for i in range(n):
            if self.valid_actions(i)[actions[i]]:
                target[i] = old[i] + ACTIONS[actions[i]]
        # Resolve conflicts: same target cell or swapping places -> both stay.
        blocked = np.zeros(n, dtype=bool)
        changed = True
        while changed:
            changed = False
            for i in range(n):
                for j in range(i + 1, n):
                    same = np.array_equal(target[i], target[j])
                    swap = np.array_equal(target[i], old[j]) and np.array_equal(target[j], old[i])
                    if same or swap:
                        for k in (i, j):
                            if not np.array_equal(target[k], old[k]):
                                target[k] = old[k]
                                blocked[k] = True
                                changed = True
        collisions = int(blocked.sum())
        self.positions = target
        before = int(self.covered.sum())
        self._sense()
        new_cells = int(self.covered.sum()) - before
        self.t += 1
        cfg = self.cfg
        reward = (
            cfg.coverage_reward * new_cells / self.free_cells
            - cfg.step_penalty
            - cfg.collision_penalty * collisions / n
        )
        terminated = self.coverage >= 1.0
        truncated = self.t >= cfg.max_steps and not terminated
        return StepResult(reward, new_cells, collisions, terminated, truncated)

    def _sense(self) -> None:
        g, s = self.cfg.grid_size, self.cfg.sensor_radius
        for r, c in self.positions:
            self.covered[max(0, r - s) : min(g, r + s + 1), max(0, c - s) : min(g, c + s + 1)] = True
        self.covered &= ~self.obstacles

    # ----------------------------------------------------------- observations
    def observation(self, i: int) -> np.ndarray:
        cfg = self.cfg
        g, v, R = cfg.grid_size, cfg.view_size, cfg.view_radius
        r, c = self.positions[i]
        uncovered = np.zeros((v, v), dtype=np.float32)
        blocked = np.ones((v, v), dtype=np.float32)
        others = np.zeros((v, v), dtype=np.float32)
        r0, r1 = max(0, r - R), min(g, r + R + 1)
        c0, c1 = max(0, c - R), min(g, c + R + 1)
        wr, wc = r0 - (r - R), c0 - (c - R)
        win = (slice(wr, wr + r1 - r0), slice(wc, wc + c1 - c0))
        blocked[win] = self.obstacles[r0:r1, c0:c1]
        uncovered[win] = ~self.covered[r0:r1, c0:c1] & ~self.obstacles[r0:r1, c0:c1]
        for j in range(cfg.n_drones):
            if j != i:
                dr, dc = self.positions[j] - self.positions[i]
                if abs(dr) <= R and abs(dc) <= R:
                    others[dr + R, dc + R] = 1.0
        # Attraction towards uncovered cells (inverse-distance weighted)
        unc = ~self.covered & ~self.obstacles
        attract = np.zeros(2, dtype=np.float32)
        if unc.any():
            d = self._coords[unc] - np.array([r, c], dtype=np.float32)
            dist = np.linalg.norm(d, axis=1, keepdims=True) + 1.0
            attract = (d / dist**2).sum(axis=0)
            attract /= np.linalg.norm(attract) + 1e-6
        k = cfg.coarse_cells
        block = g // k
        coarse = (
            unc[: block * k, : block * k]
            .reshape(k, block, k, block)
            .mean(axis=(1, 3))
            .astype(np.float32)
            .ravel()
        )
        extras = np.array([r / (g - 1), c / (g - 1), self.t / cfg.max_steps], dtype=np.float32)
        return np.concatenate([uncovered.ravel(), blocked.ravel(), others.ravel(), extras, attract, coarse])

    def state(self) -> np.ndarray:
        """Global state for the centralised critic."""
        g = self.cfg.grid_size
        drones = np.zeros((g, g), dtype=np.float32)
        drones[self.positions[:, 0], self.positions[:, 1]] = 1.0
        unc = (~self.covered & ~self.obstacles).astype(np.float32)
        return np.concatenate(
            [
                unc.ravel(),
                self.obstacles.astype(np.float32).ravel(),
                drones.ravel(),
                np.array([self.t / self.cfg.max_steps], dtype=np.float32),
            ]
        )


def mask_from_observation(obs: np.ndarray, cfg: EnvConfig) -> np.ndarray:
    """Recover the valid-action mask from the local view alone.

    The C++ controller uses the same rule, so masking needs no extra topic.
    """
    v, R = cfg.view_size, cfg.view_radius
    blocked = obs[v * v : 2 * v * v].reshape(v, v)
    mask = np.ones(N_ACTIONS, dtype=bool)
    for a in range(1, N_ACTIONS):
        mask[a] = blocked[R + ACTIONS[a, 0], R + ACTIONS[a, 1]] < 0.5
    return mask
