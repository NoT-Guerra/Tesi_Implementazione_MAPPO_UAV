# Multi-Agent Reinforcement Learning for Cooperative UAV Navigation

A from-scratch **PyTorch implementation of MAPPO** (Multi-Agent Proximal Policy Optimization) for a fleet of drones that must cooperatively reach a shared hangar on a grid with randomly placed obstacles, benchmarked against a centralized **PPO** baseline (Stable-Baselines3).

This repository holds the code, trained models, benchmarks and LaTeX source of my Bachelor's thesis in Computer Science and Engineering at the University of Bologna (Cesena campus, November 2026).

📄 **Thesis (PDF, Italian):** [`Paper/tesi.pdf`](Paper/tesi.pdf)

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white)
![Gymnasium](https://img.shields.io/badge/Gymnasium-0081A5)
![Stable-Baselines3](https://img.shields.io/badge/Stable--Baselines3-PPO-555)

<p align="center">
  <img src="Paper/immagini/fig_3_1_simulazione.png" alt="Simulation: four drones, mountains and the hangar on a 10x10 grid" width="420">
</p>

---

## Table of contents

- [The problem](#the-problem)
- [The environment](#the-environment)
- [MAPPO architecture](#mappo-architecture)
- [PPO baseline](#ppo-baseline)
- [Conflict-resolution layer](#conflict-resolution-layer)
- [Results](#results)
- [Installation](#installation)
- [Usage](#usage)
- [Repository structure](#repository-structure)
- [Limitations and future work](#limitations-and-future-work)
- [Citation](#citation)

---

## The problem

A fleet of **N UAVs (1 to 4)** moves on a **10×10 grid** with **4 static obstacles** (mountains) that are randomly regenerated every episode. All drones must land on a **single shared hangar** within **100 steps**. Success is defined at the team level: an episode is successful only when **every** drone has landed.

Multi-agent RL makes this harder than it looks:

- **Combinatorial action space**: with 5 discrete actions per drone, the joint action space grows as 5ᴺ (625 joint actions for 4 drones).
- **Non-stationarity**: each drone's environment changes because the other drones are learning at the same time.
- **Credit assignment**: collision penalties are shared by the whole team, so it is hard for a single agent to know which of its actions caused them.

Thesis goals:

1. Build a Gymnasium-compatible environment, parametric in the number of drones, with full collision detection.
2. Implement MAPPO from scratch in PyTorch (parameter sharing, ego-centric observations) and compare it with a centralized PPO baseline.
3. Evaluate both systematically and reproducibly from 1 to 4 drones (3 seeds × 100 evaluation episodes).
4. Diagnose why performance collapses with 4 drones, including an extended 4,000,000-step training run, and identify the **deadlock** and **livelock** patterns responsible.
5. Design and validate a **conflict-resolution layer** applied at execution time, **without retraining** the policies.

## The environment

Implemented in [`src/env.py`](src/env.py) as `gymnasium.Env` subclasses (`SingleUAVEnv`, `MultiUAVEnv`) with Pygame rendering.

| Element | Definition |
|---|---|
| Grid | 10×10, 4 obstacles, 1 hangar, all placed at random in distinct cells |
| Actions (per drone) | `0` Stay, `1` Right, `2` Down, `3` Left, `4` Up (`MultiDiscrete([5]*N)` for the fleet) |
| Local observation `oᵢ` | Ego-centric coordinates: own position, hangar, obstacles, other drones (18 values for N = 4) |
| Global state `s` | All drones, hangar, obstacles (used only by the centralized critic) |
| Episode length | 100 steps (truncation) |

**Team reward**

| Event | Reward |
|---|---|
| Each step a drone is still flying | −1 |
| Hitting the map border or a mountain (move cancelled) | −10 |
| Drone-to-drone collision: *vertex* (same cell) or *edge* (head-on swap) | −20 (both drones blocked) |
| Drone lands on the hangar | +100 |

Drones that have already landed can share the hangar cell and no longer collide with anyone.

## MAPPO architecture

Implemented in [`src/mappo.py`](src/mappo.py), following the **CTDE** paradigm (*Centralized Training, Decentralized Execution*) of [Yu et al., 2022](https://arxiv.org/abs/2103.01955).

```mermaid
flowchart LR
    subgraph Execution["Decentralized execution (one shared network)"]
        O1["o₁ (local obs, drone 1)"] --> A["Actor π_θ<br/>Linear 18→128 + Tanh<br/>Linear 128→128 + Tanh<br/>Linear 128→5 → Categorical"]
        O2["o₂ … o_N"] --> A
        A --> ACT["a₁ … a_N ∈ {Stay, Right, Down, Left, Up}"]
    end
    subgraph Training["Centralized training only"]
        S["global state s"] --> C["Critic V_φ(s)<br/>Linear 18→128 + Tanh<br/>Linear 128→128 + Tanh<br/>Linear 128→1"]
    end
    ACT --> ENV[("MultiUAVEnv")]
    ENV -->|rollout buffer, 1024 steps| GAE["GAE (γ=0.99, λ=0.95)"]
    C --> GAE
    GAE -->|clipped PPO update| A
    GAE -->|clipped value loss| C
```

- **Decentralized actor with parameter sharing**: one network is applied to every drone's local observation, so the policy output size stays at 5 actions regardless of fleet size.
- **Centralized critic**: sees the full global state, used only during training to reduce the variance of the advantage estimates.
- **Custom rollout buffer** with Generalized Advantage Estimation.
- Orthogonal initialization, separate Adam optimizers, gradient clipping, TensorBoard logging, `save`/`load` to `.pt` checkpoints.

| Hyperparameter | Value |
|---|---|
| Hidden size | 128 (2 layers, Tanh) |
| Learning rate actor / critic | 3·10⁻⁴ / 1·10⁻³ (Adam, ε = 10⁻⁵) |
| Rollout length (`n_steps`) | 1024 |
| Minibatch size | 64 |
| PPO epochs per update | 10 |
| Clip ε | 0.2 (policy and value) |
| Entropy coefficient | 0.01 |
| Value loss coefficient | 0.5 |
| Max gradient norm | 0.5 |
| γ / λ (GAE) | 0.99 / 0.95 |

The original thesis diagram (Italian labels) is in [`Paper/immagini/fig_4_1_architettura_mappo.png`](Paper/immagini/fig_4_1_architettura_mappo.png).

## PPO baseline

A **centralized PPO** from Stable-Baselines3 (`MlpPolicy`, default hyperparameters): a single agent observes the global state and outputs the joint action of the whole fleet (`MultiDiscrete`). Because the two setups also differ in architecture, hyperparameters and library, the comparison does not isolate the effect of CTDE or parameter sharing alone.

## Conflict-resolution layer

The 4-drone analysis showed a **symmetric coordination dilemma**: drones sharing the same weights, in mirror-like situations, make the same deterministic choice and end up stuck next to the hangar or in one-cell corridors between a mountain and the map border. Entropy collapse during training makes this worse.

[`src/analisi/test_deadlock.py`](src/analisi/test_deadlock.py) adds an execution-time layer on top of the trained policies, **with no retraining**:

1. **Precedence rule**: when several drones contend for the same free cell, the one getting closer to the hangar moves first (ties broken by drone index); the others wait without penalty.
2. **Invalid-action masking**: logits set to −∞ for moves that leave the grid, hit a mountain, or stay still before landing.
3. **Anti-livelock**: forbids returning immediately to the previous cell (A ↔ B loops) and prefers the least-visited cells.

<p align="center">
  <img src="Paper/immagini/fig_8_1_strato_risoluzione.png" alt="Conflict-resolution layer flowchart" width="720">
</p>

> Note: the precedence rule needs to know every drone's intended move in the same step, so the combined system is no longer purely decentralized.

## Results

All numbers are **mean ± sample standard deviation over 3 training seeds (42, 123, 999)**, each evaluated on 100 deterministic episodes.

### Scalability from 1 to 4 drones

| Drones | Timesteps | MAPPO success | PPO success | MAPPO reward | PPO reward |
|:---:|:---:|:---:|:---:|:---:|:---:|
| 1 | 150k | **79.7 ± 4.9 %** | 76.7 ± 3.1 % | −115.6 ± 29.6 | −165.3 ± 41.2 |
| 2 | 450k | **69.0 ± 4.4 %** | 64.7 ± 2.5 % | −267.0 ± 73.8 | −330.7 ± 47.0 |
| 3 | 750k | 34.7 ± 8.1 % | **39.3 ± 5.5 %** | −868.9 ± 219.5 | −748.7 ± 128.7 |
| 4 | 1M | 22.7 ± 4.7 % | **26.3 ± 3.1 %** | −1517.4 ± 454.5 | −1191.5 ± 184.4 |

<p align="center">
  <img src="Paper/immagini/fig_6_1_success_rate.png" alt="Success rate vs. fleet size, MAPPO vs centralized PPO" width="560">
</p>

MAPPO is slightly ahead with 1–2 drones, PPO with 3–4; the gaps are within seed variability. Full table with training time, throughput, CPU and RAM: [`benchmarks/Comparativo/benchmark_aggregato_multi_seed.md`](benchmarks/Comparativo/benchmark_aggregato_multi_seed.md).

### Extended training with 4 drones (4M steps)

| Algorithm | Success rate | Mean reward | Training time |
|---|:---:|:---:|:---:|
| MAPPO | 18.0 ± 6.6 % | −1083.3 ± 96.5 | ~90 min |
| PPO | **41.0 ± 7.5 %** | −1011.6 ± 163.1 | ~57 min |

Training longer does not help MAPPO: its policy entropy collapses and it converges to near-deterministic behaviour that cannot break symmetric deadlocks. Details: [`benchmarks/EXTENDED_4UAV/`](benchmarks/EXTENDED_4UAV/benchmark_aggregato_multi_seed.md).

<p align="center">
  <img src="Paper/immagini/fig_7_1_4uav_1M_vs_4M.png" alt="4 drones: 1M vs 4M training steps" width="560">
</p>

### Conflict-resolution layer (4 drones, 300 episodes, no retraining)

| Metric | MAPPO | MAPPO + layer | PPO | PPO + layer |
|---|:---:|:---:|:---:|:---:|
| Successful episodes | 64/300 (21.3 %) | **297/300 (99.0 %)** | 141/300 (47.0 %) | **300/300 (100 %)** |
| Recorded vertex collisions | 7,444 | 2 | 6,002 | 3 |
| Persistent deadlocks next to the hangar | 22 | 0 | 15 | 0 |
| Persistent deadlocks in 1-cell corridors | 29 | 0 | 37 | 0 |

The drop in recorded collisions partly reflects conflicts intercepted by the layer before they happen, so it should be read together with the number of layer interventions. These results use the training seeds and do not measure generalization to unseen seeds. Step-by-step traces of every critical scenario: [`benchmarks/risultati_deadlock/risultati_deadlock.md`](benchmarks/risultati_deadlock/risultati_deadlock.md).

<p align="center">
  <img src="Paper/immagini/fig_8_3_strato_sr_collisioni.png" alt="Success rate and collisions with and without the conflict-resolution layer" width="560">
</p>

All thesis figures are in [`Paper/immagini/`](Paper/immagini/) (labels in Italian).

## Installation

Requires **Python 3.10+**. A GPU is optional; training runs on CPU too.

```bash
git clone https://github.com/NoT-Guerra/Tesi_Implementazione_MAPPO_UAV.git
cd Tesi_Implementazione_MAPPO_UAV

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

Dependencies: `torch`, `gymnasium`, `stable-baselines3`, `numpy`, `pygame-ce`, `matplotlib`, `tensorboard`, `psutil`.

## Usage

Scripts import each other by module name, so run them **from the `src/` folder**:

```bash
cd src
```

### Watch a trained fleet (Pygame GUI)

Pretrained checkpoints for every configuration are included in [`models/`](models/).

```bash
# MAPPO, 4 drones, model trained for 4M steps (seed 42)
python test.py --uavs 4 --algo mappo --models-dir models/EXTENDED_4UAV --episodes 5

# Centralized PPO, 2 drones, seed 123
python test.py --uavs 2 --algo ppo --seed 123
```

Useful flags: `--delay` (seconds between frames), `--model-path` (explicit `.pt`/`.zip` file).

### Train a model

```bash
# MAPPO with 3 drones
python train.py --uavs 3 --algo mappo --timesteps 750000 --seed 42

# PPO baseline with 3 drones
python train.py --uavs 3 --algo ppo --timesteps 750000 --seed 42
```

Models are saved to `models/` and logs to `tensorboard_logs/`. Monitor training with:

```bash
tensorboard --logdir ../tensorboard_logs
```

### Reproduce the benchmarks

```bash
# MAPPO vs PPO from 1 to 4 drones for one seed (calibrated budgets: 150k, 450k, 750k, 1M)
python benchmark.py --seed 42

# Aggregate the seeds into mean ± std tables and plots
python aggregate_benchmarks.py --seeds 42,123,999

# Extended 4-drone run (4M steps per seed, several hours)
python run_extended_4uav.py --seeds 42,123,999
```

### Analysis

```bash
# Reward breakdown (step, border/mountain, drone collisions, landing bonus)
python analisi/analisi_reward.py --uavs 4

# Deadlock scenarios: compare standard policy vs. conflict-resolution layer
python analisi/test_deadlock.py --precedence compare
python analisi/test_deadlock.py --scenario all --render   # with Pygame visualisation
```

## Repository structure

```
.
├── src/
│   ├── env.py                  # Gymnasium environments (single and multi-UAV), collisions, rendering
│   ├── mappo.py                # MAPPO: actor, centralized critic, rollout buffer, GAE, training loop
│   ├── train.py                # Training CLI (MAPPO or PPO)
│   ├── test.py                 # Visual evaluation of trained policies
│   ├── benchmark.py            # MAPPO vs PPO benchmark with CPU/RAM/GPU monitoring
│   ├── aggregate_benchmarks.py # Multi-seed aggregation (mean ± std)
│   ├── run_extended_4uav.py    # 4-drone, 4M-step study
│   └── analisi/
│       ├── analisi_reward.py   # Reward decomposition
│       └── test_deadlock.py    # Deadlock scenarios + conflict-resolution layer
├── models/                     # Trained checkpoints (.pt = MAPPO, .zip = PPO) per seed
├── benchmarks/                 # CSV / Markdown / PNG results
├── tensorboard_logs/           # Training curves
├── images/                     # Sprites for the Pygame renderer
└── Paper/                      # Thesis LaTeX source, figures and PDF
```

## Limitations and future work

- The environment is a discrete grid with full observability; moving to continuous dynamics or a physics simulator is the next step towards real drones.
- MAPPO and PPO differ in implementation and hyperparameters, so the comparison is not a pure ablation of CTDE.
- Possible extensions: an agent ID or selective parameter sharing to break symmetry inside the policy, decentralized precedence through local communication, action masking during training, evaluation on unseen seeds and fleets of 5+ drones.

## Citation

```bibtex
@thesis{guerra2026mappo,
  author = {Guerra, Nicholas},
  title  = {Multi-Agent Reinforcement Learning for Cooperative UAV Navigation},
  school = {Alma Mater Studiorum - Università di Bologna},
  type   = {Bachelor's thesis},
  year   = {2026},
  note   = {Supervisor: Andrea Piroddi}
}
```

## Author

**Nicholas Guerra** · [GitHub @NoT-Guerra](https://github.com/NoT-Guerra)
