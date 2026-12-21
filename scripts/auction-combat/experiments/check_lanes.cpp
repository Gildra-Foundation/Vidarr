// Build without fast-math. Compare every tail length and both CPU branches.
#include "score_lanes.hpp"
#include <cassert>
#include <cstring>
#include <random>
#include <vector>

int main() {
  std::mt19937_64 random(3241701);
  for (size_t n = 0; n <= 750; ++n) {
    std::vector<double> rows;
    double sum = 0;
    const double center = 13099.25;
    for (size_t i = 0; i < n; ++i) {
      rows.push_back(double(random() % 10000000) / 31.0);
      const double delta = rows.back() - center;
      sum += delta * delta;
    }
    for (bool enabled : {false,true}) {
      double result = squared_deltas(rows.data(), n, center, enabled);
      assert(std::memcmp(&sum, &result, sizeof(double)) == 0);
      double in[4] = {double(n), 17.0, 0.0, double(n) + 1};
      double time[4] = {double(n), 120.0, 1.0, double(n % 2)};
      double out[4];
      rates(in, time, out, enabled);
      for (int i=0; i<4; ++i) {
        double expected = time[i] ? in[i] / time[i] : 0.;
        assert(std::memcmp(&expected, &out[i], sizeof(double)) == 0);
      }
    }
  }
}
