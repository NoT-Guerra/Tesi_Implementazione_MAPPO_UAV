"""MAPPO: PPO with a shared decentralised actor and a centralised critic.

Centralised training, decentralised execution (CTDE): during training the
critic sees the global state, while at run time each drone only needs its own
observation and the actor network. All drones share the actor parameters.
"""

from __future__ import annotations

import csv
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import torch
from torch import nn

from swarm_marl.core import N_ACTIONS, CoverageCore, EnvConfig


class Actor(nn.Module):
    """Plain ReLU MLP, so it can be re-implemented in a few lines of C++."""

    def __init__(self, obs_dim: int, hidden: int = 256):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(obs_dim, hidden),
            nn.ReLU(),
            nn.Linear(hidden, hidden),
            nn.ReLU(),
            nn.Linear(hidden, N_ACTIONS),
        )

    def forward(self, obs: torch.Tensor, mask: torch.Tensor | None = None) -> torch.Tensor:
        logits = self.net(obs)
        if mask is not None:
            logits = logits.masked_fill(~mask, -1e9)
        return logits


class Critic(nn.Module):
    def __init__(self, state_dim: int, hidden: int = 256):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(state_dim, hidden),
            nn.ReLU(),
            nn.Linear(hidden, hidden),
            nn.ReLU(),
            nn.Linear(hidden, 1),
        )

    def forward(self, state: torch.Tensor) -> torch.Tensor:
        return self.net(state).squeeze(-1)


@dataclass
class TrainConfig:
    total_steps: int = 1_000_000  # environment steps (all drones move per step)
    n_envs: int = 16
    rollout_len: int = 128
    gamma: float = 0.99
    gae_lambda: float = 0.95
    clip: float = 0.2
    lr: float = 3e-4
    epochs: int = 4
    minibatches: int = 4
    entropy_start: float = 0.02
    entropy_end: float = 0.002
    value_coef: float = 0.5
    max_grad_norm: float = 0.5
    eval_every: int = 10
    eval_episodes: int = 20
    seed: int = 0


class SwarmPolicy:
    """Deterministic or sampled actions from a trained actor."""

    def __init__(self, actor: Actor, cfg: EnvConfig, greedy: bool = True, seed: int = 0):
        self.actor = actor.eval()
        self.cfg = cfg
        self.greedy = greedy
        self.gen = torch.Generator().manual_seed(seed)

    @torch.no_grad()
    def act(self, core: CoverageCore) -> np.ndarray:
        n = core.cfg.n_drones
        obs = torch.as_tensor(np.stack([core.observation(i) for i in range(n)]))
        mask = torch.as_tensor(np.stack([core.valid_actions(i) for i in range(n)]))
        logits = self.actor(obs, mask)
        if self.greedy:
            return logits.argmax(-1).numpy()
        probs = torch.softmax(logits, -1)
        return torch.multinomial(probs, 1, generator=self.gen).squeeze(-1).numpy()


def run_episode(policy, cfg: EnvConfig, seed: int, record: bool = False) -> dict:
    """Play one episode and return coverage metrics (optionally all frames)."""
    core = CoverageCore(cfg)
    core.reset(seed)
    curve = [core.coverage]
    frames = [_snapshot(core)] if record else None
    collisions = 0
    ret = 0.0
    while True:
        res = core.step(policy.act(core))
        ret += res.reward
        collisions += res.collisions
        curve.append(core.coverage)
        if record:
            frames.append(_snapshot(core))
        if res.terminated or res.truncated:
            break
    curve_arr = np.array(curve)
    reach90 = np.flatnonzero(curve_arr >= 0.9)
    return {
        "return": ret,
        "coverage": core.coverage,
        "steps": core.t,
        "steps_to_90": int(reach90[0]) if len(reach90) else cfg.max_steps,
        "completed": core.coverage >= 1.0,
        "collisions": collisions,
        "curve": curve_arr,
        "frames": frames,
    }


def _snapshot(core: CoverageCore) -> dict:
    return {
        "obstacles": core.obstacles.copy(),
        "covered": core.covered.copy(),
        "positions": core.positions.copy(),
        "t": core.t,
        "coverage": core.coverage,
    }


def train(env_cfg: EnvConfig, cfg: TrainConfig, out_dir: Path, log=print) -> Actor:
    out_dir.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(cfg.seed)
    torch.set_num_threads(max(1, torch.get_num_threads()))
    rng = np.random.default_rng(cfg.seed)
    n_agents = env_cfg.n_drones
    actor, critic = Actor(env_cfg.obs_dim), Critic(env_cfg.state_dim)
    optim = torch.optim.Adam(list(actor.parameters()) + list(critic.parameters()), lr=cfg.lr)

    envs = [CoverageCore(env_cfg) for _ in range(cfg.n_envs)]
    for env in envs:
        env.reset(int(rng.integers(1 << 30)))

    T, E, A = cfg.rollout_len, cfg.n_envs, n_agents
    buf_obs = np.zeros((T, E, A, env_cfg.obs_dim), dtype=np.float32)
    buf_mask = np.zeros((T, E, A, N_ACTIONS), dtype=bool)
    buf_state = np.zeros((T, E, env_cfg.state_dim), dtype=np.float32)
    buf_act = np.zeros((T, E, A), dtype=np.int64)
    buf_logp = np.zeros((T, E, A), dtype=np.float32)
    buf_rew = np.zeros((T, E), dtype=np.float32)
    buf_done = np.zeros((T, E), dtype=np.float32)  # episode ended after step t
    buf_trunc_val = np.zeros((T, E), dtype=np.float32)  # bootstrap value on truncation
    buf_val = np.zeros((T, E), dtype=np.float32)

    iterations = cfg.total_steps // (T * E)
    log_path = out_dir / "training_log.csv"
    fields = [
        "iteration",
        "env_steps",
        "episodes",
        "mean_return",
        "mean_coverage",
        "mean_length",
        "eval_coverage",
        "eval_steps_to_90",
        "eval_completed",
        "seconds",
    ]
    with log_path.open("w", newline="") as f:
        csv.DictWriter(f, fieldnames=fields).writeheader()

    ep_returns = np.zeros(E)
    finished: list[tuple[float, float, int]] = []
    best_score = -np.inf
    t_start = time.time()

    for it in range(1, iterations + 1):
        frac = (it - 1) / max(1, iterations - 1)
        ent_coef = cfg.entropy_start + frac * (cfg.entropy_end - cfg.entropy_start)
        for g in optim.param_groups:
            g["lr"] = cfg.lr * (1.0 - 0.9 * frac)

        for t in range(T):
            for e, env in enumerate(envs):
                buf_obs[t, e] = np.stack([env.observation(i) for i in range(A)])
                buf_mask[t, e] = np.stack([env.valid_actions(i) for i in range(A)])
                buf_state[t, e] = env.state()
            with torch.no_grad():
                logits = actor(torch.as_tensor(buf_obs[t]), torch.as_tensor(buf_mask[t]))
                dist = torch.distributions.Categorical(logits=logits)
                act = dist.sample()
                buf_act[t] = act.numpy()
                buf_logp[t] = dist.log_prob(act).numpy()
                buf_val[t] = critic(torch.as_tensor(buf_state[t])).numpy()
            for e, env in enumerate(envs):
                res = env.step(buf_act[t, e])
                buf_rew[t, e] = res.reward
                ep_returns[e] += res.reward
                if res.terminated or res.truncated:
                    if res.truncated:
                        with torch.no_grad():
                            buf_trunc_val[t, e] = critic(torch.as_tensor(env.state())).item()
                    else:
                        buf_trunc_val[t, e] = 0.0
                    finished.append((ep_returns[e], env.coverage, env.t))
                    ep_returns[e] = 0.0
                    env.reset(int(rng.integers(1 << 30)))
                    buf_done[t, e] = 1.0
                else:
                    buf_done[t, e] = 0.0

        # GAE over the team value
        with torch.no_grad():
            last_val = critic(torch.as_tensor(np.stack([env.state() for env in envs]))).numpy()
        adv = np.zeros((T, E), dtype=np.float32)
        gae = np.zeros(E, dtype=np.float32)
        for t in reversed(range(T)):
            next_val = last_val if t == T - 1 else buf_val[t + 1]
            # On episode end, bootstrap from the truncation value (0 if terminated)
            next_val = np.where(buf_done[t] > 0, buf_trunc_val[t], next_val)
            not_done = 1.0 - buf_done[t]
            delta = buf_rew[t] + cfg.gamma * next_val - buf_val[t]
            gae = delta + cfg.gamma * cfg.gae_lambda * not_done * gae
            adv[t] = gae
        ret = adv + buf_val

        # Flatten: actor samples are (T*E*A), critic samples are (T*E)
        obs_f = torch.as_tensor(buf_obs.reshape(T * E, A, -1))
        mask_f = torch.as_tensor(buf_mask.reshape(T * E, A, -1))
        act_f = torch.as_tensor(buf_act.reshape(T * E, A))
        logp_f = torch.as_tensor(buf_logp.reshape(T * E, A))
        state_f = torch.as_tensor(buf_state.reshape(T * E, -1))
        adv_f = torch.as_tensor(adv.reshape(T * E))
        ret_f = torch.as_tensor(ret.reshape(T * E))
        adv_f = (adv_f - adv_f.mean()) / (adv_f.std() + 1e-8)

        n = T * E
        mb = n // cfg.minibatches
        for _ in range(cfg.epochs):
            perm = torch.randperm(n)
            for k in range(cfg.minibatches):
                idx = perm[k * mb : (k + 1) * mb]
                logits = actor(obs_f[idx], mask_f[idx])
                dist = torch.distributions.Categorical(logits=logits)
                logp = dist.log_prob(act_f[idx])
                ratio = torch.exp(logp - logp_f[idx])
                a = adv_f[idx].unsqueeze(-1)
                pg_loss = -torch.min(ratio * a, ratio.clamp(1 - cfg.clip, 1 + cfg.clip) * a).mean()
                v_loss = ((critic(state_f[idx]) - ret_f[idx]) ** 2).mean()
                entropy = dist.entropy().mean()
                loss = pg_loss + cfg.value_coef * v_loss - ent_coef * entropy
                optim.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(
                    list(actor.parameters()) + list(critic.parameters()), cfg.max_grad_norm
                )
                optim.step()

        row = {
            "iteration": it,
            "env_steps": it * T * E,
            "episodes": len(finished),
            "mean_return": np.mean([f[0] for f in finished]) if finished else np.nan,
            "mean_coverage": np.mean([f[1] for f in finished]) if finished else np.nan,
            "mean_length": np.mean([f[2] for f in finished]) if finished else np.nan,
            "eval_coverage": "",
            "eval_steps_to_90": "",
            "eval_completed": "",
            "seconds": round(time.time() - t_start, 1),
        }
        finished.clear()
        if it % cfg.eval_every == 0 or it == iterations:
            policy = SwarmPolicy(actor, env_cfg, greedy=True)
            res = [run_episode(policy, env_cfg, seed=10_000 + s) for s in range(cfg.eval_episodes)]
            actor.train()
            row["eval_coverage"] = float(np.mean([r["coverage"] for r in res]))
            row["eval_steps_to_90"] = float(np.mean([r["steps_to_90"] for r in res]))
            row["eval_completed"] = float(np.mean([r["completed"] for r in res]))
            # Prefer full coverage, then speed
            score = row["eval_coverage"] * 100 - row["eval_steps_to_90"] * 0.1
            if score > best_score:
                best_score = score
                torch.save({"actor": actor.state_dict(), "env": asdict(env_cfg)}, out_dir / "actor_best.pt")
            log(
                f"it {it}/{iterations} steps {row['env_steps']} ret {row['mean_return']:.2f} "
                f"cov {row['mean_coverage']:.3f} | eval cov {row['eval_coverage']:.3f} "
                f"t90 {row['eval_steps_to_90']:.1f} done {row['eval_completed']:.2f} "
                f"({row['seconds']}s)"
            )
        with log_path.open("a", newline="") as f:
            csv.DictWriter(f, fieldnames=fields).writerow(row)

    torch.save({"actor": actor.state_dict(), "env": asdict(env_cfg)}, out_dir / "actor_last.pt")
    return actor


def load_actor(path: Path) -> tuple[Actor, EnvConfig]:
    ckpt = torch.load(path, map_location="cpu", weights_only=True)
    env_cfg = EnvConfig(**ckpt["env"])
    actor = Actor(env_cfg.obs_dim)
    actor.load_state_dict(ckpt["actor"])
    return actor.eval(), env_cfg
