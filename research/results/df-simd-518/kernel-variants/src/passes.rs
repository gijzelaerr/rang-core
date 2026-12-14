//! Vector bodies of the Df solve's Cholesky factorisation and of the
//! diagonal of the inverse (issue #518).

/// `(l0, l1, l2, l3)` of row `i` for the steps `k..k + 4`, written into
/// the row and into column `i` of the rows `k..k + 4` of the upper
/// triangle: the head of the scalar four-step pass, operation for
/// operation.
#[inline(always)]
pub(super) fn tri(head: &mut [f64], row: &mut [f64], n: usize, k: usize, i: usize) -> [f64; 4] {
    let l0 = row[k] / head[k * n + k];
    let u0 = &head[k * n..];
    let l1 = (row[k + 1] - l0 * u0[k + 1]) / head[(k + 1) * n + k + 1];
    let u1 = &head[(k + 1) * n..];
    let l2 = ((row[k + 2] - l0 * u0[k + 2]) - l1 * u1[k + 2]) / head[(k + 2) * n + k + 2];
    let u2 = &head[(k + 2) * n..];
    let l3 = (((row[k + 3] - l0 * u0[k + 3]) - l1 * u1[k + 3]) - l2 * u2[k + 3])
        / head[(k + 3) * n + k + 3];
    row[k] = l0;
    row[k + 1] = l1;
    row[k + 2] = l2;
    row[k + 3] = l3;
    head[k * n + i] = l0;
    head[(k + 1) * n + i] = l1;
    head[(k + 2) * n + i] = l2;
    head[(k + 3) * n + i] = l3;
    [l0, l1, l2, l3]
}

/// One step `k` of row `i` (the scalar tail of a row).
#[inline(always)]
pub(super) fn step(head: &mut [f64], row: &mut [f64], n: usize, k: usize, i: usize) {
    let l = row[k] / head[k * n + k];
    row[k] = l;
    head[k * n + i] = l;
    let upper = &head[k * n + k + 1..=k * n + i];
    for (r, &u) in row[k + 1..].iter_mut().zip(upper) {
        *r -= l * u;
    }
}

/// The four `z` of one right-hand side for the columns `j..j + 4`, their
/// squares added to `sum` in order: the head of the scalar four-column
/// pass of `inverse_diagonal`.
#[inline(always)]
pub(super) fn tri_z(l: &[f64], n: usize, acc: &[f64], j: usize, sum: &mut f64) -> [f64; 4] {
    let (u0, rest) = l[j * n..].split_at(n);
    let (u1, rest) = rest.split_at(n);
    let (u2, rest) = rest.split_at(n);
    let u3 = &rest[..n];
    let z0 = acc[j] / u0[j];
    *sum += z0 * z0;
    let z1 = (acc[j + 1] - u0[j + 1] * z0) / u1[j + 1];
    *sum += z1 * z1;
    let z2 = ((acc[j + 2] - u0[j + 2] * z0) - u1[j + 2] * z1) / u2[j + 2];
    *sum += z2 * z2;
    let z3 = (((acc[j + 3] - u0[j + 3] * z0) - u1[j + 3] * z1) - u2[j + 3] * z2) / u3[j + 3];
    *sum += z3 * z3;
    [z0, z1, z2, z3]
}

/// One column `j` of one right-hand side (the scalar tail).
#[inline(always)]
pub(super) fn step_z(l: &[f64], n: usize, acc: &mut [f64], j: usize, sum: &mut f64) {
    let z = acc[j] / l[j * n + j];
    *sum += z * z;
    let upper = &l[j * n + j + 1..(j + 1) * n];
    for (a, &u) in acc[j + 1..n].iter_mut().zip(upper) {
        *a -= u * z;
    }
}

macro_rules! level {
    ($m:ident, $feat:literal, $w:literal, $load:ident, $store:ident, $set1:ident, $mul:ident, $sub:ident) => {
        pub mod $m {
            use super::{step, step_z, tri, tri_z};
            use std::arch::x86_64::*;

            /// For each of the `R` slices `x[r]` of `m` values:
            /// `x[j] = (((x[j] - c[r][0] u[0][j]) - c[r][1] u[1][j]) - c[r][2] u[2][j]) - c[r][3] u[3][j]`,
            /// a rounded multiply and a rounded subtract each (never
            /// fused), `UC` giving the operand order `u * c`.
            ///
            /// # Safety
            /// The CPU has the level's features; every `x[r]` and `u[q]`
            /// is valid for `m` values, and no `x` overlaps another slice.
            #[target_feature(enable = $feat)]
            unsafe fn pass<const R: usize, const UC: bool>(
                x: [*mut f64; R],
                u: [*const f64; 4],
                c: &[[f64; 4]; R],
                m: usize,
            ) {
                let mut cv = [[$set1(0.0); 4]; R];
                for r in 0..R {
                    for q in 0..4 {
                        cv[r][q] = $set1(c[r][q]);
                    }
                }
                let mut j = 0;
                while j + $w <= m {
                    // SAFETY: `j + W <= m` values are valid in every slice.
                    unsafe {
                        let uv = [
                            $load(u[0].add(j)),
                            $load(u[1].add(j)),
                            $load(u[2].add(j)),
                            $load(u[3].add(j)),
                        ];
                        for r in 0..R {
                            let mut t = $load(x[r].add(j));
                            for q in 0..4 {
                                t = $sub(t, if UC { $mul(uv[q], cv[r][q]) } else { $mul(cv[r][q], uv[q]) });
                            }
                            $store(x[r].add(j), t);
                        }
                    }
                    j += $w;
                }
                while j < m {
                    // SAFETY: `j < m`.
                    unsafe {
                        for r in 0..R {
                            let mut t = *x[r].add(j);
                            for q in 0..4 {
                                let uq = *u[q].add(j);
                                t -= if UC { uq * c[r][q] } else { c[r][q] * uq };
                            }
                            *x[r].add(j) = t;
                        }
                    }
                    j += 1;
                }
            }

            /// Row `i` from step `k` on, its pivot test and square root.
            #[target_feature(enable = $feat)]
            fn finish_row(a: &mut [f64], n: usize, i: usize, mut k: usize) -> bool {
                let (head, tail) = a.split_at_mut(i * n);
                let row = &mut tail[..=i];
                while k + 4 <= i {
                    let c = tri(head, row, n, k, i);
                    let m = i - k - 3;
                    let u = [0, 1, 2, 3].map(|q| head[(k + q) * n + k + 4..][..m].as_ptr());
                    let x = [row[k + 4..][..m].as_mut_ptr()];
                    // SAFETY: the slices above hold `m` values; `row` and
                    // `head` are disjoint.
                    unsafe { pass::<1, false>(x, u, &[c], m) };
                    k += 4;
                }
                while k < i {
                    step(head, row, n, k, i);
                    k += 1;
                }
                let d = row[i];
                if d <= 0.0 || !d.is_finite() {
                    return false;
                }
                row[i] = d.sqrt();
                true
            }

            /// `cholesky` with the four-step pass in vectors, `R` rows to
            /// a pass.
            #[target_feature(enable = $feat)]
            pub fn cholesky<const R: usize>(a: &mut [f64], n: usize) -> bool {
                let a = &mut a[..n * n];
                let mut i0 = 0;
                while i0 < n {
                    let nr = if R > 1 && i0 >= 4 && i0 + R <= n { R } else { 1 };
                    let mut k = 0;
                    if nr > 1 {
                        let (head, tail) = a.split_at_mut(i0 * n);
                        while k + 4 <= i0 {
                            let mut c = [[0f64; 4]; R];
                            for (r, c) in c.iter_mut().enumerate() {
                                *c = tri(head, &mut tail[r * n..(r + 1) * n], n, k, i0 + r);
                            }
                            // Entries k + 4..=i0 of every row; row r has
                            // r more, to its diagonal.
                            let m = i0 - k - 3;
                            let u = [0, 1, 2, 3].map(|q| head[(k + q) * n + k + 4..][..m].as_ptr());
                            let mut x = [std::ptr::null_mut(); R];
                            for (r, x) in x.iter_mut().enumerate() {
                                *x = tail[r * n + k + 4..][..m].as_mut_ptr();
                            }
                            // SAFETY: each slice holds `m` values; the
                            // rows are disjoint from each other and from
                            // `head`.
                            unsafe { pass::<R, false>(x, u, &c, m) };
                            for r in 1..R {
                                for j in i0 + 1..=i0 + r {
                                    let mut t = tail[r * n + j];
                                    for q in 0..4 {
                                        t -= c[r][q] * head[(k + q) * n + j];
                                    }
                                    tail[r * n + j] = t;
                                }
                            }
                            k += 4;
                        }
                    }
                    for r in 0..nr {
                        if !finish_row(a, n, i0 + r, k) {
                            return false;
                        }
                    }
                    i0 += nr;
                }
                true
            }

            /// `C` right-hand sides `e_i0 .. e_(i0 + C)` together.
            #[target_feature(enable = $feat)]
            fn columns<const C: usize>(l: &[f64], n: usize, acc: &mut [f64], i0: usize, diag: &mut [f64]) {
                let mut sum = [0f64; C];
                // Bring every right-hand side to column i0 + C - 1.
                let j0 = i0 + C - 1;
                for c in 0..C {
                    let a = &mut acc[c * n..(c + 1) * n];
                    a[i0 + c..].fill(0.0);
                    a[i0 + c] = 1.0;
                    for j in i0 + c..j0 {
                        step_z(l, n, a, j, &mut sum[c]);
                    }
                }
                let mut j = j0;
                while j + 4 <= n {
                    let mut z = [[0f64; 4]; C];
                    for c in 0..C {
                        z[c] = tri_z(l, n, &acc[c * n..(c + 1) * n], j, &mut sum[c]);
                    }
                    let m = n - j - 4;
                    let u = [0, 1, 2, 3].map(|q| l[(j + q) * n + j + 4..][..m].as_ptr());
                    let mut x = [std::ptr::null_mut(); C];
                    for (c, x) in x.iter_mut().enumerate() {
                        *x = acc[c * n + j + 4..][..m].as_mut_ptr();
                    }
                    // SAFETY: each slice holds `m` values; the right-hand
                    // sides are disjoint from each other and from `l`.
                    unsafe { pass::<C, true>(x, u, &z, m) };
                    j += 4;
                }
                for c in 0..C {
                    let a = &mut acc[c * n..(c + 1) * n];
                    for j in j..n {
                        step_z(l, n, a, j, &mut sum[c]);
                    }
                    diag[i0 + c] = sum[c];
                }
            }

            /// `inverse_diagonal` with the four-column pass in vectors,
            /// `C` right-hand sides to a pass.
            #[target_feature(enable = $feat)]
            pub fn inverse_diagonal<const C: usize>(
                l: &[f64],
                n: usize,
                acc: &mut Vec<f64>,
                diag: &mut Vec<f64>,
            ) {
                let l = &l[..n * n];
                acc.clear();
                acc.resize(C * n, 0.0);
                diag.clear();
                diag.resize(n, 0.0);
                let mut i0 = 0;
                while i0 + C <= n {
                    columns::<C>(l, n, acc, i0, diag);
                    i0 += C;
                }
                while i0 < n {
                    columns::<1>(l, n, acc, i0, diag);
                    i0 += 1;
                }
            }
        }
    };
}

level!(sse2, "sse2", 2, _mm_loadu_pd, _mm_storeu_pd, _mm_set1_pd, _mm_mul_pd, _mm_sub_pd);
level!(avx2, "avx2", 4, _mm256_loadu_pd, _mm256_storeu_pd, _mm256_set1_pd, _mm256_mul_pd, _mm256_sub_pd);
level!(avx512, "avx512f", 8, _mm512_loadu_pd, _mm512_storeu_pd, _mm512_set1_pd, _mm512_mul_pd, _mm512_sub_pd);
