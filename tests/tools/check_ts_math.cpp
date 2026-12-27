// SPDX-License-Identifier: MIT
// Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
//
// check_ts_math.cpp -- the functions of engines/win/tesseract/ts_math.cpp against the C library of this
// computer, bit for bit. Built and run by tests/test_ts_math.py:
//     check N       N arguments of each of 14 kinds for every function; prints "NAME ARGUMENTS DIFFERENT"
//     check N plain the variants without fused multiply-add (the C library must be told the same:
//                   GLIBC_TUNABLES=glibc.cpu.hwcaps=-FMA,-AVX2,-FMA4)
#include "ts_math.h"

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <gnu/libc-version.h>

namespace ts_math {
namespace plain {
double exp(double);
double exp2(double);
double log(double);
double log2(double);
double log10(double);
double log1p(double);
double expm1(double);
double pow(double, double);
double erfc(double);
double lgamma(double);
float logf(float);
float expf(float);
}  // namespace plain
}  // namespace ts_math

namespace {

uint64_t gState = 88172645463325252ull;
uint64_t next() {
    gState ^= gState << 13;
    gState ^= gState >> 7;
    gState ^= gState << 17;
    return gState;
}
double unit() { return static_cast<double>(next() >> 11) * 0x1p-53; }

constexpr int kKinds = 14;
// What the engine asks for (shares, counts, ratios, log-probabilities) and what it never should.
double argument(int kind) {
    static const double special[] = {0.,       -0.,      1,         -1,     2,        INFINITY, -INFINITY, NAN,    5e-324,
                                     0x1p-1022, 1e308,   709.78,    709.79, -745,     -746,     1024,      -1075,  0.5,
                                     0.25,     0.84375,  1.25,      28,     -6,       8,        3,         7.5,    1e300,
                                     1e-300,   1e17,     0.41422,   -0.2929, 0.9,     0.7316,   0.23164};
    switch (kind) {
    case 0: return unit();
    case 1: return unit() * 1e-3 * __builtin_powi(0.1, static_cast<int>(next() % 9));
    case 2: return static_cast<double>(next() % 200000);
    case 3: return static_cast<double>(next() % 5000) / static_cast<double>(1 + next() % 5000);
    case 4: return -unit() * 50;
    case 5: return unit() * 50;
    case 6: return -unit() * 745.2;
    case 7: return -unit() * __builtin_powi(0.1, static_cast<int>(next() % 12));
    case 8: return static_cast<double>(next() % 5000) + 0.5 * static_cast<double>(next() % 2) + unit();
    case 9: {
        const uint64_t bits = next();
        double any;
        std::memcpy(&any, &bits, sizeof any);
        return any;
    }
    case 10: return 1 + (unit() - 0.5) * 0.2;
    case 11: return std::ldexp(unit(), static_cast<int>(next() % 2100) - 1074);
    case 12: return special[next() % (sizeof special / sizeof special[0])];
    default: return static_cast<double>(next() % 100000) / 1000.0;
    }
}

bool same(double a, double b) { return std::memcmp(&a, &b, sizeof a) == 0 || (std::isnan(a) && std::isnan(b)); }

template <class Library, class Ours>
void compare(const char* name, Library library, Ours ours, long n, bool notNegative = false) {
    long asked = 0, different = 0;
    double where = 0;
    for (int kind = 0; kind < kKinds; ++kind)
        for (long i = 0; i < n; ++i) {
            const double x = argument(kind);
            if (notNegative && x < 0) continue;
            ++asked;
            if (!same(library(x), ours(x))) {
                ++different;
                where = x;
            }
        }
    std::printf("%s %ld %ld\n", name, asked, different);
    if (different)
        std::fprintf(stderr, "%s(%a): the C library says %a, ts_math %a\n", name, where, static_cast<double>(library(where)),
                     static_cast<double>(ours(where)));
}

}  // namespace

int main(int argc, char** argv) {
    const long n = argc > 1 ? std::atol(argv[1]) : 1000;
    const bool plain = argc > 2;
    std::printf("glibc %s\nfused %d\n", gnu_get_libc_version(), plain ? 0 : static_cast<int>(ts_math::hasFused()));
    // volatile: the compiler must not work the values out itself, or take one function for the other
#define COMPARE(name, notNegative)                                                      \
    {                                                                                   \
        double (*volatile library)(double) = ::name;                                    \
        double (*volatile ours)(double) = plain ? ts_math::plain::name : ts_math::name; \
        compare(#name, library, ours, n, notNegative);                                  \
    }
    COMPARE(exp, false)
    COMPARE(exp2, false)
    COMPARE(log, false)
    COMPARE(log2, false)
    COMPARE(log10, false)
    COMPARE(log1p, false)
    COMPARE(expm1, false)
    COMPARE(erfc, false)
    COMPARE(lgamma, true)
#define COMPARE_FLOAT(name)                                                                               \
    {                                                                                                     \
        float (*volatile library)(float) = ::name;                                                        \
        float (*volatile ours)(float) = plain ? ts_math::plain::name : ts_math::name;                     \
        compare(#name, [&](double x) { return static_cast<double>(library(static_cast<float>(x))); },     \
                [&](double x) { return static_cast<double>(ours(static_cast<float>(x))); }, n);           \
    }
    COMPARE_FLOAT(logf)
    COMPARE_FLOAT(expf)
    double (*volatile library)(double, double) = ::pow;
    double (*volatile ours)(double, double) = plain ? ts_math::plain::pow : ts_math::pow;
    long asked = 0, different = 0;
    for (long i = 0; i < kKinds * n; ++i) {
        double x = i % 5 == 0 ? 10 : argument(static_cast<int>(next() % kKinds));
        double y = i % 7 == 0 ? static_cast<double>(next() % 80) - 40 : argument(static_cast<int>(next() % kKinds));
        if (i & 1) {
            x = ::exp((unit() - .5) * 20);
            y = (unit() - .5) * 40;
        }
        if (std::isnan(x) || std::isnan(y)) continue;
        ++asked;
        if (!same(library(x, y), ours(x, y))) {
            ++different;
            std::fprintf(stderr, "pow(%a, %a): the C library says %a, ts_math %a\n", x, y, library(x, y), ours(x, y));
            if (different > 5) break;
        }
    }
    std::printf("pow %ld %ld\n", asked, different);
    return 0;
}
