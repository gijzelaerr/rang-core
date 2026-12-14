// Issue #518, scratch: vector variants of the Cholesky factorisation and of
// the diagonal of the inverse that were timed while choosing the shipped
// forms (`core/src/cal/leakage_simd.rs` is `blocked::avx2b8` and
// `blocked::avx512b8` here). A standalone program with no dependencies:
//
//     RUSTFLAGS="-C target-cpu=x86-64-v3" cargo run --release
//     RUSTFLAGS="-C target-cpu=x86-64" cargo run --release   (the wheels' flags)
//
// It asserts that every variant gives the bits of the dot-product forms
// (`chol_old`, `invdiag_old`) at n = 1..41, 61, 64, 127 and 254, for the
// levels the CPU has, and prints best-of-5 timings at n = 254 (one
// thread, 100 calls each). `chol_k4` and `invdiag_k4` are the scalar
// bodies of `leakage.rs`. Not part of the build; README.md has the
// numbers.
//
// - `passes.rs`: the scalar row-by-row form with the four-step pass in
//   vectors, R rows (or right-hand sides) sharing a pass.
// - `blocked.rs`: columns in blocks, a register per column, lanes = rows
//   (or right-hand sides); block widths 4 to 24.
// - `sweep.rs`: the same blocks with the tiles in memory and one sweep
//   over all rows per step.
use std::time::Instant;
mod passes;
mod blocked;
mod sweep;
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

struct Lcg(u64);
/// Row by row, K steps k per pass over the row.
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


fn eq(a: &[f64], b: &[f64]) -> bool {
    a.len() == b.len() && a.iter().zip(b).all(|(x, y)| x.to_bits() == y.to_bits())
}

macro_rules! check {
    ($m:ident, $r:literal, $a:expr, $n:expr, $lref:expr, $dref:expr) => {{
        let mut w = $a.clone();
        assert!(unsafe { passes::$m::cholesky::<$r>(&mut w, $n) });
        assert!(eq(&w, $lref), "chol {} R={} n={}", stringify!($m), $r, $n);
        let (mut acc, mut d) = (Vec::new(), Vec::new());
        unsafe { passes::$m::inverse_diagonal::<$r>(&w, $n, &mut acc, &mut d) };
        assert!(eq(&d, $dref), "invd {} R={} n={}", stringify!($m), $r, $n);
    }};
}
macro_rules! bench {
    ($m:ident, $r:literal, $a:expr, $n:expr, $l:expr) => {{
        let mut w = $a.clone();
        let (mut acc, mut d) = (Vec::new(), Vec::new());
        let tc = time(100, &mut || { w.copy_from_slice(&$a); unsafe { passes::$m::cholesky::<$r>(&mut w, $n) }; });
        let ti = time(100, &mut || unsafe { passes::$m::inverse_diagonal::<$r>($l, $n, &mut acc, &mut d) });
        println!("{:7} R={:<2} chol {:7.1} us  invd {:7.1} us", stringify!($m), $r, tc, ti);
    }};
}

fn upper_eq(a: &[f64], b: &[f64], n: usize) -> bool {
    (0..n).all(|i| (i..n).all(|j| a[i * n + j].to_bits() == b[i * n + j].to_bits()))
}
macro_rules! bcheck {
    ($m:ident, $a:expr, $n:expr, $lref:expr, $dref:expr) => {{
        let mut w = $a.clone();
        assert!(unsafe { blocked::$m::cholesky(&mut w, $n) });
        assert!(upper_eq(&w, $lref, $n), "chol {} n={}", stringify!($m), $n);
        let (mut acc, mut d) = (Vec::new(), Vec::new());
        unsafe { blocked::$m::inverse_diagonal(&w, $n, &mut acc, &mut d) };
        assert!(eq(&d, $dref), "invd {} n={}", stringify!($m), $n);
    }};
}
macro_rules! bbench {
    ($m:ident, $a:expr, $n:expr, $l:expr) => {{
        let mut w = $a.clone();
        let (mut acc, mut d) = (Vec::new(), Vec::new());
        let tc = time(100, &mut || { w.copy_from_slice(&$a); unsafe { blocked::$m::cholesky(&mut w, $n) }; });
        let ti = time(100, &mut || unsafe { blocked::$m::inverse_diagonal($l, $n, &mut acc, &mut d) });
        println!("blocked {:9} chol {:7.1} us  invd {:7.1} us", stringify!($m), tc, ti);
    }};
}
macro_rules! scheck {
    ($m:ident, $a:expr, $n:expr, $lref:expr) => {{
        if $n >= 16 {
        let mut w = $a.clone();
        let mut x = Vec::new();
        assert!(unsafe { sweep::$m::cholesky(&mut w, $n, &mut x) });
        assert!(upper_eq(&w, $lref, $n), "sweep chol {} n={}", stringify!($m), $n);
        }
    }};
}
macro_rules! sbench {
    ($m:ident, $a:expr, $n:expr) => {{
        let mut w = $a.clone();
        let mut x = Vec::new();
        let tc = time(100, &mut || { w.copy_from_slice(&$a); unsafe { sweep::$m::cholesky(&mut w, $n, &mut x) }; });
        println!("sweep   {:9} chol {:7.1} us", stringify!($m), tc);
    }};
}
fn main() {
    let avx512 = std::is_x86_feature_detected!("avx512f");
    let avx2 = std::is_x86_feature_detected!("avx2");
    println!("avx2 {avx2} avx512f {avx512}");
    let mut rng = Lcg(1);
    let mut ns: Vec<usize> = (1..=41).collect();
    ns.extend([61, 64, 127, 254]);
    for n in ns {
        let a = spd(n, &mut rng);
        let mut lo = a.clone();
        assert!(chol_old(&mut lo, n));
        let mut lk = a.clone();
        assert!(chol_k4(&mut lk, n));
        assert!(lower_eq(&lo, &lk, n));
        let d0 = invdiag_old(&lo, n);
        let (mut acck, mut dk) = (Vec::new(), Vec::new());
        invdiag_k4(&lk, n, &mut acck, &mut dk);
        assert!(eq(&d0, &dk));
        check!(sse2, 1, a, n, &lk, &dk);
        check!(sse2, 2, a, n, &lk, &dk);
        check!(sse2, 4, a, n, &lk, &dk);
        if avx2 {
            check!(avx2, 1, a, n, &lk, &dk);
            check!(avx2, 2, a, n, &lk, &dk);
            check!(avx2, 3, a, n, &lk, &dk);
            check!(avx2, 4, a, n, &lk, &dk);
            check!(avx2, 6, a, n, &lk, &dk);
            check!(avx2, 8, a, n, &lk, &dk);
        }
        if avx512 {
            check!(avx512, 1, a, n, &lk, &dk);
            check!(avx512, 2, a, n, &lk, &dk);
            check!(avx512, 4, a, n, &lk, &dk);
            check!(avx512, 8, a, n, &lk, &dk);
        }
        bcheck!(sse2, a, n, &lk, &dk);
        if avx2 { bcheck!(avx2, a, n, &lk, &dk); bcheck!(avx2b8, a, n, &lk, &dk); bcheck!(avx2b10, a, n, &lk, &dk); bcheck!(avx2b6, a, n, &lk, &dk); bcheck!(avx2b4, a, n, &lk, &dk); }
        if avx512 { bcheck!(avx512, a, n, &lk, &dk); bcheck!(avx512b24, a, n, &lk, &dk); bcheck!(avx512b16, a, n, &lk, &dk); bcheck!(avx512b8, a, n, &lk, &dk); bcheck!(avx512b6, a, n, &lk, &dk); }
        if avx2 { scheck!(avx2, a, n, &lk); scheck!(avx2b8, a, n, &lk); }
        if avx512 { scheck!(avx512, a, n, &lk); scheck!(avx512b16, a, n, &lk); scheck!(avx512b24, a, n, &lk); }
        if n < 254 {
            continue;
        }
        println!("identity ok");
        if avx2 { sbench!(avx2, a, n); sbench!(avx2b8, a, n); }
        if avx512 { sbench!(avx512, a, n); sbench!(avx512b16, a, n); sbench!(avx512b24, a, n); }
        bbench!(sse2, a, n, &lk);
        if avx2 { bbench!(avx2, a, n, &lk); bbench!(avx2b10, a, n, &lk); bbench!(avx2b8, a, n, &lk); bbench!(avx2b6, a, n, &lk); bbench!(avx2b4, a, n, &lk); }
        if avx512 { bbench!(avx512, a, n, &lk); bbench!(avx512b24, a, n, &lk); bbench!(avx512b16, a, n, &lk); bbench!(avx512b8, a, n, &lk); bbench!(avx512b6, a, n, &lk); }
        let mut w = a.clone();
        let tc = time(100, &mut || { w.copy_from_slice(&a); chol_k4(&mut w, n); });
        let ti = time(100, &mut || invdiag_k4(&lk, n, &mut acck, &mut dk));
        println!("scalar k4    chol {:7.1} us  invd {:7.1} us", tc, ti);
        bench!(sse2, 1, a, n, &lk);
        bench!(sse2, 2, a, n, &lk);
        bench!(sse2, 4, a, n, &lk);
        if avx2 {
            bench!(avx2, 1, a, n, &lk);
            bench!(avx2, 2, a, n, &lk);
            bench!(avx2, 3, a, n, &lk);
            bench!(avx2, 4, a, n, &lk);
            bench!(avx2, 6, a, n, &lk);
            bench!(avx2, 8, a, n, &lk);
        }
        if avx512 {
            bench!(avx512, 1, a, n, &lk);
            bench!(avx512, 2, a, n, &lk);
            bench!(avx512, 4, a, n, &lk);
            bench!(avx512, 8, a, n, &lk);
        }
    }
}
