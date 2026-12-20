#pragma once
#include <cstddef>
#include <immintrin.h>

namespace {
__attribute__((target("avx2")))
double vector_sum(const double* v, size_t n, double mean) {
  const auto center = _mm256_set1_pd(mean);
  size_t i = 0;
  double sum = 0;
  for (; i+4<=n; i+=4) {
    auto delta = _mm256_sub_pd(_mm256_loadu_pd(v+i),center);
    double terms[4];
    _mm256_storeu_pd(terms,_mm256_mul_pd(delta,delta));
    // Preserve the original reductions, including last-bit ties.
    for (double term : terms) sum += term;
  }
  for (; i<n; ++i) sum += (v[i]-mean)*(v[i]-mean);
  return sum;
}

inline double squared_deltas(const double* v, size_t n, double mean, bool enabled) {
  if (enabled && __builtin_cpu_supports("avx2") && n>=4) return vector_sum(v,n,mean);
  double sum = 0;
  for (size_t i=0; i<n; ++i) sum += (v[i]-mean)*(v[i]-mean);
  return sum;
}

__attribute__((target("avx2")))
void vector_rates(const double* value, const double* times, double* out) {
  auto t = _mm256_loadu_pd(times);
  auto skip = _mm256_cmp_pd(t,_mm256_setzero_pd(),_CMP_EQ_OQ);
  auto divisor = _mm256_blendv_pd(t,_mm256_set1_pd(1.),skip);
  auto numerator = _mm256_andnot_pd(skip,_mm256_loadu_pd(value));
  _mm256_storeu_pd(out,_mm256_div_pd(numerator,divisor));
}

inline void rates(const double* value, const double* times, double* out, bool enabled) {
  if (enabled && __builtin_cpu_supports("avx2")) return vector_rates(value,times,out);
  for (int i=0; i<4; ++i) out[i] = times[i] ? value[i]/times[i] : 0.;
}
}
