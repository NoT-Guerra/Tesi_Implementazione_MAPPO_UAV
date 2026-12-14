import numpy as np
import pytest

from swarm_marl.core import ACTIONS, CoverageCore, EnvConfig, mask_from_observation


@pytest.fixture
def core():
    c = CoverageCore(EnvConfig())
    c.reset(seed=123)
    return c


def test_reset_is_deterministic():
    a, b = CoverageCore(), CoverageCore()
    a.reset(7)
    b.reset(7)
    assert np.array_equal(a.obstacles, b.obstacles)
    assert np.array_equal(a.positions, b.positions)


def test_drones_start_on_free_distinct_cells(core):
    pos = {tuple(p) for p in core.positions}
    assert len(pos) == core.cfg.n_drones
    assert not any(core.obstacles[r, c] for r, c in pos)


def test_every_free_cell_is_reachable(core):
    # reset() turns unreachable pockets into obstacles, so full coverage is possible
    from collections import deque

    g = core.cfg.grid_size
    start = tuple(core.positions[0])
    seen, queue = {start}, deque([start])
    while queue:
        r, c = queue.popleft()
        for dr, dc in ACTIONS[1:]:
            n = (r + dr, c + dc)
            if 0 <= n[0] < g and 0 <= n[1] < g and not core.obstacles[n] and n not in seen:
                seen.add(n)
                queue.append(n)
    assert len(seen) == core.free_cells


def test_observation_shapes(core):
    for i in range(core.cfg.n_drones):
        assert core.observation(i).shape == (core.cfg.obs_dim,)
    assert core.state().shape == (core.cfg.state_dim,)


def test_invalid_moves_keep_drone_in_place():
    c = CoverageCore(EnvConfig(n_drones=1, n_obstacles=0))
    c.reset(0)
    c.positions[:] = [[0, 0]]
    c.step(np.array([1]))  # up, outside the grid
    assert tuple(c.positions[0]) == (0, 0)


def test_collisions_are_blocked_and_counted():
    c = CoverageCore(EnvConfig(n_drones=2, n_obstacles=0))
    c.reset(0)
    c.positions[:] = [[5, 5], [5, 7]]
    res = c.step(np.array([4, 3]))  # both move into (5, 6)
    assert res.collisions == 2
    assert c.positions.tolist() == [[5, 5], [5, 7]]


def test_swapping_places_is_a_collision():
    c = CoverageCore(EnvConfig(n_drones=2, n_obstacles=0))
    c.reset(0)
    c.positions[:] = [[5, 5], [5, 6]]
    res = c.step(np.array([4, 3]))
    assert res.collisions == 2


def test_reward_counts_new_cells(core):
    before = core.coverage
    res = core.step(np.zeros(core.cfg.n_drones, dtype=int))
    assert res.new_cells == 0
    assert res.reward == pytest.approx(-core.cfg.step_penalty)
    assert core.coverage == before


def test_episode_truncates_at_max_steps():
    c = CoverageCore(EnvConfig(max_steps=5))
    c.reset(0)
    for _ in range(4):
        assert not c.step(np.zeros(c.cfg.n_drones, dtype=int)).truncated
    assert c.step(np.zeros(c.cfg.n_drones, dtype=int)).truncated


def test_mask_from_observation_matches_simulator(core):
    rng = np.random.default_rng(0)
    for _ in range(50):
        for i in range(core.cfg.n_drones):
            assert np.array_equal(mask_from_observation(core.observation(i), core.cfg), core.valid_actions(i))
        core.step(rng.integers(0, 5, size=core.cfg.n_drones))
