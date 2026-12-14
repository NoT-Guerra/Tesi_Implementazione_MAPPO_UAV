#include "swarm_control/mlp.hpp"

#include <algorithm>
#include <fstream>
#include <limits>
#include <stdexcept>

namespace swarm_control
{

namespace
{
std::vector<float> read_floats(std::istream & is, std::size_t n, const std::string & what)
{
  std::vector<float> v(n);
  for (std::size_t i = 0; i < n; ++i) {
    if (!(is >> v[i])) {
      throw std::runtime_error("model file truncated while reading " + what);
    }
  }
  return v;
}
}  // namespace

Mlp Mlp::load(const std::string & path)
{
  std::ifstream is(path);
  if (!is) {
    throw std::runtime_error("cannot open model file: " + path);
  }
  std::string magic;
  int version = 0;
  std::size_t n_layers = 0;
  if (!(is >> magic >> version >> n_layers) || magic != "swarm-mlp" || version != 1) {
    throw std::runtime_error("not a swarm-mlp v1 file: " + path);
  }
  Mlp mlp;
  for (std::size_t l = 0; l < n_layers; ++l) {
    DenseLayer layer;
    if (!(is >> layer.in >> layer.out) || layer.in == 0 || layer.out == 0) {
      throw std::runtime_error("bad layer header in " + path);
    }
    if (!mlp.layers_.empty() && mlp.layers_.back().out != layer.in) {
      throw std::runtime_error("layer sizes do not chain in " + path);
    }
    layer.weights = read_floats(is, layer.in * layer.out, "weights");
    layer.bias = read_floats(is, layer.out, "bias");
    mlp.layers_.push_back(std::move(layer));
  }
  if (mlp.layers_.empty()) {
    throw std::runtime_error("model has no layers: " + path);
  }
  return mlp;
}

std::vector<float> Mlp::forward(const std::vector<float> & input) const
{
  if (input.size() != input_size()) {
    throw std::invalid_argument(
            "expected " + std::to_string(input_size()) + " inputs, got " +
            std::to_string(input.size()));
  }
  std::vector<float> x = input;
  for (std::size_t l = 0; l < layers_.size(); ++l) {
    const DenseLayer & layer = layers_[l];
    std::vector<float> y(layer.bias);
    for (std::size_t o = 0; o < layer.out; ++o) {
      const float * w = &layer.weights[o * layer.in];
      float acc = 0.0F;
      for (std::size_t i = 0; i < layer.in; ++i) {
        acc += w[i] * x[i];
      }
      y[o] += acc;
      if (l + 1 < layers_.size()) {
        y[o] = std::max(0.0F, y[o]);
      }
    }
    x = std::move(y);
  }
  return x;
}

std::array<bool, kNumActions> action_mask(const std::vector<float> & obs, int view_radius)
{
  const int v = 2 * view_radius + 1;
  if (obs.size() < static_cast<std::size_t>(2 * v * v)) {
    throw std::invalid_argument("observation too short for view radius");
  }
  // Same order as swarm_marl.core.ACTIONS: stay, up, down, left, right
  constexpr std::array<std::array<int, 2>, kNumActions> moves{{{0, 0}, {-1, 0}, {1, 0}, {0, -1},
    {0, 1}}};
  std::array<bool, kNumActions> mask{};
  mask[0] = true;
  for (int a = 1; a < kNumActions; ++a) {
    const int r = view_radius + moves[a][0];
    const int c = view_radius + moves[a][1];
    mask[a] = obs[v * v + r * v + c] < 0.5F;  // second channel = blocked
  }
  return mask;
}

int masked_argmax(const std::vector<float> & logits, const std::array<bool, kNumActions> & mask)
{
  int best = 0;
  float best_val = -std::numeric_limits<float>::infinity();
  for (int a = 0; a < kNumActions && a < static_cast<int>(logits.size()); ++a) {
    if (mask[a] && logits[a] > best_val) {
      best_val = logits[a];
      best = a;
    }
  }
  return best;
}

}  // namespace swarm_control
