// SPDX-License-Identifier: MIT
//! The minor-loop replay (research/speed-research.md 6.2, docs/agents/dev-fixtures.md).
//!
//! `-replay-dump DIR` writes, per output channel of a joined run, the dirty
//! image and the `2n × 2n` PSF exactly as the deconvolution holds them (f64,
//! gridder layout), with the channel's weight, central frequency and the beam
//! settings in their FITS cards. `-replay` then deconvolves those images with
//! no visibilities: the major cycle is [`ImageMeasurement`], whose residual is
//! `dirty − B m` with the image-domain beam `B` of the dumped PSF. Gridding is
//! out of the loop (3 % of an image on UHF run D), so a replay times the
//! minor loop, the resync and the multiscale machinery of a real image.
//! Its numbers are not those of the gridded run: the major cycle's residual
//! is the beam's, not the visibilities'.

use crate::clean_certified::Measurement;
use crate::gemclean::Beam;
use crate::gemclean::fits::{self, Card, Value, card};
use crate::sha256;
use rayon::prelude::*;
use std::path::{Path, PathBuf};

/// A replay's major cycle: `r = d − B m`, `Q = mᵀ B m − 2 mᵀ d` (the
/// visibility misfit up to the constant `yᴴ W y`, which no stopping rule
/// needs: they use differences and ratios of differences).
pub struct ImageMeasurement<'a> {
    pub dirty: Vec<f64>,
    pub beam: &'a Beam,
}

impl Measurement for ImageMeasurement<'_> {
    fn side(&self) -> usize {
        self.beam.n
    }

    fn residual(&self, model: &[f64]) -> Result<(Vec<f64>, f64), String> {
        if model.len() != self.dirty.len() {
            return Err("model and dirty image differ in size".into());
        }
        let bm = self.beam.convolve(model);
        let mut q = 0.0;
        let r = self
            .dirty
            .iter()
            .zip(&bm)
            .zip(model)
            .map(|((&d, &b), &m)| {
                q += m * (b - 2.0 * d);
                d - b
            })
            .collect();
        Ok((r, q))
    }

    fn gram_apply(&self, x: &[f64]) -> Result<Vec<f64>, String> {
        Ok(self.beam.convolve(x))
    }
}

/// One dumped channel.
pub struct Channel {
    pub dirty: Vec<f64>,
    pub psf2n: Vec<f64>,
    pub weight: f64,
    pub central: f64,
    pub patch: usize,
    pub columns: usize,
    /// The theoretic beam in pixels (0: none), the same in every channel.
    pub beam_pixels: f64,
}

fn dirty_path(dir: &Path, k: usize) -> PathBuf {
    dir.join(format!("replay-{k:04}-dirty.fits"))
}

fn psf_path(dir: &Path, k: usize) -> PathBuf {
    dir.join(format!("replay-{k:04}-psf2n.fits"))
}

/// The SHA-256 of every file of a dump, as `sha256sum` writes and checks them.
const MANIFEST: &str = "replay-manifest.txt";

/// The manifest of the files of `count` channels as they are on disk.
fn manifest(dir: &Path, count: usize) -> Result<String, String> {
    let paths: Vec<PathBuf> = (0..count)
        .flat_map(|k| [dirty_path(dir, k), psf_path(dir, k)])
        .collect();
    let lines: Result<Vec<String>, String> = paths
        .par_iter()
        .map(|path| {
            let digest = std::fs::File::open(path)
                .and_then(sha256::hex)
                .map_err(|e| format!("{}: {e}", path.display()))?;
            let name = path.file_name().unwrap_or_default().to_string_lossy();
            Ok(format!("{digest}  {name}\n"))
        })
        .collect();
    Ok(lines?.concat())
}

/// Write the manifest of a dump of `count` channels, once all are written. Two
/// dumps can share every header card, so only this ties a PSF to its dirty
/// image (#646).
pub fn write_manifest(dir: &Path, count: usize) -> Result<(), String> {
    let path = dir.join(MANIFEST);
    std::fs::write(&path, manifest(dir, count)?).map_err(|e| format!("{}: {e}", path.display()))
}

/// Write channel `k` of `channels`: the `n × n` dirty and the `2n × 2n` PSF, f64, in
/// gridder layout (`[i * side + j]`, not FITS order). The count goes into the
/// header, so that [`load`] can tell an incomplete dump.
pub fn dump(dir: &Path, k: usize, channels: usize, n: usize, c: &Channel) -> Result<(), String> {
    std::fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
    let cards: Vec<Card> = vec![
        card(
            "RPLAYOUT",
            Value::Str("gridder".into()),
            "[i * side + j], not FITS order",
        ),
        card("RPWEIGHT", Value::Float(c.weight), "joined channel weight"),
        card(
            "RPCENTRL",
            Value::Float(c.central),
            "central frequency (Hz)",
        ),
        card(
            "RPPATCH",
            Value::Int(c.patch as i64),
            "beam patch half-width",
        ),
        card(
            "RPCOLUMN",
            Value::Int(c.columns as i64),
            "beam band columns",
        ),
        card(
            "RPBEAMPX",
            Value::Float(c.beam_pixels),
            "theoretic beam (pixels)",
        ),
        card(
            "RPCHANS",
            Value::Int(channels as i64),
            "channels in the dump",
        ),
    ];
    fits::write(&dirty_path(dir, k), n, n, &c.dirty, -64, &cards)?;
    fits::write(&psf_path(dir, k), 2 * n, 2 * n, &c.psf2n, -64, &cards)
}

fn value<T: std::str::FromStr>(
    cards: &[(String, String)],
    key: &str,
    p: &Path,
) -> Result<T, String> {
    cards
        .iter()
        .find(|(k, _)| k == key)
        .and_then(|(_, v)| v.parse().ok())
        .ok_or(format!("{}: {key} missing", p.display()))
}

/// The channel numbers of `dir`'s files `replay-<k>-<kind>.fits`, sorted.
fn indices(dir: &Path, kind: &str) -> Result<Vec<usize>, String> {
    let at = |e: std::io::Error| format!("{}: {e}", dir.display());
    let mut out = Vec::new();
    for entry in std::fs::read_dir(dir).map_err(at)? {
        let name = entry.map_err(at)?.file_name();
        let number = name
            .to_str()
            .and_then(|s| s.strip_prefix("replay-")?.strip_suffix(kind))
            .and_then(|s| s.parse::<usize>().ok());
        out.extend(number);
    }
    out.sort_unstable();
    Ok(out)
}

/// Read every dumped channel of `dir` (`replay-0000-*`, `replay-0001-*`, ...).
/// Refused when a channel's file is missing or left from another dump: a
/// replay of some of the channels is another deconvolution (#646). A dump
/// from before `RPCHANS` cannot show that its last channels are missing, and
/// one without a manifest (before 0.8.0) not that a file with the same header
/// is another dump's: that is warned about.
pub fn load(dir: &Path) -> Result<Vec<Channel>, String> {
    let dirty = indices(dir, "-dirty.fits")?;
    let psf = indices(dir, "-psf2n.fits")?;
    if dirty.is_empty() && psf.is_empty() {
        return Err(format!("{}: no replay-0000-dirty.fits", dir.display()));
    }
    let count = dirty.len().max(psf.len());
    for k in 0..count {
        for (found, path) in [(&dirty, dirty_path(dir, k)), (&psf, psf_path(dir, k))] {
            if found.get(k) != Some(&k) {
                return Err(format!(
                    "{}: missing; the directory holds {} dirty images and {} PSFs",
                    path.display(),
                    dirty.len(),
                    psf.len()
                ));
            }
        }
    }
    // The cards that a channel's two files share: with those of another dump or
    // channel, the PSF is not the dirty image's.
    const SHARED: [&str; 6] = [
        "RPWEIGHT", "RPCENTRL", "RPPATCH", "RPCOLUMN", "RPBEAMPX", "RPCHANS",
    ];
    let recorded = match std::fs::read_to_string(dir.join(MANIFEST)) {
        Ok(text) => Some(text),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
            eprintln!(
                "gemclean replay: warning: {} has no {MANIFEST} (a dump from before snelkat \
                 0.8.0): files of another dump with the same header cannot be told apart",
                dir.display()
            );
            None
        }
        Err(e) => return Err(format!("{}: {e}", dir.join(MANIFEST).display())),
    };
    let mut out = Vec::with_capacity(count);
    for k in 0..count {
        let (cards, dirty) = fits::read(&dirty_path(dir, k))?;
        let p = psf_path(dir, k);
        let (psf_cards, psf2n) = fits::read(&p)?;
        let n = (dirty.len() as f64).sqrt() as usize;
        if n * n != dirty.len() || psf2n.len() != 4 * n * n {
            return Err(format!("{}: not n × n and 2n × 2n", p.display()));
        }
        let d = dirty_path(dir, k);
        let card = |cards: &[(String, String)], key: &str| {
            cards
                .iter()
                .find(|(k, _)| k == key)
                .map_or("missing".into(), |(_, v)| v.clone())
        };
        for key in SHARED {
            let (of_dirty, of_psf) = (card(&cards, key), card(&psf_cards, key));
            if of_dirty != of_psf {
                return Err(format!(
                    "{}: not of the dump of {}: {key} is {of_psf} and {of_dirty}",
                    p.display(),
                    d.display()
                ));
            }
        }
        if cards.iter().any(|(key, _)| key == "RPCHANS") {
            let channels: usize = value(&cards, "RPCHANS", &d)?;
            if channels != count {
                return Err(format!(
                    "{}: from a dump of {channels} channels, but the directory holds {count}",
                    d.display()
                ));
            }
        }
        out.push(Channel {
            dirty,
            psf2n,
            weight: value(&cards, "RPWEIGHT", &d)?,
            central: value(&cards, "RPCENTRL", &d)?,
            patch: value(&cards, "RPPATCH", &d)?,
            columns: value(&cards, "RPCOLUMN", &d)?,
            beam_pixels: value(&cards, "RPBEAMPX", &d)?,
        });
    }
    if let Some(text) = recorded {
        let found = manifest(dir, count)?;
        let mut want = text.lines();
        if let Some(line) = found.lines().find(|&line| want.next() != Some(line)) {
            return Err(format!(
                "{}: {} is not the file that this dump wrote ({MANIFEST})",
                dir.display(),
                line.rsplit(' ').next().unwrap_or_default()
            ));
        }
        if want.next().is_some() {
            return Err(format!("{}: {MANIFEST} names more files", dir.display()));
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A directory of `channels` dumped channels, 1 MHz apart.
    fn dumped(name: &str, channels: usize) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("snel-replay-{name}-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let n = 16;
        let mut c = Channel {
            dirty: vec![1.0; n * n],
            psf2n: vec![0.0; 4 * n * n],
            weight: 1.0,
            central: 815e6,
            patch: 6,
            columns: n + 1,
            beam_pixels: 2.5,
        };
        c.psf2n[n * 2 * n + n] = 1.0;
        for k in 0..channels {
            dump(&dir, k, channels, n, &c).unwrap();
            c.central += 1e6;
        }
        write_manifest(&dir, channels).unwrap();
        assert_eq!(load(&dir).unwrap().len(), channels);
        dir
    }

    /// `load`'s error, which names `file`.
    fn refused(dir: &Path, file: &str) {
        let error = load(dir).map(|c| c.len()).unwrap_err();
        assert!(error.contains(file), "{error}");
    }

    #[test]
    fn an_incomplete_dump_is_refused() {
        let dir = dumped("gap", 3);
        // The first, a middle and the last channel; then both files of the
        // last, which only the count in the headers shows.
        for k in 0..3 {
            for path in [dirty_path(&dir, k), psf_path(&dir, k)] {
                let bytes = std::fs::read(&path).unwrap();
                std::fs::remove_file(&path).unwrap();
                refused(&dir, path.file_name().unwrap().to_str().unwrap());
                std::fs::write(&path, bytes).unwrap();
            }
        }
        std::fs::remove_file(dirty_path(&dir, 2)).unwrap();
        std::fs::remove_file(psf_path(&dir, 2)).unwrap();
        refused(&dir, "3 channels, but the directory holds 2");
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn channels_of_an_earlier_dump_are_refused() {
        let (dir, new) = (dumped("old", 3), dumped("new", 2));
        for k in 0..2 {
            for path in [dirty_path(&new, k), psf_path(&new, k)] {
                std::fs::copy(&path, dir.join(path.file_name().unwrap())).unwrap();
            }
        }
        refused(&dir, "2 channels, but the directory holds 3");
        std::fs::remove_dir_all(dir).unwrap();
        std::fs::remove_dir_all(new).unwrap();
    }

    #[test]
    fn a_psf_of_another_dump_or_channel_is_refused() {
        let (dir, other) = (dumped("two", 2), dumped("four", 4));
        let psf = psf_path(&dir, 1);
        let own = std::fs::read(&psf).unwrap();
        std::fs::copy(psf_path(&other, 1), &psf).unwrap();
        refused(&dir, "replay-0001-psf2n.fits: not of the dump");
        refused(&dir, "RPCHANS is 4 and 2");
        std::fs::copy(psf_path(&dir, 0), &psf).unwrap();
        refused(&dir, "RPCENTRL is");
        std::fs::write(&psf, own).unwrap();
        assert_eq!(load(&dir).unwrap().len(), 2);
        std::fs::remove_dir_all(dir).unwrap();
        std::fs::remove_dir_all(other).unwrap();
    }

    #[test]
    fn a_file_with_the_same_header_and_other_pixels_is_refused() {
        let dir = dumped("same-header", 2);
        let path = psf_path(&dir, 0);
        let mut bytes = std::fs::read(&path).unwrap();
        let own = bytes.clone();
        let last_pixel = 2880 + 8 * 1023; // the header is one block
        bytes[last_pixel..last_pixel + 8].copy_from_slice(&0.5f64.to_be_bytes());
        std::fs::write(&path, &bytes).unwrap();
        refused(&dir, "replay-0000-psf2n.fits is not the file");
        // Every sign changed, as for the opposite visibilities.
        let dirty = dirty_path(&dir, 1);
        let kept = std::fs::read(&dirty).unwrap();
        let mut flipped = kept.clone();
        for pixel in flipped[2880..2880 + 8 * 256].chunks_mut(8) {
            pixel[0] ^= 0x80;
        }
        std::fs::write(&path, &own).unwrap();
        std::fs::write(&dirty, flipped).unwrap();
        refused(&dir, "replay-0001-dirty.fits is not the file");
        std::fs::write(&dirty, kept).unwrap();
        assert_eq!(load(&dir).unwrap().len(), 2);
        std::fs::write(&path, &bytes).unwrap();
        // Without a manifest, as before 0.8.0, that cannot be seen.
        let manifest = std::fs::read(dir.join(MANIFEST)).unwrap();
        std::fs::remove_file(dir.join(MANIFEST)).unwrap();
        assert_eq!(load(&dir).unwrap()[0].psf2n[1023], 0.5);
        std::fs::write(&path, own).unwrap();
        std::fs::write(dir.join(MANIFEST), &manifest[..40]).unwrap(); // cut short
        refused(&dir, "is not the file");
        let twice = [&manifest[..], &manifest[..]].concat();
        std::fs::write(dir.join(MANIFEST), twice).unwrap();
        refused(&dir, "names more files");
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_dump_without_the_channel_count_still_loads() {
        let dir = dumped("before-646", 2);
        std::fs::remove_file(dir.join(MANIFEST)).unwrap();
        for k in 0..2 {
            for path in [dirty_path(&dir, k), psf_path(&dir, k)] {
                let mut bytes = std::fs::read(&path).unwrap();
                let at = bytes.windows(8).position(|w| w == b"RPCHANS ").unwrap();
                bytes[at..at + 80].fill(b' ');
                std::fs::write(path, bytes).unwrap();
            }
        }
        assert_eq!(load(&dir).unwrap().len(), 2);
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn dump_and_load_round_trip_and_the_residual_is_dirty_minus_beam_model() {
        let n = 16;
        let m = 2 * n;
        // A Gaussian PSF on the 2n grid centred on (n, n).
        let psf2n: Vec<f64> = (0..m * m)
            .map(|p| {
                let (y, x) = ((p / m) as f64 - n as f64, (p % m) as f64 - n as f64);
                (-(x * x + y * y) / 4.0).exp()
            })
            .collect();
        let dirty: Vec<f64> = (0..n * n)
            .map(|p| ((p * 7919) % 13) as f64 / 13.0)
            .collect();
        let c = Channel {
            dirty: dirty.clone(),
            psf2n: psf2n.clone(),
            weight: 0.25,
            central: 815e6,
            patch: 6,
            columns: n + 1,
            beam_pixels: 2.5,
        };
        let dir = std::env::temp_dir().join(format!("snel-replay-test-{}", std::process::id()));
        dump(&dir, 0, 2, n, &c).unwrap();
        dump(&dir, 1, 2, n, &c).unwrap();
        let got = load(&dir).unwrap();
        std::fs::remove_dir_all(&dir).unwrap();
        assert_eq!(got.len(), 2);
        assert_eq!(got[1].dirty, dirty);
        assert_eq!(got[1].psf2n, psf2n);
        assert_eq!((got[1].weight, got[1].central), (0.25, 815e6));
        assert_eq!(
            (got[1].patch, got[1].columns, got[1].beam_pixels),
            (6, n + 1, 2.5)
        );

        let beam = Beam::from_double_band(n, &psf2n, 6, n + 1).unwrap();
        let im = ImageMeasurement {
            dirty: dirty.clone(),
            beam: &beam,
        };
        let (r0, q0) = im.residual(&vec![0.0; n * n]).unwrap();
        assert_eq!((r0, q0), (dirty.clone(), 0.0));
        let mut model = vec![0.0; n * n];
        model[5 * n + 7] = 0.5;
        let (r, q) = im.residual(&model).unwrap();
        let bm = beam.convolve(&model);
        for p in 0..n * n {
            assert!((r[p] - (dirty[p] - bm[p])).abs() < 1e-12);
        }
        // Q = mᵀBm − 2 mᵀd for the single component.
        let want = 0.5 * bm[5 * n + 7] - 2.0 * 0.5 * dirty[5 * n + 7];
        assert!((q - want).abs() < 1e-12);
        assert!(load(Path::new("no-such-replay-dir")).is_err());
    }
}
