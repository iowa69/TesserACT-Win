// SPDX-License-Identifier: MIT
// Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
//
// ts_math.h -- the mathematical functions of ts_math.cpp under names of their own, for the self-test
// and tests/test_ts_math.py. The engine calls the usual names (std::log and so on).
#ifndef TS_MATH_H
#define TS_MATH_H

namespace ts_math {

bool hasFused();        // this processor gets the variants with fused multiply-add

double exp(double x);
double exp2(double x);
double log(double x);
double log2(double x);
double log10(double x);
double log1p(double x);
double expm1(double x);
double pow(double x, double y);
double erfc(double x);
double lgamma(double x);
float logf(float x);
float expf(float x);

}  // namespace ts_math

#endif  // TS_MATH_H
