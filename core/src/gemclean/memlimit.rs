// SPDX-License-Identifier: MIT
//! GeMClean's estimate of its own peak resident memory, checked against
//! `-memory-limit` before the 2n PSF pass (issue #34,
//! `research/gemclean-memlimit.md`).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! Two paths are estimated, both of one polarisation: the single-image path
//! (the path the self-calibration images and rang's default `image` stage
//! take; the cases of the note's section 3), and `-multiscale` with several
//! output channels ([`multiscale_phases`], issue #71,
//! `research/multiscale-memlimit.md`). The estimate is a maximum over the phases of the
//! run. Each phase is the resident memory measured at the check (the process
//! itself, the read's leftovers) less the dense arrays it holds, plus what
//! the phase holds: exact buffer sizes from the type sizes, the weighted and
//! kept cells and the gridder's own plan, and a fixed part per pixel fitted
//! on the note's fit cases. Nothing here changes what the run computes.

/// GiB, as `-memory-limit` and the messages give it.
pub const GIB: f64 = (1u64 << 30) as f64;

/// The fixed parts, in bytes per pixel of the n × n image (`k_psf` per pixel
/// of the 2n × 2n PSF): the gridder's tables, the beam, the images and the
/// passes' transients. Fitted on F1-F4 (research/gemclean-memlimit.md,
/// section 6), per precision.
#[derive(Clone, Copy, Debug)]
pub struct Fixed {
    pub k_psf: f64,
    pub k_beam: f64,
    pub k_clean: f64,
}

/// Double precision (`-wgridder-accuracy` finer than 1e-5, or `-double`):
/// the larger of F1 (4096²) and F2 (2048²), rounded up. Refitted on
/// glacier 2026-12-15 (the #528 gate's F1-bin and F2-bin, section 4's one
/// refit; research/gemclean-memlimit.md section 12); fitted 2026-11-28 as
/// 10.6 / 74.2 / 186.0.
pub const FIXED_F64: Fixed = Fixed {
    k_psf: 10.5,
    k_beam: 74.2,
    k_clean: 177.8,
};
/// Single precision (rang's default accuracy 1e-4, or `-single`): the larger
/// of F3 and F4, rounded up. Refitted with `FIXED_F64` (was 10.7 / 73.9 /
/// 186.7).
pub const FIXED_F32: Fixed = Fixed {
    k_psf: 9.4,
    k_beam: 57.9,
    k_clean: 103.5,
};
/// The margin on the largest phase: allocator slack that grows with the
/// run's allocations and is not in the resident memory at the check.
pub const MARGIN: f64 = 1.03;
/// The fixed parts were fitted at 8 threads. Above 8, this much is added per
/// thread: at 8 to 16 threads the peak grew by 3.0 MiB per thread (F1 against
/// F1j16, glacier 2026-12-15), at 2-8 threads by at most 8 MiB (post hoc P1);
/// 8 MiB covers both (research/gemclean-memlimit.md section 12; was 16 MiB).
pub const FIT_THREADS: usize = 8;
pub const THREAD_BYTES: f64 = (8u64 << 20) as f64;

/// What the run knows at the check (after the read, the weights and the
/// row compaction).
#[derive(Clone, Copy, Debug)]
pub struct Inputs {
    /// Image side n.
    pub n: usize,
    /// Bytes of the gridder's real type (4 single, 8 double).
    pub real: usize,
    /// Cells of the rows kept (dense visibilities and weights).
    pub kept_cells: usize,
    /// Bytes of the kept rows' uvw.
    pub uvw_bytes: usize,
    /// Cells with a nonzero gridding weight.
    pub weighted: usize,
    /// Work grids of a residual pass on the n × n image.
    pub grid_n: usize,
    /// Work grids of the 2n × 2n PSF pass.
    pub grid_2n: usize,
    /// Resident bytes now and their peak so far.
    pub resident: u64,
    pub resident_peak: u64,
    /// Threads of the run (rayon's pool).
    pub threads: usize,
}

/// The estimate: each phase's bytes, and the largest with the margin.
#[derive(Clone, Debug)]
pub struct Estimate {
    pub inputs: Inputs,
    pub phases: Vec<(&'static str, f64)>,
    pub bytes: f64,
    pub phase: &'static str,
}

impl Estimate {
    pub fn gib(&self) -> f64 {
        self.bytes / GIB
    }

    /// `memory_estimate` of the report. The largest phase's name is not in
    /// it: an argmax over measured resident memory, it changed between
    /// identical runs (research/msv4-image.md, the report-determinism
    /// finding); it stays in the log line and the refusal message.
    pub fn to_json(&self, limit_gib: f64) -> String {
        let phases: Vec<String> = self
            .phases
            .iter()
            .map(|(k, b)| format!("{{\"phase\": \"{k}\", \"bytes\": {b:.0}}}"))
            .collect();
        let i = &self.inputs;
        format!(
            "{{\"limit_gib\": {limit_gib}, \"bytes\": {:.0}, \"gib\": {:.4}, \"margin\": {MARGIN}, \"phases\": [{}], \"inputs\": {{\"n\": {}, \"real\": {}, \"kept_cells\": {}, \"uvw_bytes\": {}, \"weighted\": {}, \"grid_n\": {}, \"grid_2n\": {}, \"resident\": {}, \"resident_peak\": {}, \"threads\": {}}}}}",
            self.bytes,
            self.gib(),
            phases.join(", "),
            i.n,
            i.real,
            i.kept_cells,
            i.uvw_bytes,
            i.weighted,
            i.grid_n,
            i.grid_2n,
            i.resident,
            i.resident_peak,
            i.threads
        )
    }
}

pub fn fixed(real: usize) -> Fixed {
    if real == 4 { FIXED_F32 } else { FIXED_F64 }
}

/// The estimate of `i` with the fixed parts `k`.
pub fn estimate(i: &Inputs, k: Fixed) -> Estimate {
    let t = i.real as f64;
    let c = i.kept_cells as f64;
    let a = i.weighted as f64;
    let n2 = (i.n * i.n) as f64;
    let psf2 = 4.0 * n2;
    // Dense arrays at the check: Stokes I visibilities (complex f32) and
    // gridding weights (f64) of the kept rows, and their uvw.
    let dense = 16.0 * c + i.uvw_bytes as f64;
    let rest = (i.resident as f64 - dense).max(0.0);
    // The measurement keeps the visibilities and holds the weights in the
    // gridder's type (a single-precision copy is made beside the f64 ones).
    let dense_m = (8.0 + t) * c + i.uvw_bytes as f64;
    let measurement = rest + dense + if i.real == 4 { 4.0 * c } else { 0.0 };
    // The 2n PSF pass: its work grid, its output in the gridder's type, and
    // per weighted cell the sorted index (8 B) and the stored sorted values
    // (complex, 2t).
    let psf = rest + dense_m + i.grid_2n as f64 + psf2 * t + (8.0 + 2.0 * t) * a + k.k_psf * psf2;
    // The plan and beam, then the compaction: the 2n PSF kept in f64, the
    // plan's sorted index, the compacted visibilities (complex f32) and
    // weights (the type) beside the dense ones.
    let beam = rest + dense_m + psf2 * 8.0 + 8.0 * a + (8.0 + t) * a + k.k_beam * n2;
    // The major and minor cycles: per weighted cell the visibilities (8),
    // weights (t), sorted index (8), stored sorted values (2t) and the
    // permutation (4); the residual pass's grids; images and beam per pixel.
    let clean = rest + i.uvw_bytes as f64 + (20.0 + 3.0 * t) * a + i.grid_n as f64 + k.k_clean * n2;
    let phases = vec![
        ("read and weights", i.resident_peak as f64),
        ("measurement", measurement),
        ("psf 2n", psf),
        ("plan, beam and compaction", beam),
        ("major and minor cycles", clean),
    ];
    let (phase, top) = largest(&phases);
    Estimate {
        inputs: *i,
        phases,
        bytes: with_margin(top, i.threads),
        phase,
    }
}

/// The refusal: `None` when the estimate fits `limit_gib`.
pub fn refusal(e: &Estimate, limit_gib: f64) -> Option<String> {
    refusal_of(e.bytes, e.phase, limit_gib)
}

/// [`refusal`] of an estimate of `bytes` whose largest phase is `phase`.
pub fn refusal_of(bytes: f64, phase: &str, limit_gib: f64) -> Option<String> {
    let gib = bytes / GIB;
    (gib > limit_gib).then(|| {
        let need = (gib * 10.0).ceil() / 10.0;
        format!(
            "the estimated peak memory, {:.2} GiB (in the {}), is above -memory-limit {limit_gib} GiB; \
             raise the limit to at least {need:.1} (rang-core: data.memory_limit_gb), or image fewer \
             pixels or cells (research/gemclean-memlimit.md)",
            gib, phase
        )
    })
}

/// A channel's gridder tables, bytes per pixel: measured 0.60 of an f64 image
/// at 3072² and as much at 512² (research/multiscale-memlimit.md, section 3).
const TABLES: usize = 5;

/// A pass's screens and tiles on a `side × side` image: the single-image
/// path's fitted part ([`Fixed::k_psf`]).
fn passing(real: usize, side: usize) -> usize {
    (fixed(real).k_psf * (side * side) as f64) as usize
}

/// One output channel at the check.
#[derive(Clone, Copy, Debug, Default)]
pub struct Channel {
    /// Cells of the rows kept, and the bytes of their uvw.
    pub cells: usize,
    pub uvw_bytes: usize,
    /// Cells with a nonzero gridding weight.
    pub weighted: usize,
    /// Work grids of a residual pass and of the 2n PSF pass.
    pub grid_n: usize,
    pub grid_2n: usize,
}

impl Channel {
    /// Visibilities (complex f32), gridding weights (f64) and uvw, as split.
    fn dense(&self) -> usize {
        16 * self.cells + self.uvw_bytes
    }

    /// The compacted measurement: visibilities, weights, sorted index and
    /// permutation, uvw twice (its own and the plan's), and the plan's tables.
    fn compacted(&self, real: usize, n: usize) -> usize {
        (20 + real) * self.weighted + 2 * self.uvw_bytes + TABLES * n * n
    }

    /// A residual pass: the work grids, the stored sorted values, and the
    /// screens and tiles of the gridder.
    fn pass(&self, real: usize, n: usize) -> usize {
        self.grid_n + 2 * real * self.weighted + passing(real, n)
    }
}

/// What the run knows of `-multiscale` with several output channels.
#[derive(Clone, Debug)]
pub struct MultiscaleInputs {
    pub n: usize,
    /// Bytes of the gridder's real type (4 single, 8 double).
    pub real: usize,
    pub channels: Vec<Channel>,
    /// All channels in one loop (`-join-channels`), or one loop after another.
    pub joined: bool,
    /// Whether the run will use the Fourier resync (`resolve_fourier`).
    pub fourier: bool,
    /// Scales with a mask of their own (`-auto-mask`), and a FITS mask.
    pub scale_masks: usize,
    pub fits_mask: bool,
    /// The scales' shapes together, and the half-width of the widest.
    pub shapes: usize,
    pub reach: usize,
    /// Resident bytes now and their peak so far.
    pub resident: u64,
    pub resident_peak: u64,
    pub threads: usize,
}

impl MultiscaleInputs {
    /// An image as it is resident: on Linux the allocator maps blocks of 4 MiB
    /// and more on whole 2 MiB pages (`host::HugePageAlloc`).
    fn image(&self) -> usize {
        let bytes = 8 * self.n * self.n;
        if cfg!(target_os = "linux") && bytes >= 1 << 22 {
            bytes.next_multiple_of(1 << 21)
        } else {
            bytes
        }
    }

    /// Channels in one loop.
    pub fn together(&self) -> usize {
        if self.joined { self.channels.len() } else { 1 }
    }

    /// The process at the check without the channels' data.
    fn rest(&self) -> usize {
        let dense: usize = self.channels.iter().map(Channel::dense).sum();
        (self.resident as usize).saturating_sub(dense)
    }

    /// A beam made to convolve: its whole half spectrum on the 2n grid, and
    /// per thread a block of columns and a row.
    fn beam(&self) -> usize {
        32 * self.n * (self.n + 1) + self.threads * (2 * self.n + 16) * 16 * 10
    }

    /// Held for the whole of the loop: the process, every channel's compacted
    /// measurement, beam and PSF; with channels one after another, the images
    /// of those done.
    pub fn held(&self) -> usize {
        let kc = self.channels.len();
        let data: usize = self
            .channels
            .iter()
            .map(|c| c.compacted(self.real, self.n))
            .sum();
        let done = if self.joined { 0 } else { 6 * (kc - 1) };
        self.rest() + data + kc * self.beam() + (kc + done) * self.image()
    }

    /// The loop's own arrays beside the caches and the lanes, at their
    /// largest (`run_multiscale_masked`).
    pub fn loop_arrays(&self) -> usize {
        let (img, kc) = (self.image(), self.together());
        // The dirty images set aside, the integrated dirty, residual and
        // working images, the masks and the shapes.
        let always = kc * img * self.real / 8
            + 3 * img
            + (self.scale_masks + usize::from(self.fits_mask)) * self.n * self.n
            + self.shapes;
        // Models, residuals and maps; the models at the cycle's start, which
        // the Fourier resync copies only at its end.
        let minor = (if self.fourier { 3 } else { 4 }) * kc * img;
        // Every channel's map convolved, or an integrated image and its
        // convolution, or the rows a shape's spectrum is made from.
        let rows = (2 * self.reach + 4) * (self.n + 1) * 16;
        let working = (kc * img).max(2 * img).max(rows);
        // The major cycle: models, residuals, the next residuals (the last
        // beside its single-precision image and model) and their integral.
        let pass = self
            .channels
            .iter()
            .map(|c| c.pass(self.real, self.n))
            .max();
        let major = (3 * kc + 1) * img + pass.unwrap_or(0) + 2 * self.real * self.n * self.n;
        always + (minor + working).max(4 * kc * img).max(major)
    }
}

/// The phases of the run, the loop's with `hold` bytes of caches and `width`
/// lanes of `lane` bytes ([`MultiscaleInputs`]; the terms are the note's
/// section 3).
pub fn multiscale_phases(
    i: &MultiscaleInputs,
    hold: usize,
    width: usize,
    lane: usize,
) -> Vec<(&'static str, f64)> {
    let (img, t, kc) = (i.image(), i.real, i.channels.len());
    let n2 = i.n * i.n;
    // Per channel in turn: the 2n PSF pass, the plan and beam from its 2n PSF,
    // the compaction; the channels before it are done, those after it dense.
    let mut setup = 0;
    for (k, c) in i.channels.iter().enumerate() {
        let before: usize = i.channels[..k].iter().map(|c| c.compacted(t, i.n)).sum();
        let after: usize = i.channels[k + 1..].iter().map(Channel::dense).sum();
        let own = (8 + t) * c.cells + 2 * c.uvw_bytes + TABLES * n2;
        let psf = (c.grid_2n + 4 * n2 * t + (8 + 2 * t) * c.weighted + passing(t, 2 * i.n))
            .max(4 * n2 * t + 4 * img);
        let beam = 4 * img + 8 * c.weighted + i.beam() + 32 * i.n * (i.n + 1);
        let compaction = 5 * img + i.beam() + (16 + t) * c.weighted;
        let copy = if t == 4 { 4 * c.cells } else { 0 };
        let most = own + psf.max(beam).max(compaction).max(copy);
        setup = setup.max(i.rest() + before + after + k * (i.beam() + img) + most);
    }
    // The images written: PSF, dirty, model and residual (and, one after
    // another, each channel's integrated three), the integrated or MFS seven,
    // and the restored image's 2n kernel, its rows and its spectrum.
    let images = kc * if i.joined { 4 } else { 7 } + 7 + 13;
    vec![
        ("read and weights", i.resident_peak as f64),
        ("psfs and beams", setup as f64),
        (
            "multiscale cycles",
            (i.held() + i.loop_arrays() + hold + width * lane) as f64,
        ),
        ("images written", (i.rest() + images * img) as f64),
    ]
}

/// The largest of `phases`.
pub fn largest(phases: &[(&'static str, f64)]) -> (&'static str, f64) {
    phases
        .iter()
        .fold(("", 0.0_f64), |m, &(p, b)| if b > m.1 { (p, b) } else { m })
}

/// `bytes` with the margin and the thread term of [`estimate`].
pub fn with_margin(bytes: f64, threads: usize) -> f64 {
    bytes * MARGIN + THREAD_BYTES * threads.saturating_sub(FIT_THREADS) as f64
}

#[cfg(test)]
mod tests {
    use super::*;

    fn inputs() -> Inputs {
        Inputs {
            n: 1024,
            real: 8,
            kept_cells: 10_000_000,
            uvw_bytes: 1_000_000,
            weighted: 4_000_000,
            grid_n: 50_000_000,
            grid_2n: 200_000_000,
            resident: 400_000_000,
            resident_peak: 500_000_000,
            threads: 8,
        }
    }

    #[test]
    fn largest_phase_with_margin() {
        let e = estimate(&inputs(), FIXED_F64);
        let top = e.phases.iter().map(|p| p.1).fold(0.0, f64::max);
        assert_eq!(e.bytes, top * MARGIN);
        let mut i = inputs();
        i.threads = 10;
        assert_eq!(
            estimate(&i, FIXED_F64).bytes,
            top * MARGIN + 2.0 * THREAD_BYTES
        );
        assert!(e.phases.iter().any(|p| p.0 == e.phase && p.1 == top));
    }

    #[test]
    fn grows_with_weighted_cells() {
        let mut i = inputs();
        let a = estimate(&i, FIXED_F64).bytes;
        i.weighted *= 4;
        assert!(estimate(&i, FIXED_F64).bytes > a);
    }

    #[test]
    fn refusal_names_the_figure() {
        let e = estimate(&inputs(), FIXED_F64);
        assert!(refusal(&e, 1e3).is_none());
        let msg = refusal(&e, 1e-3).unwrap();
        assert!(msg.contains(&format!("{:.2} GiB", e.gib())), "{msg}");
        assert!(msg.contains("data.memory_limit_gb"), "{msg}");
    }
}
