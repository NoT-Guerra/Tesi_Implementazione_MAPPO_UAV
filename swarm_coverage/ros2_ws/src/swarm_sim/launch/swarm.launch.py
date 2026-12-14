"""Launch the simulator and one C++ controller per drone in a single process tree."""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def _nodes(context):
    n = int(LaunchConfiguration("n_drones").perform(context))
    model = LaunchConfiguration("model_path").perform(context)
    nodes = [
        Node(
            package="swarm_sim",
            executable="sim_node",
            name="swarm_sim",
            output="screen",
            parameters=[
                {
                    "n_drones": n,
                    "episodes": int(LaunchConfiguration("episodes").perform(context)),
                    "output_dir": LaunchConfiguration("output_dir").perform(context),
                }
            ],
        )
    ]
    for i in range(n):
        nodes.append(
            Node(
                package="swarm_control",
                executable="drone_controller",
                name=f"drone_{i}_controller",
                output="screen",
                parameters=[{"drone_id": i, "model_path": model}],
            )
        )
    return nodes


def generate_launch_description():
    return LaunchDescription(
        [
            DeclareLaunchArgument("n_drones", default_value="4"),
            DeclareLaunchArgument("episodes", default_value="1"),
            DeclareLaunchArgument("model_path", default_value="/ws/models/actor_mlp.txt"),
            DeclareLaunchArgument("output_dir", default_value="/ws/output"),
            OpaqueFunction(function=_nodes),
        ]
    )
