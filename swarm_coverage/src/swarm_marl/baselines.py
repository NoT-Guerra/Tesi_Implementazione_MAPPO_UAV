"""Non-learning baselines used as reference points for the trained policy."""

from __future__ import annotations

from collections import deque

import numpy as np

from swarm_marl.core import ACTIONS, CoverageCore


class RandomPolicy:
    """Uniformly random valid move for every drone."""

    def __init__(self, seed: int | None = None):
        self.rng = np.random.default_rng(seed)

    def act(self, core: CoverageCore) -> np.ndarray:
        acts = []
        for i in range(core.cfg.n_drones):
            valid = np.flatnonzero(core.valid_actions(i))
            acts.append(self.rng.choice(valid))
        return np.array(acts)


class GreedyFrontierPolicy:
    """Each drone flies the shortest path to its nearest uncovered cell.

    Drones plan independently on the shared coverage map, with no
    coordination: the classic frontier-exploration heuristic.
    """

    def __init__(self, seed: int | None = None):
        self.rng = np.random.default_rng(seed)

    def act(self, core: CoverageCore) -> np.ndarray:
        return np.array([self._first_move(core, i) for i in range(core.cfg.n_drones)])

    def _first_move(self, core: CoverageCore, i: int) -> int:
        g = core.cfg.grid_size
        start = tuple(core.positions[i])
        uncovered = ~core.covered & ~core.obstacles
        first = {start: 0}
        queue = deque([start])
        order = self.rng.permutation(np.arange(1, len(ACTIONS)))
        while queue:
            r, c = queue.popleft()
            if uncovered[r, c] and (r, c) != start:
                return first[(r, c)]
            for a in order:
                nr, nc = r + ACTIONS[a, 0], c + ACTIONS[a, 1]
                if 0 <= nr < g and 0 <= nc < g and not core.obstacles[nr, nc] and (nr, nc) not in first:
                    first[(nr, nc)] = first[(r, c)] or int(a)
                    queue.append((nr, nc))
        return 0


BASELINES = {"random": RandomPolicy, "greedy": GreedyFrontierPolicy}
