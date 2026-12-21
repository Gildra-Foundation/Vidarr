#include "state_lanes.hpp"
#include <array>
#include <cassert>
#include <random>

// Native reference transition, including unsigned overflow at both ends.
int main() {
  std::mt19937_64 random(3241701);
  for (bool simd : {false,true}) {
    for (unsigned trial=0; trial<512; ++trial) {
      std::array<uint64_t,4> state;
      for (auto& v:state) v=random();
      auto actual=state;
      for (unsigned n=0; n<2048; ++n) {
        uint64_t expected=state[0]+state[3];
        uint64_t shifted=state[1]<<17;
        state[2]^=state[0];
        state[3]^=state[1];
        state[1]^=state[2];
        state[0]^=state[3];
        state[2]^=shifted;
        state[3]=(state[3]<<45)|(state[3]>>19);
        assert(next_state(actual.data(),simd)==expected);
        assert(actual==state);
      }
    }
  }
}
