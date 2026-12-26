// SPDX-License-Identifier: MIT
//! Run all cases in one fixed-size Rayon pool per worker count. Keep the production
//! module paths intact so crate-relative imports see the same definitions.
use std::fs::File;
use std::io::{self, BufWriter, Write};
use std::time::Instant;

include!(concat!(env!("OUT_DIR"), "/modules.rs"));
pub use production::*;

const SEED: u64 = 411;
const GRIDS: &[(usize, usize)] = &[
    (1024, 2048),
    (2048, 4096),
    (4096, 6160),
    (4096, 6776),
    (8192, 12320),
];

// Exact binary fractions, independent of scheduling and platform.
fn samples() -> impl Iterator<Item = f64> {
    let mut state = SEED;
    std::iter::from_fn(move || {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        Some(((state >> 40) as i32 - (1 << 23)) as f64 / 8_388_608.0)
    })
}

fn timed(f: impl FnOnce()) -> u128 {
    let start = Instant::now();
    f();
    start.elapsed().as_nanos()
}

struct Run {
    warmups: usize,
    repeats: usize,
    results: Vec<String>,
    bits: BufWriter<File>,
    bytes: u64,
}

impl Run {
    fn measure(&mut self, name: &str, n: usize, m: usize, mut pass: impl FnMut() -> u128) {
        for _ in 0..self.warmups {
            pass();
        }
        let samples: Vec<_> = (0..self.repeats).map(|_| pass()).collect();
        let mut ordered = samples.clone();
        ordered.sort_unstable();
        self.results.push(format!(
            r#"{{"pass":"{name}","threads":{},"image":{n},"fft":{m},"samples_ns":{samples:?},"median_ns":{},"byte_offset":{}}}"#,
            rayon::current_num_threads(), ordered[self.repeats / 2], self.bytes
        ));
    }

    fn capture<const N: usize>(&mut self, bits: impl Iterator<Item = [u8; N]>) -> io::Result<()> {
        for value in bits {
            self.bits.write_all(&value)?;
            self.bytes += N as u64;
        }
        self.bits.flush()
    }
}

pub fn run(smoke: bool, file: File) -> io::Result<()> {
    let mut run = Run {
        warmups: if smoke { 1 } else { 2 },
        repeats: if smoke { 1 } else { 9 },
        results: Vec::new(),
        bits: BufWriter::with_capacity(1 << 20, file),
        bytes: 0,
    };
    let threads: &[usize] = if smoke { &[1, 2] } else { &[1, 16] };
    let grids = if smoke { &[(64, 128)][..] } else { GRIDS };
    for &count in threads {
        let pool = rayon::ThreadPoolBuilder::new()
            .num_threads(count)
            .build()
            .unwrap();
        pool.install(|| -> io::Result<()> {
            assert_eq!(rayon::current_num_threads(), count);
            for &(n, m) in grids {
                wgridder::bench_grid(&mut run, n, m)?;
            }
            gemclean::bench_convolver(&mut run, if smoke { 64 } else { 4096 })
        })?;
    }
    println!(
        r#"{{"smoke":{smoke},"seed":{SEED},"warmups":{},"repeats":{},"bytes":{},"cases":[{}]}}"#,
        run.warmups,
        run.repeats,
        run.bytes,
        run.results.join(",")
    );
    Ok(())
}
