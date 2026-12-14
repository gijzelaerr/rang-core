//! Sweep form (issue #518 prototype): the steps left of a block are applied
//! step by step to all rows' tiles, the block's columns of a step
//! broadcast once.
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
    ($m:ident, $feat:literal, $v:ident, $w:literal, $bmax:literal, $load:ident, $store:ident, $set1:ident, $mul:ident, $sub:ident, $add:ident, $div:ident) => {
        pub mod $m {
            use super::{finish_row, width};
            use std::arch::x86_64::*;
            const W: usize = $w;

            /// The first row of group `g` of the block at `j0` of width `b`.
            #[inline(always)]
            fn first(j0: usize, b: usize, nb: usize, g: usize) -> usize {
                if g < nb { j0 + g * W } else { j0 + b + (g - nb) * W }
            }

            #[target_feature(enable = $feat)]
            fn block<const B: usize>(a: &mut [f64], n: usize, j0: usize, x: &mut Vec<f64>) -> bool {
                let nb = B.div_ceil(W);
                let ng = (n - j0 - B).div_ceil(W);
                let g_all = nb + ng;
                x.clear();
                x.resize(g_all * B * W, 0.0);
                // The tiles: `x[(g * B + j) * W + r]` is entry
                // `(first(g) + r, j0 + j)`; lanes without a row and the
                // block rows' entries right of their diagonal are zero.
                for g in 0..g_all {
                    let i0 = first(j0, B, nb, g);
                    let end = if g < nb { j0 + B } else { n };
                    for r in 0..W.min(end - i0) {
                        let i = i0 + r;
                        for j in 0..B {
                            if j0 + j <= i {
                                x[(g * B + j) * W + r] = a[i * n + j0 + j];
                            }
                        }
                    }
                }
                let (ap, xp) = (a.as_mut_ptr(), x.as_mut_ptr());
                // SAFETY: `a` holds n * n values with n >= 2 * W (the
                // caller), so the W values read at row k < j0 from a
                // column below n are inside it; `x` holds every tile.
                unsafe {
                    for k in 0..j0 {
                        let u = ap.add(k * n);
                        let mut us = [$set1(0.0); B];
                        for (j, us) in us.iter_mut().enumerate() {
                            *us = $set1(*u.add(j0 + j));
                        }
                        for g in 0..g_all {
                            let l = $load(u.add(first(j0, B, nb, g)));
                            let t = xp.add(g * B * W);
                            for (j, us) in us.iter().enumerate() {
                                let p = t.add(j * W);
                                $store(p, $sub($load(p), $mul(l, *us)));
                            }
                        }
                    }
                }
                // The block's rows: back into the lower triangle, then
                // their steps inside the block.
                for g in 0..nb {
                    let i0 = j0 + g * W;
                    for r in 0..W.min(j0 + B - i0) {
                        let i = i0 + r;
                        for j in 0..B {
                            if j0 + j <= i {
                                a[i * n + j0 + j] = x[(g * B + j) * W + r];
                            }
                        }
                    }
                }
                for i in j0..j0 + B {
                    if !finish_row(a, n, i, j0) {
                        return false;
                    }
                }
                let ap = a.as_mut_ptr();
                // SAFETY: as above; a group's `valid` rows are below n.
                unsafe {
                    for g in nb..g_all {
                        let i = first(j0, B, nb, g);
                        let valid = W.min(n - i);
                        let t = xp.add(g * B * W);
                        let mut c = [$set1(0.0); B];
                        for (j, c) in c.iter_mut().enumerate() {
                            *c = $load(t.add(j * W));
                        }
                        for k in 0..B {
                            let u = ap.add((j0 + k) * n);
                            let l = $div(c[k], $set1(*u.add(j0 + k)));
                            for j in k + 1..B {
                                c[j] = $sub(c[j], $mul(l, $set1(*u.add(j0 + j))));
                            }
                            if valid == W {
                                $store(u.add(i), l);
                            } else {
                                let mut s = [0f64; W];
                                $store(s.as_mut_ptr(), l);
                                for (r, s) in s.iter().enumerate().take(valid) {
                                    *u.add(i + r) = *s;
                                }
                            }
                        }
                    }
                }
                true
            }

            #[target_feature(enable = $feat)]
            pub fn cholesky(a: &mut [f64], n: usize, x: &mut Vec<f64>) -> bool {
                let a = &mut a[..n * n];
                let mut j0 = 0;
                while j0 < n {
                    let b = width(n - j0, $bmax);
                    let ok = match b {
                        $bmax => block::<$bmax>(a, n, j0, x),
                        8 => block::<8>(a, n, j0, x),
                        4 => block::<4>(a, n, j0, x),
                        2 => block::<2>(a, n, j0, x),
                        _ => block::<1>(a, n, j0, x),
                    };
                    if !ok {
                        return false;
                    }
                    j0 += b;
                }
                true
            }
        }
    };
}

level!(avx2, "avx2", __m256d, 4, 12, _mm256_loadu_pd, _mm256_storeu_pd, _mm256_set1_pd, _mm256_mul_pd, _mm256_sub_pd, _mm256_add_pd, _mm256_div_pd);
level!(avx2b8, "avx2", __m256d, 4, 8, _mm256_loadu_pd, _mm256_storeu_pd, _mm256_set1_pd, _mm256_mul_pd, _mm256_sub_pd, _mm256_add_pd, _mm256_div_pd);
level!(avx512, "avx512f", __m512d, 8, 12, _mm512_loadu_pd, _mm512_storeu_pd, _mm512_set1_pd, _mm512_mul_pd, _mm512_sub_pd, _mm512_add_pd, _mm512_div_pd);
level!(avx512b16, "avx512f", __m512d, 8, 16, _mm512_loadu_pd, _mm512_storeu_pd, _mm512_set1_pd, _mm512_mul_pd, _mm512_sub_pd, _mm512_add_pd, _mm512_div_pd);
level!(avx512b24, "avx512f", __m512d, 8, 24, _mm512_loadu_pd, _mm512_storeu_pd, _mm512_set1_pd, _mm512_mul_pd, _mm512_sub_pd, _mm512_add_pd, _mm512_div_pd);
