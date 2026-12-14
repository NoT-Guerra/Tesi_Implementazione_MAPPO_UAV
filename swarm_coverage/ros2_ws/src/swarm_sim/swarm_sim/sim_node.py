"""ROS 2 simulator node for the drone swarm.

It owns the world (the same ``swarm_marl.core`` used in training), sends each
drone its local observation, waits for every drone's action and then advances
the simulation. Coverage, an occupancy grid and RViz markers are published
for visualisation; at the end of each episode the node writes a GIF and a
JSON summary to ``output_dir``.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import rclpy
from nav_msgs.msg import OccupancyGrid
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from std_msgs.msg import Float32
from swarm_interfaces.msg import Action, Observation
from visualization_msgs.msg import Marker, MarkerArray

from swarm_marl.core import CoverageCore, EnvConfig


class SwarmSimNode(Node):
    def __init__(self) -> None:
        super().__init__("swarm_sim")
        self.n_drones = self.declare_parameter("n_drones", 4).value
        self.seed = self.declare_parameter("seed", 1_000_003).value
        self.episodes = self.declare_parameter("episodes", 1).value
        self.rate_hz = self.declare_parameter("rate_hz", 10.0).value
        self.action_timeout = self.declare_parameter("action_timeout_s", 2.0).value
        self.wait_for_drones_s = self.declare_parameter("wait_for_drones_s", 30.0).value
        self.output_dir = Path(self.declare_parameter("output_dir", "output").value)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.core = CoverageCore(EnvConfig(n_drones=self.n_drones))
        qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
        self.obs_pubs = [
            self.create_publisher(Observation, f"/drone_{i}/observation", qos) for i in range(self.n_drones)
        ]
        for i in range(self.n_drones):
            self.create_subscription(Action, f"/drone_{i}/action", self.on_action, qos)
        self.coverage_pub = self.create_publisher(Float32, "/swarm/coverage", 10)
        self.map_pub = self.create_publisher(OccupancyGrid, "/swarm/coverage_map", 10)
        self.marker_pub = self.create_publisher(MarkerArray, "/swarm/drones", 10)

        self.episode = 0
        self.pending: dict[int, int] = {}
        self.sent_at = 0.0
        self.started = time.monotonic()
        self.waiting_for_drones = True
        self.start_episode()
        self.timer = self.create_timer(1.0 / self.rate_hz, self.tick)

    # ----------------------------------------------------------- episode flow
    def start_episode(self) -> None:
        self.core.reset(self.seed + self.episode)
        self.frames = [self.snapshot()]
        self.collisions = 0
        self.timeouts = 0
        self.get_logger().info(
            f"episode {self.episode}: map seed {self.seed + self.episode}, {self.core.free_cells} free cells"
        )
        self.send_observations()

    def send_observations(self) -> None:
        self.pending = {}
        self.sent_at = time.monotonic()
        for i, pub in enumerate(self.obs_pubs):
            msg = Observation(step=self.core.t, drone_id=i)
            msg.data = self.core.observation(i).tolist()
            pub.publish(msg)
        self.publish_visuals()

    def on_action(self, msg: Action) -> None:
        if msg.step == self.core.t and msg.drone_id < self.n_drones:
            self.pending[msg.drone_id] = int(msg.action)

    def tick(self) -> None:
        if self.waiting_for_drones:
            ready = all(pub.get_subscription_count() > 0 for pub in self.obs_pubs)
            if ready or time.monotonic() - self.started > self.wait_for_drones_s:
                self.waiting_for_drones = False
                self.get_logger().info(
                    "all drone controllers connected" if ready else "starting without every controller"
                )
            self.send_observations()  # resend until everyone is listening
            return
        complete = len(self.pending) == self.n_drones
        if not complete and time.monotonic() - self.sent_at < self.action_timeout:
            self.send_observations_if_stale()
            return
        if not complete:
            self.timeouts += self.n_drones - len(self.pending)
        actions = np.array([self.pending.get(i, 0) for i in range(self.n_drones)])
        res = self.core.step(actions)
        self.collisions += res.collisions
        self.frames.append(self.snapshot())
        if res.terminated or res.truncated:
            self.finish_episode()
        else:
            self.send_observations()

    def send_observations_if_stale(self) -> None:
        # Re-publish once after half the timeout in case a message was lost.
        if not self.pending and time.monotonic() - self.sent_at > self.action_timeout / 2:
            for i, pub in enumerate(self.obs_pubs):
                msg = Observation(step=self.core.t, drone_id=i)
                msg.data = self.core.observation(i).tolist()
                pub.publish(msg)

    def finish_episode(self) -> None:
        curve = np.array([f["coverage"] for f in self.frames])
        reach90 = np.flatnonzero(curve >= 0.9)
        summary = {
            "episode": self.episode,
            "map_seed": self.seed + self.episode,
            "coverage_pct": round(100 * self.core.coverage, 2),
            "steps": self.core.t,
            "steps_to_90": int(reach90[0]) if len(reach90) else None,
            "collisions": self.collisions,
            "action_timeouts": self.timeouts,
        }
        self.get_logger().info(f"episode finished: {json.dumps(summary)}")
        out = self.output_dir / f"episode_{self.episode:02d}"
        out.with_suffix(".json").write_text(json.dumps(summary, indent=2) + "\n")
        try:
            from swarm_marl.render import save_gif

            save_gif({"ROS 2 + C++ controllers": self.frames}, out.with_suffix(".gif"))
            self.get_logger().info(f"saved {out.with_suffix('.gif')}")
        except Exception as exc:  # rendering must never crash the simulation
            self.get_logger().warning(f"could not save GIF: {exc}")
        self.episode += 1
        if self.episode >= self.episodes:
            self.get_logger().info("all episodes done, shutting down")
            self.timer.cancel()
            raise SystemExit(0)
        self.start_episode()

    # ------------------------------------------------------------ visuals
    def snapshot(self) -> dict:
        return {
            "obstacles": self.core.obstacles.copy(),
            "covered": self.core.covered.copy(),
            "positions": self.core.positions.copy(),
            "t": self.core.t,
            "coverage": self.core.coverage,
        }

    def publish_visuals(self) -> None:
        now = self.get_clock().now().to_msg()
        self.coverage_pub.publish(Float32(data=float(self.core.coverage)))
        g = self.core.cfg.grid_size
        grid = OccupancyGrid()
        grid.header.stamp = now
        grid.header.frame_id = "map"
        grid.info.resolution = 1.0
        grid.info.width = g
        grid.info.height = g
        # 100 = obstacle, 0 = covered, -1 = not yet seen
        cells = np.full((g, g), -1, dtype=np.int8)
        cells[self.core.covered] = 0
        cells[self.core.obstacles] = 100
        grid.data = cells.ravel().tolist()
        self.map_pub.publish(grid)
        markers = MarkerArray()
        for i, (r, c) in enumerate(self.core.positions):
            m = Marker()
            m.header.stamp = now
            m.header.frame_id = "map"
            m.ns, m.id, m.type = "drones", i, Marker.SPHERE
            m.pose.position.x, m.pose.position.y, m.pose.position.z = c + 0.5, r + 0.5, 2.0
            m.pose.orientation.w = 1.0
            m.scale.x = m.scale.y = m.scale.z = 0.8
            m.color.r, m.color.g, m.color.b, m.color.a = 0.9, 0.3, 0.2, 1.0
            markers.markers.append(m)
        self.marker_pub.publish(markers)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = SwarmSimNode()
    try:
        rclpy.spin(node)
    except (SystemExit, KeyboardInterrupt):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
