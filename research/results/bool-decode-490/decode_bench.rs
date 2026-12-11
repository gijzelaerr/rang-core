// SPDX-License-Identifier: MIT
//! #490 decode micro-benchmark: `rustc -C opt-level=3 decode_bench.rs`.
//! `unpack_bits` and `BIT_BYTES` copied verbatim from core/src/ms.rs at
//! 2256c68b (#461), against a plain fill of the same output (the floor no
//! decode can beat) and a table-free multiply-and-mask variant. Each is
//! timed on an in-cache buffer (4 KiB of bits -> 32 KiB) and a large one
//! (36 MiB of bits -> 302 MB, about dev-cal's FLAG file), bit offset 3 so
//! the head and tail loops run. Outputs are checked equal.
use std::hint::black_box;
use std::time::Instant;

const BIT_BYTES: [u64; 256] = {
    let mut table = [0u64; 256];
    let mut b = 0;
    while b < 256 {
        let mut v = 0u64;
        let mut k = 0;
        while k < 8 {
            v |= (((b >> k) & 1) as u64) << (8 * k);
            k += 1;
        }
        table[b] = v;
        b += 1;
    }
    table
};

fn unpack_bits(out: &mut [u8], src: &[u8], bit0: usize) {
    let count = out.len();
    if count == 0 {
        return;
    }
    assert!(bit0 + count <= src.len() * 8);
    let mut k = 0;
    let mut bit = bit0;
    while k < count && !bit.is_multiple_of(8) {
        out[k] = (src[bit / 8] >> (bit % 8)) & 1;
        k += 1;
        bit += 1;
    }
    let whole = (count - k) / 8;
    let from = &src[bit / 8..bit / 8 + whole];
    for (to, &byte) in out[k..k + 8 * whole].chunks_exact_mut(8).zip(from) {
        to.copy_from_slice(&BIT_BYTES[byte as usize].to_le_bytes());
    }
    k += 8 * whole;
    bit += 8 * whole;
    while k < count {
        out[k] = (src[bit / 8] >> (bit % 8)) & 1;
        k += 1;
        bit += 1;
    }
}

#[inline(always)]
fn spread(b: u8) -> u64 {
    let x = (b as u64).wrapping_mul(0x0101_0101_0101_0101) & 0x8040_2010_0804_0201;
    ((x + 0x7f7f_7f7f_7f7f_7f7f) >> 7) & 0x0101_0101_0101_0101
}

fn unpack_mul(out: &mut [u8], src: &[u8], bit0: usize) {
    let count = out.len();
    let mut k = 0;
    let mut bit = bit0;
    while k < count && !bit.is_multiple_of(8) {
        out[k] = (src[bit / 8] >> (bit % 8)) & 1;
        k += 1;
        bit += 1;
    }
    let whole = (count - k) / 8;
    let from = &src[bit / 8..bit / 8 + whole];
    for (to, &byte) in out[k..k + 8 * whole].chunks_exact_mut(8).zip(from) {
        to.copy_from_slice(&spread(byte).to_le_bytes());
    }
    k += 8 * whole;
    bit += 8 * whole;
    while k < count {
        out[k] = (src[bit / 8] >> (bit % 8)) & 1;
        k += 1;
        bit += 1;
    }
}

fn time(name: &str, reps: usize, out: &mut [u8], f: &mut dyn FnMut(&mut [u8])) -> f64 {
    f(out); // warm
    let mut best = f64::MAX;
    for _ in 0..reps {
        let t = Instant::now();
        f(black_box(&mut *out));
        best = best.min(t.elapsed().as_secs_f64());
    }
    let gbs = out.len() as f64 / best / 1e9;
    println!("{name:>6}: best {:.6} s for {} output bytes ({gbs:.2} GB/s out)", best, out.len());
    best
}

fn main() {
    let mut seed = 0x1234_5678_9abc_def0u64;
    for (label, src_len, reps) in [("cache", 4096usize, 2000usize), ("large", 36 << 20, 15)] {
        let src: Vec<u8> = (0..src_len)
            .map(|_| {
                seed ^= seed << 13;
                seed ^= seed >> 7;
                seed ^= seed << 17;
                seed as u8
            })
            .collect();
        let n = src_len * 8 - 8;
        let (mut a, mut b) = (vec![0u8; n], vec![0u8; n]);
        unpack_bits(&mut a, &src, 3);
        unpack_mul(&mut b, &src, 3);
        assert_eq!(a, b, "mul variant differs");
        println!("{label}: {src_len} bytes of bits, offset 3");
        let t_tab = time("table", reps, &mut a, &mut |o| unpack_bits(o, black_box(&src), 3));
        let t_mul = time("mul", reps, &mut a, &mut |o| unpack_mul(o, black_box(&src), 3));
        let t_fill = time("fill", reps, &mut a, &mut |o| o.fill(black_box(0)));
        println!(
            "{label}: table/fill {:.2}, mul/fill {:.2}, table/mul {:.2}",
            t_tab / t_fill,
            t_mul / t_fill,
            t_tab / t_mul
        );
    }
}
