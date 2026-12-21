#pragma once
#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <stdexcept>

namespace audit {
struct trace_t {
  uint64_t actions=0, draws=0, ids=1, times=1, random=1;
  static uint64_t mix(uint64_t a,uint64_t b) { return (a^b)*1099511628211ULL; }
  void action(uint64_t kind, uint64_t id, uint64_t actor, uint64_t target, uint64_t time) {
    ++actions;
    ids=mix(mix(mix(mix(ids,kind),id),actor),target);
    times=mix(times,time);
  }
  void draw(uint64_t value) { ++draws; random=mix(mix(random,actions),value); }
  void save(uint64_t seed) {
    auto path=std::getenv("GILDRA_ROTATION_TRACE");
    if (path) {
      auto f=std::fopen(path,"a");
      if(!f) throw std::runtime_error("Cannot record combat");
      std::fprintf(f,"%llu %llu %llu %llu %llu %llu\n",
         (unsigned long long)seed,(unsigned long long)ids,(unsigned long long)actions,
         (unsigned long long)times,(unsigned long long)draws,(unsigned long long)random);
      if(std::fclose(f)) throw std::runtime_error("Incomplete trace");
    }
    *this={};
  }
};
inline thread_local trace_t fight;
}
