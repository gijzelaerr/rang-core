// Issue #509, scratch: variants of the Cholesky factorisation and of the
// diagonal of the inverse that were timed while choosing the shipped
// forms (`cholesky` and `inverse_diagonal` in core/src/cal/leakage.rs are
// `chol_k4` and `invdiag_k4` here). A standalone program (no dependencies;
// `RUSTFLAGS="-C target-cpu=x86-64-v3" cargo run --release` with this file
// as src/main.rs, codegen-units = 1): it asserts that every variant gives
// the bits of `chol_old` / `invdiag_old` at n = 1..13, 61 and 254 and
// prints best-of-5 timings at n = 254. Not part of the build; README.md
// has the numbers.
use std::time::Instant;
const W: usize = 4;

fn chol_old(a: &mut [f64], n: usize) -> bool {
    for j in 0..n {
        let mut d = a[j * n + j];
        for k in 0..j {
            d -= a[j * n + k] * a[j * n + k];
        }
        if d <= 0.0 || !d.is_finite() {
            return false;
        }
        let d = d.sqrt();
        a[j * n + j] = d;
        for i in j + 1..n {
            let mut s = a[i * n + j];
            for k in 0..j {
                s -= a[i * n + k] * a[j * n + k];
            }
            a[i * n + j] = s / d;
        }
    }
    true
}

fn chol_row(a: &mut [f64], n: usize) -> bool {
    for i in 0..n {
        let (head, tail) = a.split_at_mut(i * n);
        let row = &mut tail[..=i];
        for k in 0..i {
            let l = row[k] / head[k * n + k];
            row[k] = l;
            head[k * n + i] = l;
            let upper = &head[k * n + k + 1..=k * n + i];
            for (r, &u) in row[k + 1..].iter_mut().zip(upper) {
                *r -= l * u;
            }
        }
        let d = row[i];
        if d <= 0.0 || !d.is_finite() {
            return false;
        }
        row[i] = d.sqrt();
    }
    true
}

/// Blocks of R rows: steps k below the block are applied to all its rows
/// together; then each row is finished with the steps inside the block.
fn chol_block<const R: usize>(a: &mut [f64], n: usize) -> bool {
    let mut i0 = 0;
    while i0 < n {
        let i1 = (i0 + R).min(n);
        let (head, tail) = a.split_at_mut(i0 * n);
        for k in 0..i0 {
            let d = head[k * n + k];
            let mut ls = [0f64; R];
            for (m, row) in tail.chunks_mut(n).take(i1 - i0).enumerate() {
                let l = row[k] / d;
                row[k] = l;
                head[k * n + i0 + m] = l;
                ls[m] = l;
            }
            for (m, row) in tail.chunks_mut(n).take(i1 - i0).enumerate() {
                let i = i0 + m;
                let l = ls[m];
                let upper = &head[k * n + k + 1..=k * n + i];
                for (r, &u) in row[k + 1..=i].iter_mut().zip(upper) {
                    *r -= l * u;
                }
            }
        }
        for i in i0..i1 {
            let (head, tail) = a.split_at_mut(i * n);
            let row = &mut tail[..=i];
            for k in i0..i {
                let l = row[k] / head[k * n + k];
                row[k] = l;
                head[k * n + i] = l;
                let upper = &head[k * n + k + 1..=k * n + i];
                for (r, &u) in row[k + 1..].iter_mut().zip(upper) {
                    *r -= l * u;
                }
            }
            let d = row[i];
            if d <= 0.0 || !d.is_finite() {
                return false;
            }
            row[i] = d.sqrt();
        }
        i0 = i1;
    }
    true
}

fn invdiag_old(l: &[f64], n: usize) -> Vec<f64> {
    let mut lt = vec![0f64; n * n];
    for k in 0..n {
        for j in 0..=k {
            lt[j * n + k] = l[k * n + j];
        }
    }
    let mut diag = vec![0f64; n];
    let mut acc = vec![0f64; n];
    for (i, d) in diag.iter_mut().enumerate() {
        acc[i..].iter_mut().for_each(|v| *v = 0.0);
        acc[i] = 1.0;
        let mut sum = 0f64;
        for j in i..n {
            let z = acc[j] / lt[j * n + j];
            sum += z * z;
            let col = &lt[j * n + j + 1..(j + 1) * n];
            for (a, &c) in acc[j + 1..].iter_mut().zip(col) {
                *a -= c * z;
            }
        }
        *d = sum;
    }
    diag
}

fn invdiag_new(l: &[f64], n: usize, acc: &mut Vec<f64>, diag: &mut Vec<f64>) {
    acc.clear();
    acc.resize(n, 0.0);
    diag.clear();
    diag.resize(n, 0.0);
    for (i, d) in diag.iter_mut().enumerate() {
        acc[i..].iter_mut().for_each(|v| *v = 0.0);
        acc[i] = 1.0;
        let mut sum = 0f64;
        for j in i..n {
            let z = acc[j] / l[j * n + j];
            sum += z * z;
            let upper = &l[j * n + j + 1..(j + 1) * n];
            for (a, &u) in acc[j + 1..].iter_mut().zip(upper) {
                *a -= u * z;
            }
        }
        *d = sum;
    }
}

/// C right-hand sides e_i0..e_i0+C at once, acc[row][c].
fn invdiag_batch<const C: usize>(l: &[f64], n: usize, acc: &mut Vec<[f64; C]>, diag: &mut Vec<f64>) {
    acc.clear();
    acc.resize(n, [0.0; C]);
    diag.clear();
    diag.resize(n, 0.0);
    let mut i0 = 0;
    while i0 < n {
        let nc = C.min(n - i0);
        for a in acc[i0..].iter_mut() {
            *a = [0.0; C];
        }
        for c in 0..nc {
            acc[i0 + c][c] = 1.0;
        }
        let mut sum = [0f64; C];
        for j in i0..n {
            let ljj = l[j * n + j];
            let mut z = acc[j];
            for c in 0..C {
                z[c] /= ljj;
                sum[c] += z[c] * z[c];
            }
            let upper = &l[j * n + j + 1..(j + 1) * n];
            for (a, &u) in acc[j + 1..].iter_mut().zip(upper) {
                for c in 0..C {
                    a[c] -= u * z[c];
                }
            }
        }
        diag[i0..i0 + nc].copy_from_slice(&sum[..nc]);
        i0 += nc;
    }
}

/// Row by row, four steps k per pass over the row.
fn chol_k4(a: &mut [f64], n: usize) -> bool {
    for i in 0..n {
        let (head, tail) = a.split_at_mut(i * n);
        let row = &mut tail[..=i];
        let mut k = 0;
        while k + 4 <= i {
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
            let (h0, rest) = head[k * n..].split_at(n);
            let (h1, rest) = rest.split_at(n);
            let (h2, rest) = rest.split_at(n);
            let u0 = &h0[k + 4..=i];
            let u1 = &h1[k + 4..=i];
            let u2 = &h2[k + 4..=i];
            let u3 = &rest[k + 4..=i];
            let r = &mut row[k + 4..];
            let m = r.len();
            let (u0, u1, u2, u3) = (&u0[..m], &u1[..m], &u2[..m], &u3[..m]);
            for j in 0..m {
                r[j] = (((r[j] - l0 * u0[j]) - l1 * u1[j]) - l2 * u2[j]) - l3 * u3[j];
            }
            k += 4;
        }
        while k < i {
            let l = row[k] / head[k * n + k];
            row[k] = l;
            head[k * n + i] = l;
            let upper = &head[k * n + k + 1..=k * n + i];
            for (r, &u) in row[k + 1..].iter_mut().zip(upper) {
                *r -= l * u;
            }
            k += 1;
        }
        let d = row[i];
        if d <= 0.0 || !d.is_finite() {
            return false;
        }
        row[i] = d.sqrt();
    }
    true
}

/// Four columns j per pass over acc.
fn invdiag_k4(l: &[f64], n: usize, acc: &mut Vec<f64>, diag: &mut Vec<f64>) {
    acc.clear();
    acc.resize(n, 0.0);
    diag.clear();
    diag.resize(n, 0.0);
    for (i, d) in diag.iter_mut().enumerate() {
        acc[i..].iter_mut().for_each(|v| *v = 0.0);
        acc[i] = 1.0;
        let mut sum = 0f64;
        let mut j = i;
        while j + 4 <= n {
            let (u0, rest) = l[j * n..].split_at(n);
            let (u1, rest) = rest.split_at(n);
            let (u2, rest) = rest.split_at(n);
            let u3 = &rest[..n];
            let z0 = acc[j] / u0[j];
            sum += z0 * z0;
            let z1 = (acc[j + 1] - u0[j + 1] * z0) / u1[j + 1];
            sum += z1 * z1;
            let z2 = ((acc[j + 2] - u0[j + 2] * z0) - u1[j + 2] * z1) / u2[j + 2];
            sum += z2 * z2;
            let z3 = (((acc[j + 3] - u0[j + 3] * z0) - u1[j + 3] * z1) - u2[j + 3] * z2) / u3[j + 3];
            sum += z3 * z3;
            let a = &mut acc[j + 4..];
            let m = a.len();
            let (u0, u1, u2, u3) = (&u0[j + 4..][..m], &u1[j + 4..][..m], &u2[j + 4..][..m], &u3[j + 4..][..m]);
            for t in 0..m {
                a[t] = (((a[t] - u0[t] * z0) - u1[t] * z1) - u2[t] * z2) - u3[t] * z3;
            }
            j += 4;
        }
        while j < n {
            let z = acc[j] / l[j * n + j];
            sum += z * z;
            let upper = &l[j * n + j + 1..(j + 1) * n];
            for (a, &u) in acc[j + 1..].iter_mut().zip(upper) {
                *a -= u * z;
            }
            j += 1;
        }
        *d = sum;
    }
}

/// Row by row, K steps k per pass over the row.
fn chol_kn<const K: usize>(a: &mut [f64], n: usize) -> bool {
    for i in 0..n {
        let (head, tail) = a.split_at_mut(i * n);
        let row = &mut tail[..=i];
        let mut k = 0;
        while k + K <= i {
            let mut l = [0f64; K];
            for c in 0..K {
                let mut v = row[k + c];
                for (b, lb) in l[..c].iter().enumerate() {
                    v -= lb * head[(k + b) * n + k + c];
                }
                l[c] = v / head[(k + c) * n + k + c];
            }
            for c in 0..K {
                row[k + c] = l[c];
                head[(k + c) * n + i] = l[c];
            }
            let r = &mut row[k + K..];
            let m = r.len();
            let u: [&[f64]; K] = std::array::from_fn(|c| &head[(k + c) * n + k + K..][..m]);
            for j in 0..m {
                let mut v = r[j];
                for c in 0..K {
                    v -= l[c] * u[c][j];
                }
                r[j] = v;
            }
            k += K;
        }
        while k < i {
            let l = row[k] / head[k * n + k];
            row[k] = l;
            head[k * n + i] = l;
            let upper = &head[k * n + k + 1..=k * n + i];
            for (r, &u) in row[k + 1..].iter_mut().zip(upper) {
                *r -= l * u;
            }
            k += 1;
        }
        let d = row[i];
        if d <= 0.0 || !d.is_finite() {
            return false;
        }
        row[i] = d.sqrt();
    }
    true
}

fn invdiag_kn<const K: usize>(l: &[f64], n: usize, acc: &mut Vec<f64>, diag: &mut Vec<f64>) {
    acc.clear();
    acc.resize(n, 0.0);
    diag.clear();
    diag.resize(n, 0.0);
    for (i, d) in diag.iter_mut().enumerate() {
        acc[i..].iter_mut().for_each(|v| *v = 0.0);
        acc[i] = 1.0;
        let mut sum = 0f64;
        let mut j = i;
        while j + K <= n {
            let mut z = [0f64; K];
            for c in 0..K {
                let mut v = acc[j + c];
                for (b, zb) in z[..c].iter().enumerate() {
                    v -= l[(j + b) * n + j + c] * zb;
                }
                z[c] = v / l[(j + c) * n + j + c];
                sum += z[c] * z[c];
            }
            let a = &mut acc[j + K..];
            let m = a.len();
            let u: [&[f64]; K] = std::array::from_fn(|c| &l[(j + c) * n + j + K..][..m]);
            for t in 0..m {
                let mut v = a[t];
                for c in 0..K {
                    v -= u[c][t] * z[c];
                }
                a[t] = v;
            }
            j += K;
        }
        while j < n {
            let z = acc[j] / l[j * n + j];
            sum += z * z;
            let upper = &l[j * n + j + 1..(j + 1) * n];
            for (a, &u) in acc[j + 1..].iter_mut().zip(upper) {
                *a -= u * z;
            }
            j += 1;
        }
        *d = sum;
    }
}

/// The four multipliers of row `row` for steps k..k+4 (rows k..k+4 of
/// `head` final).
#[inline(always)]
fn tri4(head: &[f64], n: usize, row: &[f64], k: usize) -> [f64; 4] {
    let u0 = &head[k * n..(k + 1) * n];
    let u1 = &head[(k + 1) * n..(k + 2) * n];
    let u2 = &head[(k + 2) * n..(k + 3) * n];
    let u3 = &head[(k + 3) * n..(k + 4) * n];
    let l0 = row[k] / u0[k];
    let l1 = (row[k + 1] - l0 * u0[k + 1]) / u1[k + 1];
    let l2 = ((row[k + 2] - l0 * u0[k + 2]) - l1 * u1[k + 2]) / u2[k + 2];
    let l3 = (((row[k + 3] - l0 * u0[k + 3]) - l1 * u1[k + 3]) - l2 * u2[k + 3]) / u3[k + 3];
    [l0, l1, l2, l3]
}

/// row[k + 4..=i] loses the four steps' products.
#[inline(always)]
fn pass4(head: &[f64], n: usize, row: &mut [f64], k: usize, i: usize, l: [f64; 4]) {
    let r = &mut row[k + 4..=i];
    let m = r.len();
    let (rc, rt) = r.as_chunks_mut::<W>();
    let nv = rc.len();
    let (c0, t0) = head[k * n + k + 4..][..m].as_chunks::<W>();
    let (c1, t1) = head[(k + 1) * n + k + 4..][..m].as_chunks::<W>();
    let (c2, t2) = head[(k + 2) * n + k + 4..][..m].as_chunks::<W>();
    let (c3, t3) = head[(k + 3) * n + k + 4..][..m].as_chunks::<W>();
    let (c0, c1, c2, c3) = (&c0[..nv], &c1[..nv], &c2[..nv], &c3[..nv]);
    for v in 0..nv {
        for t in 0..W {
            rc[v][t] = (((rc[v][t] - l[0] * c0[v][t]) - l[1] * c1[v][t]) - l[2] * c2[v][t]) - l[3] * c3[v][t];
        }
    }
    let nt = rt.len();
    let (t0, t1, t2, t3) = (&t0[..nt], &t1[..nt], &t2[..nt], &t3[..nt]);
    for j in 0..nt {
        rt[j] = (((rt[j] - l[0] * t0[j]) - l[1] * t1[j]) - l[2] * t2[j]) - l[3] * t3[j];
    }
}

/// Steps k0..i of row i (rows below i final), then its pivot.
#[inline(always)]
fn finish_row(a: &mut [f64], n: usize, i: usize, k0: usize) -> bool {
    let (head, tail) = a.split_at_mut(i * n);
    let row = &mut tail[..=i];
    let mut k = k0;
    while k + 4 <= i {
        let l = tri4(head, n, row, k);
        for c in 0..4 {
            row[k + c] = l[c];
            head[(k + c) * n + i] = l[c];
        }
        pass4(head, n, row, k, i, l);
        k += 4;
    }
    while k < i {
        let l = row[k] / head[k * n + k];
        row[k] = l;
        head[k * n + i] = l;
        let upper = &head[k * n + k + 1..=k * n + i];
        for (r, &u) in row[k + 1..].iter_mut().zip(upper) {
            *r -= l * u;
        }
        k += 1;
    }
    let d = row[i];
    if d <= 0.0 || !d.is_finite() {
        return false;
    }
    row[i] = d.sqrt();
    true
}

/// R rows together for the steps below the block, four steps per pass.
fn chol_rk4<const R: usize>(a: &mut [f64], n: usize) -> bool {
    let mut i0 = 0;
    while i0 < n {
        let nr = R.min(n - i0);
        let (head, tail) = a.split_at_mut(i0 * n);
        let mut k = 0;
        while k + 4 <= i0 {
            let mut l = [[0f64; 4]; R];
            for (m, row) in tail.chunks(n).take(nr).enumerate() {
                l[m] = tri4(head, n, row, k);
            }
            for (m, row) in tail.chunks_mut(n).take(nr).enumerate() {
                for c in 0..4 {
                    row[k + c] = l[m][c];
                    head[(k + c) * n + i0 + m] = l[m][c];
                }
            }
            for (m, row) in tail.chunks_mut(n).take(nr).enumerate() {
                pass4(head, n, row, k, i0 + m, l[m]);
            }
            k += 4;
        }
        for i in i0..i0 + nr {
            if !finish_row(a, n, i, k) {
                return false;
            }
        }
        i0 += nr;
    }
    true
}

/// Steps k0.. of row i (four to a pass, then singly) and its pivot.
#[inline(always)]
fn row_steps(head: &mut [f64], row: &mut [f64], n: usize, i: usize, k0: usize) -> bool {
    let mut k = k0;
    while k + 4 <= i {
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
        let (h0, rest) = head[k * n..].split_at(n);
        let (h1, rest) = rest.split_at(n);
        let (h2, rest) = rest.split_at(n);
        let r = &mut row[k + 4..];
        let m = r.len();
        let u0 = &h0[k + 4..][..m];
        let u1 = &h1[k + 4..][..m];
        let u2 = &h2[k + 4..][..m];
        let u3 = &rest[k + 4..][..m];
        for j in 0..m {
            r[j] = (((r[j] - l0 * u0[j]) - l1 * u1[j]) - l2 * u2[j]) - l3 * u3[j];
        }
        k += 4;
    }
    while k < i {
        let l = row[k] / head[k * n + k];
        row[k] = l;
        head[k * n + i] = l;
        let upper = &head[k * n + k + 1..=k * n + i];
        for (r, &u) in row[k + 1..].iter_mut().zip(upper) {
            *r -= l * u;
        }
        k += 1;
    }
    let d = row[i];
    if d <= 0.0 || !d.is_finite() {
        return false;
    }
    row[i] = d.sqrt();
    true
}

fn chol_h(a: &mut [f64], n: usize) -> bool {
    for i in 0..n {
        let (head, tail) = a.split_at_mut(i * n);
        if !row_steps(head, &mut tail[..=i], n, i, 0) {
            return false;
        }
    }
    true
}

#[inline(always)]
fn tri(head: &[f64], n: usize, row: &[f64], k: usize) -> [f64; 4] {
    let l0 = row[k] / head[k * n + k];
    let u0 = &head[k * n..];
    let l1 = (row[k + 1] - l0 * u0[k + 1]) / head[(k + 1) * n + k + 1];
    let u1 = &head[(k + 1) * n..];
    let l2 = ((row[k + 2] - l0 * u0[k + 2]) - l1 * u1[k + 2]) / head[(k + 2) * n + k + 2];
    let u2 = &head[(k + 2) * n..];
    let l3 = (((row[k + 3] - l0 * u0[k + 3]) - l1 * u1[k + 3]) - l2 * u2[k + 3])
        / head[(k + 3) * n + k + 3];
    [l0, l1, l2, l3]
}

/// Rows in pairs for the steps below the pair.
fn chol_pair(a: &mut [f64], n: usize) -> bool {
    let mut i = 0;
    while i + 1 < n {
        let (head, tail) = a.split_at_mut(i * n);
        let (row0, row1) = tail.split_at_mut(n);
        let mut k = 0;
        while k + 4 <= i {
            let l = tri(head, n, row0, k);
            let p = tri(head, n, row1, k);
            for c in 0..4 {
                row0[k + c] = l[c];
                row1[k + c] = p[c];
                head[(k + c) * n + i] = l[c];
                head[(k + c) * n + i + 1] = p[c];
            }
            let (h0, rest) = head[k * n..].split_at(n);
            let (h1, rest) = rest.split_at(n);
            let (h2, rest) = rest.split_at(n);
            let r0 = &mut row0[k + 4..=i];
            let m = r0.len();
            let r1 = &mut row1[k + 4..][..m];
            let u0 = &h0[k + 4..][..m];
            let u1 = &h1[k + 4..][..m];
            let u2 = &h2[k + 4..][..m];
            let u3 = &rest[k + 4..][..m];
            for j in 0..m {
                r0[j] = (((r0[j] - l[0] * u0[j]) - l[1] * u1[j]) - l[2] * u2[j]) - l[3] * u3[j];
                r1[j] = (((r1[j] - p[0] * u0[j]) - p[1] * u1[j]) - p[2] * u2[j]) - p[3] * u3[j];
            }
            row1[i + 1] = (((row1[i + 1] - p[0] * p[0]) - p[1] * p[1]) - p[2] * p[2]) - p[3] * p[3];
            k += 4;
        }
        if !row_steps(head, &mut row0[..=i], n, i, k) {
            return false;
        }
        let (head, tail) = a.split_at_mut((i + 1) * n);
        if !row_steps(head, &mut tail[..=i + 1], n, i + 1, k) {
            return false;
        }
        i += 2;
    }
    if i < n {
        let (head, tail) = a.split_at_mut(i * n);
        if !row_steps(head, &mut tail[..=i], n, i, 0) {
            return false;
        }
    }
    true
}

/// Two right-hand sides to a pass, four columns to a pass.
fn invdiag_pair(l: &[f64], n: usize, acc: &mut Vec<f64>, diag: &mut Vec<f64>) {
    acc.clear();
    acc.resize(2 * n, 0.0);
    diag.clear();
    diag.resize(n, 0.0);
    let (acc0, acc1) = acc.split_at_mut(n);
    let mut i = 0;
    while i < n {
        acc0[i..].iter_mut().for_each(|v| *v = 0.0);
        acc1[i..].iter_mut().for_each(|v| *v = 0.0);
        acc0[i] = 1.0;
        if i + 1 < n {
            acc1[i + 1] = 1.0;
        }
        let (mut s0, mut s1) = (0f64, 0f64);
        let mut j = i;
        while j + 4 <= n {
            let (u0, rest) = l[j * n..].split_at(n);
            let (u1, rest) = rest.split_at(n);
            let (u2, rest) = rest.split_at(n);
            let u3 = &rest[..n];
            let x0 = acc0[j] / u0[j];
            s0 += x0 * x0;
            let x1 = (acc0[j + 1] - u0[j + 1] * x0) / u1[j + 1];
            s0 += x1 * x1;
            let x2 = ((acc0[j + 2] - u0[j + 2] * x0) - u1[j + 2] * x1) / u2[j + 2];
            s0 += x2 * x2;
            let x3 = (((acc0[j + 3] - u0[j + 3] * x0) - u1[j + 3] * x1) - u2[j + 3] * x2) / u3[j + 3];
            s0 += x3 * x3;
            let y0 = acc1[j] / u0[j];
            s1 += y0 * y0;
            let y1 = (acc1[j + 1] - u0[j + 1] * y0) / u1[j + 1];
            s1 += y1 * y1;
            let y2 = ((acc1[j + 2] - u0[j + 2] * y0) - u1[j + 2] * y1) / u2[j + 2];
            s1 += y2 * y2;
            let y3 = (((acc1[j + 3] - u0[j + 3] * y0) - u1[j + 3] * y1) - u2[j + 3] * y2) / u3[j + 3];
            s1 += y3 * y3;
            let a0 = &mut acc0[j + 4..];
            let m = a0.len();
            let a1 = &mut acc1[j + 4..][..m];
            let u0 = &u0[j + 4..][..m];
            let u1 = &u1[j + 4..][..m];
            let u2 = &u2[j + 4..][..m];
            let u3 = &u3[j + 4..][..m];
            for t in 0..m {
                a0[t] = (((a0[t] - u0[t] * x0) - u1[t] * x1) - u2[t] * x2) - u3[t] * x3;
                a1[t] = (((a1[t] - u0[t] * y0) - u1[t] * y1) - u2[t] * y2) - u3[t] * y3;
            }
            j += 4;
        }
        while j < n {
            let x = acc0[j] / l[j * n + j];
            s0 += x * x;
            let y = acc1[j] / l[j * n + j];
            s1 += y * y;
            let upper = &l[j * n + j + 1..(j + 1) * n];
            for ((a0, a1), &u) in acc0[j + 1..].iter_mut().zip(acc1[j + 1..].iter_mut()).zip(upper) {
                *a0 -= u * x;
                *a1 -= u * y;
            }
            j += 1;
        }
        diag[i] = s0;
        if i + 1 < n {
            diag[i + 1] = s1;
        }
        i += 2;
    }
}

#[inline(always)]
fn sub4<const V: usize>(r: &mut [f64], u: [&[f64]; 4], l: [f64; 4]) {
    let [u0, u1, u2, u3] = u;
    if V == 4 {
        for ((((x, a0), a1), a2), a3) in r.iter_mut().zip(u0).zip(u1).zip(u2).zip(u3) {
            *x = (((*x - l[0] * a0) - l[1] * a1) - l[2] * a2) - l[3] * a3;
        }
    } else if V == 8 {
        // two two-step passes over stack copies
        let m = r.len();
        let mut buf = [0f64; 256];
        let t = &mut buf[..m];
        t.copy_from_slice(r);
        for ((x, a0), a1) in t.iter_mut().zip(&u0[..m]).zip(&u1[..m]) {
            *x = (*x - l[0] * a0) - l[1] * a1;
        }
        for ((x, a2), a3) in t.iter_mut().zip(&u2[..m]).zip(&u3[..m]) {
            *x = (*x - l[2] * a2) - l[3] * a3;
        }
        r.copy_from_slice(t);
    } else {
        let m = r.len();
        let mut buf = [0f64; 256];
        let t = &mut buf[..m];
        t.copy_from_slice(r);
        for ((((x, a0), a1), a2), a3) in t.iter_mut().zip(&u0[..m]).zip(&u1[..m]).zip(&u2[..m]).zip(&u3[..m]) {
            *x = (((*x - l[0] * a0) - l[1] * a1) - l[2] * a2) - l[3] * a3;
        }
        r.copy_from_slice(t);
    }
}

fn chol_v<const V: usize>(a: &mut [f64], n: usize) -> bool {
    for i in 0..n {
        let (head, tail) = a.split_at_mut(i * n);
        let row = &mut tail[..=i];
        let mut k = 0;
        while k + 4 <= i {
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
            let (h0, rest) = head[k * n..].split_at(n);
            let (h1, rest) = rest.split_at(n);
            let (h2, rest) = rest.split_at(n);
            sub4::<V>(&mut row[k + 4..], [&h0[k + 4..], &h1[k + 4..], &h2[k + 4..], &rest[k + 4..]], [l0, l1, l2, l3]);
            k += 4;
        }
        while k < i {
            let l = row[k] / head[k * n + k];
            row[k] = l;
            head[k * n + i] = l;
            let upper = &head[k * n + k + 1..=k * n + i];
            for (r, &u) in row[k + 1..].iter_mut().zip(upper) {
                *r -= l * u;
            }
            k += 1;
        }
        let d = row[i];
        if d <= 0.0 || !d.is_finite() {
            return false;
        }
        row[i] = d.sqrt();
    }
    true
}

fn invdiag_v<const V: usize>(l: &[f64], n: usize, acc: &mut Vec<f64>, diag: &mut Vec<f64>) {
    acc.clear();
    acc.resize(n, 0.0);
    diag.clear();
    diag.resize(n, 0.0);
    for (i, d) in diag.iter_mut().enumerate() {
        acc[i..].iter_mut().for_each(|v| *v = 0.0);
        acc[i] = 1.0;
        let mut sum = 0f64;
        let mut j = i;
        while j + 4 <= n {
            let (u0, rest) = l[j * n..].split_at(n);
            let (u1, rest) = rest.split_at(n);
            let (u2, rest) = rest.split_at(n);
            let u3 = &rest[..n];
            let z0 = acc[j] / u0[j];
            sum += z0 * z0;
            let z1 = (acc[j + 1] - u0[j + 1] * z0) / u1[j + 1];
            sum += z1 * z1;
            let z2 = ((acc[j + 2] - u0[j + 2] * z0) - u1[j + 2] * z1) / u2[j + 2];
            sum += z2 * z2;
            let z3 = (((acc[j + 3] - u0[j + 3] * z0) - u1[j + 3] * z1) - u2[j + 3] * z2) / u3[j + 3];
            sum += z3 * z3;
            sub4::<V>(&mut acc[j + 4..], [&u0[j + 4..], &u1[j + 4..], &u2[j + 4..], &u3[j + 4..]], [z0, z1, z2, z3]);
            j += 4;
        }
        while j < n {
            let z = acc[j] / l[j * n + j];
            sum += z * z;
            let upper = &l[j * n + j + 1..(j + 1) * n];
            for (a, &u) in acc[j + 1..].iter_mut().zip(upper) {
                *a -= u * z;
            }
            j += 1;
        }
        *d = sum;
    }
}

struct Lcg(u64);
impl Lcg {
    fn next(&mut self) -> f64 {
        self.0 = self.0.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        ((self.0 >> 11) as f64) / ((1u64 << 53) as f64) - 0.5
    }
}
fn spd(n: usize, rng: &mut Lcg) -> Vec<f64> {
    let b: Vec<f64> = (0..n * n).map(|_| rng.next()).collect();
    let mut a = vec![0f64; n * n];
    for i in 0..n {
        for j in 0..n {
            let mut s = 0.0;
            for k in 0..n {
                s += b[i * n + k] * b[j * n + k];
            }
            a[i * n + j] = s + if i == j { n as f64 } else { 0.0 };
        }
    }
    a
}
fn lower_eq(a: &[f64], b: &[f64], n: usize) -> bool {
    (0..n).all(|i| (0..=i).all(|j| a[i * n + j].to_bits() == b[i * n + j].to_bits()))
}
fn time(reps: u32, f: &mut dyn FnMut()) -> f64 {
    let mut best = f64::MAX;
    for _ in 0..5 {
        let t = Instant::now();
        for _ in 0..reps {
            f();
        }
        best = best.min(t.elapsed().as_secs_f64() * 1e6 / f64::from(reps));
    }
    best
}

fn main() {
    let mut rng = Lcg(1);
    for n in [1usize, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 61, 254] {
        let a = spd(n, &mut rng);
        let mut lo = a.clone();
        assert!(chol_old(&mut lo, n));
        let mut l1 = a.clone();
        assert!(chol_row(&mut l1, n));
        assert!(lower_eq(&lo, &l1, n));
        let mut l2 = a.clone();
        assert!(chol_block::<2>(&mut l2, n));
        assert!(l2.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "b2 {n}");
        let mut l4 = a.clone();
        assert!(chol_block::<4>(&mut l4, n));
        assert!(l4.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "b4 {n}");
        let mut l8 = a.clone();
        assert!(chol_block::<8>(&mut l8, n));
        assert!(l8.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "b8 {n}");
        let mut lk = a.clone();
        assert!(chol_k4(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "k4 {n}");
        let d0 = invdiag_old(&lo, n);
        let (mut acck, mut dk) = (Vec::new(), Vec::new());
        invdiag_k4(&l1, n, &mut acck, &mut dk);
        assert!(d0.iter().zip(&dk).all(|(x, y)| x.to_bits() == y.to_bits()), "ik4 {n}");
        let (mut acc, mut d1) = (Vec::new(), Vec::new());
        invdiag_new(&l1, n, &mut acc, &mut d1);
        assert!(d0.iter().zip(&d1).all(|(x, y)| x.to_bits() == y.to_bits()));
        let (mut acc4, mut d4) = (Vec::new(), Vec::new());
        invdiag_batch::<4>(&l1, n, &mut acc4, &mut d4);
        assert!(d0.iter().zip(&d4).all(|(x, y)| x.to_bits() == y.to_bits()), "batch4 {n}");
        let (mut acc8, mut d8) = (Vec::new(), Vec::new());
        invdiag_batch::<8>(&l1, n, &mut acc8, &mut d8);
        assert!(d0.iter().zip(&d8).all(|(x, y)| x.to_bits() == y.to_bits()), "batch8 {n}");
        { let mut lk = a.clone(); assert!(chol_kn::<2>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "kn2 {n}");
        invdiag_kn::<2>(&l1, n, &mut acck, &mut dk);
        assert!(d0.iter().zip(&dk).all(|(x, y)| x.to_bits() == y.to_bits()), "ikn2 {n}"); }
        { let mut lk = a.clone(); assert!(chol_kn::<4>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "kn4 {n}");
        invdiag_kn::<4>(&l1, n, &mut acck, &mut dk);
        assert!(d0.iter().zip(&dk).all(|(x, y)| x.to_bits() == y.to_bits()), "ikn4 {n}"); }
        { let mut lk = a.clone(); assert!(chol_kn::<6>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "kn6 {n}");
        invdiag_kn::<6>(&l1, n, &mut acck, &mut dk);
        assert!(d0.iter().zip(&dk).all(|(x, y)| x.to_bits() == y.to_bits()), "ikn6 {n}"); }
        { let mut lk = a.clone(); assert!(chol_kn::<8>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "kn8 {n}");
        invdiag_kn::<8>(&l1, n, &mut acck, &mut dk);
        assert!(d0.iter().zip(&dk).all(|(x, y)| x.to_bits() == y.to_bits()), "ikn8 {n}"); }
        { let mut lk = a.clone(); assert!(chol_kn::<12>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "kn12 {n}");
        invdiag_kn::<12>(&l1, n, &mut acck, &mut dk);
        assert!(d0.iter().zip(&dk).all(|(x, y)| x.to_bits() == y.to_bits()), "ikn12 {n}"); }
        { let mut lk = a.clone(); assert!(chol_kn::<16>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "kn16 {n}");
        invdiag_kn::<16>(&l1, n, &mut acck, &mut dk);
        assert!(d0.iter().zip(&dk).all(|(x, y)| x.to_bits() == y.to_bits()), "ikn16 {n}"); }
        { let mut lk = a.clone(); assert!(chol_rk4::<1>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "rk1 {n}"); }
        { let mut lk = a.clone(); assert!(chol_rk4::<2>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "rk2 {n}"); }
        { let mut lk = a.clone(); assert!(chol_rk4::<3>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "rk3 {n}"); }
        { let mut lk = a.clone(); assert!(chol_rk4::<4>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "rk4 {n}"); }
        { let mut lk = a.clone(); assert!(chol_rk4::<6>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "rk6 {n}"); }
        { let mut lk = a.clone(); assert!(chol_rk4::<8>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "rk8 {n}"); }
        { let mut lk = a.clone(); assert!(chol_h(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "h {n}");
        let mut lk = a.clone(); assert!(chol_pair(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "pair {n}");
        invdiag_pair(&l1, n, &mut acck, &mut dk);
        assert!(d0.iter().zip(&dk).all(|(x, y)| x.to_bits() == y.to_bits()), "ipair {n}"); }
        { let mut lk = a.clone(); assert!(chol_v::<4>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "v {n}");
        invdiag_v::<4>(&l1, n, &mut acck, &mut dk);
        assert!(d0.iter().zip(&dk).all(|(x, y)| x.to_bits() == y.to_bits()), "iv {n}"); }
        { let mut lk = a.clone(); assert!(chol_v::<8>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "v {n}");
        invdiag_v::<8>(&l1, n, &mut acck, &mut dk);
        assert!(d0.iter().zip(&dk).all(|(x, y)| x.to_bits() == y.to_bits()), "iv {n}"); }
        { let mut lk = a.clone(); assert!(chol_v::<16>(&mut lk, n));
        assert!(lk.iter().zip(&l1).all(|(x, y)| x.to_bits() == y.to_bits()), "v {n}");
        invdiag_v::<16>(&l1, n, &mut acck, &mut dk);
        assert!(d0.iter().zip(&dk).all(|(x, y)| x.to_bits() == y.to_bits()), "iv {n}"); }
        if n < 254 {
            continue;
        }
        let mut w = a.clone();
        let reps = 100;
        println!("copy       {:7.1} us", time(reps, &mut || w.copy_from_slice(&a)));
        println!("chol old   {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_old(&mut w, n); }));
        println!("chol row   {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_row(&mut w, n); }));
        println!("chol blk2  {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_block::<2>(&mut w, n); }));
        println!("chol blk4  {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_block::<4>(&mut w, n); }));
        println!("chol blk8  {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_block::<8>(&mut w, n); }));
        println!("chol blk16 {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_block::<16>(&mut w, n); }));
        println!("chol k4    {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_k4(&mut w, n); }));
        println!("invd k4    {:7.1} us", time(reps, &mut || invdiag_k4(&l1, n, &mut acck, &mut dk)));
        println!("chol kn2   {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_kn::<2>(&mut w, n); }));
        println!("invd kn2   {:7.1} us", time(reps, &mut || invdiag_kn::<2>(&l1, n, &mut acck, &mut dk)));
        println!("chol kn4   {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_kn::<4>(&mut w, n); }));
        println!("invd kn4   {:7.1} us", time(reps, &mut || invdiag_kn::<4>(&l1, n, &mut acck, &mut dk)));
        println!("chol kn6   {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_kn::<6>(&mut w, n); }));
        println!("invd kn6   {:7.1} us", time(reps, &mut || invdiag_kn::<6>(&l1, n, &mut acck, &mut dk)));
        println!("chol kn8   {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_kn::<8>(&mut w, n); }));
        println!("invd kn8   {:7.1} us", time(reps, &mut || invdiag_kn::<8>(&l1, n, &mut acck, &mut dk)));
        println!("chol kn12   {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_kn::<12>(&mut w, n); }));
        println!("invd kn12   {:7.1} us", time(reps, &mut || invdiag_kn::<12>(&l1, n, &mut acck, &mut dk)));
        println!("chol kn16   {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_kn::<16>(&mut w, n); }));
        println!("invd kn16   {:7.1} us", time(reps, &mut || invdiag_kn::<16>(&l1, n, &mut acck, &mut dk)));
        println!("chol r1k4  {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_rk4::<1>(&mut w, n); }));
        println!("chol r2k4  {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_rk4::<2>(&mut w, n); }));
        println!("chol r3k4  {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_rk4::<3>(&mut w, n); }));
        println!("chol r4k4  {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_rk4::<4>(&mut w, n); }));
        println!("chol r6k4  {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_rk4::<6>(&mut w, n); }));
        println!("chol r8k4  {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_rk4::<8>(&mut w, n); }));
        println!("chol h     {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_h(&mut w, n); }));
        println!("chol pair  {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_pair(&mut w, n); }));
        println!("invd pair  {:7.1} us", time(reps, &mut || invdiag_pair(&l1, n, &mut acck, &mut dk)));
        println!("chol v4    {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_v::<4>(&mut w, n); }));
        println!("invd v4    {:7.1} us", time(reps, &mut || invdiag_v::<4>(&l1, n, &mut acck, &mut dk)));
        println!("chol v8    {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_v::<8>(&mut w, n); }));
        println!("invd v8    {:7.1} us", time(reps, &mut || invdiag_v::<8>(&l1, n, &mut acck, &mut dk)));
        println!("chol v16    {:7.1} us", time(reps, &mut || { w.copy_from_slice(&a); chol_v::<16>(&mut w, n); }));
        println!("invd v16    {:7.1} us", time(reps, &mut || invdiag_v::<16>(&l1, n, &mut acck, &mut dk)));
        println!("invd old   {:7.1} us", time(reps, &mut || { std::hint::black_box(invdiag_old(&lo, n)); }));
        println!("invd new   {:7.1} us", time(reps, &mut || invdiag_new(&l1, n, &mut acc, &mut d1)));
        println!("invd b4    {:7.1} us", time(reps, &mut || invdiag_batch::<4>(&l1, n, &mut acc4, &mut d4)));
        println!("invd b8    {:7.1} us", time(reps, &mut || invdiag_batch::<8>(&l1, n, &mut acc8, &mut d8)));
    }
}
