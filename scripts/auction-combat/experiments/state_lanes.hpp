#pragma once
#include <cstdint>
#include <immintrin.h>

namespace {
// Process the four state words of a live SimC draw, without speculating
// about which branch a future fight takes or skipping any RNG advances.
__attribute__((target("avx2")))
uint64_t vector_draw(uint64_t* s) noexcept {
  const auto result = s[0] + s[3];
  const auto input = _mm256_loadu_si256(reinterpret_cast<const __m256i*>(s));
  const auto pair = _mm256_permute4x64_epi64(input,_MM_SHUFFLE(1,0,2,3));
  const auto mixed = _mm256_xor_si256(input,pair);
  const auto last = _mm256_or_si256(_mm256_slli_epi64(mixed,45),_mm256_srli_epi64(mixed,19));
  const auto correction = _mm256_permute4x64_epi64(input,_MM_SHUFFLE(0,1,0,1));
  const auto adjusted = _mm256_blend_epi32(correction,_mm256_slli_epi64(correction,17),0x30);
  const auto output = _mm256_blend_epi32(_mm256_xor_si256(mixed,adjusted),last,0xc0);
  _mm256_storeu_si256(reinterpret_cast<__m256i*>(s),output);
  return result;
}

inline uint64_t next_state(uint64_t* s, bool enabled) noexcept {
  if (enabled && __builtin_cpu_supports("avx2")) return vector_draw(s);
  const auto result=s[0]+s[3];
  const auto t=s[1]<<17;
  s[2]^=s[0];
  s[3]^=s[1];
  s[1]^=s[2];
  s[0]^=s[3];
  s[2]^=t;
  s[3]=(s[3]<<45)|(s[3]>>19);
  return result;
}
}
