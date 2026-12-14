//! Blocked vector bodies (issue #518): lanes are rows (Cholesky) or
//! right-hand sides (diagonal of the inverse).

/// One step `k` of row `i` (as the scalar tail of a row).
#[inline(always)]
fn step(head: &mut [f64], row: &mut [f64], n: usize, k: usize, i: usize) {
    let l = row[k] / head[k * n + k];
    row[k] = l;
    head[k * n + i] = l;
    let upper = &head[k * n + k + 1..=k * n + i];
    for (r, &u) in row[k + 1..].iter_mut().zip(upper) {
        *r -= l * u;
    }
}

/// Row `i` from step `k0` on, its pivot test and square root.
#[inline(always)]
fn finish_row(a: &mut [f64], n: usize, i: usize, k0: usize) -> bool {
    let (head, tail) = a.split_at_mut(i * n);
    let row = &mut tail[..=i];
    for k in k0..i {
        step(head, row, n, k, i);
    }
    let d = row[i];
    if d <= 0.0 || !d.is_finite() {
        return false;
    }
    row[i] = d.sqrt();
    true
}

/// The widths a block of columns can have: the largest that fits.
#[inline(always)]
fn width(rem: usize, max: usize) -> usize {
    if rem >= max {
        max
    } else if rem >= 8 {
        8
    } else if rem >= 4 {
        4
    } else if rem >= 2 {
        2
    } else {
        1
    }
}

macro_rules! level {
    ($m:ident, $feat:literal, $v:ident, $w:literal, $bmax:literal, $col:expr, $load:ident, $store:ident, $set1:ident, $mul:ident, $sub:ident, $add:ident, $div:ident) => {
        pub mod $m {
            use super::{finish_row, width};
            use std::arch::x86_64::*;
            const W: usize = $w;
            /// The rows of the identity.
            static UNITS: [[f64; W]; W] = {
                let mut u = [[0f64; W]; W];
                let mut r = 0;
                while r < W {
                    u[r][r] = 1.0;
                    r += 1;
                }
                u
            };

            /// Columns `j0..j0 + B` of the rows `i..i + valid` (lanes):
            /// every entry loses `l_ik * l_jk` for `k < j0` in ascending
            /// `k`. Rows of the block itself (`diag`) stop there, with
            /// the entries up to their diagonal written back; rows below
            /// it go on through the block's columns and their `l` are
            /// written into the upper triangle.
            ///
            /// # Safety
            /// The CPU has the level's features; `a` holds `n * n`
            /// values, `j0 + B <= n`, `i + valid <= n`, `1 <= valid <= W`.
            #[target_feature(enable = $feat)]
            unsafe fn rows<const B: usize>(a: *mut f64, n: usize, j0: usize, i: usize, valid: usize, diag: bool) {
                // SAFETY: the caller's bounds.
                unsafe {
                    let mut t = [[0f64; W]; B];
                    if diag || valid < W {
                    for r in 0..valid {
                        for j in 0..B {
                            if !diag || j0 + j <= i + r {
                                t[j][r] = *a.add((i + r) * n + j0 + j);
                            }
                        }
                    }
                    }
                    let mut x = [$set1(0.0); B];
                    if !diag && valid == W {
                        for j in 0..B {
                            x[j] = ($col)(a.add(i * n + j0 + j) as *const f64, n);
                        }
                    } else {
                    for j in 0..B {
                        x[j] = $load(t[j].as_ptr());
                    }
                    }
                    for k in 0..j0 {
                        let u = a.add(k * n);
                        let l = if valid == W {
                            $load(u.add(i))
                        } else {
                            let mut s = [0f64; W];
                            for r in 0..valid {
                                s[r] = *u.add(i + r);
                            }
                            $load(s.as_ptr())
                        };
                        for j in 0..B {
                            x[j] = $sub(x[j], $mul(l, $set1(*u.add(j0 + j))));
                        }
                    }
                    if diag {
                        for j in 0..B {
                            $store(t[j].as_mut_ptr(), x[j]);
                        }
                        for r in 0..valid {
                            for j in 0..B {
                                if j0 + j <= i + r {
                                    *a.add((i + r) * n + j0 + j) = t[j][r];
                                }
                            }
                        }
                        return;
                    }
                    for k in 0..B {
                        let u = a.add((j0 + k) * n);
                        let l = $div(x[k], $set1(*u.add(j0 + k)));
                        for j in k + 1..B {
                            x[j] = $sub(x[j], $mul(l, $set1(*u.add(j0 + j))));
                        }
                        if valid == W {
                            $store(u.add(i), l);
                        } else {
                            let mut s = [0f64; W];
                            $store(s.as_mut_ptr(), l);
                            for r in 0..valid {
                                *u.add(i + r) = s[r];
                            }
                        }
                    }
                }
            }

            #[target_feature(enable = $feat)]
            fn block<const B: usize>(a: &mut [f64], n: usize, j0: usize) -> bool {
                let p = a.as_mut_ptr();
                if j0 > 0 {
                    let mut i = j0;
                    while i < j0 + B {
                        // SAFETY: `a` holds n * n values, the block and
                        // the rows are inside it.
                        unsafe { rows::<B>(p, n, j0, i, W.min(j0 + B - i), true) };
                        i += W;
                    }
                }
                for i in j0..j0 + B {
                    if !finish_row(a, n, i, j0) {
                        return false;
                    }
                }
                let p = a.as_mut_ptr();
                let mut i = j0 + B;
                while i < n {
                    // SAFETY: as above.
                    unsafe { rows::<B>(p, n, j0, i, W.min(n - i), false) };
                    i += W;
                }
                true
            }

            #[target_feature(enable = $feat)]
            pub fn cholesky(a: &mut [f64], n: usize) -> bool {
                let a = &mut a[..n * n];
                let mut j0 = 0;
                while j0 < n {
                    let b = width(n - j0, $bmax);
                    let ok = match b {
                        $bmax => block::<$bmax>(a, n, j0),
                        8 => block::<8>(a, n, j0),
                        4 => block::<4>(a, n, j0),
                        2 => block::<2>(a, n, j0),
                        _ => block::<1>(a, n, j0),
                    };
                    if !ok {
                        return false;
                    }
                    j0 += b;
                }
                true
            }

            /// Rows `j0..j0 + B` of `L^-1 e_i` for the right-hand sides
            /// `i0..i0 + W` (lanes), the squares added to `sum`.
            ///
            /// # Safety
            /// The CPU has the level's features; `l` holds `n * n`
            /// values and `z` `n * W`; `i0 <= j0`, `j0 + B <= n`.
            #[target_feature(enable = $feat)]
            unsafe fn zblock<const B: usize>(l: *const f64, n: usize, z: *mut f64, i0: usize, j0: usize, mut sum: $v) -> $v {
                // SAFETY: the caller's bounds.
                unsafe {
                    let mut x = [$set1(0.0); B];
                    for (j, x) in x.iter_mut().enumerate() {
                        if j0 + j < i0 + W {
                            *x = $load(UNITS[j0 + j - i0].as_ptr());
                        }
                    }
                    for k in i0..j0 {
                        let u = l.add(k * n);
                        let zk = $load(z.add(k * W));
                        for j in 0..B {
                            x[j] = $sub(x[j], $mul($set1(*u.add(j0 + j)), zk));
                        }
                    }
                    for k in 0..B {
                        let u = l.add((j0 + k) * n);
                        let zk = $div(x[k], $set1(*u.add(j0 + k)));
                        sum = $add(sum, $mul(zk, zk));
                        $store(z.add((j0 + k) * W), zk);
                        for j in k + 1..B {
                            x[j] = $sub(x[j], $mul($set1(*u.add(j0 + j)), zk));
                        }
                    }
                    sum
                }
            }

            #[target_feature(enable = $feat)]
            pub fn inverse_diagonal(l: &[f64], n: usize, acc: &mut Vec<f64>, diag: &mut Vec<f64>) {
                let l = &l[..n * n];
                acc.clear();
                acc.resize(n * W, 0.0);
                diag.clear();
                diag.resize(n, 0.0);
                let (lp, z) = (l.as_ptr(), acc.as_mut_ptr());
                let mut i0 = 0;
                while i0 < n {
                    let mut sum = $set1(0.0);
                    let mut j0 = i0;
                    while j0 < n {
                        let b = width(n - j0, $bmax);
                        // SAFETY: `l` holds n * n values, `acc` n * W,
                        // and `i0 <= j0`, `j0 + b <= n`.
                        sum = unsafe {
                            match b {
                                $bmax => zblock::<$bmax>(lp, n, z, i0, j0, sum),
                                8 => zblock::<8>(lp, n, z, i0, j0, sum),
                                4 => zblock::<4>(lp, n, z, i0, j0, sum),
                                2 => zblock::<2>(lp, n, z, i0, j0, sum),
                                _ => zblock::<1>(lp, n, z, i0, j0, sum),
                            }
                        };
                        j0 += b;
                    }
                    let mut s = [0f64; W];
                    // SAFETY: `s` holds W values.
                    unsafe { $store(s.as_mut_ptr(), sum) };
                    for r in 0..W.min(n - i0) {
                        diag[i0 + r] = s[r];
                    }
                    i0 += W;
                }
            }
        }
    };
}

level!(sse2, "sse2", __m128d, 2, 12, |p: *const f64, n: usize| _mm_set_pd(*p.add(n), *p), _mm_loadu_pd, _mm_storeu_pd, _mm_set1_pd, _mm_mul_pd, _mm_sub_pd, _mm_add_pd, _mm_div_pd);
level!(avx2, "avx2", __m256d, 4, 12, |p: *const f64, n: usize| _mm256_set_pd(*p.add(3 * n), *p.add(2 * n), *p.add(n), *p), _mm256_loadu_pd, _mm256_storeu_pd, _mm256_set1_pd, _mm256_mul_pd, _mm256_sub_pd, _mm256_add_pd, _mm256_div_pd);
level!(avx2b8, "avx2", __m256d, 4, 8, |p: *const f64, n: usize| _mm256_set_pd(*p.add(3 * n), *p.add(2 * n), *p.add(n), *p), _mm256_loadu_pd, _mm256_storeu_pd, _mm256_set1_pd, _mm256_mul_pd, _mm256_sub_pd, _mm256_add_pd, _mm256_div_pd);
level!(avx512, "avx512f", __m512d, 8, 12, |p: *const f64, n: usize| _mm512_set_pd(*p.add(7 * n), *p.add(6 * n), *p.add(5 * n), *p.add(4 * n), *p.add(3 * n), *p.add(2 * n), *p.add(n), *p), _mm512_loadu_pd, _mm512_storeu_pd, _mm512_set1_pd, _mm512_mul_pd, _mm512_sub_pd, _mm512_add_pd, _mm512_div_pd);
level!(avx512b24, "avx512f", __m512d, 8, 24, |p: *const f64, n: usize| _mm512_set_pd(*p.add(7 * n), *p.add(6 * n), *p.add(5 * n), *p.add(4 * n), *p.add(3 * n), *p.add(2 * n), *p.add(n), *p), _mm512_loadu_pd, _mm512_storeu_pd, _mm512_set1_pd, _mm512_mul_pd, _mm512_sub_pd, _mm512_add_pd, _mm512_div_pd);
level!(avx512b16, "avx512f", __m512d, 8, 16, |p: *const f64, n: usize| _mm512_set_pd(*p.add(7 * n), *p.add(6 * n), *p.add(5 * n), *p.add(4 * n), *p.add(3 * n), *p.add(2 * n), *p.add(n), *p), _mm512_loadu_pd, _mm512_storeu_pd, _mm512_set1_pd, _mm512_mul_pd, _mm512_sub_pd, _mm512_add_pd, _mm512_div_pd);
level!(avx2b10, "avx2", __m256d, 4, 10, |p: *const f64, n: usize| _mm256_set_pd(*p.add(3 * n), *p.add(2 * n), *p.add(n), *p), _mm256_loadu_pd, _mm256_storeu_pd, _mm256_set1_pd, _mm256_mul_pd, _mm256_sub_pd, _mm256_add_pd, _mm256_div_pd);
level!(avx2b6, "avx2", __m256d, 4, 6, |p: *const f64, n: usize| _mm256_set_pd(*p.add(3 * n), *p.add(2 * n), *p.add(n), *p), _mm256_loadu_pd, _mm256_storeu_pd, _mm256_set1_pd, _mm256_mul_pd, _mm256_sub_pd, _mm256_add_pd, _mm256_div_pd);
level!(avx2b4, "avx2", __m256d, 4, 4, |p: *const f64, n: usize| _mm256_set_pd(*p.add(3 * n), *p.add(2 * n), *p.add(n), *p), _mm256_loadu_pd, _mm256_storeu_pd, _mm256_set1_pd, _mm256_mul_pd, _mm256_sub_pd, _mm256_add_pd, _mm256_div_pd);
level!(avx512b8, "avx512f", __m512d, 8, 8, |p: *const f64, n: usize| _mm512_set_pd(*p.add(7 * n), *p.add(6 * n), *p.add(5 * n), *p.add(4 * n), *p.add(3 * n), *p.add(2 * n), *p.add(n), *p), _mm512_loadu_pd, _mm512_storeu_pd, _mm512_set1_pd, _mm512_mul_pd, _mm512_sub_pd, _mm512_add_pd, _mm512_div_pd);
level!(avx512b6, "avx512f", __m512d, 8, 6, |p: *const f64, n: usize| _mm512_set_pd(*p.add(7 * n), *p.add(6 * n), *p.add(5 * n), *p.add(4 * n), *p.add(3 * n), *p.add(2 * n), *p.add(n), *p), _mm512_loadu_pd, _mm512_storeu_pd, _mm512_set1_pd, _mm512_mul_pd, _mm512_sub_pd, _mm512_add_pd, _mm512_div_pd);
