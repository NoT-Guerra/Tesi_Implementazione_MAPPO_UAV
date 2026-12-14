# Drone swarm coverage with MAPPO and ROS 2

[![Swarm coverage CI](https://github.com/NoT-Guerra/Tesi_Implementazione_MAPPO_UAV/actions/workflows/swarm-coverage.yml/badge.svg?branch=sviluppi_futuri)](https://github.com/NoT-Guerra/Tesi_Implementazione_MAPPO_UAV/actions/workflows/swarm-coverage.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white)
![ROS 2](https://img.shields.io/badge/ROS%202-Jazzy-22314E?logo=ros)
![C++17](https://img.shields.io/badge/C%2B%2B-17-00599C?logo=cplusplus)

A follow-up to my Bachelor's thesis on MAPPO for cooperative UAV navigation
(the rest of this repository). Here a team of drones learns to **cover an
unknown area together** as fast as possible. The policy is trained in Python
with **MAPPO** and then runs on **one C++ ROS 2 node per drone**, each in its
own container, with a single command.

<p align="center">
  <img src="docs/demo.gif" alt="MAPPO, greedy frontier and random walk covering the same map" width="760">
</p>

*Same unseen map, same start: MAPPO (left) against a greedy frontier planner
and a random walk. Green cells have been seen by at least one drone.*

## Results

Measured on **100 random maps never used in training or model selection**
(20×20 grid, random obstacles, 4 drones, 100-step budget).

| Policy | Steps to 90% coverage | Maps fully covered | Steps to 100% (completed maps) | Collisions / episode |
|---|:---:|:---:|:---:|:---:|
| **MAPPO (this work)** | **34.8 ± 3.7** | **99%** | **55.8** | **0.04** |
| Greedy frontier | 43.5 ± 8.2 | 96% | 65.5 | 10.16 |
| Random walk | did not reach 90% | 0% | n/a | 15.51 |

- MAPPO reaches 90% coverage **20% faster** than the greedy frontier baseline,
  where every drone flies the shortest path to its nearest unseen cell.
- The drones learn to **spread out**: collisions drop from about 10 per
  episode to 0.04, with no hand-written coordination rule.
- The spread across maps is less than half that of the baseline
  (standard deviation 3.7 against 8.2 steps), so the behaviour is more
  predictable.

<p align="center">
  <img src="docs/coverage_curves.png" alt="Mean coverage over time for each policy" width="520">
</p>

**Fleet-size generalisation.** The observation does not depend on how many
drones are flying, so the network trained with 4 drones runs unchanged on
fleets of 2 to 6 (50 unseen maps per size):

| Drones | MAPPO steps to 90% | Greedy steps to 90% | MAPPO maps fully covered | Greedy maps fully covered |
|:---:|:---:|:---:|:---:|:---:|
| 2 | **66.4** | 78.0 | **58%** | 8% |
| 3 | **44.7** | 55.7 | **96%** | 90% |
| 4 | **34.7** | 43.8 | **100%** | 98% |
| 5 | **29.8** | 36.4 | **100%** | 98% |
| 6 | **27.8** | 34.4 | **100%** | 100% |

With 2 drones the 100-step budget is simply too short to cover the whole map.
Raw numbers: [`docs/results.json`](docs/results.json).

### Training

About **33 minutes on 4 CPU cores** (3 M environment steps, no GPU). The
checkpoint is chosen on a separate set of validation maps.

<p align="center">
  <img src="docs/training_curves.png" alt="Training reward and validation steps-to-90% over training" width="760">
</p>

## How this extends the thesis

The thesis ends with a list of future work. This project tackles several
items of that list on a new cooperative task:

| Thesis future work | What is done here |
|---|---|
| Move towards a real robotics stack | Policy exported from PyTorch and executed by **C++ ROS 2 nodes**, one process and one container per drone, talking only over ROS 2 topics |
| Action masking during training | Invalid moves are masked in the actor during **training and execution**; the C++ node rebuilds the mask from its own observation |
| Evaluation on unseen seeds | Every number above comes from maps never seen during training or checkpoint selection |
| Fleets of 5+ drones | The same network covers maps with **2 to 6 drones** without retraining |
| Symmetric deadlocks of shared policies | Ego-centric views that include nearby drones; on this task the shared policy shows no persistent deadlocks and 0.04 collisions per episode |

## The task

| Element | Definition |
|---|---|
| World | 20×20 grid, 5 random rectangular obstacles, regenerated every episode; unreachable pockets are filled |
| Drones | 4 (configurable), start together in a random corner |
| Sensor | each drone sees the 3×3 cells below it; the coverage map is shared |
| Actions | `0` stay, `1` up, `2` down, `3` left, `4` right |
| Collisions | two drones entering the same cell or swapping cells are both stopped |
| Team reward | `+10 × new cells / free cells`, `−0.01` per step, `−0.1` per blocked drone |
| End | every free cell covered, or 100 steps |

**Local observation (273 values, the only input to each drone at run time):**
a 9×9 egocentric window with three channels (unseen cells, obstacles or
outside, other drones), the drone's position, the elapsed time, a unit vector
pointing to the mass of unseen cells, and a 5×5 coarse map of what is still
unseen.

## Architecture

```mermaid
flowchart LR
    subgraph Training["Training (Python, PyTorch)"]
        ENV["CoverageCore<br/>(NumPy, PettingZoo wrapper)"] --> BUF["Rollouts from 16 envs"]
        BUF --> ACT["Shared actor MLP<br/>273→256→256→5, ReLU<br/>+ action mask"]
        BUF --> CRI["Centralised critic<br/>global state 1201→256→256→1"]
        ACT --> EXP["export.py<br/>actor_mlp.txt"]
    end
    subgraph Runtime["Runtime (docker compose, ROS 2 Jazzy)"]
        SIM["sim container<br/>swarm_sim (Python node)<br/>same CoverageCore"]
        D0["drone_0 container<br/>drone_controller (C++)"]
        D1["drone_1 … drone_3<br/>drone_controller (C++)"]
        SIM -- "/drone_i/observation" --> D0
        SIM -- "/drone_i/observation" --> D1
        D0 -- "/drone_i/action" --> SIM
        D1 -- "/drone_i/action" --> SIM
        SIM -- "/swarm/coverage_map<br/>/swarm/drones (RViz)" --> VIZ["RViz / Foxglove"]
    end
    EXP --> D0
    EXP --> D1
```

- **CTDE, as in the thesis**: the critic sees the whole map during training;
  at run time each drone needs only its own observation and the shared actor.
- **One source of truth for the dynamics**: the ROS 2 simulator imports the
  same `CoverageCore` used in training, so there is no sim-to-sim gap.
- **C++ inference without libtorch**: the actor is a plain MLP exported to a
  text file. A gtest checks the C++ logits against PyTorch to 1e-3, and the
  ROS 2 run reproduces the Python episode step for step (same seed, 50 steps,
  90% reached at step 32 in both).
- The simulator publishes `/swarm/coverage_map` (`nav_msgs/OccupancyGrid`),
  `/swarm/drones` (`visualization_msgs/MarkerArray`) and `/swarm/coverage`
  for live viewing; it waits for every drone's action and falls back to
  "hover" if a controller does not answer in time.

## Quick start

### Run the swarm (Docker only)

```bash
cd swarm_coverage
docker compose up --build
```

This starts the simulator and four drone containers, flies one episode on an
unseen map and writes `output/episode_00.gif` and `output/episode_00.json`.
All containers stop on their own at the end. Set `EPISODES` in `.env` (see
`.env.example`) to fly more maps.

<p align="center">
  <img src="docs/ros2_demo.gif" alt="Episode flown by the C++ ROS 2 controllers" width="300">
</p>

### Train and evaluate (Python)

```bash
cd swarm_coverage
python -m venv .venv && source .venv/bin/activate
pip install -e ".[train,dev]"

make train      # ~30 min on CPU, writes runs/mappo and models/actor.pt
make export     # models/actor_mlp.txt + fixture for the C++ test
make evaluate   # docs/results.md, plots and demo GIF
make test lint  # pytest + ruff
make docker-test  # colcon build + gtest inside the ROS 2 image
```

## Repository layout

```
swarm_coverage/
├── src/swarm_marl/
│   ├── core.py            # environment dynamics, observations, global state (NumPy only)
│   ├── pettingzoo_env.py  # PettingZoo ParallelEnv wrapper
│   ├── mappo.py           # MAPPO: shared actor, centralised critic, GAE, training loop
│   ├── baselines.py       # random walk and greedy frontier planner
│   ├── train.py / evaluate.py / export.py / render.py
├── ros2_ws/src/
│   ├── swarm_interfaces/  # Observation.msg, Action.msg
│   ├── swarm_control/     # C++ MLP inference + drone_controller node + gtest
│   └── swarm_sim/         # simulator node and launch file
├── models/                # trained actor (.pt), exported MLP, training log
├── docs/                  # results, plots, GIFs
├── docker/ docker-compose.yml Makefile
└── tests/                 # pytest suite (dynamics, PettingZoo API, training, export)
```

## Limitations and next steps

- Grid world with perfect localisation and a shared map; the next step is a
  physics simulator (Gazebo with PX4 SITL) where the discrete moves become
  waypoints for a position controller.
- One training seed; the thesis protocol of 3 seeds × 100 episodes would give
  error bars across training runs as well.
- The map is shared instantly by all drones. Limited-range communication
  would make the task closer to real swarms.
- Moving obstacles and a target-search variant would test the same pipeline
  on harder tasks.

## License

MIT, see [LICENSE](LICENSE).
