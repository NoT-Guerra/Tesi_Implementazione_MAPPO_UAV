// Minimal dependency-free MLP used to run the trained MAPPO actor on board.
#pragma once

#include <array>
#include <cstddef>
#include <string>
#include <vector>

namespace swarm_control
{

constexpr int kNumActions = 5;

struct DenseLayer
{
  std::size_t in = 0;
  std::size_t out = 0;
  std::vector<float> weights;  // row-major, out x in
  std::vector<float> bias;
};

class Mlp
{
public:
  // Loads the text format written by `python -m swarm_marl.export`.
  // Throws std::runtime_error on malformed files.
  static Mlp load(const std::string & path);

  // ReLU after every layer except the last one.
  std::vector<float> forward(const std::vector<float> & input) const;

  std::size_t input_size() const {return layers_.empty() ? 0 : layers_.front().in;}
  std::size_t output_size() const {return layers_.empty() ? 0 : layers_.back().out;}

private:
  std::vector<DenseLayer> layers_;
};

// Valid moves derived from the "blocked" channel of the local view, exactly
// like swarm_marl.core.mask_from_observation.
std::array<bool, kNumActions> action_mask(const std::vector<float> & obs, int view_radius);

// Highest-logit valid action (stay is always valid).
int masked_argmax(const std::vector<float> & logits, const std::array<bool, kNumActions> & mask);

}  // namespace swarm_control
