// SPDX-License-Identifier: MIT AND BSD-3-Clause
//! pocketfft's complex transform, operation for operation (issue #185,
//! research/tricolour-exact-185.md).
//!
//! Tricolour's `uvcontsub_flagger` smooths each spectrum with `np.fft.fft`,
//! zeroes the high bins and transforms back with `np.fft.ifft`. Under NumPy
//! 2.0 the forward call runs pocketfft in double precision (its scale factor
//! is a Python `1`) and rounds to complex64, and the inverse call runs
//! pocketfft in single precision (its scale factor is `float32(1/n)`). A
//! single-precision FFT's result depends on its exact sequence of roundings,
//! so this module translates pocketfft's `cfftp` (the Cooley-Tukey plan used
//! for every length whose prime factors are 2, 3 and 5) from
//! `numpy/fft/pocketfft/pocketfft_hdronly.h` of NumPy 2.0.2: the
//! factorisation, the twiddle table (`sincos_2pibyn`, computed in double and
//! rounded) and the radix 2, 3, 4, 5 and 8 passes, generic over f32 and f64.
//! Lengths with another prime factor are refused (`Plan::new` returns
//! `None`). Bit-for-bit agreement with NumPy is tested in
//! `tests/test_tricolour_exact_185.py`.
//!
//! pocketfft is distributed under this licence:
//!
//! > Copyright (C) 2010-2022 Max-Planck-Society
//! > Copyright (C) 2019-2020 Peter Bell
//! > Authors: Martin Reinecke, Peter Bell. All rights reserved.
//! >
//! > Redistribution and use in source and binary forms, with or without
//! > modification, are permitted provided that the following conditions are
//! > met:
//! >
//! > * Redistributions of source code must retain the above copyright notice,
//! >   this list of conditions and the following disclaimer.
//! > * Redistributions in binary form must reproduce the above copyright
//! >   notice, this list of conditions and the following disclaimer in the
//! >   documentation and/or other materials provided with the distribution.
//! > * Neither the name of the copyright holder nor the names of its
//! >   contributors may be used to endorse or promote products derived from
//! >   this software without specific prior written permission.
//! >
//! > THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS
//! > IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
//! > THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
//! > PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR
//! > CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
//! > EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
//! > PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
//! > PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
//! > LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
//! > NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
//! > SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

use std::ops::{Add, Mul, Neg, Sub};

/// The two element types pocketfft is instantiated with here.
pub trait Real:
    Copy + Add<Output = Self> + Sub<Output = Self> + Mul<Output = Self> + Neg<Output = Self>
{
    fn from_f64(x: f64) -> Self;
    fn one() -> Self;
    /// `T0(literal L)`: a long double literal converted to the type.
    fn lit(x: f64) -> Self;
}

impl Real for f32 {
    fn from_f64(x: f64) -> Self {
        x as f32
    }
    fn one() -> Self {
        1.0
    }
    fn lit(x: f64) -> Self {
        x as f32
    }
}

impl Real for f64 {
    fn from_f64(x: f64) -> Self {
        x
    }
    fn one() -> Self {
        1.0
    }
    fn lit(x: f64) -> Self {
        x
    }
}

/// `pocketfft::detail::cmplx`.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct C<T> {
    pub r: T,
    pub i: T,
}

impl<T: Real> C<T> {
    pub fn new(r: T, i: T) -> Self {
        C { r, i }
    }
    fn add(self, o: Self) -> Self {
        C::new(self.r + o.r, self.i + o.i)
    }
    fn sub(self, o: Self) -> Self {
        C::new(self.r - o.r, self.i - o.i)
    }
    fn scale(self, s: T) -> Self {
        C::new(self.r * s, self.i * s)
    }
}

/// `PM(a, b, c, d)`: `a = c + d; b = c - d`.
#[inline]
fn pm<T: Real>(c: C<T>, d: C<T>) -> (C<T>, C<T>) {
    (c.add(d), c.sub(d))
}

/// `ROTX90<fwd>`.
#[inline]
fn rotx90<T: Real>(fwd: bool, a: C<T>) -> C<T> {
    if fwd {
        C::new(a.i, -a.r)
    } else {
        C::new(-a.i, a.r)
    }
}

/// `special_mul<fwd>(v1, v2)`.
#[inline]
fn special_mul<T: Real>(fwd: bool, v1: C<T>, v2: C<T>) -> C<T> {
    if fwd {
        C::new(v1.r * v2.r + v1.i * v2.i, v1.i * v2.r - v1.r * v2.i)
    } else {
        C::new(v1.r * v2.r - v1.i * v2.i, v1.r * v2.i + v1.i * v2.r)
    }
}

const HSQT2: f64 = std::f64::consts::FRAC_1_SQRT_2;

#[inline]
fn rotx45<T: Real>(fwd: bool, a: C<T>) -> C<T> {
    let h = T::lit(HSQT2);
    if fwd {
        C::new(h * (a.r + a.i), h * (a.i - a.r))
    } else {
        C::new(h * (a.r - a.i), h * (a.i + a.r))
    }
}

#[inline]
fn rotx135<T: Real>(fwd: bool, a: C<T>) -> C<T> {
    let h = T::lit(HSQT2);
    if fwd {
        C::new(h * (a.i - a.r), h * (-a.r - a.i))
    } else {
        C::new(h * (-a.r - a.i), h * (a.r - a.i))
    }
}

/// `0.25L * pi / n` rounded to double as the platform's `long double`
/// computes it: x86-64 outside MSVC carries a 64-bit mantissa, everything
/// else this runs on rounds `pi / 4 / n` in double.
fn quarter_pi_over(n: usize) -> f64 {
    if cfg!(all(target_arch = "x86_64", not(target_env = "msvc"))) {
        extended_quarter_pi_over(n as u64)
    } else {
        0.25 * std::f64::consts::PI / n as f64
    }
}

/// x87 80-bit: pi rounded to 64 bits (0xC90FDAA22168C235 * 2^-62), divided
/// by 4n with round to nearest even at 64 bits, then rounded to 53.
fn extended_quarter_pi_over(n: u64) -> f64 {
    const PI_MANT: u128 = 0xC90F_DAA2_2168_C235;
    // value = PI_MANT * 2^-62 / (4 n) = PI_MANT / n * 2^-64
    let num = PI_MANT << 64;
    let q = num / n as u128;
    let rem = num % n as u128;
    // normalise q to 64 significant bits
    let bits = 128 - q.leading_zeros();
    let drop = bits.saturating_sub(64);
    let mut mant = q >> drop;
    let lost = q & ((1u128 << drop) - 1);
    let half = if drop > 0 { 1u128 << (drop - 1) } else { 0 };
    let sticky = rem != 0;
    if drop > 0 && (lost > half || (lost == half && (sticky || mant & 1 == 1))) {
        mant += 1;
    } else if drop == 0 && sticky {
        // exact division needs no rounding at 64 bits when nothing is lost
        // other than the remainder: compare 2*rem with n
        let twice = rem * 2;
        if twice > n as u128 || (twice == n as u128 && mant & 1 == 1) {
            mant += 1;
        }
    }
    let mut exp = drop as i32 - 128; // value = mant * 2^exp
    if mant >> 64 != 0 {
        mant >>= 1;
        exp += 1;
    }
    // round the 64-bit mantissa to 53 bits (nearest even)
    let low = mant & 0x7FF;
    let mut m53 = mant >> 11;
    if low > 0x400 || (low == 0x400 && m53 & 1 == 1) {
        m53 += 1;
    }
    (m53 as f64) * 2f64.powi(exp + 11)
}

/// `sincos_2pibyn<T0>`: the values in double, read back as `T0`.
struct SinCos {
    n: usize,
    mask: usize,
    shift: usize,
    v1: Vec<(f64, f64)>,
    v2: Vec<(f64, f64)>,
}

impl SinCos {
    fn calc(x: usize, n: usize, ang: f64) -> (f64, f64) {
        let x = x << 3;
        if x < 4 * n {
            if x < 2 * n {
                if x < n {
                    return ((x as f64 * ang).cos(), (x as f64 * ang).sin());
                }
                return (
                    ((2 * n - x) as f64 * ang).sin(),
                    ((2 * n - x) as f64 * ang).cos(),
                );
            }
            let x = x - 2 * n;
            if x < n {
                return (-(x as f64 * ang).sin(), (x as f64 * ang).cos());
            }
            return (
                -((2 * n - x) as f64 * ang).cos(),
                ((2 * n - x) as f64 * ang).sin(),
            );
        }
        let x = 8 * n - x;
        if x < 2 * n {
            if x < n {
                return ((x as f64 * ang).cos(), -(x as f64 * ang).sin());
            }
            return (
                ((2 * n - x) as f64 * ang).sin(),
                -((2 * n - x) as f64 * ang).cos(),
            );
        }
        let x = x - 2 * n;
        if x < n {
            return (-(x as f64 * ang).sin(), -(x as f64 * ang).cos());
        }
        (
            -((2 * n - x) as f64 * ang).cos(),
            -((2 * n - x) as f64 * ang).sin(),
        )
    }

    fn new(n: usize) -> Self {
        let ang = quarter_pi_over(n);
        let nval = (n + 2) / 2;
        let mut shift = 1;
        while (1usize << shift) * (1usize << shift) < nval {
            shift += 1;
        }
        let mask = (1usize << shift) - 1;
        let mut v1 = vec![(1.0, 0.0); mask + 1];
        for (i, v) in v1.iter_mut().enumerate().skip(1) {
            *v = Self::calc(i, n, ang);
        }
        let mut v2 = vec![(1.0, 0.0); nval.div_ceil(mask + 1)];
        for (i, v) in v2.iter_mut().enumerate().skip(1) {
            *v = Self::calc(i * (mask + 1), n, ang);
        }
        SinCos {
            n,
            mask,
            shift,
            v1,
            v2,
        }
    }

    fn get<T: Real>(&self, idx: usize) -> C<T> {
        if 2 * idx <= self.n {
            let (a, b) = (self.v1[idx & self.mask], self.v2[idx >> self.shift]);
            return C::new(
                T::from_f64(a.0 * b.0 - a.1 * b.1),
                T::from_f64(a.0 * b.1 + a.1 * b.0),
            );
        }
        let idx = self.n - idx;
        let (a, b) = (self.v1[idx & self.mask], self.v2[idx >> self.shift]);
        C::new(
            T::from_f64(a.0 * b.0 - a.1 * b.1),
            -T::from_f64(a.0 * b.1 + a.1 * b.0),
        )
    }
}

/// A `cfftp` plan for one length and element type.
pub struct Plan<T> {
    length: usize,
    factors: Vec<usize>,
    twiddles: Vec<Vec<C<T>>>,
}

impl<T: Real> Plan<T> {
    /// The plan pocketfft makes for `length`, or `None` when the length has
    /// a prime factor other than 2, 3 and 5 (pocketfft's radix 7, 11 and
    /// generic passes are not translated).
    pub fn new(length: usize) -> Option<Self> {
        if length == 0 {
            return None;
        }
        let mut factors = Vec::new();
        if length > 1 {
            let mut len = length;
            while len & 7 == 0 {
                factors.push(8);
                len >>= 3;
            }
            while len & 3 == 0 {
                factors.push(4);
                len >>= 2;
            }
            if len & 1 == 0 {
                len >>= 1;
                factors.push(2);
                let last = factors.len() - 1;
                factors.swap(0, last);
            }
            let mut divisor = 3;
            while divisor * divisor <= len {
                while len.is_multiple_of(divisor) {
                    factors.push(divisor);
                    len /= divisor;
                }
                divisor += 2;
            }
            if len > 1 {
                factors.push(len);
            }
            if factors.iter().any(|&f| !matches!(f, 2 | 3 | 4 | 5 | 8)) {
                return None;
            }
        }
        let sc = SinCos::new(length);
        let mut twiddles = Vec::with_capacity(factors.len());
        let mut l1 = 1;
        for &ip in &factors {
            let ido = length / (l1 * ip);
            let mut tw = vec![C::new(T::from_f64(0.0), T::from_f64(0.0)); (ip - 1) * (ido - 1)];
            for j in 1..ip {
                for i in 1..ido {
                    tw[(j - 1) * (ido - 1) + i - 1] = sc.get(j * l1 * i);
                }
            }
            twiddles.push(tw);
            l1 *= ip;
        }
        Some(Plan {
            length,
            factors,
            twiddles,
        })
    }

    pub fn len(&self) -> usize {
        self.length
    }

    pub fn is_empty(&self) -> bool {
        self.length == 0
    }

    /// `cfftp::exec(c, fct, fwd)`: the transform in place, scaled by `fct`
    /// as pocketfft scales (after the passes, only when `fct != 1`).
    pub fn exec(&self, c: &mut [C<T>], fct: T, fwd: bool)
    where
        T: PartialEq,
    {
        assert_eq!(c.len(), self.length);
        if self.length == 1 {
            c[0] = c[0].scale(fct);
            return;
        }
        let mut ch = vec![C::new(T::from_f64(0.0), T::from_f64(0.0)); self.length];
        let mut in_c = true; // p1 is c
        let mut l1 = 1;
        for (k, &ip) in self.factors.iter().enumerate() {
            let l2 = ip * l1;
            let ido = self.length / l2;
            let wa = &self.twiddles[k];
            {
                let (src, dst): (&[C<T>], &mut [C<T>]) = if in_c {
                    (&*c, &mut ch[..])
                } else {
                    (&ch[..], &mut *c)
                };
                // `src` and `dst` never alias: split borrows through raw
                // copies would cost a copy, so the passes take both slices.
                match ip {
                    2 => pass2(fwd, ido, l1, src, dst, wa),
                    3 => pass3(fwd, ido, l1, src, dst, wa),
                    4 => pass4(fwd, ido, l1, src, dst, wa),
                    5 => pass5(fwd, ido, l1, src, dst, wa),
                    8 => pass8(fwd, ido, l1, src, dst, wa),
                    _ => unreachable!(),
                }
            }
            in_c = !in_c;
            l1 = l2;
        }
        let one = fct == T::one();
        if !in_c {
            for (x, &y) in c.iter_mut().zip(&ch) {
                *x = if one { y } else { y.scale(fct) };
            }
        } else if !one {
            for x in c.iter_mut() {
                *x = x.scale(fct);
            }
        }
    }
}

fn pass2<T: Real>(fwd: bool, ido: usize, l1: usize, cc: &[C<T>], ch: &mut [C<T>], wa: &[C<T>]) {
    let cci = |a: usize, b: usize, c: usize| cc[a + ido * (b + 2 * c)];
    let chi = |a: usize, b: usize, c: usize| a + ido * (b + l1 * c);
    let w = |x: usize, i: usize| wa[i - 1 + x * (ido - 1)];
    for k in 0..l1 {
        ch[chi(0, k, 0)] = cci(0, 0, k).add(cci(0, 1, k));
        ch[chi(0, k, 1)] = cci(0, 0, k).sub(cci(0, 1, k));
        for i in 1..ido {
            ch[chi(i, k, 0)] = cci(i, 0, k).add(cci(i, 1, k));
            ch[chi(i, k, 1)] = special_mul(fwd, cci(i, 0, k).sub(cci(i, 1, k)), w(0, i));
        }
    }
}

fn pass3<T: Real>(fwd: bool, ido: usize, l1: usize, cc: &[C<T>], ch: &mut [C<T>], wa: &[C<T>]) {
    let tw1r = T::lit(-0.5);
    let s = T::lit(0.866_025_403_784_438_6);
    let tw1i = if fwd { -s } else { s };
    let cci = |a: usize, b: usize, c: usize| cc[a + ido * (b + 3 * c)];
    let chi = |a: usize, b: usize, c: usize| a + ido * (b + l1 * c);
    let w = |x: usize, i: usize| wa[i - 1 + x * (ido - 1)];
    for k in 0..l1 {
        for i in 0..ido {
            let t0 = cci(i, 0, k);
            let (t1, t2) = pm(cci(i, 1, k), cci(i, 2, k));
            ch[chi(i, k, 0)] = t0.add(t1);
            let ca = t0.add(t1.scale(tw1r));
            let cb = C::new(-(t2.i * tw1i), t2.r * tw1i);
            if i == 0 {
                let (a, b) = pm(ca, cb);
                ch[chi(0, k, 1)] = a;
                ch[chi(0, k, 2)] = b;
            } else {
                ch[chi(i, k, 1)] = special_mul(fwd, ca.add(cb), w(0, i));
                ch[chi(i, k, 2)] = special_mul(fwd, ca.sub(cb), w(1, i));
            }
        }
    }
}

fn pass4<T: Real>(fwd: bool, ido: usize, l1: usize, cc: &[C<T>], ch: &mut [C<T>], wa: &[C<T>]) {
    let cci = |a: usize, b: usize, c: usize| cc[a + ido * (b + 4 * c)];
    let chi = |a: usize, b: usize, c: usize| a + ido * (b + l1 * c);
    let w = |x: usize, i: usize| wa[i - 1 + x * (ido - 1)];
    for k in 0..l1 {
        {
            let (t2, t1) = pm(cci(0, 0, k), cci(0, 2, k));
            let (t3, t4) = pm(cci(0, 1, k), cci(0, 3, k));
            let t4 = rotx90(fwd, t4);
            let (a, b) = pm(t2, t3);
            ch[chi(0, k, 0)] = a;
            ch[chi(0, k, 2)] = b;
            let (a, b) = pm(t1, t4);
            ch[chi(0, k, 1)] = a;
            ch[chi(0, k, 3)] = b;
        }
        for i in 1..ido {
            let (t2, t1) = pm(cci(i, 0, k), cci(i, 2, k));
            let (t3, t4) = pm(cci(i, 1, k), cci(i, 3, k));
            let t4 = rotx90(fwd, t4);
            ch[chi(i, k, 0)] = t2.add(t3);
            ch[chi(i, k, 1)] = special_mul(fwd, t1.add(t4), w(0, i));
            ch[chi(i, k, 2)] = special_mul(fwd, t2.sub(t3), w(1, i));
            ch[chi(i, k, 3)] = special_mul(fwd, t1.sub(t4), w(2, i));
        }
    }
}

fn pass5<T: Real>(fwd: bool, ido: usize, l1: usize, cc: &[C<T>], ch: &mut [C<T>], wa: &[C<T>]) {
    let sgn = |x: T| if fwd { -x } else { x };
    let tw1r = T::lit(0.309_016_994_374_947_45);
    let tw1i = sgn(T::lit(0.951_056_516_295_153_5));
    let tw2r = T::lit(-0.809_016_994_374_947_5);
    let tw2i = sgn(T::lit(0.587_785_252_292_473_1));
    let cci = |a: usize, b: usize, c: usize| cc[a + ido * (b + 5 * c)];
    let chi = |a: usize, b: usize, c: usize| a + ido * (b + l1 * c);
    let w = |x: usize, i: usize| wa[i - 1 + x * (ido - 1)];
    for k in 0..l1 {
        for i in 0..ido {
            let t0 = cci(i, 0, k);
            let (t1, t4) = pm(cci(i, 1, k), cci(i, 4, k));
            let (t2, t3) = pm(cci(i, 2, k), cci(i, 3, k));
            ch[chi(i, k, 0)] = C::new(t0.r + t1.r + t2.r, t0.i + t1.i + t2.i);
            // (u1, u2, twar, twbr, twai, twbi): (1, 4, tw1r, tw2r, +tw1i, +tw2i)
            // and (2, 3, tw2r, tw1r, +tw2i, -tw1i)
            for (u1, u2, twar, twbr, twai, twbi, minus) in [
                (1, 4, tw1r, tw2r, tw1i, tw2i, false),
                (2, 3, tw2r, tw1r, tw2i, tw1i, true),
            ] {
                let ca = C::new(
                    t0.r + twar * t1.r + twbr * t2.r,
                    t0.i + twar * t1.i + twbr * t2.i,
                );
                let cb = if minus {
                    C::new(-(twai * t4.i - twbi * t3.i), twai * t4.r - twbi * t3.r)
                } else {
                    C::new(-(twai * t4.i + twbi * t3.i), twai * t4.r + twbi * t3.r)
                };
                if i == 0 {
                    let (a, b) = pm(ca, cb);
                    ch[chi(0, k, u1)] = a;
                    ch[chi(0, k, u2)] = b;
                } else {
                    ch[chi(i, k, u1)] = special_mul(fwd, ca.add(cb), w(u1 - 1, i));
                    ch[chi(i, k, u2)] = special_mul(fwd, ca.sub(cb), w(u2 - 1, i));
                }
            }
        }
    }
}

fn pass8<T: Real>(fwd: bool, ido: usize, l1: usize, cc: &[C<T>], ch: &mut [C<T>], wa: &[C<T>]) {
    let cci = |a: usize, b: usize, c: usize| cc[a + ido * (b + 8 * c)];
    let chi = |a: usize, b: usize, c: usize| a + ido * (b + l1 * c);
    let w = |x: usize, i: usize| wa[i - 1 + x * (ido - 1)];
    for k in 0..l1 {
        {
            let (a1, a5) = pm(cci(0, 1, k), cci(0, 5, k));
            let (a3, a7) = pm(cci(0, 3, k), cci(0, 7, k));
            // PMINPLACE(a1, a3): a1 = a1 + a3; a3 = a1_old - a3
            let (a1, a3) = (a1.add(a3), a1.sub(a3));
            let a3 = rotx90(fwd, a3);
            let a7 = rotx90(fwd, a7);
            let (a5, a7) = (a5.add(a7), a5.sub(a7));
            let a5 = rotx45(fwd, a5);
            let a7 = rotx135(fwd, a7);
            let (a0, a4) = pm(cci(0, 0, k), cci(0, 4, k));
            let (a2, a6) = pm(cci(0, 2, k), cci(0, 6, k));
            let (x, y) = pm(a0.add(a2), a1);
            ch[chi(0, k, 0)] = x;
            ch[chi(0, k, 4)] = y;
            let (x, y) = pm(a0.sub(a2), a3);
            ch[chi(0, k, 2)] = x;
            ch[chi(0, k, 6)] = y;
            let a6 = rotx90(fwd, a6);
            let (x, y) = pm(a4.add(a6), a5);
            ch[chi(0, k, 1)] = x;
            ch[chi(0, k, 5)] = y;
            let (x, y) = pm(a4.sub(a6), a7);
            ch[chi(0, k, 3)] = x;
            ch[chi(0, k, 7)] = y;
        }
        for i in 1..ido {
            let (a1, a5) = pm(cci(i, 1, k), cci(i, 5, k));
            let (a3, a7) = pm(cci(i, 3, k), cci(i, 7, k));
            let a7 = rotx90(fwd, a7);
            let (a1, a3) = (a1.add(a3), a1.sub(a3));
            let a3 = rotx90(fwd, a3);
            let (a5, a7) = (a5.add(a7), a5.sub(a7));
            let a5 = rotx45(fwd, a5);
            let a7 = rotx135(fwd, a7);
            let (a0, a4) = pm(cci(i, 0, k), cci(i, 4, k));
            let (a2, a6) = pm(cci(i, 2, k), cci(i, 6, k));
            let (a0, a2) = (a0.add(a2), a0.sub(a2));
            ch[chi(i, k, 0)] = a0.add(a1);
            ch[chi(i, k, 4)] = special_mul(fwd, a0.sub(a1), w(3, i));
            ch[chi(i, k, 2)] = special_mul(fwd, a2.add(a3), w(1, i));
            ch[chi(i, k, 6)] = special_mul(fwd, a2.sub(a3), w(5, i));
            let a6 = rotx90(fwd, a6);
            let (a4, a6) = (a4.add(a6), a4.sub(a6));
            ch[chi(i, k, 1)] = special_mul(fwd, a4.add(a5), w(0, i));
            ch[chi(i, k, 5)] = special_mul(fwd, a4.sub(a5), w(4, i));
            ch[chi(i, k, 3)] = special_mul(fwd, a6.add(a7), w(2, i));
            ch[chi(i, k, 7)] = special_mul(fwd, a6.sub(a7), w(6, i));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn dft(x: &[C<f64>], fwd: bool) -> Vec<C<f64>> {
        let n = x.len();
        (0..n)
            .map(|k| {
                let mut s = C::new(0.0, 0.0);
                for (j, v) in x.iter().enumerate() {
                    let a = 2.0 * std::f64::consts::PI * ((j * k) % n) as f64 / n as f64;
                    let a = if fwd { -a } else { a };
                    s = s.add(C::new(
                        v.r * a.cos() - v.i * a.sin(),
                        v.r * a.sin() + v.i * a.cos(),
                    ));
                }
                s
            })
            .collect()
    }

    #[test]
    fn matches_the_dft() {
        for n in [1, 2, 3, 4, 5, 6, 8, 12, 15, 16, 30, 40, 64, 120, 1000, 1024] {
            let plan = Plan::<f64>::new(n).unwrap();
            let x: Vec<C<f64>> = (0..n)
                .map(|j| C::new((j as f64 * 0.37).sin(), (j as f64 * 0.11).cos()))
                .collect();
            for fwd in [true, false] {
                let mut y = x.clone();
                plan.exec(&mut y, 1.0, fwd);
                let want = dft(&x, fwd);
                for (a, b) in y.iter().zip(&want) {
                    assert!(
                        (a.r - b.r).abs() < 1e-9 && (a.i - b.i).abs() < 1e-9,
                        "n {n}"
                    );
                }
            }
        }
    }

    #[test]
    fn refuses_other_primes() {
        assert!(Plan::<f32>::new(7).is_none());
        assert!(Plan::<f32>::new(4096 - 2).is_none()); // 2 * 23 * 89
        assert!(Plan::<f32>::new(4000).is_some());
    }

    #[test]
    fn the_extended_angle_is_pi_over_4n_for_powers_of_two() {
        for n in [1u64, 2, 1024, 4096] {
            assert_eq!(
                extended_quarter_pi_over(n),
                0.25 * std::f64::consts::PI / n as f64
            );
        }
    }
}
