"""Rendering helpers: single frames, demo GIFs and result plots."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from swarm_marl.core import CoverageCore

# Colour palette (RGB)
FREE = (236, 239, 244)
COVERED = (163, 207, 187)
OBSTACLE = (59, 66, 82)
DRONE_COLOURS = [(208, 73, 73), (52, 120, 200), (230, 160, 40), (140, 80, 180), (30, 150, 150)]


def draw_frame(core_or_snapshot, cell: int = 16) -> np.ndarray:
    """Return an RGB uint8 image of the grid."""
    if isinstance(core_or_snapshot, CoverageCore):
        obstacles, covered = core_or_snapshot.obstacles, core_or_snapshot.covered
        positions = core_or_snapshot.positions
    else:
        obstacles = core_or_snapshot["obstacles"]
        covered = core_or_snapshot["covered"]
        positions = core_or_snapshot["positions"]
    g = obstacles.shape[0]
    img = np.empty((g, g, 3), dtype=np.uint8)
    img[:] = FREE
    img[covered] = COVERED
    img[obstacles] = OBSTACLE
    img = img.repeat(cell, axis=0).repeat(cell, axis=1)
    img[::cell, :] = 210
    img[:, ::cell] = 210
    yy, xx = np.mgrid[0:cell, 0:cell]
    disk = (yy - cell / 2 + 0.5) ** 2 + (xx - cell / 2 + 0.5) ** 2 <= (cell * 0.38) ** 2
    for k, (r, c) in enumerate(positions):
        patch = img[r * cell : (r + 1) * cell, c * cell : (c + 1) * cell]
        patch[disk] = DRONE_COLOURS[k % len(DRONE_COLOURS)]
    return img


def save_gif(episodes: dict[str, list[dict]], path: Path, fps: int = 8) -> None:
    """Side-by-side GIF of several policies playing the same map."""
    import matplotlib

    matplotlib.use("Agg")
    import imageio.v2 as imageio
    import matplotlib.pyplot as plt

    names = list(episodes)
    length = max(len(f) for f in episodes.values())
    fig, axes = plt.subplots(1, len(names), figsize=(3.2 * len(names), 3.9), dpi=80)
    axes = np.atleast_1d(axes)
    images = []
    for ax, name in zip(axes, names, strict=True):
        ax.set_xticks([])
        ax.set_yticks([])
        images.append(ax.imshow(draw_frame(episodes[name][0])))
    titles = [ax.set_title(f"{n}\nstep 0", fontsize=10) for ax, n in zip(axes, names, strict=True)]
    fig.tight_layout(pad=1.2)
    frames = []
    for t in range(length):
        for name, im, title in zip(names, images, titles, strict=True):
            snap = episodes[name][min(t, len(episodes[name]) - 1)]
            im.set_data(draw_frame(snap))
            title.set_text(f"{name}\nstep {snap['t']:3d}  coverage {snap['coverage']:.0%}")
        fig.canvas.draw()
        frames.append(np.asarray(fig.canvas.buffer_rgba())[..., :3].copy())
    frames += [frames[-1]] * fps * 2  # hold the final frame
    plt.close(fig)
    imageio.mimsave(path, frames, duration=1000 / fps, loop=0)


def plot_training(log_csv: Path, path: Path) -> None:
    import csv

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    with log_csv.open() as f:
        rows = list(csv.DictReader(f))
    steps = np.array([float(r["env_steps"]) for r in rows]) / 1e6
    ret = np.array([float(r["mean_return"]) for r in rows])
    ev = [r for r in rows if r["eval_steps_to_90"]]
    ev_steps = np.array([float(r["env_steps"]) for r in ev]) / 1e6
    ev_t90 = np.array([float(r["eval_steps_to_90"]) for r in ev])
    k = 10
    smooth = lambda x: np.convolve(x, np.ones(k) / k, mode="valid")  # noqa: E731
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 3.6), dpi=110)
    a1.plot(steps, ret, color="#9db4d8", lw=0.8)
    a1.plot(steps[k - 1 :], smooth(ret), color="#2f5fa7", lw=2)
    a1.set(xlabel="environment steps (M)", ylabel="episode team return", title="Training reward")
    a2.plot(ev_steps, ev_t90, color="#2b8a5f", lw=1.5, marker="o", ms=2)
    a2.set(
        xlabel="environment steps (M)",
        ylabel="steps to reach 90% coverage",
        title="Validation maps (argmax policy, lower is better)",
    )
    for a in (a1, a2):
        a.grid(alpha=0.3)
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def plot_coverage_curves(curves: dict[str, np.ndarray], path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colours = {"MAPPO (ours)": "#2f5fa7", "Greedy frontier": "#e0a030", "Random walk": "#999999"}
    fig, ax = plt.subplots(figsize=(6, 3.6), dpi=110)
    for name, c in curves.items():
        ax.plot(np.arange(len(c)), c * 100, label=name, lw=2, color=colours.get(name))
    ax.axhline(90, ls="--", color="#bbb", lw=1)
    ax.set(xlabel="step", ylabel="mean coverage (%)", title="Coverage over time (100 test maps)")
    ax.legend(frameon=False)
    ax.grid(alpha=0.3)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
