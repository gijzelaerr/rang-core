// SPDX-License-Identifier: MIT
//! Issue #463 driver (temporary; kept in research/results/gemclean-mem-463/):
//! writes the gemclean_memlimit test's Measurement Set to $MEM463_MS
//! (24 antennas, 40 dumps, 64 channels), the same write_case byte for byte.

use rang_core::gemclean::input::{MsArrays, write_ms};
use rang_core::gemclean::sim::{antennas, baseline_uvw, enu};
use std::path::Path;

fn write_case(path: &Path, nant: usize, dumps: usize, nchan: usize) {
    let itrf: Vec<[f64; 3]> = antennas().into_iter().take(nant).collect();
    let (positions, lat) = enu(&itrf);
    let dec = (-30.0f64).to_radians();
    let freq: Vec<f64> = (0..nchan).map(|c| 1.3e9 + 2.0e6 * c as f64).collect();
    let (mut uvw, mut ant1, mut ant2, mut time) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    for t in 0..dumps {
        let h = ((t as f64 + 0.5) / dumps as f64 - 0.5) * 4.0 * std::f64::consts::PI / 12.0;
        for p in 0..nant {
            for q in p + 1..nant {
                let d = [
                    positions[p][0] - positions[q][0],
                    positions[p][1] - positions[q][1],
                    positions[p][2] - positions[q][2],
                ];
                uvw.extend_from_slice(&baseline_uvw(d, lat, h, dec));
                ant1.push(p as i32);
                ant2.push(q as i32);
                time.push(5.0e9 + 360.0 * t as f64);
            }
        }
    }
    let nrow = ant1.len();
    let mut state = 0x2026_1115_0032_0001u64;
    let mut next = || {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        (state >> 11) as f64 / (1u64 << 53) as f64
    };
    // The source at (l, m) = 20 pixels of 2″ east: phase 2π (u l) / λ.
    let l = (20.0 * 2.0 / 3600.0f64).to_radians();
    let mut data = vec![0.0f32; 2 * nrow * nchan * 4];
    let mut weight = vec![0.0f32; nrow * nchan * 4];
    for row in 0..nrow {
        for (c, f) in freq.iter().enumerate() {
            let cell = (row * nchan + c) * 4;
            let phase = 2.0 * std::f64::consts::PI * uvw[3 * row] * f / 299_792_458.0 * l;
            let on = next() >= 0.7;
            for corr in 0..4 {
                let (mut re, mut im) = (0.05 * (next() - 0.5), 0.05 * (next() - 0.5));
                if corr == 0 || corr == 3 {
                    re += phase.cos();
                    im += phase.sin();
                }
                data[2 * (cell + corr)] = re as f32;
                data[2 * (cell + corr) + 1] = im as f32;
                weight[cell + corr] = if on { 1.0 } else { 0.0 };
            }
        }
    }
    write_ms(
        path,
        &MsArrays {
            uvw: &uvw,
            antenna1: &ant1,
            antenna2: &ant2,
            time: &time,
            interval: 360.0,
            freq: &freq,
            data: &data,
            weight_spectrum: &weight,
            antennas: &itrf,
            dish_diameter: 13.5,
            phase_dir: (0.0, dec),
        },
    )
    .unwrap();
}


#[test]
fn write_mem463_ms() {
    let p = std::env::var("MEM463_MS").expect("MEM463_MS");
    write_case(Path::new(&p), 24, 40, 64);
}
