#include <gtest/gtest.h>

#include <cmath>
#include <fstream>
#include <string>
#include <vector>

#include "swarm_control/mlp.hpp"

using swarm_control::Mlp;

namespace
{
const std::string kModelDir = MODEL_DIR;
}

TEST(Mlp, MatchesPyTorchLogits)
{
  const Mlp mlp = Mlp::load(kModelDir + "/actor_mlp.txt");
  std::ifstream fx(kModelDir + "/actor_fixture.txt");
  ASSERT_TRUE(fx.good());
  std::size_t n = 0, obs_dim = 0, n_out = 0;
  fx >> n >> obs_dim >> n_out;
  ASSERT_EQ(obs_dim, mlp.input_size());
  ASSERT_EQ(n_out, mlp.output_size());
  for (std::size_t k = 0; k < n; ++k) {
    std::vector<float> obs(obs_dim), expected(n_out);
    for (auto & x : obs) {fx >> x;}
    for (auto & x : expected) {fx >> x;}
    const auto logits = mlp.forward(obs);
    for (std::size_t a = 0; a < n_out; ++a) {
      EXPECT_NEAR(logits[a], expected[a], 1e-3F) << "sample " << k << " action " << a;
    }
  }
}

TEST(Mlp, RejectsWrongInputSize)
{
  const Mlp mlp = Mlp::load(kModelDir + "/actor_mlp.txt");
  EXPECT_THROW(mlp.forward(std::vector<float>(3, 0.0F)), std::invalid_argument);
}

TEST(Mlp, RejectsMissingFile)
{
  EXPECT_THROW(Mlp::load("/nonexistent/model.txt"), std::runtime_error);
}

TEST(ActionMask, BlocksWallsAndObstacles)
{
  const int R = 1, v = 3;
  std::vector<float> obs(3 * v * v, 0.0F);
  obs[v * v + 0 * v + 1] = 1.0F;  // cell above is blocked
  obs[v * v + 1 * v + 2] = 1.0F;  // cell to the right is blocked
  const auto mask = swarm_control::action_mask(obs, R);
  EXPECT_TRUE(mask[0]);
  EXPECT_FALSE(mask[1]);
  EXPECT_TRUE(mask[2]);
  EXPECT_TRUE(mask[3]);
  EXPECT_FALSE(mask[4]);
}

TEST(ActionMask, ArgmaxSkipsInvalidMoves)
{
  const std::vector<float> logits{0.1F, 5.0F, 0.2F, 0.3F, 4.0F};
  const std::array<bool, 5> mask{true, false, true, true, true};
  EXPECT_EQ(swarm_control::masked_argmax(logits, mask), 4);
}
