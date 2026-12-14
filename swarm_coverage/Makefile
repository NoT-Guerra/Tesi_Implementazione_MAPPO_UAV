.PHONY: install train evaluate export test lint run docker-test clean

PY ?= python

install:            ## Python package with training and dev extras
	$(PY) -m pip install -e ".[train,dev]"

train:              ## Train MAPPO (about 30 min on 4 CPU cores)
	$(PY) -m swarm_marl.train --steps 3000000 --out runs/mappo
	cp runs/mappo/actor_best.pt models/actor.pt
	cp runs/mappo/training_log.csv models/training_log.csv

evaluate:           ## Compare against baselines, write docs/ results, plots and GIF
	$(PY) -m swarm_marl.evaluate --ckpt models/actor.pt --episodes 100
	$(PY) -c "from pathlib import Path; from swarm_marl.render import plot_training; plot_training(Path('models/training_log.csv'), Path('docs/training_curves.png'))"

export:             ## Export the actor for the C++ controllers
	$(PY) -m swarm_marl.export --ckpt models/actor.pt

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check src tests ros2_ws/src/swarm_sim
	$(PY) -m ruff format --check src tests ros2_ws/src/swarm_sim

run:                ## Full ROS 2 simulation in Docker
	docker compose up --build --abort-on-container-exit --exit-code-from sim

docker-test:        ## C++ unit tests inside the ROS 2 image
	docker build -f docker/Dockerfile --target test -t marl-drone-swarm:test .

clean:
	rm -rf runs output .pytest_cache
