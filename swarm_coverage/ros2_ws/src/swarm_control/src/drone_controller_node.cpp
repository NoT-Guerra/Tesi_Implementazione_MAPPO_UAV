// Decentralised controller: one process per drone. It receives only its own
// local observation and runs the shared MAPPO actor to choose the next move.
#include <chrono>
#include <memory>
#include <optional>
#include <string>

#include "rclcpp/rclcpp.hpp"
#include "swarm_control/mlp.hpp"
#include "swarm_interfaces/msg/action.hpp"
#include "swarm_interfaces/msg/observation.hpp"

namespace swarm_control
{

class DroneController : public rclcpp::Node
{
public:
  DroneController()
  : Node("drone_controller")
  {
    drone_id_ = declare_parameter<int>("drone_id", 0);
    view_radius_ = declare_parameter<int>("view_radius", 4);
    const auto model_path = declare_parameter<std::string>("model_path", "models/actor_mlp.txt");
    idle_shutdown_s_ = declare_parameter<double>("idle_shutdown_s", 15.0);
    policy_ = Mlp::load(model_path);
    RCLCPP_INFO(
      get_logger(), "drone %d loaded policy %s (%zu inputs)", drone_id_, model_path.c_str(),
      policy_.input_size());

    const std::string ns = "/drone_" + std::to_string(drone_id_);
    auto qos = rclcpp::QoS(10).reliable();
    pub_ = create_publisher<swarm_interfaces::msg::Action>(ns + "/action", qos);
    sub_ = create_subscription<swarm_interfaces::msg::Observation>(
      ns + "/observation", qos,
      [this](swarm_interfaces::msg::Observation::ConstSharedPtr msg) {on_observation(*msg);});
    // Exit once the simulator has gone quiet, so `docker compose up` ends by itself.
    if (idle_shutdown_s_ > 0.0) {
      idle_timer_ = create_wall_timer(std::chrono::seconds(1), [this]() {check_idle();});
    }
  }

private:
  void check_idle()
  {
    if (!last_obs_) {
      return;
    }
    const double idle = std::chrono::duration<double>(
      std::chrono::steady_clock::now() - *last_obs_).count();
    if (idle > idle_shutdown_s_) {
      RCLCPP_INFO(get_logger(), "no observation for %.0f s, shutting down", idle);
      rclcpp::shutdown();
    }
  }

  void on_observation(const swarm_interfaces::msg::Observation & msg)
  {
    last_obs_ = std::chrono::steady_clock::now();
    const auto start = std::chrono::steady_clock::now();
    swarm_interfaces::msg::Action out;
    out.step = msg.step;
    out.drone_id = static_cast<uint32_t>(drone_id_);
    try {
      const std::vector<float> obs(msg.data.begin(), msg.data.end());
      out.action = static_cast<uint8_t>(
        masked_argmax(policy_.forward(obs), action_mask(obs, view_radius_)));
    } catch (const std::exception & e) {
      RCLCPP_ERROR(get_logger(), "inference failed at step %u: %s", msg.step, e.what());
      out.action = 0;  // hover in place
    }
    pub_->publish(out);
    const auto us = std::chrono::duration_cast<std::chrono::microseconds>(
      std::chrono::steady_clock::now() - start).count();
    RCLCPP_DEBUG(get_logger(), "step %u action %u (%ld us)", msg.step, out.action, us);
  }

  int drone_id_{0};
  int view_radius_{4};
  double idle_shutdown_s_{15.0};
  std::optional<std::chrono::steady_clock::time_point> last_obs_;
  rclcpp::TimerBase::SharedPtr idle_timer_;
  Mlp policy_;
  rclcpp::Publisher<swarm_interfaces::msg::Action>::SharedPtr pub_;
  rclcpp::Subscription<swarm_interfaces::msg::Observation>::SharedPtr sub_;
};

}  // namespace swarm_control

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  try {
    rclcpp::spin(std::make_shared<swarm_control::DroneController>());
  } catch (const std::exception & e) {
    RCLCPP_FATAL(rclcpp::get_logger("drone_controller"), "%s", e.what());
    rclcpp::shutdown();
    return 1;
  }
  rclcpp::shutdown();
  return 0;
}
