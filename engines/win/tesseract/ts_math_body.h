// SPDX-License-Identifier: MIT
// Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
//
// ts_math_body.h -- the functions of ts_math.cpp. That file includes this one twice: once for
// processors with fused multiply-add (TS_MATH_FUSED 1) and once for those without (0).
//
//   exp exp2 log log2 pow logf expf   Copyright (c) 2017-2018, Arm Limited. MIT licence.
//                                After the copy in musl 1.2.5, src/math.
//   log10 log1p expm1 erfc lgamma   Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.
//                                Developed at SunSoft, a Sun Microsystems, Inc. business.
//                                Permission to use, copy, modify, and distribute this software is
//                                freely granted, provided that this notice is preserved.
//                                After FDLIBM 5.3, www.netlib.org/fdlibm.
//
// The order of the additions and multiplications IS the function here: it decides the last digit.
// MA(a, b, c) is a * b + c, in one rounding or in two. Nothing may be regrouped or simplified, and
// the file must be compiled with -ffp-contract=off.

#if TS_MATH_FUSED
#  define MA(a, b, c) __builtin_fma((a), (b), (c))
#else
#  define MA(a, b, c) ((a) * (b) + (c))
#endif

// -------------------------------------------------------------------------------------- Arm: exp, exp2

// scale * (1 + tmp) when the exponent of the result leaves the normal range. `up`: what was taken
// from the exponent of a large result.
inline double scaled(double tmp, uint64_t sbits, uint64_t ki, int up) {
    if ((ki & 0x80000000u) == 0) {
        sbits -= static_cast<uint64_t>(up) << 52;
        const double scale = fromBits(sbits);
        return (up == 1 ? 2.0 : 0x1p1009) * MA(scale, tmp, scale);
    }
    sbits += 1022ull << 52;
    const double scale = fromBits(sbits);
    double y = scale + scale * tmp;         // never fused: the product is needed again below
    if (std::fabs(y) < 1.0) {               // round once, at the precision the result will have
        const double one = y < 0.0 ? -1.0 : 1.0;
        double lo = scale - y + scale * tmp;
        const double hi = one + y;
        lo = one - hi + y + lo;
        y = (hi + lo) - one;
        if (y == 0.0) y = fromBits(sbits & 0x8000000000000000ull);
    }
    return 0x1p-1022 * y;
}

// exp(x + more), negated when `sign` is set.
inline double expSum(double x, double more, bool sum, uint32_t sign) {
    uint32_t top = top12(x) & 0x7ff;
    bool special = false;
    if (top - 0x3c9u >= 0x408u - 0x3c9u) {              // |x| < 2^-54 or |x| >= 512
        if (top - 0x3c9u >= 0x80000000u) return sign ? -(1.0 + x) : 1.0 + x;
        if (top >= 0x409u) {                            // |x| >= 1024, infinite or not a number
            if (bits(x) == bits(-kInf)) return 0.0;
            if (top >= 0x7ffu) return 1.0 + x;
            const double huge = bits(x) >> 63 ? 0.0 : kInf;
            return sign ? -huge : huge;
        }
        special = true;
    }
    double kd = MA(kExpInvLn2N, x, kExpShift);
    const uint64_t ki = bits(kd);
    kd -= kExpShift;
    double r = MA(kd, kExpNegLn2loN, MA(kd, kExpNegLn2hiN, x));
    if (sum) r += more;
    const uint64_t at = 2 * (ki % 128);
    const double tail = fromBits(kExpTab[at]);
    const uint64_t sbits = kExpTab[at + 1] + ((ki + sign) << 45);
    const double r2 = r * r;
    const double* const C = kExpPoly;
    const double tmp = MA(r2 * r2, MA(r, C[3], C[2]), MA(r2, MA(r, C[1], C[0]), tail + r));
    if (special) return scaled(tmp, sbits, ki, 1009);
    const double scale = fromBits(sbits);
    return MA(scale, tmp, scale);
}

double exp(double x) { return expSum(x, 0.0, false, 0); }

#if !TS_MATH_FUSED          // the GNU C library has one variant of exp2 only
double exp2(double x) {
    const uint32_t top = top12(x) & 0x7ff;
    bool special = false;
    if (top - 0x3c9u >= 0x408u - 0x3c9u) {
        if (top - 0x3c9u >= 0x80000000u) return 1.0 + x;
        if (top >= 0x409u) {
            if (bits(x) == bits(-kInf)) return 0.0;
            if (top >= 0x7ffu) return 1.0 + x;
            if (!(bits(x) >> 63)) return kInf;
            if (bits(x) >= bits(-1075.0)) return 0.0;
        }
        special = 2 * bits(x) > 2 * bits(928.0);
    }
    double kd = x + kExp2Shift;
    const uint64_t ki = bits(kd);
    kd -= kExp2Shift;
    const double r = x - kd;
    const uint64_t at = 2 * (ki % 128);
    const double tail = fromBits(kExpTab[at]);
    const uint64_t sbits = kExpTab[at + 1] + (ki << 45);
    const double r2 = r * r;
    const double* const C = kExp2Poly;
    const double tmp = tail + r * C[0] + r2 * (C[1] + r * C[2]) + r2 * r2 * (C[3] + r * C[4]);
    if (special) return scaled(tmp, sbits, ki, 1);
    const double scale = fromBits(sbits);
    return scale + scale * tmp;
}
#endif

// --------------------------------------------------------------------------------- Arm: log, log2, logf

double log(double x) {
    uint64_t ix = bits(x);
    if (ix - bits(1.0 - 0x1p-4) < bits(1.0 + 0x1.09p-4) - bits(1.0 - 0x1p-4)) {     // close to 1
        if (ix == bits(1.0)) return 0.0;
        const double* const B = kLogPoly1;
        const double r = x - 1.0, r2 = r * r, r3 = r * r2;
        const double p3 = MA(r3, B[10], MA(r2, B[9], MA(r, B[8], B[7])));
        const double p2 = MA(r3, p3, MA(r2, B[6], MA(r, B[5], B[4])));
        const double p1 = MA(r3, p2, MA(r2, B[3], MA(r, B[2], B[1])));
        double w = r * 0x1p27;
        const double rhi = r + w - w, rlo = r - rhi;
        w = rhi * rhi * B[0];
        const double hi = r + w;
        double lo = r - hi + w;
        lo = MA(B[0] * rlo, rhi + r, lo);
        return MA(r3, p1, lo) + hi;
    }
    if (!normalize(x, ix)) return logSpecial(x);
    const uint64_t tmp = ix - 0x3fe6000000000000ull;
    const int i = static_cast<int>((tmp >> 45) % 128);
    const double kd = static_cast<double>(static_cast<int64_t>(tmp) >> 52);
    const double z = fromBits(ix - (tmp & 0xfffull << 52));
    const double invc = kLogTab[i][0], logc = kLogTab[i][1];
#if TS_MATH_FUSED
    const double r = MA(z, invc, -1.0);
#else
    const double r = (z - kLogTab2[i][0] - kLogTab2[i][1]) * invc;
#endif
    const double* const A = kLogPoly;
    const double w = MA(kd, kLogLn2hi, logc), hi = w + r;
    const double lo = MA(kd, kLogLn2lo, w - hi + r);
    const double r2 = r * r;
    return MA(r * r2, MA(r2, MA(r, A[4], A[3]), MA(r, A[2], A[1])), MA(r2, A[0], lo)) + hi;
}

double log2(double x) {
    uint64_t ix = bits(x);
    if (ix - bits(1.0 - 0x1.5b51p-5) < bits(1.0 + 0x1.6ab2p-5) - bits(1.0 - 0x1.5b51p-5)) {
        if (ix == bits(1.0)) return 0.0;
        const double* const B = kLog2Poly1;
        const double r = x - 1.0;
#if TS_MATH_FUSED
        const double hi = r * kLog2InvLn2hi;
        double lo = MA(r, kLog2InvLn2lo, MA(r, kLog2InvLn2hi, -hi));
#else
        const double rhi = fromBits(bits(r) & ~0ull << 32), rlo = r - rhi;
        const double hi = rhi * kLog2InvLn2hi;
        double lo = rlo * kLog2InvLn2hi + r * kLog2InvLn2lo;
#endif
        const double r2 = r * r, r4 = r2 * r2;
        const double p = MA(r, B[1], B[0]);
        double y = MA(r2, p, hi);
        lo += MA(r2, p, hi - y);
        lo = MA(r4, MA(r4, MA(r2, MA(r, B[9], B[8]), MA(r, B[7], B[6])),
                       MA(r2, MA(r, B[5], B[4]), MA(r, B[3], B[2]))), lo);
        y += lo;
        return y;
    }
    if (!normalize(x, ix)) return logSpecial(x);
    const uint64_t tmp = ix - 0x3fe6000000000000ull;
    const int i = static_cast<int>((tmp >> 46) % 64);
    const double kd = static_cast<double>(static_cast<int64_t>(tmp) >> 52);
    const double z = fromBits(ix - (tmp & 0xfffull << 52));
    const double invc = kLog2Tab[i][0], logc = kLog2Tab[i][1];
#if TS_MATH_FUSED
    const double r = MA(z, invc, -1.0), t1 = r * kLog2InvLn2hi;
    const double t2 = MA(r, kLog2InvLn2lo, MA(r, kLog2InvLn2hi, -t1));
#else
    const double r = (z - kLog2Tab2[i][0] - kLog2Tab2[i][1]) * invc;
    const double rhi = fromBits(bits(r) & ~0ull << 32), rlo = r - rhi, t1 = rhi * kLog2InvLn2hi;
    const double t2 = rlo * kLog2InvLn2hi + r * kLog2InvLn2lo;
#endif
    const double* const A = kLog2Poly;
    const double t3 = kd + logc, hi = t3 + t1, lo = t3 - hi + t1 + t2;
    const double r2 = r * r, r4 = r2 * r2;
    const double p = MA(r4, MA(r, A[5], A[4]), MA(r2, MA(r, A[3], A[2]), MA(r, A[1], A[0])));
    return MA(r2, p, lo) + hi;
}

float logf(float x) {
    uint32_t ix = bitsf(x);
    if (ix == 0x3f800000u) return 0.0f;
    if (ix - 0x00800000u >= 0x7f800000u - 0x00800000u) {
        if (ix * 2 == 0) return -static_cast<float>(kInf);
        if (ix == 0x7f800000u) return x;
        if ((ix & 0x80000000u) || ix * 2 >= 0xff000000u) return static_cast<float>(logSpecial(x));
        ix = bitsf(x * 0x1p23f) - (23u << 23);          // a denormal number
    }
    const uint32_t tmp = ix - 0x3f330000u;
    const int i = static_cast<int>((tmp >> 19) % 16);
    const int k = static_cast<int32_t>(tmp) >> 23;
    const double z = static_cast<double>(fromBitsf(ix - (tmp & 0xff800000u)));
    const double* const A = kLogfPoly;
    const double r = MA(z, kLogfTab[i][0], -1.0);
    const double y0 = MA(static_cast<double>(k), kLogfLn2, kLogfTab[i][1]);
    const double r2 = r * r;
    const double y = MA(A[0], r2, MA(A[1], r, A[2]));
    return static_cast<float>(MA(y, r2, y0 + r));
}

float expf(float x) {
    const uint32_t size = bitsf(x) & 0x7fffffffu;
    if (size >= 0x42b00000u) {                          // 88 or more, or not a number
        if (bitsf(x) == 0xff800000u) return 0.0f;
        if (size >= 0x7f800000u) return x + x;
        if (x > 0x1.62e42ep6f) return static_cast<float>(kInf);
        if (x < -0x1.9fe368p6f) return 0.0f;
    }
    const double xd = static_cast<double>(x), shifted = MA(kExpfInvLn2N, xd, kExpfShift);
    const uint64_t ki = bits(shifted);
    const double r = MA(kExpfInvLn2N, xd, -(shifted - kExpfShift));
    const double s = fromBits(kExpfTab[ki % 32] + (ki << 47));
    const double* const C = kExpfPoly;
    return static_cast<float>(MA(MA(C[0], r, C[1]), r * r, MA(C[2], r, 1.0)) * s);
}

// ------------------------------------------------------------------------------------------- Arm: pow

double pow(double x, double y) {
    uint32_t sign = 0;
    uint64_t ix = bits(x);
    const uint64_t iy = bits(y);
    const uint32_t topx = top12(x), topy = top12(y);
    if (topx - 0x001u >= 0x7ffu - 0x001u || (topy & 0x7ff) - 0x3beu >= 0x43eu - 0x3beu) {
        const uint64_t one = bits(1.0), inf = bits(kInf);
        if (2 * iy - 1 >= 2 * inf - 1) {                // y is 0, infinite or not a number
            if (2 * iy == 0) return 1.0;
            if (ix == one) return 1.0;
            if (2 * ix > 2 * inf || 2 * iy > 2 * inf) return x + y;
            if (2 * ix == 2 * one) return 1.0;
            if ((2 * ix < 2 * one) == !(iy >> 63)) return 0.0;
            return y * y;
        }
        if (2 * ix - 1 >= 2 * inf - 1) {                // so is x
            double x2 = x * x;
            if (ix >> 63 && wholeNumber(iy) == 1) x2 = -x2;
            return iy >> 63 ? 1 / x2 : x2;
        }
        if (ix >> 63) {                                 // x < 0
            const int whole = wholeNumber(iy);
            if (whole == 0) return logSpecial(-1.0);
            if (whole == 1) sign = 0x800u << 7;
            ix &= 0x7fffffffffffffffull;
        }
        if ((topy & 0x7ff) - 0x3beu >= 0x43eu - 0x3beu) {
            if (ix == one) return 1.0;
            if ((topy & 0x7ff) < 0x3beu) return ix > one ? 1.0 + y : 1.0 - y;
            return (ix > one) == (topy < 0x800u) ? kInf : 0.0;
        }
        if ((topx & 0x7ff) == 0) {                      // a denormal number
            ix = bits(x * 0x1p52) & 0x7fffffffffffffffull;
            ix -= 52ull << 52;
        }
    }

    // log(x) as hi + rest
    const uint64_t tmp = ix - 0x3fe6955500000000ull;
    const int i = static_cast<int>((tmp >> 45) % 128);
    const double kd = static_cast<double>(static_cast<int64_t>(tmp) >> 52);
    const uint64_t iz = ix - (tmp & 0xfffull << 52);
    const double z = fromBits(iz);
    const double invc = kPowTab[i][0], logc = kPowTab[i][1], logctail = kPowTab[i][2];
    const double* const A = kPowPoly;
#if TS_MATH_FUSED
    const double r = MA(z, invc, -1.0);
#else
    const double zhi = fromBits((iz + (1ull << 31)) & (~0ull << 32)), zlo = z - zhi;
    const double rhi = zhi * invc - 1.0, rlo = zlo * invc;
    const double r = rhi + rlo;
#endif
    const double t1 = MA(kd, kPowLn2hi, logc), t2 = t1 + r;
    const double lo1 = MA(kd, kPowLn2lo, logctail), lo2 = t1 - t2 + r;
    const double ar = A[0] * r, ar2 = r * ar, ar3 = r * ar2;
#if TS_MATH_FUSED
    const double h = t2 + ar2, lo3 = MA(ar, r, -ar2), lo4 = t2 - h + ar2;
#else
    const double arhi = A[0] * rhi, arhi2 = rhi * arhi;
    const double h = t2 + arhi2, lo3 = rlo * (ar + arhi), lo4 = t2 - h + arhi2;
#endif
    const double p = MA(ar2, MA(ar2, MA(r, A[6], A[5]), MA(r, A[4], A[3])), MA(r, A[2], A[1]));
    const double l = MA(ar3, p, lo1 + lo2 + lo3 + lo4);
    const double hi = h + l, rest = h - hi + l;

    // y * (hi + rest)
#if TS_MATH_FUSED
    const double ehi = y * hi, elo = MA(y, rest, MA(y, hi, -ehi));
#else
    const double yhi = fromBits(iy & ~0ull << 27), ylo = y - yhi;
    const double lhi = fromBits(bits(hi) & ~0ull << 27), llo = hi - lhi + rest;
    const double ehi = yhi * lhi, elo = ylo * lhi + y * llo;
#endif
    return expSum(ehi, elo, true, sign);
}

// ------------------------------------------------------------- Sun: log10, log1p, expm1, erfc, lgamma

double log10(double x) {
    uint64_t ix = bits(x);
    if (!normalize(x, ix)) return logSpecial(x);
    const int k = static_cast<int>(static_cast<int64_t>(ix) >> 52) - 1023;
    const int i = k < 0 ? 1 : 0;
    const double y = k + i;
    x = fromBits((ix & 0xfffffffffffffull) | static_cast<uint64_t>(0x3ff - i) << 52);
    const double z = y * 3.69423907715893078616e-13 + 4.34294481903251816668e-01 * log(x);
    return z + y * 3.01029995663611771306e-01;
}

double log1p(double x) {
    const int32_t hx = high(x), ax = hx & 0x7fffffff;
    int k = 1;
    int32_t hu = 0;
    double f = 0, c = 0;
    if (hx < 0x3FDA827A) {                              // x < 0.41422
        if (ax >= 0x3ff00000) return x == -1.0 ? -kInf : logSpecial(-1.0);
        if (ax < 0x3e200000) return ax < 0x3c900000 ? x : MA(-(x * x), 0.5, x);
        if (hx > 0 || hx <= static_cast<int32_t>(0xbfd2bec3)) { k = 0; f = x; hu = 1; }
    }
    if (hx >= 0x7ff00000) return x + x;
    if (k != 0) {
        double u;
        if (hx < 0x43400000) {
            u = 1.0 + x;
            hu = high(u);
            k = (hu >> 20) - 1023;
            c = k > 0 ? 1.0 - (u - x) : x - (u - 1.0);
            c /= u;
        } else {
            u = x;
            hu = high(u);
            k = (hu >> 20) - 1023;
            c = 0;
        }
        hu &= 0x000fffff;
        if (hu < 0x6a09e) {
            u = withHigh(u, hu | 0x3ff00000);
        } else {
            ++k;
            u = withHigh(u, hu | 0x3fe00000);
            hu = (0x00100000 - hu) >> 2;
        }
        f = u - 1.0;
    }
    const double kd = k, hfsq = 0.5 * f * f;
    if (hu == 0) {                                      // |f| < 2^-20
        if (f == 0) return k == 0 ? 0.0 : MA(kd, kLn2hi, MA(kd, kLn2lo, c));
        const double R = hfsq * MA(-0.66666666666666666, f, 1.0);
        if (k == 0) return f - R;
        return MA(kd, kLn2hi, -((R - MA(kd, kLn2lo, c)) - f));
    }
    const double s = f / (2.0 + f), z = s * s, z2 = z * z, z4 = z2 * z2, z6 = z4 * z2;
    const double R2 = MA(z, 2.857142874366239149e-01, 3.999999999940941908e-01);
    const double R3 = MA(z, 1.818357216161805012e-01, 2.222219843214978396e-01);
    const double R4 = MA(z, 1.479819860511658591e-01, 1.531383769920937332e-01);
    const double R = MA(z6, R4, MA(z4, R3, MA(z, 6.666666666666735130e-01, z2 * R2)));
    const double sR = s * (hfsq + R);                   // never fused: both results need it
    if (k == 0) return f - (hfsq - sR);
    return MA(kd, kLn2hi, -((hfsq - (sR + MA(kd, kLn2lo, c))) - f));
}

double expm1(double x) {
    const uint32_t whole = static_cast<uint32_t>(high(x)), hx = whole & 0x7fffffffu;
    const bool minus = (whole & 0x80000000u) != 0;
    if (hx >= 0x4043687Au) {                            // |x| >= 56 ln 2
        if (hx >= 0x7ff00000u) return std::isnan(x) ? x + x : minus ? -1.0 : x;
        if (x > 7.09782712893383973096e+02) return kInf;
        if (minus) return -1.0;
    }
    int k = 0;
    double c = 0;
    if (hx > 0x3fd62e42u) {                             // |x| > 0.5 ln 2
        double hi, lo;
        if (hx < 0x3FF0A2B2u) {                         // and < 1.5 ln 2
            k = minus ? -1 : 1;
            hi = minus ? x + kLn2hi : x - kLn2hi;
            lo = minus ? -kLn2lo : kLn2lo;
        } else {
            k = static_cast<int>(MA(1.44269504088896338700e+00, x, minus ? -0.5 : 0.5));
            const double t = k;
            hi = MA(-t, kLn2hi, x);
            lo = t * kLn2lo;
        }
        x = hi - lo;
        c = (hi - x) - lo;
    } else if (hx < 0x3c900000u) {
        return x;
    }
    const double hfx = 0.5 * x, hxs = x * hfx, h2 = hxs * hxs, h4 = h2 * h2;
    const double R1 = MA(hxs, -3.33333333333331316428e-02, 1.0);
    const double R2 = MA(hxs, -7.93650757867487942473e-05, 1.58730158725481460165e-03);
    const double R3 = MA(hxs, -2.01099218183624371326e-07, 4.00821782732936239552e-06);
    const double r1 = MA(h4, R3, MA(h2, R2, R1));
    double t = MA(-r1, hfx, 3.0);
    double e = hxs * ((r1 - t) / MA(-x, t, 6.0));
    if (k == 0) return x - MA(x, e, -hxs);
    e = MA(x, e - c, -c);
    e -= hxs;
    if (k == -1) return 0.5 * (x - e) - 0.5;
    if (k == 1) return x < -0.25 ? -2.0 * (e - (x + 0.5)) : 1.0 + 2.0 * (x - e);
    if (k <= -2 || k > 56) return addExponent(1.0 - (e - x), k) - 1.0;
    if (k < 20) {
        t = withHigh(1.0, 0x3ff00000 - (0x200000 >> k));
        return addExponent(t - (e - x), k);
    }
    t = withHigh(1.0, (0x3ff - k) << 20);
    return addExponent(x - (e + t) + 1.0, k);
}

// The GNU C library compiles this one without fused multiply-add; only its exp has two variants.
double erfc(double x) {
    const int32_t hx = high(x), ix = hx & 0x7fffffff;
    if (ix >= 0x7ff00000) return std::isnan(x) ? x + x : hx < 0 ? 2.0 : 0.0;
    if (ix < 0x3feb0000) {                              // |x| < 0.84375
        if (ix < 0x3c700000) return 1.0 - x;
        const double z = x * x, z2 = z * z, z4 = z2 * z2;
        const double r1 = 1.28379167095512558561e-01 + z * -3.25042107247001499370e-01;
        const double r2 = -2.84817495755985104766e-02 + z * -5.77027029648944159157e-03;
        const double r = r1 + z2 * r2 + z4 * -2.37630166566501626084e-05;
        const double s1 = 1.0 + z * 3.97917223959155352819e-01;
        const double s2 = 6.50222499887672944485e-02 + z * 5.08130628187576562776e-03;
        const double s3 = 1.32494738004321644526e-04 + z * -3.96022827877536812320e-06;
        const double y = r / (s1 + z2 * s2 + z4 * s3);
        if (hx < 0x3fd00000) return 1.0 - (x + x * y);
        return 0.5 - (x * y + (x - 0.5));
    }
    if (ix < 0x3ff40000) {                              // 0.84375 <= |x| < 1.25
        const double erx = 8.45062911510467529297e-01;
        const double s = std::fabs(x) - 1.0, s2 = s * s, s4 = s2 * s2, s6 = s4 * s2;
        const double p1 = -2.36211856075265944077e-03 + s * 4.14856118683748331666e-01;
        const double p2 = -3.72207876035701323847e-01 + s * 3.18346619901161753674e-01;
        const double p3 = -1.10894694282396677476e-01 + s * 3.54783043256182359371e-02;
        const double P = p1 + s2 * p2 + s4 * p3 + s6 * -2.16637559486879084300e-03;
        const double q1 = 1.0 + s * 1.06420880400844228286e-01;
        const double q2 = 5.40397917702171048937e-01 + s * 7.18286544141962662868e-02;
        const double q3 = 1.26171219808761642112e-01 + s * 1.36370839120290507362e-02;
        const double Q = q1 + s2 * q2 + s4 * q3 + s6 * 1.19844998467991074170e-02;
        return hx >= 0 ? (1.0 - erx) - P / Q : 1.0 + (erx + P / Q);
    }
    if (ix >= 0x403c0000) return hx > 0 ? 0.0 : 2.0;    // |x| >= 28
    x = std::fabs(x);
    const double s = 1.0 / (x * x), s2 = s * s, s4 = s2 * s2, s6 = s4 * s2;
    double R, S;
    if (ix < 0x4006DB6D) {                              // |x| < 1 / 0.35
        const double r1 = -9.86494403484714822705e-03 + s * -6.93858572707181764372e-01;
        const double r2 = -1.05586262253232909814e+01 + s * -6.23753324503260060396e+01;
        const double r3 = -1.62396669462573470355e+02 + s * -1.84605092906711035994e+02;
        const double r4 = -8.12874355063065934246e+01 + s * -9.81432934416914548592e+00;
        R = r1 + s2 * r2 + s4 * r3 + s6 * r4;
        const double s1 = 1.0 + s * 1.96512716674392571292e+01, s8 = s4 * s4;
        const double t2 = 1.37657754143519042600e+02 + s * 4.34565877475229228821e+02;
        const double t3 = 6.45387271733267880336e+02 + s * 4.29008140027567833386e+02;
        const double t4 = 1.08635005541779435134e+02 + s * 6.57024977031928170135e+00;
        S = s1 + s2 * t2 + s4 * t3 + s6 * t4 + s8 * -6.04244152148580987438e-02;
    } else {
        if (hx < 0 && ix >= 0x40180000) return 2.0;     // x < -6
        const double r1 = -9.86494292470009928597e-03 + s * -7.99283237680523006574e-01;
        const double r2 = -1.77579549177547519889e+01 + s * -1.60636384855821916062e+02;
        const double r3 = -6.37566443368389627722e+02 + s * -1.02509513161107724954e+03;
        R = r1 + s2 * r2 + s4 * r3 + s6 * -4.83519191608651397019e+02;
        const double s1 = 1.0 + s * 3.03380607434824582924e+01;
        const double t2 = 3.25792512996573918826e+02 + s * 1.53672958608443695994e+03;
        const double t3 = 3.19985821950859553908e+03 + s * 2.55305040643316442583e+03;
        const double t4 = 4.74528541206955367215e+02 + s * -2.24409524465858183362e+01;
        S = s1 + s2 * t2 + s4 * t3 + s6 * t4;
    }
    const double z = fromBits(bits(x) & ~0ull << 32);
    const double r = exp(-z * z - 0.5625) * exp((z - x) * (z + x) + R / S);
    return hx > 0 ? r / x : 2.0 - r / x;
}

// Also without fused multiply-add; only its log has two variants.
double lgamma(double x) {
    const int32_t hx = high(x), ix = hx & 0x7fffffff;
    if (ix >= 0x7ff00000) return x * x;
    if (x == 0) return kInf;
    if (ix < 0x3b900000) return -log(std::fabs(x));     // |x| < 2^-70
    double nadj = 0;
    if (hx < 0) {                                       // the engine never asks for this: not bit for bit
        if (std::floor(x) == x) return kInf;
        const double y = -x - 2.0 * std::floor(-0.5 * x);
        nadj = log(kPi / std::fabs(std::sin(kPi * y) * x));
        x = -x;
    }
    double r;
    if (x == 1.0 || x == 2.0) {
        r = 0;
    } else if (ix < 0x40000000) {                       // x < 2
        double y;
        int part;
        if (ix <= 0x3feccccc) {
            r = -log(x);
            if (ix >= 0x3FE76944) { y = 1.0 - x; part = 0; }
            else if (ix >= 0x3FCDA661) { y = x - (kTc - 1.0); part = 1; }
            else { y = x; part = 2; }
        } else {
            r = 0;
            if (ix >= 0x3FFBB4C3) { y = 2.0 - x; part = 0; }
            else if (ix >= 0x3FF3B4C4) { y = x - kTc; part = 1; }
            else { y = x - 1.0; part = 2; }
        }
        if (part == 0) {
            const double z = y * y;
            const double p1 = kLgA[0] + z * (kLgA[2] + z * (kLgA[4] + z * (kLgA[6] + z * (kLgA[8] + z * kLgA[10]))));
            const double p2 = z * (kLgA[1] + z * (kLgA[3] + z * (kLgA[5] + z * (kLgA[7] + z * (kLgA[9] + z * kLgA[11])))));
            const double p = y * p1 + p2;
            r += (p - 0.5 * y);
        } else if (part == 1) {
            const double z = y * y, w = z * y;
            const double p1 = kLgT[0] + w * (kLgT[3] + w * (kLgT[6] + w * (kLgT[9] + w * kLgT[12])));
            const double p2 = kLgT[1] + w * (kLgT[4] + w * (kLgT[7] + w * (kLgT[10] + w * kLgT[13])));
            const double p3 = kLgT[2] + w * (kLgT[5] + w * (kLgT[8] + w * (kLgT[11] + w * kLgT[14])));
            const double p = z * p1 - (-3.63867699703950536541e-18 - w * (p2 + y * p3));
            r += (-1.21486290535849611461e-01 + p);
        } else {
            const double p1 = y * (kLgU[0] + y * (kLgU[1] + y * (kLgU[2] + y * (kLgU[3] + y * (kLgU[4] + y * kLgU[5])))));
            const double p2 = 1.0 + y * (kLgV[0] + y * (kLgV[1] + y * (kLgV[2] + y * (kLgV[3] + y * kLgV[4]))));
            r += (-0.5 * y + p1 / p2);
        }
    } else if (ix < 0x40200000) {                       // x < 8
        const int i = static_cast<int>(x);
        const double y = x - i;
        const double p = y * (kLgS[0] + y * (kLgS[1] + y * (kLgS[2] + y * (kLgS[3] + y * (kLgS[4] + y * (kLgS[5] + y * kLgS[6]))))));
        const double q = 1.0 + y * (kLgR[0] + y * (kLgR[1] + y * (kLgR[2] + y * (kLgR[3] + y * (kLgR[4] + y * kLgR[5])))));
        r = 0.5 * y + p / q;
        double z = 1.0;
        for (int n = i; n >= 3; --n) z *= (y + (n - 1));
        if (i >= 3) r += log(z);
    } else if (ix < 0x43900000) {                       // x < 2^58
        const double t = log(x), z = 1.0 / x, y = z * z;
        const double w = kLgW[0] + z * (kLgW[1] + y * (kLgW[2] + y * (kLgW[3] + y * (kLgW[4] + y * (kLgW[5] + y * kLgW[6])))));
        r = (x - 0.5) * (t - 1.0) + w;
    } else {
        r = x * (log(x) - 1.0);
    }
    return hx < 0 ? nadj - r : r;
}

#undef MA
