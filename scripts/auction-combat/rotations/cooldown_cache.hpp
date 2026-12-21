#pragma once

#ifdef ROTATION_COUNTS
#include <cstdio>
struct cd_sample {
  unsigned long long hits=0,misses=0;
  ~cd_sample(){std::fprintf(stderr,"checks %llu %llu\n",hits,misses);}
};
inline thread_local cd_sample cd_counts;
#endif

template<class Time, bool Interval>
struct cooldown_cache {
  Time last{},deadline{};
  bool valid=false,value=false;
  bool up(Time ready,Time now) {
    if (valid && ready==deadline &&
        (now==last || (Interval && now>last && (value || now<deadline)))) {
#ifdef ROTATION_COUNTS
      ++cd_counts.hits;
#endif
      return value;
    }
#ifdef ROTATION_COUNTS
    ++cd_counts.misses;
#endif
    valid=true;
    last=now;
    deadline=ready;
    return value=ready<=now;
  }
};
