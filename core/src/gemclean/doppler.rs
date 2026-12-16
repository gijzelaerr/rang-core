// SPDX-License-Identifier: MIT
//! Doppler correction in the gridder (issue #226,
//! `research/gridder-doppler-226.md`): each visibility goes to an output
//! channel of a barycentric or LSRK grid by its own frame frequency, with
//! its own topocentric uv coordinates, so no resampled MS is written.
//!
//! The frame factor k = f_frame / f_topo of every MS row comes from a
//! sidecar that `rang-core line doppler-factors` writes
//! (`rang.line_regrid.row_factors`): the magic `RANGDPF1`, a little-endian
//! `u64` row count, the frame name in 8 bytes (ASCII, space padded), then
//! one `f64` per row.

use super::input::StokesI;
use rustfft::num_complex::Complex;
use std::path::{Path, PathBuf};

/// The sidecar's first eight bytes.
pub const MAGIC: &[u8; 8] = b"RANGDPF1";

/// How a visibility is placed on the output grid.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    /// Whole, in the channel whose centre is nearest (tclean's channel map).
    Bin,
    /// Its weight shared between the two channels around it, (1 − t, t).
    Split,
}

impl Mode {
    pub fn name(self) -> &'static str {
        match self {
            Mode::Bin => "bin",
            Mode::Split => "split",
        }
    }
}

/// The frame factors of an MS's rows.
#[derive(Clone, Debug)]
pub struct Factors {
    pub path: PathBuf,
    /// `BARY` or `LSRK`.
    pub frame: String,
    pub k: Vec<f64>,
}

impl Factors {
    /// The FITS `SPECSYS` of the frame.
    pub fn specsys(&self) -> &'static str {
        if self.frame == "LSRK" {
            "LSRK"
        } else {
            "BARYCENT"
        }
    }
}

/// Read a factor sidecar.
pub fn read_factors(path: &Path) -> Result<Factors, String> {
    let bytes = std::fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let bad = |what: &str| format!("{}: not a Doppler factor file ({what})", path.display());
    if bytes.len() < 24 || &bytes[..8] != MAGIC {
        return Err(bad("magic"));
    }
    let rows = u64::from_le_bytes(bytes[8..16].try_into().unwrap()) as usize;
    if bytes.len() != 24 + 8 * rows {
        return Err(bad("size"));
    }
    let frame = String::from_utf8_lossy(&bytes[16..24]).trim().to_string();
    if frame != "BARY" && frame != "LSRK" {
        return Err(bad(&format!("frame {frame:?} is not BARY or LSRK")));
    }
    let k: Vec<f64> = bytes[24..]
        .as_chunks::<8>()
        .0
        .iter()
        .map(|b| f64::from_le_bytes(*b))
        .collect();
    Ok(Factors {
        path: path.to_path_buf(),
        frame,
        k,
    })
}

/// The option: factors, the output grid (channel j centred at
/// `start + j × width`, Hz, in the frame) and the mode.
#[derive(Clone, Debug)]
pub struct Spec {
    pub factors: Factors,
    pub start: f64,
    pub width: f64,
    pub n: usize,
    pub mode: Mode,
}

impl Spec {
    /// Centre of output channel `j`.
    pub fn centre(&self, j: usize) -> f64 {
        self.start + j as f64 * self.width
    }

    /// The grid's middle frequency: the reference of the entries' uvw.
    pub fn reference(&self) -> f64 {
        self.centre(0) + 0.5 * (self.n as f64 - 1.0) * self.width
    }
}

/// Every visibility placed on the grid: a single-channel [`StokesI`] at
/// the grid's reference frequency with one row per entry (uvw scaled by
/// f_c / f_ref, so the uv coordinates in wavelengths are the visibility's
/// own; weight × share), and per entry its output and input channel.
/// Flagged rows, zero weights and visibilities off the grid give no entry.
pub struct Entries {
    pub data: StokesI,
    pub out: Vec<u32>,
    pub input: Vec<u32>,
}

/// Place the selected rows of `data` (`rows`: their MS row numbers) on the
/// grid of `spec`.
pub fn place(data: &StokesI, rows: &[u64], spec: &Spec) -> Result<Entries, String> {
    let nrows = data.rows();
    if rows.len() != nrows {
        return Err(format!(
            "-doppler-factors: {} rows selected, {} row numbers",
            nrows,
            rows.len()
        ));
    }
    let nchan = data.freq.len();
    let f_ref = spec.reference();
    let mut uvw = Vec::new();
    let mut vis = Vec::new();
    let mut weight = Vec::new();
    let mut out = Vec::new();
    let mut input = Vec::new();
    for (r, &ms_row) in rows.iter().enumerate() {
        if data.flag_row[r] {
            continue;
        }
        let k = match spec.factors.k.get(ms_row as usize) {
            Some(&k) if k.is_finite() && k > 0.0 => k,
            Some(_) => {
                return Err(format!(
                    "{}: row {ms_row} has no finite positive factor",
                    spec.factors.path.display()
                ));
            }
            None => {
                return Err(format!(
                    "{}: {} rows, the MS row {ms_row} is selected",
                    spec.factors.path.display(),
                    spec.factors.k.len()
                ));
            }
        };
        let u = &data.uvw[3 * r..3 * r + 3];
        for c in 0..nchan {
            let w = data.weight[r * nchan + c];
            if w == 0.0 {
                continue;
            }
            let f = data.freq[c];
            let x = (f * k - spec.start) / spec.width;
            let mut push = |j: f64, share: f64| {
                if share > 0.0 && j >= 0.0 && j < spec.n as f64 {
                    let s = f / f_ref;
                    uvw.extend_from_slice(&[u[0] * s, u[1] * s, u[2] * s]);
                    vis.push(data.vis[r * nchan + c]);
                    weight.push((f64::from(w) * share) as f32);
                    out.push(j as u32);
                    input.push(c as u32);
                }
            };
            match spec.mode {
                Mode::Bin => push(x.round(), 1.0),
                Mode::Split => {
                    let j = x.floor();
                    let t = x - j;
                    push(j, 1.0 - t);
                    push(j + 1.0, t);
                }
            }
        }
    }
    let n = out.len();
    Ok(Entries {
        data: StokesI {
            uvw,
            freq: vec![f_ref],
            vis,
            weight,
            flag_row: vec![false; n],
            phase_dir: data.phase_dir,
            rows_total: data.rows_total,
            correlations: data.correlations.clone(),
            weight_spectrum: data.weight_spectrum,
            nonfinite: data.nonfinite,
        },
        out,
        input,
    })
}

/// The entries of each of the `n` output channels, in entry order.
pub fn by_channel(e: &Entries, n: usize) -> Vec<Vec<usize>> {
    let mut out = vec![Vec::new(); n];
    for (i, &j) in e.out.iter().enumerate() {
        out[j as usize].push(i);
    }
    out
}

/// A single-channel [`StokesI`] of the entries `idx` (for per-channel
/// imaging weights).
pub fn subset(e: &Entries, idx: &[usize]) -> StokesI {
    let d = &e.data;
    let mut uvw = Vec::with_capacity(3 * idx.len());
    for &i in idx {
        uvw.extend_from_slice(&d.uvw[3 * i..3 * i + 3]);
    }
    StokesI {
        uvw,
        freq: d.freq.clone(),
        vis: idx.iter().map(|&i| d.vis[i]).collect::<Vec<Complex<f32>>>(),
        weight: idx.iter().map(|&i| d.weight[i]).collect(),
        flag_row: vec![false; idx.len()],
        phase_dir: d.phase_dir,
        rows_total: d.rows_total,
        correlations: d.correlations.clone(),
        weight_spectrum: d.weight_spectrum,
        nonfinite: d.nonfinite,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn data(freq: Vec<f64>) -> StokesI {
        let nchan = freq.len();
        StokesI {
            uvw: vec![100.0, 50.0, 1.0, 10.0, 20.0, 3.0],
            freq,
            vis: (0..2 * nchan)
                .map(|i| Complex::new(i as f32, 0.0))
                .collect(),
            weight: vec![1.0; 2 * nchan],
            flag_row: vec![false, false],
            phase_dir: (0.0, 0.0),
            rows_total: 3,
            correlations: vec![9, 12],
            weight_spectrum: true,
            nonfinite: Default::default(),
        }
    }

    fn spec(k: Vec<f64>, mode: Mode) -> Spec {
        Spec {
            factors: Factors {
                path: PathBuf::from("f"),
                frame: "BARY".into(),
                k,
            },
            start: 1.0e9,
            width: 1.0e6,
            n: 3,
            mode,
        }
    }

    #[test]
    fn bin_and_split_place_each_visibility_by_its_frame_frequency() {
        let d = data(vec![1.0e9, 1.001e9, 1.002e9]);
        // Row 0 (MS row 2) unshifted, row 1 (MS row 0) shifted by 0.4 channel.
        let k1 = (1.0e9 + 0.4e6) / 1.0e9;
        let e = place(&d, &[2, 0], &spec(vec![k1, 9.0, 1.0], Mode::Bin)).unwrap();
        assert_eq!(e.out, vec![0, 1, 2, 0, 1, 2]);
        assert_eq!(e.input, vec![0, 1, 2, 0, 1, 2]);
        // uv in wavelengths is the visibility's own.
        let f_ref = 1.001e9;
        assert!((e.data.uvw[3] * f_ref - 100.0 * 1.001e9).abs() < 1e-3);
        let e = place(&d, &[2, 0], &spec(vec![k1, 9.0, 1.0], Mode::Split)).unwrap();
        // Row 0: three entries at t = 0; row 1: (0.6, 0.4) shares, the last
        // channel's upper share off the grid.
        assert_eq!(e.out, vec![0, 1, 2, 0, 1, 1, 2, 2]);
        let w: Vec<f32> = e.data.weight.clone();
        assert!((w[3] - 0.6).abs() < 1e-6 && (w[4] - 0.4).abs() < 1e-6);
        assert_eq!(by_channel(&e, 3)[1], vec![1, 4, 5]);
    }

    #[test]
    fn a_missing_factor_is_refused() {
        let d = data(vec![1.0e9]);
        assert!(place(&d, &[0, 5], &spec(vec![1.0; 3], Mode::Bin)).is_err());
        assert!(place(&d, &[0, 1], &spec(vec![1.0, f64::NAN, 1.0], Mode::Bin)).is_err());
    }
}
