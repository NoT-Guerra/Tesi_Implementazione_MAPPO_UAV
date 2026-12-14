# ROS 2 Jazzy image with the simulator (Python) and drone controllers (C++)
FROM ros:jazzy-ros-base AS build

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3-numpy python3-matplotlib python3-imageio \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /ws
# The simulator reuses the training environment (NumPy only, no PyTorch)
COPY src ./src
ENV PYTHONPATH=/ws/src

COPY models ./models
COPY ros2_ws/src ./ros2_ws/src
RUN . /opt/ros/jazzy/setup.sh \
    && cd ros2_ws \
    && colcon build --event-handlers console_direct- --cmake-args -DCMAKE_BUILD_TYPE=Release

COPY docker/entrypoint.sh /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
CMD ["ros2", "launch", "swarm_sim", "swarm.launch.py"]

# `docker build --target test` runs the C++ unit tests (CI)
FROM build AS test
RUN . /opt/ros/jazzy/setup.sh && cd ros2_ws \
    && colcon test --packages-select swarm_control --event-handlers console_direct+ \
    && colcon test-result --verbose

FROM build AS runtime
