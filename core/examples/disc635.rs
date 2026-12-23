// SPDX-License-Identifier: MIT
//! Generate the joined disc cut and its truth image (research/multiscale-resync.md §3).
//! Run with a new output directory as the only argument.

use snelkat_core::gemclean::sim::{SimSpec, Sky, simulate};
use std::io::{BufWriter, Write};
use std::path::PathBuf;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let dir = PathBuf::from(
        std::env::args_os()
            .nth(1)
            .ok_or("expected output directory")?,
    );
    std::fs::create_dir(&dir)?;
    let spec = SimSpec {
        sky: Sky::Disc,
        side: 2048,
        cell_arcsec: 2.0,
        dumps: 90,
        dump_seconds: 8.0,
        nchan: 8,
        hours: 6.0,
        first_freq: 1.30e9,
        channel_width: 20e6,
        dec_deg: -40.0,
        ra_rad: 0.0,
        noise_sigma: 0.01,
        seed: 7,
    };
    let out = simulate(&dir.join("disc.ms"), &spec)?;
    assert_eq!(out.rows, 181_440);
    let mut truth = BufWriter::new(std::fs::File::create(dir.join("disc.f64le"))?);
    for value in out.model {
        truth.write_all(&value.to_le_bytes())?;
    }
    truth.flush()?;
    Ok(())
}
