// SPDX-License-Identifier: MIT
// Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
//
// ts_math.cpp -- exp, exp2, log, log2, log10, log1p, expm1, pow, erfc, lgamma, logf, expf for Windows,
// with the same result as on Linux down to the last digit.
//
// Why: these functions are not exact. The C library of Windows (ucrtbase.dll), the one of MinGW-w64
// and the GNU C library of Linux each round the last digit of some results differently. The engine
// adds up many logarithms and compares the sums, so one last digit can decide which of two equally
// good paths wins, and then the assembly of a read set would not be the same on Linux and Windows.
//
// How: the functions below follow the formulas the GNU C library uses, step by step. Its formulas
// come from two sources with free licences, and those are what this file is made from:
//   * Arm's "optimized routines" (MIT licence), in the copy of musl 1.2.5: ts_math_tables.h and the
//     first half of ts_math_body.h;
//   * Sun's FDLIBM 5.3 (notice in ts_math_body.h), with its polynomials added up in the order that
//     was measured to give the results of the GNU C library.
// Like the GNU C library since 2.39, it takes the variant with fused multiply-add on a processor that
// has it (nearly all since 2013), so a PC gives the same digits under Linux and under Windows.
// `cbrt` and `sin` are left to the Windows library: the engine rounds their results to whole numbers
// (gap_posterior.cpp, om2_alloc.cpp).
//
// Windows: the functions have the names of the C library, so the linker takes them for every call.
// Linux:   the C library is used, nothing here is called but by the comparison in the self-test
//          (line "math" in ts_selftest.cpp) and by tests/test_ts_math.py, which holds these
//          functions against the C library of the computer it runs on.
//
// Not kept: errno, floating-point exceptions and rounding modes, none of which the engine uses.
#include "ts_math.h"
#include "ts_math_tables.h"

#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>

#if !defined(__x86_64__)
#  error "ts_math.cpp is written for x86-64"
#endif

namespace ts_math {
namespace {

constexpr double kInf = std::numeric_limits<double>::infinity();
constexpr double kPi = 3.14159265358979311600e+00;
constexpr double kLn2hi = 6.93147180369123816490e-01, kLn2lo = 1.90821492927058770002e-10;

// lgamma (Sun): the place of its minimum and the coefficients a, t, u, v, s, r, w of the original.
constexpr double kTc = 1.46163214496836224576e+00;
constexpr double kLgA[12] = {
    7.72156649015328655494e-02, 3.22467033424113591611e-01, 6.73523010531292681824e-02, 2.05808084325167332806e-02,
    7.38555086081402883957e-03, 2.89051383673415629091e-03, 1.19270763183362067845e-03, 5.10069792153511336608e-04,
    2.20862790713908385557e-04, 1.08011567247583939954e-04, 2.52144565451257326939e-05, 4.48640949618915160150e-05};
constexpr double kLgT[15] = {
    4.83836122723810047042e-01, -1.47587722994593911752e-01, 6.46249402391333854778e-02, -3.27885410759859649565e-02,
    1.79706750811820387126e-02, -1.03142241298341437450e-02, 6.10053870246291332635e-03, -3.68452016781138256760e-03,
    2.25964780900612472250e-03, -1.40346469989232843813e-03, 8.81081882437654011382e-04, -5.38595305356740546715e-04,
    3.15632070903625950361e-04, -3.12754168375120860518e-04, 3.35529192635519073543e-04};
constexpr double kLgU[6] = {
    -7.72156649015328655494e-02, 6.32827064025093366517e-01, 1.45492250137234768737e+00, 9.77717527963372745603e-01,
    2.28963728064692451092e-01, 1.33810918536787660377e-02};
constexpr double kLgV[5] = {
    2.45597793713041134822e+00, 2.12848976379893395361e+00, 7.69285150456672783825e-01, 1.04222645593369134254e-01,
    3.21709242282423911810e-03};
constexpr double kLgS[7] = {
    -7.72156649015328655494e-02, 2.14982415960608852501e-01, 3.25778796408930981787e-01, 1.46350472652464452805e-01,
    2.66422703033638609560e-02, 1.84028451407337715652e-03, 3.19475326584100867617e-05};
constexpr double kLgR[6] = {
    1.39200533467621045958e+00, 7.21935547567138069525e-01, 1.71933865632803078993e-01, 1.86459191715652901344e-02,
    7.77942496381893596434e-04, 7.32668430744625636189e-06};
constexpr double kLgW[7] = {
    4.18938533204672725052e-01, 8.33333333333329678849e-02, -2.77777777728775536470e-03, 7.93650558643019558500e-04,
    -5.95187557450339963135e-04, 8.36339918996282139126e-04, -1.63092934096575273989e-03};

template <class To, class From> inline To copyBits(From from) {
    static_assert(sizeof(To) == sizeof(From), "same size");
    To to;
    std::memcpy(&to, &from, sizeof to);
    return to;
}

inline uint64_t bits(double x) { return copyBits<uint64_t>(x); }
inline double fromBits(uint64_t i) { return copyBits<double>(i); }
inline uint32_t bitsf(float x) { return copyBits<uint32_t>(x); }
inline float fromBitsf(uint32_t i) { return copyBits<float>(i); }
inline uint32_t top12(double x) { return static_cast<uint32_t>(bits(x) >> 52); }
inline int32_t high(double x) { return static_cast<int32_t>(bits(x) >> 32); }
inline double withHigh(double x, int32_t h) {
    return fromBits((bits(x) & 0xffffffffull) | static_cast<uint64_t>(static_cast<uint32_t>(h)) << 32);
}
inline double addExponent(double x, int k) { return fromBits(bits(x) + (static_cast<uint64_t>(static_cast<int64_t>(k)) << 52)); }

// False for 0, negative, infinite and not-a-number arguments of a logarithm: logSpecial has their
// results. A denormal number is scaled: `ix` then has an exponent below that of any double.
inline bool normalize(double x, uint64_t& ix) {
    const uint32_t top = static_cast<uint32_t>(ix >> 48);
    if (top - 0x0010u < 0x7ff0u - 0x0010u) return true;
    if (ix * 2 == 0 || (top & 0x8000u) || (top & 0x7ff0u) == 0x7ff0u) return false;
    ix = bits(x * 0x1p52) - (52ull << 52);
    return true;
}
double logSpecial(double x) {
    if (x == 0) return -kInf;
    if (x < 0) return std::numeric_limits<double>::quiet_NaN();
    return x;                                           // +infinity or not a number
}

// 0: y is not a whole number, 1: odd, 2: even.
inline int wholeNumber(uint64_t iy) {
    const int e = static_cast<int>(iy >> 52 & 0x7ff);
    if (e < 0x3ff) return 0;
    if (e > 0x3ff + 52) return 2;
    if (iy & ((1ull << (0x3ff + 52 - e)) - 1)) return 0;
    return (iy & (1ull << (0x3ff + 52 - e))) ? 1 : 2;
}

}  // namespace

namespace plain {
#define TS_MATH_FUSED 0
#include "ts_math_body.h"
#undef TS_MATH_FUSED
}  // namespace plain

#pragma GCC push_options
#pragma GCC target("fma,avx2")
namespace fused {
#define TS_MATH_FUSED 1
#include "ts_math_body.h"
#undef TS_MATH_FUSED
}  // namespace fused
#pragma GCC pop_options

// The condition of the GNU C library: fused multiply-add and AVX2, both usable under this system.
bool hasFused() {
    static signed char known = -1;                      // written with one value only: a race is harmless
    signed char now = __atomic_load_n(&known, __ATOMIC_RELAXED);
    if (now < 0) {
        __builtin_cpu_init();                           // called before the constructors of other files too
        now = __builtin_cpu_supports("fma") && __builtin_cpu_supports("avx2") ? 1 : 0;
        __atomic_store_n(&known, now, __ATOMIC_RELAXED);
    }
    return now != 0;
}

double exp(double x) { return hasFused() ? fused::exp(x) : plain::exp(x); }
double exp2(double x) { return plain::exp2(x); }
double log(double x) { return hasFused() ? fused::log(x) : plain::log(x); }
double log2(double x) { return hasFused() ? fused::log2(x) : plain::log2(x); }
double log10(double x) { return hasFused() ? fused::log10(x) : plain::log10(x); }
double log1p(double x) { return hasFused() ? fused::log1p(x) : plain::log1p(x); }
double expm1(double x) { return hasFused() ? fused::expm1(x) : plain::expm1(x); }
double pow(double x, double y) { return hasFused() ? fused::pow(x, y) : plain::pow(x, y); }
double erfc(double x) { return hasFused() ? fused::erfc(x) : plain::erfc(x); }
double lgamma(double x) { return hasFused() ? fused::lgamma(x) : plain::lgamma(x); }
float logf(float x) { return hasFused() ? fused::logf(x) : plain::logf(x); }
float expf(float x) { return hasFused() ? fused::expf(x) : plain::expf(x); }

}  // namespace ts_math

#ifdef _WIN32
extern "C" {
double exp(double x) { return ts_math::exp(x); }
double exp2(double x) { return ts_math::exp2(x); }
double log(double x) { return ts_math::log(x); }
double log2(double x) { return ts_math::log2(x); }
double log10(double x) { return ts_math::log10(x); }
double log1p(double x) { return ts_math::log1p(x); }
double expm1(double x) { return ts_math::expm1(x); }
double pow(double x, double y) { return ts_math::pow(x, y); }
double erfc(double x) { return ts_math::erfc(x); }
double lgamma(double x) { return ts_math::lgamma(x); }
float logf(float x) { return ts_math::logf(x); }
float expf(float x) { return ts_math::expf(x); }
}  // extern "C"
#endif
