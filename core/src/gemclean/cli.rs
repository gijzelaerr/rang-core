// SPDX-License-Identifier: GPL-3.0-or-later
//! The command line of `gemclean`, a reference CLEAN imager for Measurement
//! Sets with WSClean-like flags (`research/gemclean.md`). One code for both
//! front ends (task G8, `research/g8-wheel.md`): the source build's binary
//! (`src/bin/gemclean.rs`) and the wheel's console script through the
//! extension (`snel._core.gemclean_main`).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the GNU General Public
//! License, version 3 or (at your option) any later version; see `LICENSE`.
//!
//! ```text
//! gemclean -name out -size 1024 1024 -scale 2asec -weight briggs 0 \
//!     -niter 100000 -gain 0.1 -mgain 0.8 -auto-threshold 3 obs.ms
//! ```
//!
//! Reads the MS with the core reader, forms Stokes I and WSClean's imaging
//! weights, images with the exact `wgridder` (w-gridding, f64), runs the
//! gemclean minor/major loop and writes `-dirty`, `-psf`, `-model`,
//! `-residual` and `-image` FITS files in WSClean's orientation, plus
//! `-report.json`.

use std::io::Write as _;

use crate::clean_certified::{Complex, Measurement, misfit_floor};
use crate::gemclean::doppler;
use crate::gemclean::fits::{self, Card, Value, card};
use crate::gemclean::input::{self, Selection};
use crate::gemclean::joined::{
    run_joined, run_joined_masked, run_joined_spill_kept, run_joined_spilling_compact, spill_read,
};
use crate::gemclean::json::{arr, num, obj, opt, text};
use crate::gemclean::kernels::{self, Level};
use crate::gemclean::mask::{self, AutoMask, Masking};
use crate::gemclean::measure::{
    GridMeasurement, MAJOR_GRIDS_HELD, PSF_GRIDS_HELD, REORDER_PSF_GRIDS_HELD, Started,
};
use crate::gemclean::memlimit;
use crate::gemclean::memory::{self, bytes_of};
use crate::gemclean::multiscale::{self, MultiscaleSettings};
use crate::gemclean::narrow::{self, Image};
use crate::gemclean::predict;
use crate::gemclean::replay;
use crate::gemclean::scratch::{self, TempFile};
use crate::gemclean::spectral::{self, PolynomialFit};
use crate::gemclean::stale_bound::{BoundKind, StaleBound, StopBound};
use crate::gemclean::stokes::{self, Pol};
use crate::gemclean::{self, Beam, CycleStop, Settings, StopReason};
use crate::gridder_gram::{GramMeasurement, GramOperator, WExpansion};
use crate::weights::{GridOptions, UvTapers, WeightClass};
use crate::wgridder::{Options, Real};

use rayon::prelude::*;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Instant;

/// The run's stop tolerance when `-stop-tolerance` is not given, on the loops it
/// applies to (research/stop28-default.md, outcome 1).
const DEFAULT_STOP_TOLERANCE: f64 = 0.02;

const USAGE: &str = "usage: gemclean [options] <ms> [<ms> ...]
       gemclean -version

  Several Measurement Sets are imaged as one, their rows concatenated in the
  order given; they must share the band and the imaged field's phase centre,
  and the model column is written to each (issue #135).

  -name <prefix>            output prefix (default gemclean)
  -size <width> <height>    image size in pixels (square, even)
  -scale <angle>            pixel size: 8asec, 1.5amin, 0.002deg, 500mas (plain number: degrees)
  -weight <mode> [robust]   natural | uniform | briggs <robust> (default uniform)
  -super-weight <f>         weight-grid cells f times the uv cell (WSClean's; default 1, below 1
                            for subpixel weighting; CASA's superuniform)
  -weighting-rank-filter <l>
                            clip weight-grid cells above l times their local mean (WSClean's;
                            default 3; below 1: off)
  -weighting-rank-filter-size <n>
                            the rank filter's window, cells (default 16)
  -niter <n>                maximum number of components (default 0: dirty image only)
  -gain <g>                 loop gain (default 0.1)
  -mgain <g>                end every minor cycle at (1 - g) of its first peak, as WSClean's -mgain
                            (without it: the measured rule below, with g = 0.95 for the first cycle)
  -mgain-misfit <f>         end it instead when a fraction f of the misfit has gone (with the forcing rule)
  -stale-rule <rho>         end it at rho times the pointwise error measured by the last major cycle,
                            per unit of flux cleaned (default 1; the first cycle uses -mgain as g);
                            wins over -mgain as a rule, whatever the order
  -stale-floor <f>          also end a later cycle at f of its first peak, under the measured rule
                            (default 0.01; 0: no floor; research/stale-floor.md)
  -stop-tolerance <e>       also end the run when the exact peak after a major cycle is below
                            (1 + e) times the threshold; the minor cycles still clean to the
                            threshold (default 0.02; 0: the exact stop; 0 and not settable with
                            -auto-mask, -multiscale and the joins; research/stop28-default.md)
  -stop-rule <rule>         certified: end a cycle at the proved rule, kappa |r_p| <= the bound on
                            the beam error at the pick (research/stop-rule-theorem.md); wins over
                            the other rules. The default is the rules above
  -stop-rule-kappa <k>      kappa of -stop-rule certified (default 0.5; descent needs k < 1 - gain/2)
  -stop-rule-samples <n>    0: the bound on Chebyshev nodes, a supremum in eta on paper (default);
                            n > 0: n uniform samples of eta, cheaper and only measured
  -stop-rule-bound <kind>   envelope (default) or radial, the cheaper and looser form
  -minor-to-threshold       never hand back before the threshold
  -nmiter <n>               maximum number of major cycles (default 20)
  -threshold <Jy>           absolute stopping threshold (alias -abs-threshold)
  -auto-threshold <sigma>   stopping threshold in robust sigma (1.4826 MAD) of the residual
  -patch <pixels>           half-width of the beam patch subtracted per step (default 64)
  -theta <t>                forcing parameter of the major-cycle rule (default 0.5)
  -drift <d>                resync when |r_p - r~_p| > d |r~_p| (default 0.1)
  -tau-min <t>              resync when the weak-greedy certificate falls below t (default 0.5)
  -resync-every <k>         resync after k components (default 2000)
  -data-column <name>       default CORRECTED_DATA if present, else DATA
  -apply-diagonal-gains <file>
                            correct every selected row by a self-calibration round's
                            diagonal gains as it is read (a sidecar the pipeline writes;
                            research/p9-selfcal-io.md section 6)
  -field <id>               field id (default 0)
  -scans <list>             only the rows of these scans, comma-separated (snelkat's own;
                            also the rows the model column gets; research/w6-imaging-inputs.md)
  -unit-weights             every correlation weighs 1 in place of WEIGHT_SPECTRUM or WEIGHT,
                            flags still applied (snelkat's own; not -weight uniform)
  -j <threads>              worker threads (default: RAYON_NUM_THREADS, which heavy_lock.py run
                            sets to the hold's slots, else all cores)
  -wgridder-accuracy <eps>  gridder accuracy (default 1e-4; research/g7-defaults.md)
  -no-wgridding             disable the w-term
  -single                   grid in single precision (the default when the accuracy is 1e-5 or
                            coarser, so 1e-4 by default; research/g7-defaults.md)
  -double                   grid in double precision (the default for an accuracy finer than
                            1e-5; -wgridder-accuracy 1e-6 alone gives the form before G7)
  -gram-operator S,THETA    major cycles without visibilities: the w-node Toeplitz
                            operator of research/gridder-theory.md, S stencil nodes
                            at phase step THETA; prototype, off by default; the final
                            residual is still one exact pass through the gridder
  -no-plan-reuse            replan every gridder call (same images, for comparison)
  -reorder                  with several polarisations: keep each polarisation's read and each
                            entry's visibilities in temporary files, read back where used (same
                            images, less memory; research/gemclean-memory2.md, -memory3.md); the
                            default with -join-polarizations; ignored, with a warning, for one
                            polarisation; with -channel-range or -average-channels > 1 each
                            polarisation is read whole first. The files take 12 B per row, channel
                            and polarisation read plus 8 B per weighted visibility and polarisation
                            (about 28 GB for 115,000 rows of 4096 channels in IQUV); a killed run
                            leaves them (<name>-*.tmp, *.spill)
  -no-reorder               keep all of that in memory, also with -join-polarizations
  -temp-dir <dir>           where -reorder's files and the joined runs' dirty-image spill files
                            (<name>-dirty-<n>.spill) go (default: the directory of -name)
  -beam-no-w                the 2n beam without the w-term (the major cycle keeps it)
  -beam-band                resyncs use the beam's spectrum only as far as the longest baseline and
                            the w-term reach; what is left out is logged
  -floor-iterations <n>     estimate Q_inf by n conjugate-gradient iterations (default 0: off)
  -audit                    recompute every exact peak by brute force and report the largest error
  -simd <level>             cap the kernels at scalar | avx2 | avx512
  -bitpix <32|64>           FITS sample format (default 32)
  -tile <pixels>            tile side of the argmax (default 64)
  -eager-tiles              rescan every tile a patch touches (same picks, for comparison)
  -no-restore               do not write the restored image
  -memory-report            print the heap held per phase and the main buffers' sizes
                            (always in -report.json)
  -memory-limit <GiB>       stop before the PSF pass when the estimated peak resident memory is
                            above GiB (snelkat passes data.memory_limit_gb); estimated with one
                            polarisation on the single-image path and for -multiscale with
                            -channels-out above 1, elsewhere not checked
                            (research/gemclean-memlimit.md, research/multiscale-memlimit.md)

Model column (research/g6-predict.md; WSClean's options):
  -update-model-required    after imaging, predict the model images just written into the
                            model column of the selected rows (the default)
  -no-update-model-required do not write the Measurement Set
  -predict                  no imaging: predict the existing <name>-model.fits (with
                            -channels-out n, <name>-0000-model.fits ...) into the model column
  -model-column <name>      the column written (default MODEL_DATA; added if missing); never
                            DATA, nor the column being imaged
  -start-model <prefix>     start from the model images of an earlier run, <prefix>-model.fits
                            (with -channels-out n, <prefix>-0000-model.fits ...) on this run's
                            grid (size, scale and phase centre; refused otherwise): the
                            residual is taken against start + what this run adds, the model
                            images written and predicted are the sum, and -dirty.fits holds
                            the residual of the start model. Stokes I; not with -predict,
                            -replay, -replay-dump, -stop-rule certified, -gram-operator,
                            -floor-iterations or -audit. The images' frequencies must be
                            this run's output channels' (within 1 kHz). With an automatic
                            mask and no <prefix>-masks.fits the masks start empty, with a
                            warning (research/selfcal-warm-start.md)

Minor-loop replay (docs/agents/dev-fixtures.md; joined channels):
  -replay-dump <dir>        also write each channel's dirty image and 2n PSF, f64, into dir
  -replay                   no visibilities: the positional argument is a -replay-dump
                            directory, deconvolved with the image-domain beam as major cycle

Channels (research/g3-spectral.md; WSClean's options):
  -channels-out <n>         image n output channels, <name>-0000-<kind>.fits and the
                            weighted MFS images <name>-MFS-<kind>.fits (default 1)
  -join-channels            deconvolve the output channels together: peaks on the
                            weighted sum, a component in every channel
  -fit-spectral-pol <n>     fit an n-term polynomial in nu/nu_ref - 1 to every
                            component's channel values (needs -join-channels)
  -channel-range <s> <e>    image the channels s to e - 1 (ascending frequency)
  -average-channels <n>     average n adjacent channels before imaging (snelkat's own:
                            Stokes I weighted means, the weights summed); prints the
                            predicted peak loss of the bandwidth decorrelation this adds
                            (research/gate3c-averaging.md) and warns above 1 % at the
                            image half-width
  -average-channels-max-loss <f>  average fewer channels when needed: the largest factor up
                            to -average-channels whose predicted peak loss at the image
                            half-width (natural weights) is at most f (snelkat's own)
  -doppler-factors <file>   grid each visibility at its own barycentric or LSRK frequency
                            (issue #226): the frame factor of every MS row, as
                            `snel line doppler-factors` writes it; needs -doppler-grid
                            and -no-update-model-required (snelkat's own, off by default)
  -doppler-grid <start> <width> <n>  the output channels in the frame: n channels
                            centred at start + j * width (Hz)
  -doppler-mode <bin|split> bin (default): a visibility goes whole to the channel
                            nearest its frame frequency (tclean's channel map); split:
                            its weight is shared between the two channels around it
  -mf-weighting             one weight grid for all output channels (the default
                            with -join-channels)
  -no-mf-weighting          weights per output channel (the default without it)

Polarisations (research/g9-stokes.md; WSClean's options, linear feeds):
  -pol <list>               I, Q, U, V, XX, YY in any combination (default I), as WSClean
                            parses it (iquv, xx,yy); several write <name>[-0000]-<pol>-<kind>.fits
                            and one <name>[-0000]-psf.fits from the first polarisation
  -join-polarizations       deconvolve the polarisations together: peaks on their
                            normalised sum (WSClean 3.7's default loop), a component in each

Multiscale (research/g5-multiscale.md; WSClean's options and defaults):
  -multiscale               clean on several scales (radler's multiscale algorithm with
                            its sub-minor loop); takes -mgain, the measured rule or
                            -minor-to-threshold
  -multiscale-scales <list> scales in pixels, comma-separated (default: 0, then 4, 8, 16, ...
                            times the theoretic beam, below half the image)
  -multiscale-max-scales <n> at most n automatic scales (default 0: all that fit)
  -multiscale-scale-bias <b> bias towards larger scales, lower is stronger (default 0.6)
  -multiscale-shape <shape> tapered-quadratic (default) or gaussian
  -multiscale-gain <g>      a sub-minor loop takes its scale's peak down by g (default 0.2)
  -multiscale-cache-gb <G>  GiB the shape convolvers and twice-convolved PSFs may hold
                            (default: the memory left under -memory-limit, else half
                            the available memory, at least 3.7; the same image)
  -fits-mask-scales         with -fits-mask and -multiscale: a scale's components only
                            where its whole shape lies in the mask, so the model has no
                            flux outside it (default: the mask confines the centres)
  -multiscale-double        the minor loop's convolutions on f64 transforms and its
                            twice-convolved PSFs held in f64: the images of versions up
                            to 0.5.0, about 1.5 times slower and 5 GiB more at 4800² x 6.
                            Use it above a dynamic range of about 1e4 when differences
                            below 1σ on the brightest sources matter
  -multiscale-single        the default since 2026-12-06: those convolutions on f32
                            transforms and the twice-convolved PSFs in f32; images, model
                            and major cycles stay f64. At a dynamic range of 12,000 the
                            image departs from the f64 one as much as two f64 runs that
                            differ in rounding do; at 170,000 1.3 to 1.5 times as much
                            (0.9σ on source), rms +0.5 % (research/speed-research-2.md,
                            4c-4e)
  -multiscale-fourier-resync the resync as one 2n FFT pair per channel with the beam's
                            and the shape's spectra, the model built once per major
                            cycle, with a third cache (research/p10-fourier-minor.md;
                            the same image up to rounding). The default, except with
                            -multiscale-shape gaussian or a kernel wider than its scale's
                            border, which keep the per-loop resync and log a line; given
                            explicitly, those are refused
  -no-multiscale-fourier-resync the per-loop resync
  -multiscale-trace <file>  a line of JSON per sub-minor loop: the scale, its pixels and
                            flux, and every scale's exact peak after it (the same
                            image; the run is slower, so not for timings)
  -no-negative              no negative components (radler's; with -multiscale only)
  -no-negative-from-scale <S>  no negative components on scales of at least S pixels, or
                            S beams with the suffix beams (4beams); scale 0 and smaller
                            scales stay signed (issue #419; off by default)

Selection and masks (research/g4-masks.md; WSClean's options):
  -padding <factor>         weight grid size over image size (WSClean's -padding, default
                            1.2): the uv cell of uniform and Briggs weighting; no image
                            padding (the gridder is exact over the field)
  -taper-gaussian <angle>   Gaussian taper of the weights, beam size (plain number: asec)
  -taper-tukey <lambda>     Tukey transition below -maxuv-l
  -taper-inner-tukey <l>    Tukey transition above -minuv-l
  -taper-edge <lambda>      zero the weights within lambda of the uv grid's edge
  -taper-edge-tukey <l>     Tukey transition inside the edge
  -minuv-l / -maxuv-l <l>   uv distance range in wavelengths (on the weight grid's cells)
  -minuvw-m / -maxuvw-m <m> baseline |uvw| range in metres (rows)
  -fits-mask <file>         clean only where the FITS image (same size, one plane) is nonzero
                            (with -multiscale: the component centres, at every scale; their
                            scale shapes reach outside the mask, as in WSClean)
  -fits-mask-after-auto     with -fits-mask and -auto-mask: clean unmasked to the auto-mask
                            threshold, then inside the automatic mask OR the FITS mask
                            (#551; without it the FITS mask bounds phase 1 and phase 2
                            uses the automatic mask alone)
  -auto-mask <sigma>        radler's automatic mask: clean to sigma times the noise, then
                            on inside the mask of what was found, to the final threshold;
                            takes -mgain or -minor-to-threshold; with
                            -join-polarizations the noise and the peaks are those of the
                            joined residual and the mask is every polarisation's
  -abs-auto-mask <Jy>       the same with an absolute mask threshold
  -auto-mask-nmiter <n>     major cycles after the mask is made (default 2)
  -save-masks               with -auto-mask or -abs-auto-mask: write the automatic masks as
                            they stand at the end to <name>-masks.fits (BITPIX 8, one plane
                            per scale with -multiscale, else one plane; what the masked phase
                            would use when the run ended before it). -start-model continues
                            them when <prefix>-masks.fits exists (same grid and scales, else
                            refused): the masked phase cleans inside the earlier masks and
                            what this run adds. One polarisation; channels joined or one
  -fast-subminor            radler's sub-minor candidate set (WSClean's default Högbom): each
                            minor loop picks only among the pixels at or above its first
                            threshold, max(threshold, (1 - mgain) peak), at the loop's start.
                            Off (-no-fast-subminor, the default): any pixel, WSClean's
                            -no-fast-subminor. Högbom only; needs -mgain or -minor-to-threshold.
                            The whole PSF is subtracted, not only WSClean's image-sized part
                            (research/major-single-541.md, sections 6 and 10)
  -radler-residual          in dual mode, start the continued loop inside the automatic mask
                            from WSClean 3.7's approximate residual (the minor loop's model
                            convolved with the image-sized PSF, circularly on a 1.1x grid)
                            instead of the exact one; for comparisons with WSClean. Needs
                            -auto-mask or -abs-auto-mask; not with -multiscale or
                            -major-iteration-mode single (research/dual-gap-541.md)
  -major-iteration-mode <m>  with -auto-mask or -abs-auto-mask: dual (radler's default: each
                            major iteration continues inside the automatic mask) or single
                            (WSClean 3.6's behaviour: one minor loop per major iteration;
                            research/major-single-541.md)";

/// WSClean options gemclean refuses, each group with what follows "<flag>
/// is not implemented" in its error (issue #164): the parser's refusals and
/// the list at the end of `-help` come from this one table.
const NOT_IMPLEMENTED: &[(&[&str], &str)] = &[
    (&["-link-polarizations"], " (research/g9-stokes.md)"),
    (
        &["-fit-spectral-log-pol"],
        " (WSClean's non-linear power-law fitter is not ported; research/g3-spectral.md): \
         use -fit-spectral-pol",
    ),
    (
        &[
            "-local-rms",
            "-local-rms-strength",
            "-local-rms-window",
            "-local-rms-image",
            "-local-rms-method",
            "-casa-mask",
            "-horizon-mask",
            "-clean-border",
        ],
        " (research/g4-masks.md; CARACal's selfcal leaves -local-rms off by default)",
    ),
    (
        &[
            "-multiscale-convolution-padding",
            "-no-multiscale-fast-subminor",
        ],
        ": gemclean's shape convolutions are linear and its multiscale loop is the \
         sub-minor one (research/g5-multiscale.md)",
    ),
    (
        &[
            "-deconvolution-channels",
            "-squared-channel-joining",
            "-channel-division-frequencies",
            "-divide-channels-by-gaps",
        ],
        " (research/g3-spectral.md, owner decision 4)",
    ),
];

/// The refusal of a WSClean option in `NOT_IMPLEMENTED`, if `flag` is one.
fn not_implemented(flag: &str) -> Option<String> {
    NOT_IMPLEMENTED
        .iter()
        .find(|(flags, _)| flags.contains(&flag))
        .map(|(_, why)| format!("{flag} is not implemented{why}"))
}

/// `text` in lines of at most 96 columns, each starting with `indent`.
fn wrapped(text: &str, indent: &str) -> String {
    let mut lines = vec![indent.to_string()];
    for word in text.split(' ') {
        let line = lines.last_mut().expect("one line at least");
        if line.len() > indent.len() && line.len() + 1 + word.len() > 96 {
            lines.push(format!("{indent}{word}"));
        } else {
            if line.len() > indent.len() {
                line.push(' ');
            }
            line.push_str(word);
        }
    }
    lines.join("\n")
}

/// `-help`: the options, then the WSClean options that are refused.
fn usage() -> String {
    let mut out = format!(
        "{USAGE}\n\nWSClean options not implemented (refused, with this reason;\n\
         -major-iteration-mode takes dual or single):"
    );
    for (flags, why) in NOT_IMPLEMENTED {
        out.push('\n');
        out.push_str(&wrapped(&flags.join(", "), "  "));
        out.push('\n');
        out.push_str(&wrapped(&format!("not implemented{why}"), &" ".repeat(28)));
    }
    out
}

struct Args {
    ms: PathBuf,
    /// Issue #135: every positional Measurement Set, in order; with more
    /// than one, `ms` names their concatenation (`input::ConcatSource`).
    ms_list: Vec<PathBuf>,
    replay: bool,
    replay_dump: Option<PathBuf>,
    name: String,
    size: usize,
    scale: f64,
    weight: WeightClass,
    niter: usize,
    gain: f64,
    mgain: f64,
    mgain_misfit: f64,
    cycle_stop: CycleStop,
    stop_samples: usize,
    stop_bound: BoundKind,
    nmiter: usize,
    threshold: f64,
    auto_threshold: Option<f64>,
    patch: usize,
    theta: f64,
    drift: f64,
    tau_min: f64,
    resync_every: usize,
    data_column: Option<String>,
    apply_gains: Option<PathBuf>,
    field: i32,
    threads: Option<usize>,
    epsilon: f64,
    wgridding: bool,
    floor_iterations: usize,
    audit: bool,
    simd: Option<Level>,
    bitpix: i32,
    restore: bool,
    tile: usize,
    single: bool,
    gram_operator: Option<(usize, f64)>,
    plan_reuse: bool,
    /// `-reorder` and `-temp-dir` (research/gemclean-memory2.md).
    reorder: bool,
    temp_dir: Option<PathBuf>,
    beam_no_w: bool,
    beam_band: bool,
    lazy_bounds: bool,
    stop_tolerance: f64,
    /// `-fast-subminor` (issue #541): radler's sub-minor candidate set.
    fast_subminor: bool,
    /// `-stale-rule` was given.
    stale_given: bool,
    /// `-radler-residual` (issue #541): the dual continued loop from radler's residual.
    radler_residual: bool,
    memory_report: bool,
    /// `-memory-limit` in GiB (research/gemclean-memlimit.md).
    memory_limit: Option<f64>,
    channels_out: usize,
    /// `-doppler-factors`, `-doppler-grid`, `-doppler-mode` (issue #226):
    /// the factor file and grid as given, the spec once the file is read,
    /// and the MS row numbers of the rows read.
    doppler_factors: Option<PathBuf>,
    doppler_grid: Option<(f64, f64, usize)>,
    doppler_mode: Option<doppler::Mode>,
    doppler: Option<doppler::Spec>,
    doppler_rows: Vec<u64>,
    join_channels: bool,
    fit_spectral_pol: Option<usize>,
    channel_range: Option<(usize, usize)>,
    average_channels: usize,
    /// `-average-channels-max-loss` (research/gate3c-averaging.md).
    average_channels_max_loss: Option<f64>,
    mf_weighting: Option<bool>,
    pols: Vec<Pol>,
    join_pols: bool,
    predict: bool,
    update_model: bool,
    model_column: String,
    /// `-start-model` (research/selfcal-warm-start.md): the prefix, and the
    /// images per output channel in the gridder's layout (read in
    /// `run_parsed`, once the phase centre is known).
    start_model: Option<String>,
    start_images: Vec<Vec<f64>>,
    /// `CRVAL3` of each start image, when it has one.
    start_frequencies: Vec<Option<f64>>,
    /// `-save-masks`, and the phase centre the masks file carries (known
    /// once the data are read).
    save_masks: bool,
    phase_dir: (f64, f64),
    scans: Vec<i32>,
    unit_weights: bool,
    multiscale: Option<MultiscaleSettings>,
    /// Task G4: tapers and uv cuts of the weights, the |uvw| row range,
    /// the masks (the FITS file is read in `run`).
    tapers: UvTapers,
    /// WSClean's `-padding`: the weight grid's size over the image size
    /// (default 1.2); gemclean pads no image.
    padding: f64,
    /// `-super-weight` and `-weighting-rank-filter[-size]`.
    grid_options: GridOptions,
    min_uvw_m: f64,
    max_uvw_m: f64,
    fits_mask: Option<PathBuf>,
    fits_after_auto: bool,
    auto_mask: Option<AutoMask>,
    masking: Masking,
    /// The header cards from the MS and the command line
    /// ([`observation_cards`]), known once the data column is.
    obs_cards: Vec<Card>,
}

/// An angle with WSClean's units, in radians, a plain number in arcseconds
/// (`Angle::Parse(..., kArcseconds)`, as `-taper-gaussian` reads it).
fn parse_angle_asec(s: &str) -> Result<f64, String> {
    match s.trim().parse::<f64>() {
        Ok(v) => Ok((v / 3600.0).to_radians()),
        Err(_) => parse_angle(s),
    }
}

/// An angle with WSClean's units, in radians (plain numbers are degrees).
fn parse_angle(s: &str) -> Result<f64, String> {
    let units = [
        ("mas", 1.0 / 3_600_000.0),
        ("masec", 1.0 / 3_600_000.0),
        ("asec", 1.0 / 3600.0),
        ("arcsec", 1.0 / 3600.0),
        ("amin", 1.0 / 60.0),
        ("arcmin", 1.0 / 60.0),
        ("deg", 1.0),
    ];
    let mut best: Option<(&str, f64)> = None;
    for (suffix, factor) in units {
        if s.ends_with(suffix) && best.is_none_or(|(b, _)| suffix.len() > b.len()) {
            best = Some((suffix, factor));
        }
    }
    let (number, factor) = match best {
        Some((suffix, factor)) => (&s[..s.len() - suffix.len()], factor),
        None => (s, 1.0),
    };
    let v: f64 = number
        .trim()
        .parse()
        .map_err(|_| format!("cannot read the angle {s:?}"))?;
    Ok((v * factor).to_radians())
}

/// `-doppler-*` (issue #226): both or neither of the factors and the grid,
/// the refused combinations, and `-channels-out` set to the grid's channels.
fn doppler_options(a: &mut Args) -> Result<(), String> {
    let Some((start, width, n)) = a.doppler_grid else {
        if a.doppler_factors.is_some() || a.doppler_mode.is_some() {
            return Err("-doppler-factors and -doppler-mode need -doppler-grid".into());
        }
        return Ok(());
    };
    if a.doppler_factors.is_none() {
        return Err("-doppler-grid needs -doppler-factors".into());
    }
    if !(start > 0.0 && start.is_finite() && width > 0.0 && width.is_finite()) || n < 2 {
        return Err("-doppler-grid: start and width must be positive (Hz) and n at least 2".into());
    }
    let refused = [
        (a.ms_list.len() > 1, "several MS"),
        (a.pols != [Pol::I], "a -pol other than I"),
        (a.channel_range.is_some(), "-channel-range"),
        (a.average_channels > 1, "-average-channels"),
        (a.channels_out != 1, "-channels-out (the grid sets it)"),
        (a.start_model.is_some(), "-start-model"),
        (a.predict, "-predict"),
        (a.replay, "-replay"),
        (a.replay_dump.is_some(), "-replay-dump"),
        (
            a.update_model,
            "the model column update (add -no-update-model-required)",
        ),
    ];
    if let Some((_, what)) = refused.iter().find(|(on, _)| *on) {
        return Err(format!(
            "-doppler-factors does not take {what} (issue #226)"
        ));
    }
    a.channels_out = n;
    Ok(())
}

fn parse_args(raw: &[String]) -> Result<Args, String> {
    // -single or -double; otherwise single precision for an accuracy of 1e-5
    // or coarser (task G7, research/g7-defaults.md).
    let mut precision: Option<bool> = None;
    let mut reorder: Option<bool> = None;
    let mut a = Args {
        ms: PathBuf::new(),
        ms_list: Vec::new(),
        replay: false,
        replay_dump: None,
        name: "gemclean".into(),
        size: 0,
        scale: 0.0,
        weight: WeightClass::Uniform,
        niter: 0,
        gain: 0.1,
        mgain: 0.95,
        mgain_misfit: 0.8,
        cycle_stop: CycleStop::MeasuredStale {
            rho: 1.0,
            g: 0.95,
            floor: 0.01,
        },
        stop_samples: 0,
        stop_bound: BoundKind::Envelope,
        nmiter: 20,
        threshold: 0.0,
        auto_threshold: None,
        patch: 64,
        theta: 0.5,
        drift: 0.1,
        tau_min: 0.5,
        resync_every: 2000,
        data_column: None,
        apply_gains: None,
        field: 0,
        threads: None,
        epsilon: 1e-4,
        wgridding: true,
        floor_iterations: 0,
        audit: false,
        simd: None,
        bitpix: -32,
        restore: true,
        tile: 64,
        single: false,
        gram_operator: None,
        plan_reuse: true,
        reorder: false,
        temp_dir: None,
        beam_no_w: false,
        beam_band: false,
        lazy_bounds: true,
        stop_tolerance: 0.0,
        fast_subminor: false,
        stale_given: false,
        radler_residual: false,
        memory_report: false,
        memory_limit: None,
        channels_out: 1,
        doppler_factors: None,
        doppler_grid: None,
        doppler_mode: None,
        doppler: None,
        doppler_rows: Vec::new(),
        join_channels: false,
        fit_spectral_pol: None,
        channel_range: None,
        average_channels: 1,
        average_channels_max_loss: None,
        mf_weighting: None,
        pols: vec![Pol::I],
        join_pols: false,
        predict: false,
        update_model: true,
        model_column: "MODEL_DATA".into(),
        start_model: None,
        start_images: Vec::new(),
        start_frequencies: Vec::new(),
        save_masks: false,
        phase_dir: (0.0, 0.0),
        scans: Vec::new(),
        unit_weights: false,
        multiscale: None,
        tapers: UvTapers::default(),
        padding: input::DEFAULT_PADDING,
        grid_options: GridOptions::default(),
        min_uvw_m: 0.0,
        max_uvw_m: 0.0,
        fits_mask: None,
        fits_after_auto: false,
        auto_mask: None,
        masking: Masking::default(),
        obs_cards: Vec::new(),
    };
    let (mut am_sigma, mut am_abs, mut am_nmiter) = (None::<f64>, None::<f64>, 2usize);
    let mut major_single = false;
    // f32 transforms in the minor loop unless -multiscale-double
    // (research/speed-research-2.md, 4e).
    let mut ms = MultiscaleSettings {
        single: true,
        ..MultiscaleSettings::default()
    };
    let (mut ms_on, mut ms_option) = (false, None::<&str>);
    let (mut size_given, mut scale_given) = (false, false);
    let mut i = 0;
    let mut positional = Vec::new();
    let (mut mgain_given, mut misfit_given, mut to_threshold) = (false, false, false);
    let (mut certified, mut kappa) = (false, 0.5);
    let mut stale_rho: Option<f64> = None;
    let mut stop_tolerance: Option<f64> = None;
    let mut floor = 0.01;
    let value = |i: &mut usize| -> Result<String, String> {
        *i += 1;
        raw.get(*i)
            .cloned()
            .ok_or_else(|| format!("{} needs a value", raw[*i - 1]))
    };
    fn number<T: std::str::FromStr>(flag: &str, s: String) -> Result<T, String> {
        s.parse().map_err(|_| format!("{flag}: cannot read {s:?}"))
    }
    // WSClean's `ParseDouble(..., 0.0, ...)`: finite and not below zero.
    fn non_negative(flag: &str, s: String) -> Result<f64, String> {
        let v: f64 = number(flag, s)?;
        if !v.is_finite() || v < 0.0 {
            return Err(format!(
                "Parameter value for {flag} was {v} but is not allowed to be smaller than 0"
            ));
        }
        Ok(v)
    }
    while i < raw.len() {
        let flag = raw[i].as_str();
        match flag {
            "-h" | "-help" | "--help" => return Err(usage()),
            "-name" => a.name = value(&mut i)?,
            "-size" => {
                let w: usize = number(flag, value(&mut i)?)?;
                let h: usize = number(flag, value(&mut i)?)?;
                if w != h {
                    return Err("gemclean images square fields: -size W H needs W = H".into());
                }
                a.size = w;
                size_given = true;
            }
            "-scale" => {
                a.scale = parse_angle(&value(&mut i)?)?;
                scale_given = true;
            }
            "-weight" => {
                a.weight = match value(&mut i)?.as_str() {
                    "natural" => WeightClass::Natural,
                    "uniform" => WeightClass::Uniform,
                    "briggs" => WeightClass::Briggs(number(flag, value(&mut i)?)?),
                    other => return Err(format!("-weight: unknown mode {other}")),
                }
            }
            "-niter" => a.niter = number(flag, value(&mut i)?)?,
            "-gain" => a.gain = number(flag, value(&mut i)?)?,
            "-mgain" => {
                a.mgain = number(flag, value(&mut i)?)?;
                mgain_given = true;
            }
            "-mgain-misfit" => {
                a.mgain_misfit = number(flag, value(&mut i)?)?;
                misfit_given = true;
            }
            "-stale-rule" => stale_rho = Some(number(flag, value(&mut i)?)?),
            "-stale-floor" => floor = number(flag, value(&mut i)?)?,
            "-stop-tolerance" => stop_tolerance = Some(number(flag, value(&mut i)?)?),
            "-minor-to-threshold" => to_threshold = true,
            "-stop-rule" => match value(&mut i)?.as_str() {
                "certified" => certified = true,
                other => return Err(format!("-stop-rule: unknown rule {other}")),
            },
            "-stop-rule-kappa" => kappa = number(flag, value(&mut i)?)?,
            "-stop-rule-samples" => a.stop_samples = number(flag, value(&mut i)?)?,
            "-stop-rule-bound" => {
                a.stop_bound = match value(&mut i)?.as_str() {
                    "envelope" => BoundKind::Envelope,
                    "radial" => BoundKind::Radial,
                    other => return Err(format!("-stop-rule-bound: unknown kind {other}")),
                }
            }
            "-nmiter" => a.nmiter = number(flag, value(&mut i)?)?,
            // A NaN threshold never stops the minor cycle; finite and not below
            // zero, as -auto-mask (research/correctness-audit-2026-11-13.md).
            "-threshold" | "-abs-threshold" => a.threshold = non_negative(flag, value(&mut i)?)?,
            "-auto-threshold" => a.auto_threshold = Some(non_negative(flag, value(&mut i)?)?),
            "-patch" => a.patch = number(flag, value(&mut i)?)?,
            "-theta" => a.theta = number(flag, value(&mut i)?)?,
            "-drift" => a.drift = number(flag, value(&mut i)?)?,
            "-tau-min" => a.tau_min = number(flag, value(&mut i)?)?,
            "-resync-every" => a.resync_every = number(flag, value(&mut i)?)?,
            "-data-column" => a.data_column = Some(value(&mut i)?),
            "-apply-diagonal-gains" => a.apply_gains = Some(PathBuf::from(value(&mut i)?)),
            "-field" => a.field = number(flag, value(&mut i)?)?,
            "-j" => a.threads = Some(number(flag, value(&mut i)?)?),
            "-wgridder-accuracy" => a.epsilon = number(flag, value(&mut i)?)?,
            "-no-wgridding" => a.wgridding = false,
            "-floor-iterations" => a.floor_iterations = number(flag, value(&mut i)?)?,
            "-audit" => a.audit = true,
            "-simd" => {
                a.simd = Some(match value(&mut i)?.as_str() {
                    "scalar" => Level::Scalar,
                    "avx2" => Level::Avx2,
                    "avx512" => Level::Avx512,
                    other => return Err(format!("-simd: unknown level {other}")),
                })
            }
            "-bitpix" => {
                a.bitpix = match value(&mut i)?.as_str() {
                    "32" | "-32" => -32,
                    "64" | "-64" => -64,
                    other => return Err(format!("-bitpix: {other} is not 32 or 64")),
                }
            }
            "-no-restore" => a.restore = false,
            "-memory-report" => a.memory_report = true,
            "-memory-limit" => {
                let v: f64 = number(flag, value(&mut i)?)?;
                if !(v > 0.0 && v.is_finite()) {
                    return Err(format!(
                        "-memory-limit: {v} is not a positive number of GiB"
                    ));
                }
                a.memory_limit = Some(v);
            }
            "-tile" => a.tile = number(flag, value(&mut i)?)?,
            "-eager-tiles" => a.lazy_bounds = false,
            "-single" => precision = Some(true),
            "-double" => precision = Some(false),
            "-gram-operator" => {
                let v = value(&mut i)?;
                let (s, t) = v.split_once(',').ok_or("-gram-operator takes S,THETA")?;
                a.gram_operator =
                    Some((number(flag, s.to_string())?, number(flag, t.to_string())?));
            }
            "-no-plan-reuse" => a.plan_reuse = false,
            "-reorder" => reorder = Some(true),
            "-no-reorder" => reorder = Some(false),
            "-temp-dir" => a.temp_dir = Some(PathBuf::from(value(&mut i)?)),
            "-beam-no-w" => a.beam_no_w = true,
            "-beam-band" => a.beam_band = true,
            "-channels-out" => a.channels_out = number(flag, value(&mut i)?)?,
            "-doppler-factors" => a.doppler_factors = Some(PathBuf::from(value(&mut i)?)),
            "-doppler-grid" => {
                let start: f64 = number(flag, value(&mut i)?)?;
                let width: f64 = number(flag, value(&mut i)?)?;
                let n: usize = number(flag, value(&mut i)?)?;
                a.doppler_grid = Some((start, width, n));
            }
            "-doppler-mode" => {
                a.doppler_mode = Some(match value(&mut i)?.as_str() {
                    "bin" => doppler::Mode::Bin,
                    "split" => doppler::Mode::Split,
                    other => return Err(format!("-doppler-mode: {other} is not bin or split")),
                })
            }
            "-join-channels" => a.join_channels = true,
            "-fit-spectral-pol" => a.fit_spectral_pol = Some(number(flag, value(&mut i)?)?),
            "-channel-range" => {
                let start: usize = number(flag, value(&mut i)?)?;
                let end: usize = number(flag, value(&mut i)?)?;
                a.channel_range = Some((start, end));
            }
            "-average-channels" => a.average_channels = number(flag, value(&mut i)?)?,
            "-average-channels-max-loss" => {
                a.average_channels_max_loss = Some(number(flag, value(&mut i)?)?)
            }
            "-mf-weighting" => a.mf_weighting = Some(true),
            "-no-mf-weighting" => a.mf_weighting = Some(false),
            "-pol" => a.pols = stokes::parse_list(&value(&mut i)?)?,
            "-join-polarizations" => a.join_pols = true,
            "-scans" => {
                let v = value(&mut i)?;
                a.scans = v
                    .split(',')
                    .map(|x| number::<i32>(flag, x.trim().to_string()))
                    .collect::<Result<_, _>>()?;
                if a.scans.is_empty() {
                    return Err("-scans needs at least one scan number".into());
                }
            }
            "-unit-weights" => a.unit_weights = true,
            "-predict" => a.predict = true,
            "-replay" => a.replay = true,
            "-replay-dump" => a.replay_dump = Some(PathBuf::from(value(&mut i)?)),
            "-update-model-required" => a.update_model = true,
            "-no-update-model-required" => a.update_model = false,
            "-model-column" => a.model_column = value(&mut i)?,
            "-start-model" => a.start_model = Some(value(&mut i)?),
            "-save-masks" => a.save_masks = true,
            "-padding" => {
                let p: f64 = number(flag, value(&mut i)?)?;
                if !(p.is_finite() && p >= 1.0) {
                    return Err(format!("-padding must be at least 1, got {p}"));
                }
                a.padding = p;
            }
            "-taper-gaussian" => a.tapers.gaussian_beam = parse_angle_asec(&value(&mut i)?)?,
            "-super-weight" => {
                let v: f64 = number(flag, value(&mut i)?)?;
                if !(v.is_finite() && v > 0.0) {
                    return Err(format!("{flag}: the factor must be above 0, not {v}"));
                }
                a.grid_options.super_weight = v;
            }
            "-weighting-rank-filter" => {
                a.grid_options.rank_filter_level = non_negative(flag, value(&mut i)?)?
            }
            "-weighting-rank-filter-size" => {
                let v: usize = number(flag, value(&mut i)?)?;
                if v == 0 {
                    return Err(format!("{flag}: the window must be at least 1 cell"));
                }
                a.grid_options.rank_filter_size = v;
            }
            "-taper-tukey" => a.tapers.tukey = non_negative(flag, value(&mut i)?)?,
            "-taper-inner-tukey" => a.tapers.inner_tukey = non_negative(flag, value(&mut i)?)?,
            "-taper-edge" => a.tapers.edge = non_negative(flag, value(&mut i)?)?,
            "-taper-edge-tukey" => a.tapers.edge_tukey = non_negative(flag, value(&mut i)?)?,
            "-minuv-l" => a.tapers.min_uv_l = non_negative(flag, value(&mut i)?)?,
            "-maxuv-l" => a.tapers.max_uv_l = non_negative(flag, value(&mut i)?)?,
            "-minuvw-m" => a.min_uvw_m = non_negative(flag, value(&mut i)?)?,
            "-maxuvw-m" => a.max_uvw_m = non_negative(flag, value(&mut i)?)?,
            "-fits-mask" => a.fits_mask = Some(PathBuf::from(value(&mut i)?)),
            "-fits-mask-after-auto" => a.fits_after_auto = true,
            "-auto-mask" => am_sigma = Some(non_negative(flag, value(&mut i)?)?),
            "-abs-auto-mask" => am_abs = Some(non_negative(flag, value(&mut i)?)?),
            "-auto-mask-nmiter" => am_nmiter = number(flag, value(&mut i)?)?,
            "-major-iteration-mode" => {
                major_single = match value(&mut i)?.as_str() {
                    "dual" => false,
                    "single" => true,
                    v => {
                        return Err(format!(
                            "-major-iteration-mode {v} is not implemented: radler's dual \
                             (the default) and single only (research/g4-masks.md, \
                             research/major-single-541.md)"
                        ));
                    }
                };
            }
            "-multiscale" => ms_on = true,
            "-fast-subminor" => a.fast_subminor = true,
            "-no-fast-subminor" => a.fast_subminor = false,
            "-radler-residual" => a.radler_residual = true,
            "-multiscale-scales" => {
                let v = value(&mut i)?;
                ms.scales = v
                    .split(',')
                    .map(|s| number(flag, s.trim().to_string()))
                    .collect::<Result<Vec<f64>, String>>()?;
                ms_option = Some(flag);
            }
            "-multiscale-max-scales" => {
                ms.max_scales = number(flag, value(&mut i)?)?;
                ms_option = Some(flag);
            }
            "-multiscale-scale-bias" => {
                ms.scale_bias = number(flag, value(&mut i)?)?;
                ms_option = Some(flag);
            }
            "-multiscale-gain" => {
                ms.sub_minor_gain = number(flag, value(&mut i)?)?;
                ms_option = Some(flag);
            }
            "-multiscale-cache-gb" => {
                let gib: f64 = number(flag, value(&mut i)?)?;
                if !(gib > 0.0 && gib.is_finite()) {
                    return Err("-multiscale-cache-gb must be positive".into());
                }
                ms.cache = Some((gib * memlimit::GIB) as usize);
                ms_option = Some(flag);
            }
            "-fits-mask-scales" => {
                ms.mask_bounds_scales = true;
                ms_option = Some(flag);
            }
            "-multiscale-single" => {
                ms.single = true;
                ms_option = Some(flag);
            }
            "-multiscale-double" => {
                ms.single = false;
                ms_option = Some(flag);
            }
            "-multiscale-trace" => {
                ms.trace = Some(value(&mut i)?.into());
                ms_option = Some(flag);
            }
            "-multiscale-fourier-resync" => {
                ms.fourier_resync = multiscale::FourierResync::On;
                ms_option = Some(flag);
            }
            "-no-multiscale-fourier-resync" => {
                ms.fourier_resync = multiscale::FourierResync::Off;
                ms_option = Some(flag);
            }
            "-minor-psf" => {
                return Err(
                    "-minor-psf was removed: with n a deep clean without a mask could diverge \
                     (research/minor-psf-158.md). Leave the option out; the exact 2n PSF is \
                     always used"
                        .into(),
                );
            }
            "-multiscale-shape" => {
                ms.shape = match value(&mut i)?.as_str() {
                    "tapered-quadratic" => multiscale::Shape::TaperedQuadratic,
                    "gaussian" => multiscale::Shape::Gaussian,
                    other => return Err(format!("-multiscale-shape: unknown shape {other}")),
                };
                ms_option = Some(flag);
            }
            "-no-negative" => {
                ms.allow_negative = false;
                ms_option = Some(flag);
            }
            "-no-negative-from-scale" => {
                ms.positive_from = Some(multiscale::ScaleBound::parse(&value(&mut i)?)?);
                ms_option = Some(flag);
            }
            s if not_implemented(s).is_some() => {
                return Err(not_implemented(s).unwrap_or_default());
            }
            s if s.starts_with('-') && s.len() > 1 => {
                return Err(format!("unknown option {s}\n\n{}", usage()));
            }
            _ => positional.push(raw[i].clone()),
        }
        i += 1;
    }
    // The rule does not depend on the order of the flags.
    a.stale_given = stale_rho.is_some();
    a.cycle_stop = if certified {
        CycleStop::Certified { kappa }
    } else if to_threshold {
        CycleStop::Threshold
    } else if misfit_given {
        CycleStop::MisfitFraction
    } else if let Some(rho) = stale_rho {
        CycleStop::MeasuredStale {
            rho,
            g: a.mgain,
            floor,
        }
    } else if mgain_given {
        CycleStop::PeakFraction(a.mgain)
    } else {
        CycleStop::MeasuredStale {
            rho: 1.0,
            g: a.mgain,
            floor,
        }
    };
    match positional.as_slice() {
        [] => {
            return Err(format!("a Measurement Set is needed\n\n{}", usage()));
        }
        [ms] => a.ms = PathBuf::from(ms),
        several => {
            // Issue #135: read as one (input::ConcatSource), under a name
            // that is no path on disk, so nothing reads one MS by mistake.
            if a.replay {
                return Err("-replay takes one dump, not several inputs".into());
            }
            a.ms = PathBuf::from(format!("concat:{}", several.join(",")));
        }
    }
    a.ms_list = positional.iter().map(PathBuf::from).collect();
    // -predict takes the size and scale from the model images (and checks
    // them against -size and -scale when given).
    if (size_given || !a.predict) && (a.size < 2 || !a.size.is_multiple_of(2)) {
        return Err("-size must be an even number of pixels".into());
    }
    if (scale_given || !a.predict) && !(a.scale > 0.0 && a.scale.is_finite()) {
        return Err("-scale must be positive and finite".into());
    }
    doppler_options(&mut a)?;
    if a.channels_out == 0 || a.average_channels == 0 {
        return Err("-channels-out and -average-channels must be at least 1".into());
    }
    if let Some(f) = a.average_channels_max_loss
        && !(f > 0.0 && f < 1.0)
    {
        return Err("-average-channels-max-loss must be above 0 and below 1".into());
    }
    if let Some(terms) = a.fit_spectral_pol {
        if terms == 0 {
            return Err("-fit-spectral-pol needs at least one term".into());
        }
        if !a.join_channels || a.channels_out < 2 {
            return Err(
                "-fit-spectral-pol needs -join-channels and -channels-out of 2 or more".into(),
            );
        }
    }
    if a.channels_out > 1
        && (matches!(a.cycle_stop, CycleStop::Certified { .. })
            || a.gram_operator.is_some()
            || a.floor_iterations > 0
            || a.audit)
    {
        return Err(
            "-channels-out takes neither -stop-rule certified, -gram-operator,              -floor-iterations nor -audit (research/g3-spectral.md)"
                .into(),
        );
    }
    if a.pols != [Pol::I] && (a.predict || a.update_model) {
        return Err(
            "MODEL_DATA (-predict, and the model update after imaging) is written for Stokes I \
             only; a model of other polarisations is a follow-up of research/g9-stokes.md, not \
             implemented: add -no-update-model-required"
                .into(),
        );
    }
    if (a.predict || a.update_model)
        && let Some(e) = model_column_error(&a.model_column, a.data_column.as_deref())
    {
        return Err(e);
    }
    if a.start_model.is_some() {
        // Each of these reads the residual of an empty model as the dirty
        // image, or deconvolves without the visibilities.
        let with = [
            (a.predict, "-predict"),
            (a.replay, "-replay"),
            (a.replay_dump.is_some(), "-replay-dump"),
            (a.pols != [Pol::I], "a -pol other than I"),
            (
                matches!(a.cycle_stop, CycleStop::Certified { .. }),
                "-stop-rule certified",
            ),
            (a.gram_operator.is_some(), "-gram-operator"),
            (a.floor_iterations > 0, "-floor-iterations"),
            (a.audit, "-audit"),
        ];
        if let Some((_, what)) = with.iter().find(|(on, _)| *on) {
            return Err(format!(
                "-start-model is not implemented with {what} (research/selfcal-warm-start.md)"
            ));
        }
    }
    if a.join_pols && a.pols.len() < 2 {
        return Err(
            "Joined/linked polarization deconvolution requested, but only one polarization is \
             being imaged. Specify multiple polarizations, or do not request to join the \
             polarizations."
                .into(),
        );
    }
    if a.pols.len() > 1
        && (matches!(a.cycle_stop, CycleStop::Certified { .. })
            || a.gram_operator.is_some()
            || a.floor_iterations > 0
            || a.audit)
    {
        return Err(
            "several polarisations take neither -stop-rule certified, -gram-operator, \
             -floor-iterations nor -audit (research/g9-stokes.md)"
                .into(),
        );
    }
    if ms_on && a.pols.len() > 1 {
        return Err(
            "-multiscale with several polarisations is not implemented (a follow-up of \
             research/g9-stokes.md, section 12); image one polarisation at a time"
                .into(),
        );
    }
    if am_sigma.is_some() || am_abs.is_some() {
        if a.auto_threshold.zip(am_sigma).is_some_and(|(t, m)| t >= m) {
            return Err("The auto-masking threshold was smaller or equal to the \
                 auto-threshold. This does not make sense. Did you accidentally reverse \
                 the auto-mask and auto-threshold values?"
                .into());
        }
        gemclean::auto_mask_mgain(a.cycle_stop)?;
        a.auto_mask = Some(AutoMask {
            sigma: am_sigma,
            absolute: am_abs,
            nmiter: am_nmiter,
            single: major_single,
        });
    }
    if a.save_masks {
        let why = if a.auto_mask.is_none() {
            Some("needs -auto-mask or -abs-auto-mask")
        } else if a.pols.len() > 1 {
            Some("is not implemented with several polarisations")
        } else if a.channels_out > 1 && !a.join_channels {
            Some("needs -join-channels with -channels-out above 1 (one set of masks)")
        } else if a.predict || a.replay {
            Some("does not go with -predict or -replay")
        } else {
            None
        };
        if let Some(why) = why {
            return Err(format!(
                "-save-masks {why} (research/selfcal-warm-start.md)"
            ));
        }
    }
    // Masks on several polarisations need them joined (radler's mask acts on
    // the joined set's integrated residual; research/e2b-misses.md, arm A5).
    if (a.auto_mask.is_some() || a.fits_mask.is_some())
        && ((a.pols.len() > 1 && (!a.join_pols || a.fits_mask.is_some()))
            || a.gram_operator.is_some()
            || a.audit
            || matches!(a.cycle_stop, CycleStop::Certified { .. }))
    {
        return Err(
            "-fits-mask takes one polarisation, -auto-mask one or joined polarisations \
             (-join-polarizations), and neither takes -gram-operator, -audit or -stop-rule \
             certified (research/g4-masks.md)"
                .into(),
        );
    }
    // research/stop28-default.md: 0.02 by default where the tolerance applies;
    // the loops with their own stop keep 0 and refuse an explicit nonzero value.
    let own_stop = a.auto_mask.is_some() || ms_on || a.join_channels || a.join_pols;
    a.stop_tolerance = match stop_tolerance {
        Some(e) => e,
        None if own_stop => 0.0,
        None => DEFAULT_STOP_TOLERANCE,
    };
    if !(a.stop_tolerance >= 0.0 && a.stop_tolerance.is_finite()) {
        return Err("-stop-tolerance must be a finite number of at least 0".into());
    }
    if a.stop_tolerance > 0.0 && own_stop {
        return Err(
            "-stop-tolerance takes neither -auto-mask, -multiscale, -join-channels nor -join-polarizations: those loops have their own stop (research/gemclean-stop28.md)"
                .into(),
        );
    }
    if let Some(flag) = ms_option.filter(|_| !ms_on) {
        return Err(format!("{flag} needs -multiscale"));
    }
    if a.radler_residual
        && (ms_on || a.auto_mask.is_none() || a.auto_mask.as_ref().is_some_and(|m| m.single))
    {
        return Err(
            "-radler-residual needs -auto-mask or -abs-auto-mask in dual mode, without \
             -multiscale (research/dual-gap-541.md)"
                .into(),
        );
    }
    if a.fast_subminor && ms_on {
        return Err(
            "-fast-subminor is for the Högbom loop: -multiscale has its own sub-minor \
             loop (-no-multiscale-fast-subminor)"
                .into(),
        );
    }
    if a.fast_subminor
        && !matches!(
            a.cycle_stop,
            CycleStop::PeakFraction(_) | CycleStop::Threshold
        )
    {
        return Err(
            "-fast-subminor needs -mgain or -minor-to-threshold: radler's candidate set \
             is defined on the peak fraction (research/major-single-541.md, section 6)"
                .into(),
        );
    }
    if a.fits_after_auto && (a.fits_mask.is_none() || a.auto_mask.is_none()) {
        return Err(
            "-fits-mask-after-auto needs -fits-mask and -auto-mask or -abs-auto-mask (#551)".into(),
        );
    }
    if ms_on {
        if matches!(
            a.cycle_stop,
            CycleStop::Certified { .. } | CycleStop::MisfitFraction
        ) || a.gram_operator.is_some()
            || a.floor_iterations > 0
            || a.audit
        {
            return Err(
                "-multiscale takes neither -stop-rule certified, -mgain-misfit, -gram-operator, \
                 -floor-iterations nor -audit (research/g5-multiscale.md)"
                    .into(),
            );
        }
        let valid = ms.sub_minor_gain > 0.0 && ms.sub_minor_gain <= 1.0 && ms.scale_bias > 0.0;
        if !valid {
            return Err(
                "-multiscale-gain must be in (0, 1] and -multiscale-scale-bias positive".into(),
            );
        }
        a.multiscale = Some(ms);
    }
    a.single = precision.unwrap_or(a.epsilon >= 1e-5);
    // -reorder is the default with joined polarisations
    // (research/gemclean-memory3.md, section 6); -no-reorder switches it off.
    a.reorder = reorder.unwrap_or(a.pols.len() > 1 && a.join_pols);
    Ok(a)
}

/// The header cards WSClean 3.7 writes from the MS and the command line
/// that the WCS and counter cards do not cover: `TELESCOP`, `OBSERVER`,
/// `OBJECT`, `DATE-OBS` (and `MJD-OBS`), `RADESYS`, `WSCFIELD`, `WSCWEIGH`,
/// `WSCGAIN` and `WSCMGAIN`. An entry the input does not give is left out,
/// as WSClean leaves it out. Two WSClean keys are not written, so that the
/// same image keeps the same bytes: `HISTORY` (the command line, with
/// `-name` and the MS path) and `WSCDATAC` (the column read: the selfcal
/// round's gains applied at read from DATA give the image of the corrected
/// column, byte for byte; tests/test_p9_selfcal_apply.py).
fn observation_cards(args: &Args) -> Vec<Card> {
    // FITS strings are ASCII and at most 68 characters on one card.
    let text = |v: &str| {
        let s: String = v
            .chars()
            .map(|c| {
                if c.is_ascii() && !c.is_ascii_control() {
                    c
                } else {
                    '?'
                }
            })
            .take(68)
            .collect();
        Value::Str(s)
    };
    let info = input::observation_info(&args.ms, args.field, 0);
    let mut c = Vec::new();
    if let Some(t) = &info.telescope {
        c.push(card("TELESCOP", text(t), ""));
    }
    if let Some(o) = &info.observer {
        c.push(card("OBSERVER", text(o), ""));
    }
    if let Some(o) = &info.object {
        c.push(card("OBJECT", text(o), ""));
    }
    if let Some(r) = info.radesys {
        c.push(card("RADESYS", text(r), "frame of the MS PHASE_DIR"));
    }
    // Issue #525: the frequency axis's frame, from MEAS_FREQ_REF; it
    // replaces the WCS cards' TOPOCENT (`fits::write` keeps one card per
    // key), so a topocentric MS gives the same bytes as before.
    if let Some(f) = info.specsys.filter(|f| *f != "TOPOCENT") {
        c.push(card("SPECSYS", text(f), ""));
    }
    if let Some(t) = info.start_time {
        c.push(card(
            "DATE-OBS",
            text(&fits::date_obs(t)),
            "first TIME of the MS",
        ));
        c.push(card("MJD-OBS", Value::Float(t / 86_400.0), ""));
    }
    let weigh = match args.weight {
        WeightClass::Natural => "natural".to_string(),
        WeightClass::Uniform => "uniform".to_string(),
        WeightClass::Briggs(r) => format!("Briggs'({r})"),
    };
    c.extend([
        card("WSCFIELD", Value::Float(args.field as f64), ""),
        card("WSCWEIGH", text(&weigh), ""),
        card("WSCGAIN", Value::Float(args.gain), ""),
        card("WSCMGAIN", Value::Float(args.mgain), ""),
    ]);
    c
}

fn write_image(
    path: &Path,
    n: usize,
    grid: &[f64],
    bitpix: i32,
    base: &[Card],
    extra: &[Card],
) -> Result<(), String> {
    let mut cards = base.to_vec();
    cards.extend_from_slice(extra);
    fits::write_grid(path, n, grid, bitpix, &cards)
}

/// The beam, the fitted restoring beam and the CLEAN run.
struct Cleaned {
    /// The PSF on the `n × n` image, cropped from the `2n` PSF.
    psf: Vec<f64>,
    beam: Beam,
    restoring: gemclean::RestoringBeam,
    outcome: gemclean::Outcome,
    floor_json: String,
    q_floor: Option<f64>,
    t_psf: f64,
    t_beam: f64,
    /// The multiscale part of the report (`-multiscale` only).
    multiscale: Option<String>,
}

/// The run's beam from its `2n` PSF: the multiscale loop only convolves with
/// it ([`Beam::convolving`]), the others need it whole.
fn make_beam(
    args: &Args,
    n: usize,
    psf2n: &[f64],
    patch: usize,
    columns: usize,
) -> Result<Beam, String> {
    if let Some(ms) = &args.multiscale {
        Beam::convolving_in(n, psf2n, patch, columns, ms.single)
    } else {
        Beam::from_double_band(n, psf2n, patch, columns)
    }
}

/// The gridder-precision-dependent part of the run.
fn deconvolve<T: Real + Send + Sync>(
    args: &Args,
    uvw: Vec<f64>,
    freq: &[f64],
    vis: Vec<Complex<f32>>,
    wgt: Vec<f64>,
    opts: Options,
) -> Result<Cleaned, String> {
    let n = args.size;
    let gram_operator = match args.gram_operator {
        Some((stencil, theta)) => {
            let t = Instant::now();
            let sum: f64 = wgt.iter().sum();
            let normalised: Vec<f64> = wgt.iter().map(|w| w / sum).collect();
            let ridge = 1e-3 * (args.epsilon * args.epsilon).max(1e-14);
            let expansion = WExpansion::new(stencil, theta, ridge)?;
            let op = GramOperator::<T>::new(
                &Options {
                    nx: n,
                    ny: n,
                    pixsize_x: args.scale,
                    pixsize_y: args.scale,
                    epsilon: args.epsilon,
                    ..opts
                },
                &uvw,
                freq,
                &normalised,
                &expansion,
                args.epsilon,
            )?;
            println!(
                "gram operator: {} nodes, stencil {}, theta {}, w {:.1}-{:.1}, n-1 range {:.3e}, expansion error {:.2e}, Lebesgue {:.2}, cube {:.2} GB, {:.1} s (grid {:.1} s, FFT {:.1} s)",
                op.stats.planes,
                op.stats.stencil,
                op.stats.theta,
                op.stats.wmin,
                op.stats.wmax,
                op.stats.x_range,
                op.stats.sup_error,
                op.stats.lebesgue,
                op.stats.cube_bytes as f64 / 1e9,
                t.elapsed().as_secs_f64(),
                op.stats.setup_grid_seconds,
                op.stats.setup_fft_seconds
            );
            Some(op)
        }
        None => None,
    };
    // The bound of the certified rule reads the same uvw and weights.
    let certified = matches!(args.cycle_stop, CycleStop::Certified { .. });
    if certified && (args.beam_no_w || gram_operator.is_some() || !args.wgridding) {
        return Err("-stop-rule certified needs the default beam and gridder".into());
    }
    let keep = certified.then(|| (uvw.clone(), wgt.clone()));
    // WSClean's theoretic beam: the start of the restoring-beam fit, and the
    // multiscale scales.
    let theoretic_raw = multiscale::theoretic_beam(&uvw, freq, &wgt, n, args.scale);
    let fit_estimate =
        gemclean::beam_fit_estimate(theoretic_raw, args.scale, args.tapers.gaussian_beam);
    let theoretic = args
        .multiscale
        .as_ref()
        .and(theoretic_raw)
        .map(|b| b.max(args.tapers.gaussian_beam));
    // The plan of the image grid is made after the 2n PSF, which does not use it.
    let measurement: GridMeasurement<T> = GridMeasurement::from_single_unprepared(
        uvw,
        freq.to_vec(),
        vis,
        wgt,
        n,
        args.scale,
        args.epsilon,
        opts,
    )?;
    memory::mark("measurement");
    let t = Instant::now();
    // With the operator and -beam-no-w the PSF needs no gridding pass of its own.
    let psf2n = match (&gram_operator, args.beam_no_w) {
        (Some(op), true) => op.psf_no_w.clone(),
        _ => measurement.psf_image_with(2 * n, args.wgridding && !args.beam_no_w)?,
    };
    let t_psf = t.elapsed().as_secs_f64();
    memory::mark("psf 2n");
    let measurement = if args.plan_reuse {
        measurement.prepare()?
    } else {
        measurement.without_plan_reuse()
    };
    memory::mark("plan");
    let t = Instant::now();
    let columns = if args.beam_band {
        measurement.band_columns(2 * n)
    } else {
        n + 1
    };
    let beam = make_beam(args, n, &psf2n, args.patch, columns)?;
    let t_beam = t.elapsed().as_secs_f64();
    let restoring = gemclean::fit_restoring_beam(n, &psf2n, fit_estimate);
    memory::mark("beam");
    let scale_deg = args.scale.to_degrees();
    println!(
        "beam: peak {:.12}, patch ±{}, f {:.4e} outside the patch; {} of {} spectrum columns, {:.2e} left out; restoring beam {:.3}\" × {:.3}\" PA {:.2}° ({} pixels fitted); PSF {:.2} s, FFT {:.2} s",
        beam.peak,
        beam.patch,
        beam.f,
        beam.columns().0,
        beam.columns().1,
        beam.dropped_rms(),
        restoring.major * scale_deg * 3600.0,
        restoring.minor * scale_deg * 3600.0,
        restoring.pa.to_degrees(),
        restoring.pixels,
        t_psf,
        t_beam
    );
    let mut floor_json = "null".to_string();
    let mut q_floor = None;
    if args.floor_iterations > 0 {
        let (dirty, _) = measurement.residual(&vec![0.0; n * n])?;
        let (floor, _) = misfit_floor(&measurement, &dirty, args.floor_iterations, 1e-12)?;
        println!(
            "Q_inf <= {:.6e} after {} CG iterations ({:.1} s)",
            floor.q_floor, floor.iterations, floor.seconds
        );
        q_floor = Some(floor.q_floor);
        floor_json = obj(&[
            ("q_floor", num(floor.q_floor)),
            ("iterations", floor.iterations.to_string()),
            ("relative_residual", num(floor.relative_residual)),
            ("seconds", num(floor.seconds)),
        ]);
    }
    // From here on only residuals read the measurement (the gram operator's
    // exact pass too), so only the active visibilities, sorted, are kept, as
    // on the channel and polarisation paths (research/selfcal-mem-34.md):
    // residuals keep their bits.
    let mut grid = if args.plan_reuse {
        measurement.compacted()?
    } else {
        measurement
    };
    // The plan holds the row coordinates; the measurement's own uvw is read
    // no more once compacted (issue #505, as #504 in the joined build).
    grid.drop_uvw();
    memory::mark("compacted");
    // -start-model: the residual is that of start + model from here on.
    let measurement = Started {
        inner: &grid,
        start: args.start_images.first().map(|m| &m[..]),
    };
    let settings = Settings {
        gain: args.gain,
        cycle_stop: args.cycle_stop,
        major_fraction: args.mgain_misfit,
        threshold: args.threshold,
        auto_threshold: args.auto_threshold,
        max_components: effective_niter(args),
        max_major: args.nmiter,
        theta: args.theta,
        drift: args.drift,
        tau_min: args.tau_min,
        resync_every: args.resync_every,
        audit: args.audit,
        level: args.simd.map(|l| l.min(kernels::level())),
        tile: args.tile,
        lazy_bounds: args.lazy_bounds,
        stop_tolerance: args.stop_tolerance,
        subminor_set: args.fast_subminor,
        radler_residual: args.radler_residual,
    };
    let stop_bound = match keep {
        Some((uvw, wgt)) => {
            let sum: f64 = wgt.iter().sum();
            let normalised: Vec<f64> = wgt.iter().map(|w| w / sum).collect();
            let table = StaleBound::compute(
                n,
                args.scale,
                &opts,
                &uvw,
                freq,
                &normalised,
                &psf2n,
                args.epsilon,
                args.stop_samples,
            )?;
            println!(
                "stop bound: {} gridder calls, {:.1} s; largest |E| {:.3e}; first samples below {:.2e} from the moment bound; w mean {:.1} rms {:.1} max {:.1}",
                table.sampling.calls(),
                table.seconds,
                table.delta(),
                table.sampling.h0,
                table.moments.m1,
                table.moments.m2.sqrt(),
                table.moments.max
            );
            Some(StopBound::new(&table, args.stop_bound)?)
        }
        None => None,
    };
    // Nothing reads the 2n PSF from here on but the PSF image written at the end.
    let mut psf = vec![0.0; n * n];
    for i in 0..n {
        for j in 0..n {
            psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
        }
    }
    let psf2n_bytes = bytes_of(&psf2n);
    drop(psf2n);
    let masking = args.masking.is_active().then_some(&args.masking);
    if let Some(ms) = &args.multiscale {
        let ms = &with_cache(ms, args.memory_limit, args.size, 1, || {
            grid.residual_grid_bytes()
        });
        let out = multiscale::run_multiscale_masked(
            &[(&measurement, &beam, &psf[..])],
            &[1.0],
            None,
            &settings,
            ms,
            theoretic.map_or(0.0, |b| b / args.scale),
            masking,
        )?;
        print_multiscale(&out, theoretic, 0);
        report_masking(args, &[out.joined.auto.as_ref()], &[&out.joined.integrated])?;
        if args.save_masks {
            save_masks(args, scale_masks(&out))?;
        }
        memory::mark("clean: end");
        memory::note("psf 2n image (freed before the run)", psf2n_bytes);
        memory::note("psf n x n crop", bytes_of(&psf));
        for (label, bytes) in grid.memory().into_iter().chain(beam.memory()) {
            memory::note(label, bytes);
        }
        return Ok(Cleaned {
            psf,
            beam,
            restoring,
            multiscale: Some(out.to_json(ms, theoretic)),
            outcome: out.joined.integrated,
            floor_json,
            q_floor,
            t_psf,
            t_beam,
        });
    }
    let outcome = match gram_operator {
        None if masking.is_some() => {
            let (o, auto) = gemclean::run_masked(
                &measurement,
                &beam,
                &settings,
                q_floor,
                stop_bound.as_ref(),
                masking,
            )?;
            report_masking(args, &[auto.as_ref()], &[&o])?;
            o
        }
        None => {
            gemclean::run_with_bound(&measurement, &beam, &settings, q_floor, stop_bound.as_ref())?
        }
        Some(op) => {
            let (dirty, q0) = measurement.residual(&vec![0.0; n * n])?;
            let gram = GramMeasurement::new(op, dirty, q0);
            let mut outcome = gemclean::run(&gram, &beam, &settings, q_floor)?;
            // The score of the run comes from the gridder, not from the operator.
            let t = Instant::now();
            let (exact, q_exact) = measurement.residual(&outcome.model)?;
            let gap = exact
                .iter()
                .zip(&outcome.residual)
                .map(|(a, b)| (a - b).abs())
                .fold(0.0, f64::max);
            println!(
                "gram operator: last residual against the gridder, L-inf {:.3e}; Q {:.10e} operator, {:.10e} gridder; exact pass {:.2} s; major cycles were {:.2} s",
                gap,
                outcome.q_final,
                q_exact,
                t.elapsed().as_secs_f64(),
                outcome.timings.major
            );
            outcome.residual = exact;
            outcome.q_final = q_exact;
            outcome
        }
    };
    memory::mark("clean: end");
    memory::note("psf 2n image (freed before the run)", psf2n_bytes);
    memory::note("psf n x n crop", bytes_of(&psf));
    for (label, bytes) in grid.memory().into_iter().chain(beam.memory()) {
        memory::note(label, bytes);
    }
    let image = n * n * std::mem::size_of::<f64>();
    memory::note("one n x n f64 image", image);
    if args.save_masks {
        save_masks(args, plain_masks(args, &[&outcome.model])?)?;
    }
    Ok(Cleaned {
        psf,
        beam,
        restoring,
        outcome,
        floor_json,
        q_floor,
        t_psf,
        t_beam,
        multiscale: None,
    })
}

/// Append to the existing summary so readers of the stop and Q/Q0 still
/// recognise it. Keep full precision for selfcal's summary.json.
fn budget_log(o: &gemclean::Outcome) -> String {
    if o.stop == StopReason::Threshold {
        return String::new();
    }
    format!(
        "; residual_peak_abs {:e} Jy, target_threshold {:e} Jy",
        o.residual_peak_abs(),
        o.target_threshold
    )
}

impl Args {
    /// Whether a smaller `-mgain` makes every cycle shallower. The other rules
    /// do not read it, and `-stale-rule` does so in the first cycle only.
    fn mgain_helps(&self) -> bool {
        match self.cycle_stop {
            CycleStop::PeakFraction(_) => true,
            CycleStop::MeasuredStale { .. } => !self.stale_given,
            _ => false,
        }
    }
}

/// One warning line when a run's major cycles lost more than
/// `LOST_SHARE_LIMIT` of the misfit decrease they predicted (#678), or `None`.
/// `groups` holds the label and the cycles of every group that did, out of
/// `total` cleaned separately; the worst one is named.
fn lost_share_warning(
    mgain: bool,
    groups: &[(String, gemclean::LostShare)],
    total: usize,
) -> Option<String> {
    let (label, l) = groups
        .iter()
        .max_by(|a, b| a.1.worst.total_cmp(&b.1.worst))?;
    let place = if total > 1 {
        format!(", {label} ({} of {total} groups affected)", groups.len())
    } else {
        String::new()
    };
    use std::cmp::Ordering::{Equal, Greater, Less};
    let what = match l.misfit {
        None => "left a misfit too large to measure".to_string(),
        Some(Greater) => "raised the misfit instead of lowering it".to_string(),
        Some(Equal) => "did not lower the misfit".to_string(),
        Some(Less) => format!(
            "lost {:.0} % of the predicted misfit decrease",
            100.0 * l.worst
        ),
    };
    let advice = if mgain {
        "A smaller -mgain makes the cycles shallower"
    } else {
        "Shallower cycles help: use -mgain in place of the cycle rule given"
    };
    Some(format!(
        "warning: gemclean {what} in report cycle {}{place}: source fluxes can be wrong. \
         {advice} (#678)",
        l.cycle,
    ))
}

/// One line on stderr. Unlike `eprintln!` this does not panic when nobody
/// reads it any more: a warning must not cost the run its images.
fn warn(line: &str) {
    let _ = writeln!(std::io::stderr(), "{line}");
}

/// Print [`lost_share_warning`] for `runs`, the label and outcome of each group.
fn warn_lost_share<'a>(
    mgain: bool,
    runs: impl IntoIterator<Item = (String, &'a gemclean::Outcome)>,
) {
    let mut total = 0;
    let mut lost = Vec::new();
    for (label, o) in runs {
        total += 1;
        // A diverged run has its own warning (#681).
        if o.stop != StopReason::Diverged {
            lost.extend(o.lost_share().map(|l| (label, l)));
        }
    }
    if let Some(w) = lost_share_warning(mgain, &lost, total) {
        warn(&w);
    }
}

/// The masks of a run (task G4): one log line per auto-masked major cycle
/// and `<name>-mask.json` (nothing without a mask).
fn report_masking(
    args: &Args,
    autos: &[Option<&mask::AutoState>],
    outcomes: &[&gemclean::Outcome],
) -> Result<(), String> {
    if !args.masking.is_active() {
        return Ok(());
    }
    // Picks outside the FITS mask (meaningful without the automatic mask,
    // whose phase 2 the FITS mask does not bind in multiscale).
    let fits_outside = args.masking.fits.as_ref().map(|m| {
        outcomes
            .iter()
            .flat_map(|o| o.steps.iter())
            .filter(|s| !m[s.pixel])
            .count()
    });
    let pixels = args
        .masking
        .fits
        .as_ref()
        .map(|m| m.iter().filter(|&&v| v).count());
    if let Some(p) = pixels {
        println!("fits mask: {p} pixels");
    }
    let mut runs = Vec::new();
    for (a, o) in autos.iter().zip(outcomes) {
        let Some(a) = a else { continue };
        for c in &a.cycles {
            println!(
                "auto-mask: major iteration {}, sigma {:.6e} Jy, threshold {:.6e} Jy{}{}",
                c.index,
                c.sigma,
                c.threshold,
                if c.phase2 { ", in the mask" } else { "" },
                match c.continued {
                    Some(k) => format!(
                        "; continued in the mask at gain {:.4}, threshold {:.6e} Jy",
                        k.gain, k.threshold
                    ),
                    None => String::new(),
                }
            );
        }
        if let Some(i) = a.finishing {
            if i == o.cycles.len() && o.stop != StopReason::Threshold {
                println!("auto-mask: mask construction ended in major iteration {i}");
            } else {
                println!("auto-mask: threshold reached in major iteration {i}");
            }
        }
        runs.push(a.to_json());
    }
    let json = obj(&[
        ("fits_mask_pixels", opt(pixels.map(|p| p as f64))),
        ("fits_outside_picks", opt(fits_outside.map(|p| p as f64))),
        (
            "picks",
            outcomes
                .iter()
                .map(|o| o.steps.len())
                .sum::<usize>()
                .to_string(),
        ),
        ("auto", arr(&runs)),
    ]);
    let path = format!("{}-mask.json", args.name);
    std::fs::write(&path, json + "\n").map_err(|e| format!("{path}: {e}"))
}

/// WSClean's theoretic beam and the multiscale summary.
fn print_multiscale(out: &multiscale::Multiscale, theoretic: Option<f64>, group: usize) {
    let run = &out.joined.integrated;
    if run.stop == StopReason::Diverged
        && let Some(c) = run.cycles.last()
    {
        warn(&format!(
            "warning: gemclean multiscale Diverged in report cycle {}, channel group {group}, Q before {:e}, Q after {:e}",
            c.index, c.q_before, c.q_after
        ));
    }
    println!(
        "multiscale: theoretic beam {:.4}\" ({:.4} pixels), {} scales, {} sub-minor loops, end {:?}",
        theoretic.map_or(f64::NAN, |b| b.to_degrees() * 3600.0),
        out.beam_pixels,
        out.scales.len(),
        out.sub_minor_loops,
        out.end
    );
    out.print_scales();
}

/// Print the memory report (`-memory-report`) and return the report's
/// `memory` section (`null` when the allocator does not count).
fn memory_section(args: &Args) -> String {
    let phases = memory::phases();
    let buffers = memory::buffers();
    let gb = |b: usize| b as f64 / 1e9;
    if args.memory_report && memory::counting() {
        println!(
            "memory by phase (heap GB: held at the end, most during; RSS GB: at the end, peak so far; swap GB):"
        );
        for p in &phases {
            println!(
                "  {:<26} held {:>7.3}  most {:>7.3}  rss {:>7.3}  peak rss {:>7.3}  swap {:>6.3}",
                p.label,
                gb(p.live),
                gb(p.peak),
                p.rss.map_or(f64::NAN, |b| b as f64 / 1e9),
                p.hwm.map_or(f64::NAN, |b| b as f64 / 1e9),
                p.swap.map_or(f64::NAN, |b| b as f64 / 1e9)
            );
        }
        println!("memory by buffer (GB):");
        for (label, bytes) in &buffers {
            println!("  {label:<44} {:>8.3}", gb(*bytes));
        }
        // research/gemclean-memory3.md: the live blocks at the highest heap.
        let (live, phase, blocks) = memory::peak_blocks();
        let during = phases
            .get(phase)
            .map_or("after the last phase", |p| p.label.as_str());
        println!(
            "heap at its highest: {:.3} GB, during the phase ended by \"{during}\"; blocks of 1 MiB or more then:",
            gb(live)
        );
        let mut rest = live;
        for (size, count) in &blocks {
            rest = rest.saturating_sub(size * count);
            println!(
                "  {count:>5} x {size:>13} bytes  {:>8.3} GB",
                gb(size * count)
            );
        }
        println!(
            "  smaller blocks                          {:>8.3} GB",
            gb(rest)
        );
    }
    if memory::counting() {
        obj(&[
            (
                "phases",
                arr(&phases
                    .iter()
                    .map(|p| {
                        obj(&[
                            ("label", text(&p.label)),
                            ("heap_end_bytes", p.live.to_string()),
                            ("heap_peak_bytes", p.peak.to_string()),
                            ("rss_bytes", p.rss.map_or("null".into(), |b| b.to_string())),
                            (
                                "swap_bytes",
                                p.swap.map_or("null".into(), |b| b.to_string()),
                            ),
                            (
                                "rss_peak_bytes",
                                p.hwm.map_or("null".into(), |b| b.to_string()),
                            ),
                        ])
                    })
                    .collect::<Vec<_>>()),
            ),
            (
                "buffers",
                arr(&buffers
                    .iter()
                    .map(|(l, b)| obj(&[("label", text(l)), ("bytes", b.to_string())]))
                    .collect::<Vec<_>>()),
            ),
        ])
    } else {
        "null".into()
    }
}

fn run(raw: &[String]) -> Result<(), String> {
    let wall = Instant::now();
    if raw.iter().any(|a| a == "-version" || a == "--version") {
        println!("gemclean {}", env!("CARGO_PKG_VERSION"));
        return Ok(());
    }
    let mut args = parse_args(raw)?;
    if args.memory_report {
        memory::trace_blocks();
    }
    if let Some(p) = &args.fits_mask {
        args.masking.fits = Some(mask::read_fits_mask(p, args.size)?);
    }
    args.masking.auto = args.auto_mask;
    args.masking.fits_after_auto = args.fits_after_auto;
    // Every run, with or without -j, in a pool of WORKER_STACK stacks (#57).
    if worker_pool(args.threads).build_global().is_err() {
        // The global pool exists already (a second run in one process,
        // through the extension): this run gets a pool of its own.
        let pool = worker_pool(args.threads)
            .build()
            .map_err(|e| e.to_string())?;
        return pool.install(|| run_parsed(args, raw, wall));
    }
    run_parsed(args, raw, wall)
}

/// The stack of each of gemclean's worker threads (issue #57,
/// research/gemclean-57.md). A worker waiting in a `join` runs stolen jobs on
/// top of its own stack, so the depth grows with the thread count: 129 KiB at
/// -j 32, 380 KiB at -j 72 and 1,867 KiB at -j 128 on the reported shape
/// (nash), against rayon's 2 MiB default. Inside the Python extension an
/// overflow is a silent SIGSEGV. The stack is reserved address space; only
/// the pages a thread touches are committed.
pub const WORKER_STACK: usize = 64 << 20;

/// A pool builder with `threads` (default: rayon's) and [`WORKER_STACK`].
fn worker_pool(threads: Option<usize>) -> rayon::ThreadPoolBuilder {
    rayon::ThreadPoolBuilder::new()
        .num_threads(threads.unwrap_or(0))
        .stack_size(WORKER_STACK)
}

/// What `-reorder` and `-temp-dir` will not do for these options (v0.3.0
/// review B-12, research/v030-review.md), printed as warnings before the run.
fn temp_warnings(args: &Args) -> Vec<String> {
    let mut out = Vec::new();
    let spectral_sel = args.channel_range.is_some() || args.average_channels > 1;
    if args.reorder && args.pols.len() < 2 {
        out.push(
            "-reorder is ignored with one polarisation (it acts on several -pol entries)".into(),
        );
    } else if args.reorder && spectral_sel {
        out.push(
            "-reorder with -channel-range or -average-channels > 1: each polarisation is read \
             whole into memory first; only the entries' visibilities and the dirty images go \
             to temporary files"
                .into(),
        );
    }
    // Only the several-polarisation path spills a joined run's dirty images.
    let joined =
        args.pols.len() > 1 && (args.join_pols || args.join_channels && args.channels_out > 1);
    if args.temp_dir.is_some() && !args.reorder && !joined && !args.predict {
        out.push("-temp-dir has no effect without -reorder or a joined deconvolution".into());
    }
    out
}

/// The file a joined run's dirty images wait in (research/gemclean-memory.md):
/// beside `-name`, or in `-temp-dir` when given (B-11).
fn spill_path(args: &Args, run: usize) -> PathBuf {
    let file = format!("{}-dirty-{run}.spill", args.name);
    match &args.temp_dir {
        Some(dir) => {
            let stem = Path::new(&args.name)
                .file_name()
                .map(|s| s.to_string_lossy().into_owned())
                .unwrap_or_else(|| "gemclean".into());
            dir.join(format!("{stem}-dirty-{run}.spill"))
        }
        None => PathBuf::from(file),
    }
}

fn run_parsed(mut args: Args, raw: &[String], wall: Instant) -> Result<(), String> {
    for w in temp_warnings(&args) {
        println!("warning: {w}");
    }
    // A store read through the extension (research/msv4-image.md) is not
    // written: the model column needs an MS.
    // Issue #135: several Measurement Sets are read as one source for the
    // length of the run; the model column is written to each.
    let _concat = if args.ms_list.len() > 1 {
        if args.apply_gains.is_some() {
            return Err(
                "-apply-diagonal-gains takes one Measurement Set: its row gains are per MS row"
                    .into(),
            );
        }
        let source = input::ConcatSource::open(&args.ms_list)?;
        Some(input::register_source(
            &args.ms,
            std::sync::Arc::new(source),
        ))
    } else {
        None
    };
    let several = args.ms_list.len() > 1;
    if !several && input::is_source(&args.ms) && args.apply_gains.is_some() {
        return Err(format!(
            "{}: -apply-diagonal-gains reads an MS, not a store",
            args.ms.display()
        ));
    }
    if !several && input::is_source(&args.ms) && (args.predict || args.update_model) {
        return Err(format!(
            "{}: -predict and the model column update write an MS; on a store \
             pass -no-update-model-required (research/msv4-image.md)",
            args.ms.display()
        ));
    }
    if args.predict {
        return predict_only(&args, raw, wall);
    }
    if args.replay {
        return run_replay(&args, wall);
    }
    if let (Some(limit), Some(why)) = (args.memory_limit, unestimated(&args)) {
        println!(
            "memory limit: no estimate for this path ({why}); -memory-limit {limit} GiB not checked"
        );
    }
    let n = args.size;
    let column = match &args.data_column {
        Some(c) => c.clone(),
        None => {
            if input::has_column(&args.ms, "CORRECTED_DATA")? {
                "CORRECTED_DATA".into()
            } else {
                "DATA".into()
            }
        }
    };
    // The input column may only now be known (CORRECTED_DATA when the MS has
    // it): refuse before anything is read or written (E5-02).
    if args.update_model
        && let Some(e) = model_column_error(&args.model_column, Some(&column))
    {
        return Err(e);
    }
    args.obs_cards = observation_cards(&args);
    if let (Some(path), Some((start, width, n))) = (&args.doppler_factors, args.doppler_grid) {
        if input::is_source(&args.ms) {
            return Err(format!(
                "{}: -doppler-factors reads an MS, not a store",
                args.ms.display()
            ));
        }
        let spec = doppler::Spec {
            factors: doppler::read_factors(path)?,
            start,
            width,
            n,
            mode: args.doppler_mode.unwrap_or(doppler::Mode::Bin),
        };
        // The frequency axis is the frame's (issue #525's card replaced).
        args.obs_cards.retain(|(k, _, _)| k != "SPECSYS");
        args.obs_cards.push(card(
            "SPECSYS",
            Value::Str(spec.factors.specsys().into()),
            "gemclean -doppler-factors",
        ));
        args.doppler = Some(spec);
    }
    let gains = match &args.apply_gains {
        Some(p) => Some(std::sync::Arc::new(input::read_row_gains(p)?)),
        None => None,
    };
    let t = Instant::now();
    let selection = Selection {
        data_column: column.clone(),
        gains,
        field: args.field,
        polarization: args.pols[0],
        scans: args.scans.clone(),
        unit_weights: args.unit_weights,
        min_uvw_m: args.min_uvw_m,
        max_uvw_m: args.max_uvw_m,
        ..Selection::default()
    };
    if args.pols.len() > 1 {
        if args.average_channels > 1 {
            println!(
                "averaging: the predicted decorrelation loss and -average-channels-max-loss \
                 are not checked with several polarisations"
            );
        }
        return run_polarizations(&args, raw, &selection, &column, wall);
    }
    let mut data = input::read_ms(&args.ms, &selection)?;
    if args.doppler.is_some() {
        args.doppler_rows = input::selected_rows(&args.ms, &selection)?;
    }
    if let Some(w) = input::nonfinite_warning(&args.ms, &data.nonfinite) {
        println!("warning: {w}");
    }
    args.phase_dir = data.phase_dir;
    if let Some(prefix) = args.start_model.clone() {
        (args.start_images, args.start_frequencies) =
            read_start_model(&prefix, &args, data.phase_dir)?;
        if args.masking.auto.is_some() {
            args.masking.seed = read_start_masks(&prefix, &args)?;
        }
    }
    // Channel selection and averaging come before the weights, as WSClean's
    // -channel-range does; without them the data are as read.
    let spectral = args.channel_range.is_some() || args.average_channels > 1;
    let mut widths = Vec::new();
    if spectral || args.channels_out > 1 {
        widths = input::channel_widths(&args.ms, &selection)?;
        if widths.len() != data.freq.len() {
            return Err("CHAN_WIDTH and CHAN_FREQ differ in length".into());
        }
    }
    let averaging = if args.average_channels > 1 {
        let check = averaging_check(&data, &widths, &args)?;
        args.average_channels = check.used;
        Some(check)
    } else {
        None
    };
    if spectral {
        (data, widths) = select_and_average(data, widths, &args)?;
    }
    if args.channels_out > 1 {
        let t_read = t.elapsed().as_secs_f64();
        return run_channels(
            &args,
            raw,
            data,
            &widths,
            &column,
            wall,
            t_read,
            averaging.as_ref(),
        );
    }
    let t_read = t.elapsed().as_secs_f64();
    memory::mark("read");
    memory::note("read: Stokes I visibilities", bytes_of(&data.vis));
    memory::note("read: Stokes I weights", bytes_of(&data.weight));
    memory::note(
        "read: uvw and row flags",
        bytes_of(&data.uvw) + bytes_of(&data.flag_row),
    );
    let t = Instant::now();
    let mut weights = input::gridding_weights_tapered(
        &data,
        args.weight,
        n,
        args.scale,
        &args.tapers,
        args.padding,
        args.grid_options,
    )?;
    let t_weights = t.elapsed().as_secs_f64();
    memory::mark("weights");
    memory::note("weights: gridding weights", bytes_of(&weights.weights));
    println!(
        "{}: {} of {} rows selected (field {}, {column}), {} channels {:.4}-{:.4} MHz, {} visibilities weighted, weight sum {:.6} ({:.2} s read, {:.2} s weights)",
        args.ms.display(),
        data.rows(),
        data.rows_total,
        args.field,
        data.freq.len(),
        data.freq.first().copied().unwrap_or(0.0) / 1e6,
        data.freq.last().copied().unwrap_or(0.0) / 1e6,
        weights.count,
        weights.total,
        t_read,
        t_weights
    );
    // Keep the rows that carry weight, in place: the rows kept move down over
    // the rows dropped, so no second copy of the visibilities is held, and the
    // gridding weights are not kept beside the copy the measurement takes.
    let nchan = data.freq.len();
    let rows = data.rows();
    let phase_dir = data.phase_dir;
    let input::StokesI {
        mut uvw,
        freq,
        mut vis,
        weight,
        flag_row,
        ..
    } = data;
    drop((weight, flag_row));
    let mut wgt = std::mem::take(&mut weights.weights);
    let mut kept_rows = 0;
    for row in 0..rows {
        let (a, b) = (row * nchan, (row + 1) * nchan);
        if wgt[a..b].iter().any(|&x| x != 0.0) {
            if kept_rows != row {
                uvw.copy_within(3 * row..3 * row + 3, 3 * kept_rows);
                vis.copy_within(a..b, kept_rows * nchan);
                wgt.copy_within(a..b, kept_rows * nchan);
            }
            kept_rows += 1;
        }
    }
    uvw.truncate(3 * kept_rows);
    vis.truncate(kept_rows * nchan);
    wgt.truncate(kept_rows * nchan);
    uvw.shrink_to_fit();
    vis.shrink_to_fit();
    wgt.shrink_to_fit();
    memory::mark("compact");
    memory::note("compact: visibilities", bytes_of(&vis));
    memory::note("compact: weights", bytes_of(&wgt));
    memory::note("compact: uvw", bytes_of(&uvw));
    let opts = Options {
        flip_v: true,
        flip_w: true,
        do_wgridding: args.wgridding,
        ..Options::default()
    };
    check_start_frequencies(&args, &[fits::band_centre(&freq)])?;
    let memory_estimate = match args.memory_limit {
        Some(limit) if unestimated(&args).is_none() => {
            check_memory(&args, limit, &opts, &uvw, &freq, &vis, &wgt, weights.count)?
        }
        _ => "null".to_string(),
    };
    let cleaned = if args.single {
        deconvolve::<f32>(&args, uvw, &freq, vis, wgt, opts)?
    } else {
        deconvolve::<f64>(&args, uvw, &freq, vis, wgt, opts)?
    };
    let Cleaned {
        psf,
        beam,
        restoring,
        mut outcome,
        floor_json,
        q_floor,
        t_psf,
        t_beam,
        multiscale: multiscale_json,
    } = cleaned;
    // -start-model: the model written, restored, predicted and reported is
    // the start model plus what this run added.
    if let Some(start) = args.start_images.first() {
        for (m, s) in outcome.model.iter_mut().zip(start) {
            *m += s;
        }
    }
    let scale_deg = args.scale.to_degrees();
    let tq = outcome.tau_quantiles();
    println!(
        "{} components, {} major cycles, {} resyncs, stop {:?}; Q/Q0 {:.4e}; tau min {:.3} median {:.3}; minor {:.2} s (corrections {:.3} s), resync {:.2} s, major {:.2} s{}",
        outcome.steps.len(),
        outcome.cycles.len(),
        outcome.resyncs.total(),
        outcome.stop,
        outcome.q_final / outcome.q0,
        tq.map_or(f64::NAN, |t| t.0),
        tq.map_or(f64::NAN, |t| t.3),
        outcome.timings.minor,
        outcome.timings.correction,
        outcome.timings.resync,
        outcome.timings.major,
        budget_log(&outcome)
    );
    warn_lost_share(args.mgain_helps(), [(String::new(), &outcome)]);

    let t = Instant::now();
    let mut base = fits::wcs_cards(phase_dir.0, phase_dir.1, n, args.scale, &freq);
    if args.pols[0] != Pol::I {
        stokes::set_stokes_card(&mut base, args.pols[0]);
    }
    base.extend([
        card(
            "BMAJ",
            Value::Float(restoring.major * scale_deg),
            "fitted restoring beam (deg)",
        ),
        card("BMIN", Value::Float(restoring.minor * scale_deg), ""),
        card("BPA", Value::Float(restoring.pa.to_degrees()), ""),
        card(
            "WSCNVIS",
            Value::Float(weights.count as f64),
            "visibilities with nonzero weight",
        ),
        card(
            "WSCIMGWG",
            Value::Float(weights.total),
            "sum of the gridding weights",
        ),
        card("WSCVWSUM", Value::Float(weights.visibility_weight_sum), ""),
        card(
            "WSCNITER",
            Value::Float(outcome.steps.len() as f64),
            "components",
        ),
        card(
            "WSCMAJOR",
            Value::Float(outcome.cycles.len() as f64),
            "major cycles",
        ),
        card("ORIGIN", Value::Str("gemclean (snelkat)".into()), ""),
    ]);
    base.extend_from_slice(&args.obs_cards);
    let jy_pixel = [card("BUNIT", Value::Str("JY/PIXEL".into()), "")];
    let prefix = &args.name;
    let path = |kind: &str| PathBuf::from(format!("{prefix}-{kind}.fits"));
    write_image(&path("dirty"), n, &outcome.dirty, args.bitpix, &base, &[])?;
    write_image(&path("psf"), n, &psf, args.bitpix, &base, &[])?;
    let mut model_cards: Vec<Card> = base
        .iter()
        .filter(|(k, _, _)| k != "BUNIT")
        .cloned()
        .collect();
    model_cards.extend_from_slice(&jy_pixel);
    write_image(
        &path("model"),
        n,
        &outcome.model,
        args.bitpix,
        &model_cards,
        &[],
    )?;
    write_image(
        &path("residual"),
        n,
        &outcome.residual,
        args.bitpix,
        &base,
        &[],
    )?;
    let t_restore = Instant::now();
    if args.restore {
        let image = gemclean::restore(n, &outcome.model, &outcome.residual, &restoring);
        write_image(&path("image"), n, &image, args.bitpix, &base, &[])?;
    }
    let t_restore = t_restore.elapsed().as_secs_f64();
    let t_write = t.elapsed().as_secs_f64() - t_restore;
    memory::mark("write");
    let model_json = update_model(&args)?;
    if args.update_model {
        memory::mark("model");
    }
    let memory_json = memory_section(&args);

    let threads = rayon::current_num_threads();
    let argv: Vec<String> = raw.iter().map(|s| text(s)).collect();
    let mut fields = vec![
        ("tool", text("gemclean")),
        ("version", text(env!("CARGO_PKG_VERSION"))),
        ("argv", arr(&argv)),
        ("ms", text(&args.ms.display().to_string())),
        ("data_column", text(&column)),
        ("field", args.field.to_string()),
        (
            "scans",
            if args.scans.is_empty() {
                "null".into()
            } else {
                arr(&args.scans.iter().map(|x| x.to_string()).collect::<Vec<_>>())
            },
        ),
        ("unit_weights", args.unit_weights.to_string()),
        (
            "rows_total",
            data_rows_total(&args.ms).map_or("null".into(), |r| r.to_string()),
        ),
        ("rows_gridded", kept_rows.to_string()),
        ("channels", nchan.to_string()),
        ("visibilities_weighted", weights.count.to_string()),
        ("weight_sum", num(weights.total)),
        ("weight_grid_padded", weights.padded.to_string()),
        ("size", n.to_string()),
        ("scale_arcsec", num(args.scale.to_degrees() * 3600.0)),
        ("wgridding", args.wgridding.to_string()),
        ("gridder_single", args.single.to_string()),
        ("wgridder_accuracy", num(args.epsilon)),
        ("phase_dir_rad", arr(&[num(phase_dir.0), num(phase_dir.1)])),
        (
            "settings",
            obj(&{
                let mut v = vec![
                    ("gain", num(args.gain)),
                    ("mgain", num(args.mgain)),
                    ("cycle_stop", text(&format!("{:?}", args.cycle_stop))),
                    ("niter", args.niter.to_string()),
                    ("nmiter", args.nmiter.to_string()),
                    ("threshold", num(args.threshold)),
                    ("auto_threshold", opt(args.auto_threshold)),
                    ("patch", args.patch.to_string()),
                    ("theta", num(args.theta)),
                    ("drift", num(args.drift)),
                    ("tau_min", num(args.tau_min)),
                    ("resync_every", args.resync_every.to_string()),
                    ("audit", args.audit.to_string()),
                ];
                // Only when nonzero, so that an exact-stop report is unchanged.
                if args.stop_tolerance > 0.0 {
                    v.push(("stop_tolerance", num(args.stop_tolerance)));
                }
                v
            }),
        ),
        (
            "beam",
            obj(&[
                ("peak", num(beam.peak)),
                ("f_outside_patch", num(beam.f)),
                ("bmaj_deg", num(restoring.major * scale_deg)),
                ("bmin_deg", num(restoring.minor * scale_deg)),
                ("bpa_deg", num(restoring.pa.to_degrees())),
                ("fit_pixels", restoring.pixels.to_string()),
            ]),
        ),
        ("floor", floor_json),
        ("model_update", model_json),
        (
            "multiscale",
            multiscale_json.unwrap_or_else(|| "null".into()),
        ),
        ("run", outcome.to_json(q_floor)),
        (
            "seconds",
            obj(&[
                ("read", num(t_read)),
                ("weights", num(t_weights)),
                ("psf_2n", num(t_psf)),
                ("beam_fft", num(t_beam)),
                ("clean", num(outcome.timings.total)),
                ("restore", num(t_restore)),
                ("write", num(t_write)),
                ("wall", num(wall.elapsed().as_secs_f64())),
            ]),
        ),
        ("threads", threads.to_string()),
        ("simd_detected", text(kernels::detected().name())),
        (
            "peak_memory_bytes",
            gemclean::peak_memory_bytes().map_or("null".into(), |b| b.to_string()),
        ),
        ("memory_estimate", memory_estimate),
        ("memory", memory_json),
        (
            "averaging",
            averaging
                .as_ref()
                .map_or("null".into(), |a| a.to_json(None)),
        ),
    ];
    // Only with -start-model, so that other reports are unchanged.
    if let Some(p) = &args.start_model {
        fields.push(("start_model", start_json(&args, p, None)));
    }
    let report = obj(&fields);
    std::fs::write(format!("{prefix}-report.json"), report + "\n").map_err(|e| e.to_string())?;
    println!("wall {:.2} s", wall.elapsed().as_secs_f64());
    Ok(())
}

/// Why `-memory-limit` is not checked on this run's path, or `None` on the
/// estimated one: one polarisation, one output channel, no channel selection
/// or averaging, the Hogbom clean with plan reuse and no masks, the floor or
/// the certified rule (research/gemclean-memlimit.md, section 2); or
/// `-multiscale` with several output channels.
fn unestimated(args: &Args) -> Option<&'static str> {
    if args.pols.len() > 1 {
        Some("several polarisations")
    } else if args.channels_out > 1 && args.multiscale.is_some() {
        // research/multiscale-memlimit.md: the channels are selected and
        // averaged before the check, and the loop's masks are counted.
        if !args.plan_reuse {
            Some("-no-plan-reuse")
        } else if args.replay_dump.is_some() {
            Some("-replay-dump")
        } else {
            None
        }
    } else if args.channels_out > 1 {
        Some("-channels-out above 1")
    } else if args.channel_range.is_some() || args.average_channels > 1 {
        Some("-channel-range or -average-channels")
    } else if args.multiscale.is_some() {
        Some("-multiscale")
    } else if args.gram_operator.is_some() {
        Some("-gram-operator")
    } else if !args.plan_reuse {
        Some("-no-plan-reuse")
    } else if matches!(args.cycle_stop, CycleStop::Certified { .. }) {
        Some("-stop-rule certified")
    } else if args.floor_iterations > 0 {
        Some("-floor-iterations")
    } else if args.masking.is_active() {
        Some("a mask")
    } else {
        None
    }
}

/// `-memory-limit` on the estimated path (research/gemclean-memlimit.md):
/// the estimate from the kept rows (`vis`, `wgt`, `uvw`), the weighted cells
/// and the gridder's plans of the 2n PSF and the n residual passes, printed;
/// an error naming it when it is above `limit` GiB. Returns the report's
/// `memory_estimate`. Reads the arrays only.
#[allow(clippy::too_many_arguments)]
fn check_memory(
    args: &Args,
    limit: f64,
    opts: &Options,
    uvw: &[f64],
    freq: &[f64],
    vis: &[Complex<f32>],
    wgt: &[f64],
    weighted: u64,
) -> Result<String, String> {
    let n = args.size;
    let at = |side: usize, wgridding: bool| Options {
        nx: side,
        ny: side,
        pixsize_x: args.scale,
        pixsize_y: args.scale,
        epsilon: args.epsilon,
        do_wgridding: wgridding,
        ..*opts
    };
    // Issue #528: the 2n PSF pass holds PSF_GRIDS_HELD planes' grids at a
    // time (one under -reorder, so two is the bound), not the plane group's.
    let footprint = |o: &Options, held: usize| {
        if args.single {
            crate::wgridder::gridding_footprint_held::<f32>(o, uvw, freq, wgt, 1, held)
        } else {
            crate::wgridder::gridding_footprint_held::<f64>(o, uvw, freq, wgt, 1, held)
        }
    };
    // Issue #532: the residual passes hold MAJOR_GRIDS_HELD planes' grids at
    // a time since #500 (`GridMeasurement::prepare`), not the plane group's.
    let (_, grid_n) = footprint(&at(n, args.wgridding), MAJOR_GRIDS_HELD)?;
    let (_, grid_2n) = footprint(
        &at(2 * n, args.wgridding && !args.beam_no_w),
        PSF_GRIDS_HELD,
    )?;
    let (resident, resident_peak) = memlimit_resident();
    let real = if args.single { 4 } else { 8 };
    let inputs = memlimit::Inputs {
        n,
        real,
        kept_cells: vis.len(),
        uvw_bytes: std::mem::size_of_val(uvw),
        weighted: weighted as usize,
        grid_n,
        grid_2n,
        resident,
        resident_peak,
        threads: rayon::current_num_threads(),
    };
    let e = memlimit::estimate(&inputs, memlimit::fixed(real));
    let phases: Vec<String> = e
        .phases
        .iter()
        .map(|(p, b)| format!("{p} {:.2}", b / memlimit::GIB))
        .collect();
    println!(
        "memory estimate: {:.2} GiB ({}, x{} margin) against -memory-limit {limit} GiB; GiB by phase: {}",
        e.gib(),
        e.phase,
        memlimit::MARGIN,
        phases.join(", ")
    );
    if let Some(msg) = memlimit::refusal(&e, limit) {
        return Err(msg);
    }
    Ok(e.to_json(limit))
}

/// `-memory-limit` with `-multiscale` and several output channels
/// (research/multiscale-memlimit.md), from the split channels and before the
/// first PSF: `ms` with its caches and the loop's budget, planned from the
/// estimate, and the report's `memory_estimate`; an error naming the estimate
/// when it is above `limit` GiB with one channel at once and the smallest
/// caches. `beam` is the theoretic beam in pixels.
fn check_memory_multiscale(
    args: &Args,
    ms: &MultiscaleSettings,
    limit: f64,
    opts: &Options,
    chans: &[ChannelData],
    beam: f64,
) -> Result<(MultiscaleSettings, String), String> {
    let n = args.size;
    let at = |side: usize, wgridding: bool| Options {
        nx: side,
        ny: side,
        pixsize_x: args.scale,
        pixsize_y: args.scale,
        epsilon: args.epsilon,
        do_wgridding: wgridding,
        ..*opts
    };
    let channels = chans
        .iter()
        .map(|c| {
            let footprint = |o: &Options, held: usize| {
                if args.single {
                    crate::wgridder::gridding_footprint_held::<f32>(
                        o, &c.uvw, &c.freq, &c.wgt, 1, held,
                    )
                } else {
                    crate::wgridder::gridding_footprint_held::<f64>(
                        o, &c.uvw, &c.freq, &c.wgt, 1, held,
                    )
                }
            };
            Ok(memlimit::Channel {
                cells: c.vis.len(),
                uvw_bytes: bytes_of(&c.uvw),
                weighted: c.count as usize,
                // Issue #532: the planes the residual passes hold.
                grid_n: footprint(&at(n, args.wgridding), MAJOR_GRIDS_HELD)?.1,
                // Issue #528: the planes the 2n PSF pass holds.
                grid_2n: footprint(
                    &at(2 * n, args.wgridding && !args.beam_no_w),
                    PSF_GRIDS_HELD,
                )?
                .1,
            })
        })
        .collect::<Result<Vec<_>, String>>()?;
    // The loop's scales, before any is dropped, as `run_multiscale_masked`.
    let beam = if beam > 0.0 && beam.is_finite() {
        beam
    } else {
        1.0
    };
    let values = multiscale::scale_list(beam, n, ms);
    let sides: Vec<usize> = values
        .iter()
        .map(|&v| multiscale::shape_function(v, n, ms.shape).0)
        .collect();
    let widest = sides.iter().copied().max().unwrap_or(1);
    // The resync the loop will use, its fall-back included; the loop decides
    // again and logs it, so the caller's setting goes back into the plan.
    let (fourier, _) =
        multiscale::resolve_fourier(ms, values.iter().copied().zip(sides.iter().copied()))?;
    let asked = ms.fourier_resync;
    let ms = &ms.with_fourier(fourier);
    let (resident, resident_peak) = memlimit_resident();
    let threads = rayon::current_num_threads();
    let inputs = memlimit::MultiscaleInputs {
        n,
        real: if args.single { 4 } else { 8 },
        channels,
        joined: args.join_channels,
        fourier,
        scale_masks: if args.masking.auto.is_some() {
            sides.len()
        } else {
            0
        },
        fits_mask: args.masking.fits.is_some(),
        shapes: sides.iter().map(|s| s * s * 8).sum(),
        reach: widest / 2,
        resident,
        resident_peak,
        threads,
    };
    let kc = inputs.together();
    let conv = multiscale::convolver_bytes(n, widest);
    let lane = multiscale::lane_bytes(n);
    let hold = |ms: &MultiscaleSettings| multiscale::cache_hold(ms, n, kc, sides.len(), conv);
    // What the limit leaves for the caches and the lanes, the margin aside.
    let usable = (limit * memlimit::GIB - memlimit::with_margin(0.0, threads)) / memlimit::MARGIN;
    let headroom = (usable.max(0.0) as usize)
        .saturating_sub(inputs.held())
        .saturating_sub(inputs.loop_arrays());
    let mut planned = cache_within(ms, headroom, n, kc);
    if ms.cache.is_none() {
        // Smaller caches rebuild more and change no value: shrink them before
        // refusing, down to the one item of each in use.
        while let Some(c) = planned.cache.filter(|&c| c > 0)
            && hold(&planned) + lane > headroom
        {
            planned.cache = Some(c / 8 * 7);
        }
    }
    let held = hold(&planned);
    planned.fourier_resync = asked;
    let width = multiscale::channels_at_once(Some(headroom), n, kc, held);
    let phases = memlimit::multiscale_phases(&inputs, held, width, lane);
    let (phase, top) = memlimit::largest(&phases);
    let bytes = memlimit::with_margin(top, threads);
    let by_phase: Vec<String> = phases
        .iter()
        .map(|(p, b)| format!("{p} {:.2}", b / memlimit::GIB))
        .collect();
    println!(
        "memory estimate: {:.2} GiB ({phase}, x{} margin) against -memory-limit {limit} GiB; GiB by phase: {}; caches up to {:.2} GiB, {width} of {kc} channels at once",
        bytes / memlimit::GIB,
        memlimit::MARGIN,
        by_phase.join(", "),
        held as f64 / memlimit::GIB
    );
    if let Some(msg) = memlimit::refusal_of(bytes, phase, limit) {
        return Err(msg);
    }
    let of = |f: fn(&memlimit::Channel) -> usize| {
        let v: Vec<String> = inputs.channels.iter().map(|c| f(c).to_string()).collect();
        arr(&v)
    };
    let json = obj(&[
        ("limit_gib", limit.to_string()),
        ("bytes", format!("{bytes:.0}")),
        ("gib", format!("{:.4}", bytes / memlimit::GIB)),
        ("margin", memlimit::MARGIN.to_string()),
        (
            "phases",
            arr(&phases
                .iter()
                .map(|(p, b)| obj(&[("phase", text(p)), ("bytes", format!("{b:.0}"))]))
                .collect::<Vec<_>>()),
        ),
        (
            "inputs",
            obj(&[
                ("n", n.to_string()),
                ("real", inputs.real.to_string()),
                ("kept_cells", of(|c| c.cells)),
                ("weighted", of(|c| c.weighted)),
                ("grid_n", of(|c| c.grid_n)),
                ("grid_2n", of(|c| c.grid_2n)),
                ("cache_hold", held.to_string()),
                ("channels_at_once", width.to_string()),
                ("resident", resident.to_string()),
                ("resident_peak", resident_peak.to_string()),
                ("threads", threads.to_string()),
            ]),
        ),
    ]);
    Ok((planned, json))
}

/// `ms` with the loop's `budget` set to `headroom` (what the memory limit
/// leaves above the loop's arrays) and, where it is not given, the caches to
/// what a lane per channel leaves of it, never under the fixed budget.
fn cache_within(
    ms: &MultiscaleSettings,
    headroom: usize,
    n: usize,
    kc: usize,
) -> MultiscaleSettings {
    let mut out = ms.clone();
    if out.cache.is_none() {
        let rest = headroom.saturating_sub(kc * multiscale::lane_bytes(n));
        let rest = if ms.uses_fourier() {
            rest / 3 * 2
        } else {
            rest
        };
        out.cache = Some(rest.max(2 * multiscale::CACHE_BYTES));
    }
    out.budget = Some(headroom);
    out
}

/// `ms` with the multiscale cache budget set (research/run-speed.md): the
/// `-multiscale-cache-gb` given, else the memory `-memory-limit` leaves
/// above the resident memory now, else half the available memory,
/// never under the fixed budget of before (twice
/// [`multiscale::CACHE_BYTES`]); unchanged where neither is known.
///
/// With `-memory-limit`, the loop's working images come out of the headroom
/// first (research/gemclean-memlimit.md, section 8): the images it holds
/// ([`multiscale::loop_bytes`]), the `major` cycle's work space, and a lane per channel
/// (`kc` channels of side `n`, [`multiscale::lane_bytes`]) is reserved before
/// the caches get the rest (with the Fourier resync a third cache,
/// so the two others get two thirds), and the headroom is the loop's
/// `budget`, which caps the channels at once when the caches and the lanes
/// do not fit together.
fn with_cache(
    ms: &MultiscaleSettings,
    memory_limit: Option<f64>,
    n: usize,
    kc: usize,
    major: impl FnOnce() -> usize,
) -> MultiscaleSettings {
    match memory_limit {
        Some(gib) => {
            let headroom =
                ((gib * memlimit::GIB) as u64).saturating_sub(memlimit_resident().0) as usize;
            let headroom = headroom.saturating_sub(multiscale::loop_bytes(n, kc) + major());
            cache_within(ms, headroom, n, kc)
        }
        None => {
            let mut out = ms.clone();
            if out.cache.is_none() {
                let floor = 2 * multiscale::CACHE_BYTES;
                out.cache = available_memory().map(|b| (b as usize / 2).max(floor));
            }
            out
        }
    }
}

/// The physical memory available now, in bytes: `MemAvailable` of
/// `/proc/meminfo` on Linux, `ullAvailPhys` of `GlobalMemoryStatusEx` on
/// Windows; None elsewhere.
fn available_memory() -> Option<u64> {
    #[cfg(windows)]
    {
        #[repr(C)]
        struct Status {
            length: u32,
            load: u32,
            total_phys: u64,
            avail_phys: u64,
            total_page: u64,
            avail_page: u64,
            total_virtual: u64,
            avail_virtual: u64,
            avail_extended: u64,
        }
        #[link(name = "kernel32")]
        unsafe extern "system" {
            fn GlobalMemoryStatusEx(status: *mut Status) -> i32;
        }
        let mut st = Status {
            length: std::mem::size_of::<Status>() as u32,
            load: 0,
            total_phys: 0,
            avail_phys: 0,
            total_page: 0,
            avail_page: 0,
            total_virtual: 0,
            avail_virtual: 0,
            avail_extended: 0,
        };
        // SAFETY: a buffer of the size its length field gives.
        let ok = unsafe { GlobalMemoryStatusEx(&mut st) };
        (ok != 0).then_some(st.avail_phys)
    }
    #[cfg(not(windows))]
    {
        let text = std::fs::read_to_string("/proc/meminfo").ok()?;
        let line = text.lines().find(|l| l.starts_with("MemAvailable:"))?;
        let kb: u64 = line.split_whitespace().nth(1)?.parse().ok()?;
        Some(kb * 1024)
    }
}

/// Resident bytes now and their peak so far (0 where the platform does not
/// say, which only lowers the estimate's measured part).
fn memlimit_resident() -> (u64, u64) {
    #[cfg(windows)]
    {
        memory::windows_memory().map_or((0, 0), |m| (m.working_set, m.peak_working_set))
    }
    #[cfg(not(windows))]
    {
        let kb = |key: &str| -> u64 {
            std::fs::read_to_string("/proc/self/status")
                .ok()
                .and_then(|s| {
                    s.lines()
                        .find(|l| l.starts_with(key))
                        .and_then(|l| l.split_whitespace().nth(1)?.parse::<u64>().ok())
                })
                .map_or(0, |k| k * 1024)
        };
        (kb("VmRSS:"), kb("VmHWM:"))
    }
}

/// `-channel-range` (on the channels in ascending frequency), then
/// `-average-channels`; `widths` follow (summed when averaged).
fn select_and_average(
    data: input::StokesI,
    widths: Vec<f64>,
    args: &Args,
) -> Result<(input::StokesI, Vec<f64>), String> {
    let keep = spectral::channel_groups(&data.freq, args.channel_range, 1)?.remove(0);
    let widths: Vec<f64> = keep.iter().map(|&k| widths[k]).collect();
    let data = spectral::select_channels(data, &keep);
    let a = args.average_channels;
    let widths = widths.chunks(a).map(|c| c.iter().sum()).collect();
    Ok((spectral::average_channels(data, a), widths))
}

/// The bandwidth decorrelation that `-average-channels` adds
/// (research/gate3c-averaging.md): the factor asked for and used, the native
/// channel width, the image half-width and the predicted peak loss there with
/// natural weights for each factor tried.
struct AveragingCheck {
    requested: usize,
    used: usize,
    max_loss: Option<f64>,
    native_width: f64,
    half_width: f64,
    natural: Vec<(usize, f64)>,
}

/// Radii of the imaging-weight prediction, in image half-widths (the last
/// one the half-diagonal).
const AVERAGING_RADII: [f64; 5] = [0.25, 0.5, 0.75, 1.0, std::f64::consts::SQRT_2];

impl AveragingCheck {
    /// The predicted peak loss at each of [`AVERAGING_RADII`] (radians, loss)
    /// with the imaging weights of the output channels, all channels' rows
    /// together.
    fn imaging_losses(&self, chans: &[ChannelData]) -> Vec<(f64, f64)> {
        let mut uvw = Vec::new();
        let mut w = Vec::new();
        for c in chans {
            let m = c.freq.len();
            uvw.extend_from_slice(&c.uvw);
            w.extend((0..c.rows).map(|r| c.wgt[r * m..(r + 1) * m].iter().sum::<f64>()));
        }
        AVERAGING_RADII
            .iter()
            .map(|&f| {
                let r = f * self.half_width;
                let p = spectral::averaging_peak_at(&uvw, &w, self.used, self.native_width, r);
                (r, 1.0 - p)
            })
            .collect()
    }

    fn to_json(&self, imaging: Option<&[(f64, f64)]>) -> String {
        let natural: Vec<String> = self
            .natural
            .iter()
            .map(|(n, l)| obj(&[("factor", n.to_string()), ("loss", num(*l))]))
            .collect();
        let losses = |x: Option<&[(f64, f64)]>| {
            x.map_or("null".into(), |v| {
                arr(&v
                    .iter()
                    .map(|(r, l)| obj(&[("radius_deg", num(r.to_degrees())), ("loss", num(*l))]))
                    .collect::<Vec<_>>())
            })
        };
        obj(&[
            ("requested", self.requested.to_string()),
            ("used", self.used.to_string()),
            ("max_loss", self.max_loss.map_or("null".into(), num)),
            ("native_width_hz", num(self.native_width)),
            ("half_width_deg", num(self.half_width.to_degrees())),
            ("natural_loss_at_half_width", arr(&natural)),
            ("imaging_loss", losses(imaging)),
        ])
    }
}

/// `-average-channels` above 1: the predicted peak loss at the image
/// half-width with natural weights, on the channels `-channel-range` keeps;
/// with `-average-channels-max-loss f`, the largest factor up to the one asked
/// for whose loss is at most f (1 when none is). Prints what it found and
/// warns when the factor used loses more than 1 %.
fn averaging_check(
    data: &input::StokesI,
    widths: &[f64],
    args: &Args,
) -> Result<AveragingCheck, String> {
    let keep = spectral::channel_groups(&data.freq, args.channel_range, 1)?.remove(0);
    let native_width = keep.iter().map(|&k| widths[k].abs()).sum::<f64>() / keep.len() as f64;
    let half_width = 0.5 * args.size as f64 * args.scale;
    let w = spectral::row_weights(data, &keep);
    let requested = args.average_channels;
    let mut natural = Vec::new();
    let mut used = requested;
    for n in (2..=requested).rev() {
        let loss = 1.0 - spectral::averaging_peak_at(&data.uvw, &w, n, native_width, half_width);
        natural.push((n, loss));
        used = n;
        match args.average_channels_max_loss {
            Some(f) if loss > f => used = n - 1,
            _ => break,
        }
    }
    let deg = half_width.to_degrees();
    for (n, loss) in &natural {
        println!(
            "averaging: {n} channels of {:.1} kHz, predicted peak loss {:.2} % at the image \
             half-width ({deg:.3} deg; natural weights)",
            native_width / 1e3,
            100.0 * loss
        );
    }
    if used != requested {
        println!(
            "averaging: -average-channels-max-loss {}: averaging {used} channels, not {requested}",
            args.average_channels_max_loss.unwrap_or(0.0)
        );
    }
    if let Some((_, loss)) = natural.iter().find(|(n, _)| *n == used)
        && *loss > 0.01
    {
        println!(
            "warning: -average-channels {used} loses {:.2} % of a point source's peak at the \
             image half-width ({deg:.3} deg): bandwidth decorrelation that an unaveraged \
             image does not have (research/gate3c-averaging.md)",
            100.0 * loss
        );
    }
    Ok(AveragingCheck {
        requested,
        used,
        max_loss: args.average_channels_max_loss,
        native_width,
        half_width,
        natural,
    })
}

/// One output channel: its data, weights and header counters.
struct ChannelData {
    /// Input channels (indices into the read channels, ascending frequency).
    channels: Vec<usize>,
    freq: Vec<f64>,
    low: f64,
    high: f64,
    uvw: Vec<f64>,
    vis: Vec<Complex<f32>>,
    wgt: Vec<f64>,
    rows: usize,
    /// `WSCNVIS`, `WSCIMGWG`, `WSCVWSUM`.
    count: u64,
    total: f64,
    visibility_weight_sum: f64,
}

impl ChannelData {
    fn central(&self) -> f64 {
        0.5 * (self.low + self.high)
    }
}

/// [`split_channels`] for `-doppler-factors` (issue #226): every
/// visibility placed on the frame grid ([`doppler::place`]), the imaging
/// weights formed on these entries (one grid for all with MF weighting, one
/// per output channel otherwise), and each output channel at its own centre
/// frequency, its band edges the grid's.
fn split_doppler(
    data: &input::StokesI,
    spec: &doppler::Spec,
    args: &Args,
    mf: bool,
) -> Result<Vec<ChannelData>, String> {
    let e = doppler::place(data, &args.doppler_rows, spec)?;
    let f_ref = e.data.freq[0];
    let imaging = if mf {
        Some(
            input::imaging_weights_of(
                &e.data,
                args.weight,
                args.size,
                args.scale,
                &args.tapers,
                args.padding,
                args.grid_options,
            )?
            .0,
        )
    } else {
        None
    };
    let mut out = Vec::with_capacity(spec.n);
    for (j, idx) in doppler::by_channel(&e, spec.n).into_iter().enumerate() {
        let gridding: Vec<f64> = match &imaging {
            Some(im) => idx
                .iter()
                .map(|&i| input::gridding_weight(e.data.weight[i], im[i]))
                .collect(),
            None => {
                let sub = doppler::subset(&e, &idx);
                input::gridding_weights_tapered(
                    &sub,
                    args.weight,
                    args.size,
                    args.scale,
                    &args.tapers,
                    args.padding,
                    args.grid_options,
                )?
                .weights
            }
        };
        let f_j = spec.centre(j);
        let s = f_ref / f_j;
        let (mut count, mut total, mut vsum) = (0u64, 0.0, 0.0);
        let (mut uvw, mut vis, mut wgt) = (Vec::new(), Vec::new(), Vec::new());
        let mut channels = Vec::new();
        for (&i, &g) in idx.iter().zip(&gridding) {
            if g == 0.0 {
                continue;
            }
            count += 1;
            total += g;
            vsum += f64::from(e.data.weight[i]);
            let u = &e.data.uvw[3 * i..3 * i + 3];
            uvw.extend_from_slice(&[u[0] * s, u[1] * s, u[2] * s]);
            vis.push(e.data.vis[i]);
            wgt.push(g);
            channels.push(e.input[i] as usize);
        }
        if total <= 0.0 {
            return Err(format!("output channel {j} has no weighted visibilities"));
        }
        channels.sort_unstable();
        channels.dedup();
        out.push(ChannelData {
            channels,
            freq: vec![f_j],
            low: f_j - 0.5 * spec.width,
            high: f_j + 0.5 * spec.width,
            rows: wgt.len(),
            uvw,
            vis,
            wgt,
            count,
            total,
            visibility_weight_sum: vsum,
        });
    }
    Ok(out)
}

/// Split `data` into the output channels, with MF weights (one weight grid
/// for all) or weights per output channel, and keep in each the rows with
/// weight there.
///
/// Issue #496: each output channel is gathered straight from `data` into
/// its kept rows (the rows with a nonzero gridding weight there), MF
/// channels on the pool. The counters are one serial sum per channel in row
/// and channel order over the kept rows; the rows left out add nothing to
/// them (every weight there is zero), so every array and counter is the
/// earlier copy-then-compact loop's bit for bit.
fn split_channels(
    data: input::StokesI,
    widths: &[f64],
    args: &Args,
    mf: bool,
) -> Result<Vec<ChannelData>, String> {
    let groups = spectral::channel_groups(&data.freq, None, args.channels_out)?;
    if mf {
        let (imaging, _) = input::imaging_weights_of(
            &data,
            args.weight,
            args.size,
            args.scale,
            &args.tapers,
            args.padding,
            args.grid_options,
        )?;
        let nchan = data.freq.len();
        let data = &data;
        let imaging = &imaging;
        let gridding = |row: usize, _: usize, c: usize| {
            if data.flag_row[row] {
                0.0
            } else {
                let k = row * nchan + c;
                input::gridding_weight(data.weight[k], imaging[k])
            }
        };
        let built: Vec<Result<ChannelData, String>> = groups
            .into_par_iter()
            .enumerate()
            .map(|(k, group)| gather_channel(data, widths, k, group, &gridding))
            .collect();
        // The first error in channel order, as the serial loop stopped there.
        built.into_iter().collect()
    } else {
        let rows = data.rows();
        let nchan = data.freq.len();
        let mut out = Vec::with_capacity(groups.len());
        for (k, group) in groups.into_iter().enumerate() {
            let m = group.len();
            let mut weight = Vec::with_capacity(rows * m);
            for row in 0..rows {
                for &c in &group {
                    weight.push(data.weight[row * nchan + c]);
                }
            }
            let sub = input::StokesI {
                uvw: data.uvw.clone(),
                freq: group.iter().map(|&c| data.freq[c]).collect(),
                vis: Vec::new(),
                weight,
                flag_row: data.flag_row.clone(),
                phase_dir: data.phase_dir,
                rows_total: data.rows_total,
                correlations: data.correlations.clone(),
                weight_spectrum: data.weight_spectrum,
                nonfinite: data.nonfinite,
            };
            let wgt = input::gridding_weights_tapered(
                &sub,
                args.weight,
                args.size,
                args.scale,
                &args.tapers,
                args.padding,
                args.grid_options,
            )?
            .weights;
            drop(sub);
            let gridding = |row: usize, j: usize, _: usize| wgt[row * m + j];
            out.push(gather_channel(&data, widths, k, group, &gridding)?);
        }
        Ok(out)
    }
}

/// Output channel `k` of `data` (input channels `group`): its rows with a
/// nonzero gridding weight, which `gridding(row, j, c)` gives for row `row`
/// and input channel `c`, the `j`-th of the group, and WSClean's counters.
fn gather_channel(
    data: &input::StokesI,
    widths: &[f64],
    k: usize,
    group: Vec<usize>,
    gridding: &(impl Fn(usize, usize, usize) -> f64 + Sync),
) -> Result<ChannelData, String> {
    let rows = data.rows();
    let nchan = data.freq.len();
    let m = group.len();
    let freq: Vec<f64> = group.iter().map(|&c| data.freq[c]).collect();
    let low = group
        .iter()
        .map(|&c| data.freq[c] - 0.5 * widths[c])
        .fold(f64::INFINITY, f64::min);
    let high = group
        .iter()
        .map(|&c| data.freq[c] + 0.5 * widths[c])
        .fold(f64::NEG_INFINITY, f64::max);
    // WSClean's counters over this channel's visibilities (flagged rows
    // carry zero gridding weight), and the rows kept: those with a nonzero
    // (or NaN) weight in this channel.
    let (mut count, mut total, mut vsum) = (0u64, 0.0, 0.0);
    let mut kept = Vec::new();
    for row in 0..rows {
        let mut any = false;
        for (j, &c) in group.iter().enumerate() {
            let g = gridding(row, j, c);
            if g != 0.0 {
                any = true;
                count += 1;
                total += g;
                vsum += f64::from(data.weight[row * nchan + c]);
            }
        }
        if any {
            kept.push(row);
        }
    }
    if total <= 0.0 {
        return Err(format!("output channel {k} has no weighted visibilities"));
    }
    let n = kept.len();
    let mut uvw = vec![0.0; 3 * n];
    let mut vis = vec![Complex::new(0.0f32, 0.0); n * m];
    let mut wgt = vec![0.0; n * m];
    if m > 0 {
        uvw.par_chunks_mut(3)
            .zip(vis.par_chunks_mut(m))
            .zip(wgt.par_chunks_mut(m))
            .zip(&kept)
            .for_each(|(((u, v), w), &row)| {
                u.copy_from_slice(&data.uvw[3 * row..3 * row + 3]);
                for (j, &c) in group.iter().enumerate() {
                    v[j] = data.vis[row * nchan + c];
                    w[j] = gridding(row, j, c);
                }
            });
    }
    Ok(ChannelData {
        channels: group,
        freq,
        low,
        high,
        uvw,
        vis,
        wgt,
        rows: n,
        count,
        total,
        visibility_weight_sum: vsum,
    })
}

/// The deconvolved output channels.
struct ChannelImages {
    psf: Vec<Vec<f64>>,
    restoring: Vec<gemclean::RestoringBeam>,
    /// The start of each channel's restoring-beam fit, pixels (WSClean's MFS
    /// fit starts from the smallest).
    fit_estimates: Vec<f64>,
    beam_peak: Vec<f64>,
    beam_f: Vec<f64>,
    dirty: Vec<Vec<f64>>,
    model: Vec<Vec<f64>>,
    residual: Vec<Vec<f64>>,
    /// The joined run (integrated), or one run per channel.
    joined: Option<gemclean::Outcome>,
    separate: Vec<gemclean::Outcome>,
    reference_frequency: Option<f64>,
    t_psf: f64,
    /// The multiscale part of the report (`-multiscale` only).
    multiscale: Option<String>,
    /// The report's `memory_estimate` (`-memory-limit` with `-multiscale`).
    memory_estimate: String,
}

/// A channel's measurement with its start model (`-start-model`), if any.
type StartedGrid<'a, T> = Started<'a, GridMeasurement<T>>;

fn deconvolve_channels<T: Real + Send + Sync>(
    args: &Args,
    chans: Vec<ChannelData>,
    weights: &[f64],
    central: &[f64],
    opts: Options,
) -> Result<ChannelImages, String> {
    let n = args.size;
    let t = Instant::now();
    let mut measurements: Vec<GridMeasurement<T>> = Vec::with_capacity(chans.len());
    let mut beams = Vec::with_capacity(chans.len());
    let mut restoring = Vec::with_capacity(chans.len());
    let mut psfs = Vec::with_capacity(chans.len());
    // WSClean's theoretic beam per channel: the start of its restoring-beam
    // fit; the multiscale scales use the smallest (`minTheoreticalBeamSize`).
    let theoretic_raw: Vec<Option<f64>> = chans
        .iter()
        .map(|c| multiscale::theoretic_beam(&c.uvw, &c.freq, &c.wgt, n, args.scale))
        .collect();
    let fit_estimates: Vec<f64> = theoretic_raw
        .iter()
        .map(|&b| gemclean::beam_fit_estimate(b, args.scale, args.tapers.gaussian_beam))
        .collect();
    let theoretic = args.multiscale.as_ref().and_then(|_| {
        theoretic_raw
            .iter()
            .flatten()
            .map(|b| b.max(args.tapers.gaussian_beam))
            .reduce(f64::min)
    });
    memory::trace("theoretic beams done");
    let mut planned = None;
    let mut memory_estimate = "null".to_string();
    if let (Some(limit), Some(ms), None) = (args.memory_limit, &args.multiscale, unestimated(args))
    {
        let beam = theoretic.map_or(0.0, |b| b / args.scale);
        let (ms, json) = check_memory_multiscale(args, ms, limit, &opts, &chans, beam)?;
        planned = Some(ms);
        memory_estimate = json;
    }
    for (k, c) in chans.into_iter().enumerate() {
        memory::trace(&format!("channel {k}: measurement and 2n PSF"));
        let m: GridMeasurement<T> = GridMeasurement::from_single_unprepared(
            c.uvw,
            c.freq,
            c.vis,
            c.wgt,
            n,
            args.scale,
            args.epsilon,
            opts,
        )?;
        let psf2n = m.psf_image_with(2 * n, args.wgridding && !args.beam_no_w)?;
        let m = if args.plan_reuse {
            m.prepare()?
        } else {
            m.without_plan_reuse()
        }
        .releasing_grids();
        let columns = if args.beam_band {
            m.band_columns(2 * n)
        } else {
            n + 1
        };
        beams.push(make_beam(args, n, &psf2n, args.patch, columns)?);
        restoring.push(gemclean::fit_restoring_beam(n, &psf2n, fit_estimates[k]));
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        psfs.push(psf);
        // Only the active visibilities, sorted, from here on, as on the
        // polarisation path (research/gemclean-mem-32b.md, arm V1).
        let mut m = if args.plan_reuse { m.compacted()? } else { m };
        // The plan holds the row coordinates; the measurement's own uvw is
        // read no more once compacted (issue #504).
        m.drop_uvw();
        if let Some(dir) = &args.replay_dump {
            let channel = replay::Channel {
                dirty: m.residual(&vec![0.0; n * n])?.0,
                psf2n,
                weight: weights[k],
                central: central[k],
                patch: args.patch,
                columns,
                beam_pixels: theoretic.map_or(0.0, |b| b / args.scale),
            };
            replay::dump(dir, k, weights.len(), n, &channel)?;
        }
        measurements.push(m);
        memory::mark(&format!("channel {}: psf and beam", measurements.len() - 1));
    }
    let t_psf = t.elapsed().as_secs_f64();
    let settings = Settings {
        gain: args.gain,
        cycle_stop: args.cycle_stop,
        major_fraction: args.mgain_misfit,
        threshold: args.threshold,
        auto_threshold: args.auto_threshold,
        max_components: effective_niter(args),
        max_major: args.nmiter,
        theta: args.theta,
        drift: args.drift,
        tau_min: args.tau_min,
        resync_every: args.resync_every,
        audit: args.audit,
        level: args.simd.map(|l| l.min(kernels::level())),
        tile: args.tile,
        lazy_bounds: args.lazy_bounds,
        stop_tolerance: args.stop_tolerance,
        subminor_set: args.fast_subminor,
        radler_residual: args.radler_residual,
    };
    let beam_peak = beams.iter().map(|b| b.peak).collect();
    let beam_f = beams.iter().map(|b| b.f).collect();
    let masking = args.masking.is_active().then_some(&args.masking);
    let grids = measurements;
    if !args.start_images.is_empty() && args.start_images.len() != grids.len() {
        return Err(format!(
            "-start-model: {} model images for {} output channels",
            args.start_images.len(),
            grids.len()
        ));
    }
    // -start-model: the residuals are those of start + model from here on.
    let measurements: Vec<StartedGrid<T>> = grids
        .iter()
        .enumerate()
        .map(|(k, m)| Started {
            inner: m,
            start: args.start_images.get(k).map(|s| &s[..]),
        })
        .collect();
    if let Some(ms) = &args.multiscale {
        let ms = &planned.unwrap_or_else(|| {
            let kc = if args.join_channels {
                measurements.len()
            } else {
                1
            };
            with_cache(ms, args.memory_limit, n, kc, || {
                let bytes = grids.iter().map(|m| m.residual_grid_bytes());
                bytes.max().unwrap_or(0)
            })
        });
        let beam_pixels = theoretic.map_or(0.0, |b| b / args.scale);
        let fit = args
            .fit_spectral_pol
            .filter(|_| args.join_channels)
            .map(|terms| PolynomialFit::new(terms, central.to_vec(), weights.to_vec()));
        let mut runs = Vec::new();
        if args.join_channels {
            let triples: Vec<(&StartedGrid<T>, &Beam, &[f64])> = measurements
                .iter()
                .zip(&beams)
                .zip(&psfs)
                .map(|((m, b), p)| (m, b, &p[..]))
                .collect();
            runs.push(multiscale::run_multiscale_masked(
                &triples,
                weights,
                fit.as_ref(),
                &settings,
                ms,
                beam_pixels,
                masking,
            )?);
        } else {
            for ((m, b), p) in measurements.iter().zip(&beams).zip(&psfs) {
                runs.push(multiscale::run_multiscale_masked(
                    &[(m, b, &p[..])],
                    &[1.0],
                    None,
                    &settings,
                    ms,
                    beam_pixels,
                    masking,
                )?);
                memory::mark(&format!("channel {}: clean", runs.len() - 1));
            }
        }
        memory::mark("clean: end");
        for (group, r) in runs.iter().enumerate() {
            print_multiscale(r, theoretic, group);
        }
        if args.save_masks {
            save_masks(args, scale_masks(&runs[0]))?;
        }
        report_masking(
            args,
            &runs
                .iter()
                .map(|r| r.joined.auto.as_ref())
                .collect::<Vec<_>>(),
            &runs
                .iter()
                .map(|r| &r.joined.integrated)
                .collect::<Vec<_>>(),
        )?;
        let json = arr(&runs
            .iter()
            .map(|r| r.to_json(ms, theoretic))
            .collect::<Vec<_>>());
        let (mut dirty, mut model, mut residual) = (Vec::new(), Vec::new(), Vec::new());
        let (mut joined, mut separate) = (None, Vec::new());
        for r in runs {
            let j = r.joined;
            dirty.extend(j.dirty);
            model.extend(j.model);
            residual.extend(j.residual);
            if args.join_channels {
                joined = Some(j.integrated);
            } else {
                separate.push(j.integrated);
            }
        }
        return Ok(ChannelImages {
            psf: psfs,
            restoring,
            fit_estimates,
            beam_peak,
            beam_f,
            dirty,
            model,
            residual,
            joined,
            separate,
            reference_frequency: fit.map(|f| f.reference),
            t_psf,
            multiscale: Some(json),
            memory_estimate,
        });
    }
    if args.join_channels {
        let pairs: Vec<(&Started<GridMeasurement<T>>, &Beam)> =
            measurements.iter().zip(&beams).collect();
        let fit = args
            .fit_spectral_pol
            .map(|terms| PolynomialFit::new(terms, central.to_vec(), weights.to_vec()));
        let j = if masking.is_some() {
            run_joined_masked(&pairs, 1, weights, 1.0, fit.as_ref(), &settings, masking)?
        } else {
            run_joined(&pairs, weights, fit.as_ref(), &settings)?
        };
        report_masking(args, &[j.auto.as_ref()], &[&j.integrated])?;
        if args.save_masks {
            let models: Vec<&[f64]> = j.model.iter().map(|m| &m[..]).collect();
            save_masks(args, plain_masks(args, &models)?)?;
        }
        memory::mark("clean: end");
        Ok(ChannelImages {
            psf: psfs,
            restoring,
            fit_estimates,
            beam_peak,
            beam_f,
            dirty: j.dirty,
            model: j.model,
            residual: j.residual,
            joined: Some(j.integrated),
            separate: Vec::new(),
            reference_frequency: fit.map(|f| f.reference),
            t_psf,
            multiscale: None,
            memory_estimate,
        })
    } else {
        let mut separate = Vec::with_capacity(measurements.len());
        let mut autos = Vec::new();
        for (m, b) in measurements.iter().zip(&beams) {
            if masking.is_some() {
                let (o, auto) = gemclean::run_masked(m, b, &settings, None, None, masking)?;
                separate.push(o);
                autos.push(auto);
            } else {
                separate.push(gemclean::run(m, b, &settings, None)?);
            }
            memory::mark(&format!("channel {}: clean", separate.len() - 1));
        }
        report_masking(
            args,
            &autos.iter().map(|a| a.as_ref()).collect::<Vec<_>>(),
            &separate.iter().collect::<Vec<_>>(),
        )?;
        Ok(ChannelImages {
            psf: psfs,
            restoring,
            fit_estimates,
            beam_peak,
            beam_f,
            dirty: separate.iter().map(|o| o.dirty.clone()).collect(),
            model: separate.iter().map(|o| o.model.clone()).collect(),
            residual: separate.iter().map(|o| o.residual.clone()).collect(),
            joined: None,
            separate,
            reference_frequency: None,
            t_psf,
            multiscale: None,
            memory_estimate,
        })
    }
}

/// `-replay`: deconvolve a `-replay-dump` directory with the image-domain
/// beam as major cycle (`replay::ImageMeasurement`), with this run's clean
/// options; writes `<name>-NNNN-{model,residual}.fits` (gridder layout, no
/// WCS) and `<name>-replay.json`.
fn run_replay(args: &Args, wall: Instant) -> Result<(), String> {
    let t = Instant::now();
    let chans = replay::load(&args.ms)?;
    let n = (chans[0].dirty.len() as f64).sqrt() as usize;
    if args.size != 0 && args.size != n {
        return Err(format!("-size {} but the dump is {n} pixels", args.size));
    }
    let beams = chans
        .iter()
        .map(|c| make_beam(args, n, &c.psf2n, c.patch, c.columns))
        .collect::<Result<Vec<_>, _>>()?;
    let psfs: Vec<Vec<f64>> = chans
        .iter()
        .map(|c| {
            let mut psf = vec![0.0; n * n];
            for i in 0..n {
                for j in 0..n {
                    psf[i * n + j] = c.psf2n[(i + n / 2) * 2 * n + j + n / 2];
                }
            }
            psf
        })
        .collect();
    let weights: Vec<f64> = chans.iter().map(|c| c.weight).collect();
    let central: Vec<f64> = chans.iter().map(|c| c.central).collect();
    let beam_pixels = chans[0].beam_pixels;
    let measurements: Vec<replay::ImageMeasurement> = chans
        .into_iter()
        .zip(&beams)
        .map(|(c, beam)| replay::ImageMeasurement {
            dirty: c.dirty,
            beam,
        })
        .collect();
    let t_load = t.elapsed().as_secs_f64();
    let settings = Settings {
        gain: args.gain,
        cycle_stop: args.cycle_stop,
        major_fraction: args.mgain_misfit,
        threshold: args.threshold,
        auto_threshold: args.auto_threshold,
        max_components: effective_niter(args),
        max_major: args.nmiter,
        theta: args.theta,
        drift: args.drift,
        tau_min: args.tau_min,
        resync_every: args.resync_every,
        audit: args.audit,
        level: args.simd.map(|l| l.min(kernels::level())),
        tile: args.tile,
        lazy_bounds: args.lazy_bounds,
        stop_tolerance: args.stop_tolerance,
        subminor_set: args.fast_subminor,
        radler_residual: args.radler_residual,
    };
    let masking = args.masking.is_active().then_some(&args.masking);
    let fit = args
        .fit_spectral_pol
        .map(|terms| PolynomialFit::new(terms, central.clone(), weights.clone()));
    let t = Instant::now();
    let (joined, ms_json) = if let Some(ms) = &args.multiscale {
        let ms = &with_cache(ms, args.memory_limit, n, measurements.len(), || {
            // The beams' FFT rows, filled by the image-plane major cycle.
            measurements.len() * 16 * n * (n + 1)
        });
        let triples: Vec<(&replay::ImageMeasurement, &Beam, &[f64])> = measurements
            .iter()
            .zip(&beams)
            .zip(&psfs)
            .map(|((m, b), p)| (m, b, &p[..]))
            .collect();
        let r = multiscale::run_multiscale_masked(
            &triples,
            &weights,
            fit.as_ref(),
            &settings,
            ms,
            beam_pixels,
            masking,
        )?;
        let theoretic = (beam_pixels > 0.0).then_some(beam_pixels * args.scale);
        print_multiscale(&r, theoretic, 0);
        let json = r.to_json(ms, theoretic);
        (r.joined, json)
    } else {
        let pairs: Vec<(&replay::ImageMeasurement, &Beam)> =
            measurements.iter().zip(&beams).collect();
        let j = if masking.is_some() {
            run_joined_masked(&pairs, 1, &weights, 1.0, fit.as_ref(), &settings, masking)?
        } else {
            run_joined(&pairs, &weights, fit.as_ref(), &settings)?
        };
        (j, "null".into())
    };
    let t_clean = t.elapsed().as_secs_f64();
    for (k, (model, residual)) in joined.model.iter().zip(&joined.residual).enumerate() {
        let path = |kind: &str| PathBuf::from(format!("{}-{k:04}-{kind}.fits", args.name));
        write_image(&path("model"), n, model, -64, &[], &[])?;
        write_image(&path("residual"), n, residual, -64, &[], &[])?;
    }
    let o = &joined.integrated;
    println!(
        "gemclean replay: {} channels of {n}^2, {} components, {} cycles, stop {:?}, \
         load {t_load:.1} s, clean {t_clean:.1} s{}",
        weights.len(),
        o.steps.len(),
        o.cycles.len(),
        o.stop,
        budget_log(o)
    );
    warn_lost_share(args.mgain_helps(), [(String::new(), o)]);
    let mut fields = vec![
        ("dump", text(&args.ms.display().to_string())),
        ("channels", weights.len().to_string()),
        ("size", n.to_string()),
        ("components", o.steps.len().to_string()),
        ("cycles", o.cycles.len().to_string()),
        ("stop", text(&format!("{:?}", o.stop))),
        ("model_sum", num(joined.model.iter().flatten().sum())),
        ("load_seconds", num(t_load)),
        ("clean_seconds", num(t_clean)),
        // research/p11-parallel-deconv.md 4: the minor + resync split.
        (
            "timings",
            obj(&[
                ("initial", num(o.timings.initial)),
                ("minor", num(o.timings.minor)),
                ("resync", num(o.timings.resync)),
                ("major", num(o.timings.major)),
                ("total", num(o.timings.total)),
            ]),
        ),
        ("wall_seconds", num(wall.elapsed().as_secs_f64())),
        ("multiscale", ms_json),
    ];
    if o.stop != StopReason::Threshold {
        fields.push(("residual_peak_abs", num(o.residual_peak_abs())));
        fields.push(("target_threshold", num(o.target_threshold)));
    }
    let json = obj(&fields);
    let path = format!("{}-replay.json", args.name);
    std::fs::write(&path, json + "\n").map_err(|e| format!("{path}: {e}"))
}

/// The weighted mean of `images` with `weights` (WSClean's `MakeMFSImage`).
fn weighted_mean(images: &[Vec<f64>], weights: &[f64]) -> Vec<f64> {
    let sum: f64 = weights.iter().sum();
    let mut out = vec![0.0; images[0].len()];
    for (img, &w) in images.iter().zip(weights) {
        for (o, v) in out.iter_mut().zip(img) {
            *o += v * w;
        }
    }
    for o in &mut out {
        *o /= sum;
    }
    out
}

/// An `n × n` PSF placed at the centre of a zero `2n × 2n` grid, for the
/// restoring-beam fit (whose main lobe lies well inside the crop).
fn embed_double(n: usize, psf: &[f64]) -> Vec<f64> {
    let mut out = vec![0.0; 4 * n * n];
    for i in 0..n {
        for j in 0..n {
            out[(i + n / 2) * 2 * n + j + n / 2] = psf[i * n + j];
        }
    }
    out
}

fn beam_cards(r: &gemclean::RestoringBeam, scale_deg: f64) -> Vec<Card> {
    vec![
        card(
            "BMAJ",
            Value::Float(r.major * scale_deg),
            "fitted restoring beam (deg)",
        ),
        card("BMIN", Value::Float(r.minor * scale_deg), ""),
        card("BPA", Value::Float(r.pa.to_degrees()), ""),
    ]
}

#[allow(clippy::too_many_arguments)]
fn write_set(
    prefix: &str,
    n: usize,
    bitpix: i32,
    base: &[Card],
    images: [&[f64]; 4],
    restoring: &gemclean::RestoringBeam,
    restore: bool,
) -> Result<(), String> {
    let path = |kind: &str| PathBuf::from(format!("{prefix}-{kind}.fits"));
    let [dirty, psf, model, residual] = images;
    write_image(&path("dirty"), n, dirty, bitpix, base, &[])?;
    write_image(&path("psf"), n, psf, bitpix, base, &[])?;
    let mut model_cards: Vec<Card> = base
        .iter()
        .filter(|(k, _, _)| k != "BUNIT")
        .cloned()
        .collect();
    model_cards.push(card("BUNIT", Value::Str("JY/PIXEL".into()), ""));
    write_image(&path("model"), n, model, bitpix, &model_cards, &[])?;
    write_image(&path("residual"), n, residual, bitpix, base, &[])?;
    if restore {
        let image = gemclean::restore(n, model, residual, restoring);
        write_image(&path("image"), n, &image, bitpix, base, &[])?;
    }
    Ok(())
}

/// An output channel's input channels, band edges, `WSCNVIS`, `WSCIMGWG`,
/// `WSCVWSUM` and rows gridded.
type ChannelMeta = (Vec<usize>, f64, f64, u64, f64, f64, usize);

/// More than one output channel: split, deconvolve (joined or one by one),
/// write each channel and the MFS images, as WSClean names them.
#[allow(clippy::too_many_arguments)]
fn run_channels(
    args: &Args,
    raw: &[String],
    data: input::StokesI,
    widths: &[f64],
    column: &str,
    wall: Instant,
    t_read: f64,
    averaging: Option<&AveragingCheck>,
) -> Result<(), String> {
    let n = args.size;
    let mf = args.mf_weighting.unwrap_or(args.join_channels);
    let phase_dir = data.phase_dir;
    let rows_read = data.rows();
    let nchan_read = data.freq.len();
    memory::mark("read");
    let t = Instant::now();
    let chans = match &args.doppler {
        Some(spec) => {
            let chans = split_doppler(&data, spec, args, mf)?;
            drop(data);
            chans
        }
        None => split_channels(data, widths, args, mf)?,
    };
    let t_weights = t.elapsed().as_secs_f64();
    memory::mark("weights");
    let averaging_imaging = averaging.map(|a| {
        let losses = a.imaging_losses(&chans);
        for (r, loss) in &losses {
            println!(
                "averaging: {} channels, predicted dirty peak loss {:.2} % at {:.3} deg \
                 (imaging weights; an upper bound on the restored-flux loss, which the \
                 deconvolution partly recovers)",
                a.used,
                100.0 * loss,
                r.to_degrees()
            );
        }
        losses
    });
    let weights: Vec<f64> = chans.iter().map(|c| c.total).collect();
    let central: Vec<f64> = chans.iter().map(ChannelData::central).collect();
    let meta: Vec<ChannelMeta> = chans
        .iter()
        .map(|c| {
            (
                c.channels.clone(),
                c.low,
                c.high,
                c.count,
                c.total,
                c.visibility_weight_sum,
                c.rows,
            )
        })
        .collect();
    let centres: Vec<f64> = meta.iter().map(|m| (m.1 + m.2) / 2.0).collect();
    check_start_frequencies(args, &centres)?;
    println!(
        "{}: {} rows ({column}, field {}), {} channels into {} output channels, {} weighting{}, {:.2} s read, {:.2} s weights",
        args.ms.display(),
        rows_read,
        args.field,
        nchan_read,
        chans.len(),
        if mf { "MF" } else { "per-channel" },
        if args.join_channels { ", joined" } else { "" },
        t_read,
        t_weights
    );
    let opts = Options {
        flip_v: true,
        flip_w: true,
        do_wgridding: args.wgridding,
        ..Options::default()
    };
    let mut out = if args.single {
        deconvolve_channels::<f32>(args, chans, &weights, &central, opts)?
    } else {
        deconvolve_channels::<f64>(args, chans, &weights, &central, opts)?
    };
    // -start-model: the models written, restored and predicted (per channel
    // and MFS) are the start model plus what this run added.
    for (k, start) in args.start_images.iter().enumerate() {
        let models = [
            out.model.get_mut(k),
            out.separate.get_mut(k).map(|o| &mut o.model),
        ];
        for model in models.into_iter().flatten() {
            for (m, s) in model.iter_mut().zip(start) {
                *m += s;
            }
        }
    }
    // The joined run's integrated model (the report's flux) likewise.
    if let (Some(j), false) = (&mut out.joined, args.start_images.is_empty()) {
        let mean = weighted_mean(&args.start_images, &weights);
        for (m, s) in j.model.iter_mut().zip(&mean) {
            *m += s;
        }
    }
    let averaging_json =
        averaging.map_or("null".into(), |a| a.to_json(averaging_imaging.as_deref()));
    let scale_deg = args.scale.to_degrees();
    let prefix = &args.name;
    let t = Instant::now();
    let components: Vec<usize> = match &out.joined {
        Some(j) => vec![j.steps.len(); meta.len()],
        None => out.separate.iter().map(|o| o.steps.len()).collect(),
    };
    let majors: Vec<usize> = match &out.joined {
        Some(j) => vec![j.cycles.len(); meta.len()],
        None => out.separate.iter().map(|o| o.cycles.len()).collect(),
    };
    for (k, (_, low, high, count, total, vsum, _)) in meta.iter().enumerate() {
        let mut base = fits::wcs_cards_band(phase_dir.0, phase_dir.1, n, args.scale, *low, *high);
        if args.pols[0] != Pol::I {
            stokes::set_stokes_card(&mut base, args.pols[0]);
        }
        base.extend(beam_cards(&out.restoring[k], scale_deg));
        base.extend([
            card(
                "WSCNVIS",
                Value::Float(*count as f64),
                "visibilities with nonzero weight",
            ),
            card(
                "WSCIMGWG",
                Value::Float(*total),
                "sum of the gridding weights",
            ),
            card("WSCVWSUM", Value::Float(*vsum), ""),
            card("WSCNITER", Value::Float(components[k] as f64), "components"),
            card("WSCMAJOR", Value::Float(majors[k] as f64), "major cycles"),
            card("ORIGIN", Value::Str("gemclean (snelkat)".into()), ""),
        ]);
        base.extend_from_slice(&args.obs_cards);
        write_set(
            &format!("{prefix}-{k:04}"),
            n,
            args.bitpix,
            &base,
            [&out.dirty[k], &out.psf[k], &out.model[k], &out.residual[k]],
            &out.restoring[k],
            args.restore,
        )?;
    }
    // MFS: weighted means; the restoring beam fitted on the MFS PSF.
    let psf_mfs = weighted_mean(&out.psf, &weights);
    let mfs_estimate = out
        .fit_estimates
        .iter()
        .copied()
        .fold(f64::INFINITY, f64::min);
    let restoring_mfs = gemclean::fit_restoring_beam(n, &embed_double(n, &psf_mfs), mfs_estimate);
    let low = meta.iter().map(|m| m.1).fold(f64::INFINITY, f64::min);
    let high = meta.iter().map(|m| m.2).fold(f64::NEG_INFINITY, f64::max);
    let mut base = fits::wcs_cards_band(phase_dir.0, phase_dir.1, n, args.scale, low, high);
    if args.pols[0] != Pol::I {
        stokes::set_stokes_card(&mut base, args.pols[0]);
    }
    base.extend(beam_cards(&restoring_mfs, scale_deg));
    base.extend([
        card(
            "WSCNVIS",
            Value::Float(meta.iter().map(|m| m.3).sum::<u64>() as f64),
            "visibilities with nonzero weight",
        ),
        card(
            "WSCIMGWG",
            Value::Float(weights.iter().sum()),
            "sum of the gridding weights",
        ),
        card("WSCVWSUM", Value::Float(meta.iter().map(|m| m.5).sum()), ""),
        card(
            "WSCNITER",
            Value::Float(components.iter().sum::<usize>() as f64),
            "components",
        ),
        card(
            "WSCMAJOR",
            Value::Float(majors.iter().copied().max().unwrap_or(0) as f64),
            "major cycles",
        ),
        card("ORIGIN", Value::Str("gemclean (snelkat)".into()), ""),
    ]);
    base.extend_from_slice(&args.obs_cards);
    let dirty_mfs = weighted_mean(&out.dirty, &weights);
    let model_mfs = weighted_mean(&out.model, &weights);
    let residual_mfs = weighted_mean(&out.residual, &weights);
    write_set(
        &format!("{prefix}-MFS"),
        n,
        args.bitpix,
        &base,
        [&dirty_mfs, &psf_mfs, &model_mfs, &residual_mfs],
        &restoring_mfs,
        args.restore,
    )?;
    let t_write = t.elapsed().as_secs_f64();
    memory::mark("write");
    let beam_json = |r: &gemclean::RestoringBeam| {
        obj(&[
            ("bmaj_deg", num(r.major * scale_deg)),
            ("bmin_deg", num(r.minor * scale_deg)),
            ("bpa_deg", num(r.pa.to_degrees())),
            ("fit_pixels", r.pixels.to_string()),
        ])
    };
    let channels_json: Vec<String> = meta
        .iter()
        .enumerate()
        .map(|(k, (input, low, high, count, total, _, rows))| {
            obj(&[
                ("index", k.to_string()),
                (
                    "input_channels",
                    arr(&input.iter().map(|c| c.to_string()).collect::<Vec<_>>()),
                ),
                ("band_low_hz", num(*low)),
                ("band_high_hz", num(*high)),
                ("central_hz", num(central[k])),
                ("weight_sum", num(*total)),
                ("visibilities_weighted", count.to_string()),
                ("rows_gridded", rows.to_string()),
                ("beam_peak", num(out.beam_peak[k])),
                ("f_outside_patch", num(out.beam_f[k])),
                ("restoring_beam", beam_json(&out.restoring[k])),
                (
                    "run",
                    out.separate
                        .get(k)
                        .map_or("null".into(), |o| o.to_json(None)),
                ),
            ])
        })
        .collect();
    if let Some(j) = &out.joined {
        println!(
            "joined: {} components, {} major cycles, {} resyncs, stop {:?}; Q/Q0 {:.4e}{}",
            j.steps.len(),
            j.cycles.len(),
            j.resyncs.total(),
            j.stop,
            j.q_final / j.q0,
            budget_log(j)
        );
        warn_lost_share(args.mgain_helps(), [(String::new(), j)]);
    } else {
        for (k, o) in out.separate.iter().enumerate() {
            println!(
                "channel {k}: {} components, {} major cycles, stop {:?}; Q/Q0 {:.4e}{}",
                o.steps.len(),
                o.cycles.len(),
                o.stop,
                o.q_final / o.q0,
                budget_log(o)
            );
        }
        warn_lost_share(
            args.mgain_helps(),
            out.separate
                .iter()
                .enumerate()
                .map(|(k, o)| (format!("channel {k}"), o)),
        );
    }
    let model_json = update_model(args)?;
    // -memory-report on this path too (research/gemclean-mem-32.md, arm 0).
    let memory_json = memory_section(args);
    let argv: Vec<String> = raw.iter().map(|s| text(s)).collect();
    let mut fields = vec![
        ("tool", text("gemclean")),
        ("version", text(env!("CARGO_PKG_VERSION"))),
        ("argv", arr(&argv)),
        ("ms", text(&args.ms.display().to_string())),
        ("data_column", text(column)),
        ("model_update", model_json),
        ("field", args.field.to_string()),
        (
            "scans",
            if args.scans.is_empty() {
                "null".into()
            } else {
                arr(&args.scans.iter().map(|x| x.to_string()).collect::<Vec<_>>())
            },
        ),
        ("unit_weights", args.unit_weights.to_string()),
        ("channels_read", nchan_read.to_string()),
        ("channels_out", meta.len().to_string()),
        ("join_channels", args.join_channels.to_string()),
        ("mf_weighting", mf.to_string()),
        (
            "fit_spectral_pol",
            args.fit_spectral_pol
                .map_or("null".into(), |t| t.to_string()),
        ),
        ("reference_frequency_hz", opt(out.reference_frequency)),
        ("average_channels", args.average_channels.to_string()),
        ("averaging", averaging_json),
        (
            "channel_range",
            args.channel_range
                .map_or("null".into(), |(a, b)| arr(&[a.to_string(), b.to_string()])),
        ),
        ("size", n.to_string()),
        ("scale_arcsec", num(args.scale.to_degrees() * 3600.0)),
        ("gridder_single", args.single.to_string()),
        ("wgridder_accuracy", num(args.epsilon)),
        ("phase_dir_rad", arr(&[num(phase_dir.0), num(phase_dir.1)])),
        ("channels", arr(&channels_json)),
        (
            "multiscale",
            out.multiscale.clone().unwrap_or_else(|| "null".into()),
        ),
        ("memory_estimate", out.memory_estimate.clone()),
        ("mfs_restoring_beam", beam_json(&restoring_mfs)),
        (
            "run",
            out.joined
                .as_ref()
                .map_or("null".into(), |j| j.to_json(None)),
        ),
        (
            "seconds",
            obj(&[
                ("read", num(t_read)),
                ("weights", num(t_weights)),
                ("psf_and_beams", num(out.t_psf)),
                ("write", num(t_write)),
                ("wall", num(wall.elapsed().as_secs_f64())),
            ]),
        ),
        ("threads", rayon::current_num_threads().to_string()),
        (
            "peak_memory_bytes",
            gemclean::peak_memory_bytes().map_or("null".into(), |b| b.to_string()),
        ),
        ("memory", memory_json),
    ];
    // Only with -start-model, so that other reports are unchanged.
    if let Some(p) = &args.start_model {
        fields.push(("start_model", start_json(args, p, Some(&weights))));
    }
    // Only with -doppler-factors, likewise (issue #226).
    if let Some(d) = &args.doppler {
        fields.push((
            "doppler",
            obj(&[
                ("factors", text(&d.factors.path.display().to_string())),
                ("frame", text(&d.factors.frame)),
                ("mode", text(d.mode.name())),
                ("start_hz", num(d.start)),
                ("width_hz", num(d.width)),
                ("channels", d.n.to_string()),
            ]),
        ));
    }
    let report = obj(&fields);
    std::fs::write(format!("{prefix}-report.json"), report + "\n").map_err(|e| e.to_string())?;
    println!("wall {:.2} s", wall.elapsed().as_secs_f64());
    Ok(())
}

// ---------------------------------------------------------------------------
// Several polarisations (task G9, research/g9-stokes.md).

/// One imaged output channel and polarisation: its rows with weight and the
/// gridding weights (its counters are kept apart, in `meta`).
struct PolEntry {
    uvw: Vec<f64>,
    vis: Vec<Complex<f32>>,
    wgt: Vec<f64>,
}

/// The weight sources and channel group (MF: usize::MAX) of an imaging-weight grid.
type WeightKey = (Vec<usize>, usize);

/// The images of a polarisation run, per entry (channel-major).
struct PolImages {
    /// The images in the form they are held in (research/iquv-mem2.md):
    /// the writer makes each dense while it writes it.
    psf: Vec<Image>,
    restoring: Vec<gemclean::RestoringBeam>,
    /// The start of each channel's restoring-beam fit, pixels.
    fit_estimates: Vec<f64>,
    /// Per entry: the index of its beam, and whether it is the first
    /// polarisation's of its channel.
    shared_beam: Vec<bool>,
    dirty: Vec<Image>,
    model: Vec<Image>,
    residual: Vec<Image>,
    /// Components and major cycles per entry.
    components: Vec<usize>,
    majors: Vec<usize>,
    runs_json: Vec<String>,
    reference_frequency: Option<f64>,
    t_psf: f64,
}

/// Component budget taking an all-zero `-fits-mask` into account (#570):
/// in WSClean 3.7 / Radler (`radler.cc` `ReadMask`, `generic_clean.cc:70`), an
/// all-zero mask is accepted and `FindWithMask` returns `None`, cleaning zero
/// components without running minor or major cycles (unless
/// `-fits-mask-after-auto` runs phase 1 unmasked).
fn effective_niter(args: &Args) -> usize {
    if !args.fits_after_auto
        && args
            .masking
            .fits
            .as_ref()
            .is_some_and(|m| !m.iter().any(|&v| v))
    {
        0
    } else {
        args.niter
    }
}

fn clean_settings(args: &Args) -> Settings {
    Settings {
        gain: args.gain,
        cycle_stop: args.cycle_stop,
        major_fraction: args.mgain_misfit,
        threshold: args.threshold,
        auto_threshold: args.auto_threshold,
        max_components: effective_niter(args),
        max_major: args.nmiter,
        theta: args.theta,
        drift: args.drift,
        tau_min: args.tau_min,
        resync_every: args.resync_every,
        audit: args.audit,
        level: args.simd.map(|l| l.min(kernels::level())),
        tile: args.tile,
        lazy_bounds: args.lazy_bounds,
        stop_tolerance: args.stop_tolerance,
        subminor_set: args.fast_subminor,
        radler_residual: args.radler_residual,
    }
}

/// A fingerprint of an entry's rows and gridding weights (two 64-bit
/// multiply-rotate hashes of the bits, `-0.0` as `0.0`), so that a later
/// polarisation finds an earlier one with the same rows and weights
/// without keeping its arrays (research/gemclean-memory.md).
fn fingerprint(uvw: &[f64], wgt: &[f64]) -> (u64, u64) {
    let (mut a, mut b) = (0x9e37_79b9_7f4a_7c15u64, 0xc2b2_ae3d_27d4_eb4fu64);
    let lengths = [uvw.len() as f64, wgt.len() as f64];
    for x in lengths.iter().chain(uvw).chain(wgt) {
        let v = (x + 0.0).to_bits();
        a = (a ^ v).wrapping_mul(0x0000_0100_0000_01b3).rotate_left(23);
        b = (b ^ v.rotate_left(17))
            .wrapping_mul(0xff51_afd7_ed55_8ccd)
            .rotate_left(31);
    }
    (a, b)
}

/// An earlier polarisation with a beam of its own: the fingerprint of its rows
/// and weights, its entry and its beam.
type Earlier = ((u64, u64), usize, usize);

/// The measurements, beams and per-channel PSFs of a polarisation run, built
/// entry by entry (channel-major index `e = k × npol + p`) as each
/// polarisation is read, so that neither every polarisation's band nor every
/// entry's gridding arrays are held at once (research/gemclean-memory.md).
struct PolBuild<T: Real> {
    npol: usize,
    measurements: Vec<Option<GridMeasurement<T>>>,
    beams: Vec<Beam>,
    beam_of: Vec<usize>,
    /// Per entry: whether its beam is its channel's first polarisation's.
    shared_beam: Vec<bool>,
    restoring: Vec<gemclean::RestoringBeam>,
    /// The start of each channel's restoring-beam fit, pixels.
    fit_estimates: Vec<f64>,
    psfs: Vec<Image>,
    /// Per channel: the earlier polarisations with a beam of their own, by
    /// the fingerprint of their rows and weights, entry and beam.
    earlier: Vec<Vec<Earlier>>,
    t_psf: f64,
    /// `-reorder`: the file each compacted entry's visibilities go to.
    vis_file: Option<Arc<TempFile>>,
}

impl<T: Real + Send + Sync> PolBuild<T> {
    fn new(kout: usize, npol: usize, vis_file: Option<Arc<TempFile>>) -> Self {
        let ne = kout * npol;
        PolBuild {
            npol,
            measurements: (0..ne).map(|_| None).collect(),
            beams: Vec::new(),
            beam_of: vec![usize::MAX; ne],
            shared_beam: vec![false; ne],
            restoring: Vec::with_capacity(kout),
            fit_estimates: Vec::with_capacity(kout),
            psfs: Vec::with_capacity(kout),
            earlier: (0..kout).map(|_| Vec::new()).collect(),
            t_psf: 0.0,
            vis_file,
        }
    }

    /// Entry `e`'s measurement, and its PSF and beam unless an earlier
    /// polarisation of its channel has the same rows and gridding weights,
    /// bit for bit (GeMClean's exact values need each measurement's own PSF).
    /// Every channel's first polarisation must be added before its others,
    /// and the first polarisations in channel order.
    fn add(
        &mut self,
        args: &Args,
        e: usize,
        c: PolEntry,
        freq: &[f64],
        opts: Options,
    ) -> Result<(), String> {
        let t = Instant::now();
        let n = args.size;
        let npol = self.npol;
        let (k, p) = (e / npol, e % npol);
        let print = fingerprint(&c.uvw, &c.wgt);
        if p == 0 {
            let b = multiscale::theoretic_beam(&c.uvw, freq, &c.wgt, n, args.scale);
            self.fit_estimates.push(gemclean::beam_fit_estimate(
                b,
                args.scale,
                args.tapers.gaussian_beam,
            ));
        }
        let m: GridMeasurement<T> = GridMeasurement::from_single_unprepared(
            c.uvw,
            freq.to_vec(),
            c.vis,
            c.wgt,
            n,
            args.scale,
            args.epsilon,
            opts,
        )?;
        // The fingerprint finds the earlier entry; its rows and normalised
        // weights, compared value by value, make the shared beam exactly
        // this entry's own.
        // A parked earlier entry is read back for the comparison
        // (research/iquv-mem.md) and parked again after this entry is in.
        let mut found = None;
        for &(f, ec, eb) in &self.earlier[k] {
            let Some(x) = self.measurements[ec].as_ref() else {
                continue;
            };
            if f == print {
                x.unpark()?;
                if m.same_rows_and_weights(x) {
                    found = Some((ec, eb));
                    break;
                }
                x.release()?;
            }
        }
        let same = found.map(|x| x.1);
        let psf2n = if p == 0 || same.is_none() {
            // -reorder: one w-plane's grid at a time (issue #503).
            let held = if self.vis_file.is_some() {
                REORDER_PSF_GRIDS_HELD
            } else {
                PSF_GRIDS_HELD
            };
            Some(m.psf_image_held(2 * n, args.wgridding && !args.beam_no_w, held)?)
        } else {
            None
        };
        // The same rows and weights make the same plan: share it.
        let m = match (args.plan_reuse, found) {
            (true, Some((ec, _))) => {
                let other = self.measurements[ec].as_ref().expect("built before");
                m.sharing_plan_of(other)?
            }
            (true, None) => m.prepare()?,
            (false, _) => m.without_plan_reuse(),
        }
        .releasing_grids();
        match psf2n {
            Some(psf2n) => {
                if npol > 1 && same.is_none() && p + 1 < npol {
                    self.earlier[k].push((print, e, self.beams.len()));
                }
                let columns = if args.beam_band {
                    m.band_columns(2 * n)
                } else {
                    n + 1
                };
                let mut beam = Beam::from_double_band(n, &psf2n, args.patch, columns)?;
                // -reorder: the resyncs read the beam's spectrum from the
                // file (research/iquv-mem2.md).
                if let Some(f) = &self.vis_file {
                    beam.park_spectrum(f)?;
                    // The exterior waits in the file until the clean
                    // (research/iquv-memory.md).
                    beam.park_exterior(f)?;
                }
                self.beams.push(beam);
                if p == 0 {
                    self.restoring.push(gemclean::fit_restoring_beam(
                        n,
                        &psf2n,
                        self.fit_estimates[k],
                    ));
                    let mut psf = vec![0.0; n * n];
                    for i in 0..n {
                        for j in 0..n {
                            psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
                        }
                    }
                    self.psfs.push(Image::from_vec(psf));
                }
                self.beam_of[e] = self.beams.len() - 1;
                self.shared_beam[e] = p == 0;
            }
            None => {
                let first = self.beam_of[e - p];
                self.beam_of[e] = same.unwrap_or(first);
                self.shared_beam[e] = same == Some(first);
            }
        }
        // Only the active visibilities, sorted, from here on.
        let m = if args.plan_reuse { m.compacted()? } else { m };
        // -reorder: the compacted visibilities wait in a file between uses.
        let m = match &self.vis_file {
            Some(f) => m.on_disk(f)?,
            None => m,
        };
        // -reorder: the plan and weights wait in the file until a residual
        // needs them (research/iquv-mem.md). A shared plan is parked with
        // this entry, and the earlier entry's with it.
        let mut m = m;
        if let Some(f) = &self.vis_file {
            m.park(f)?;
        }
        self.measurements[e] = Some(m);
        // The row coordinates are compared only within a channel; once its
        // last polarisation is in, a compacted entry's uvw is read no more
        // (its plan holds the row coordinates), with or without -reorder
        // (issue #505).
        if p + 1 == npol {
            for x in self.measurements[k * npol..(k + 1) * npol]
                .iter_mut()
                .flatten()
            {
                x.drop_uvw();
            }
        }
        memory::mark(&format!("entry {e}: psf and beam"));
        self.t_psf += t.elapsed().as_secs_f64();
        Ok(())
    }
}

/// A file removed when this is dropped, if it is still there (`-reorder`'s
/// kept dirty images, also after an error).
struct RemoveOnDrop(PathBuf);

impl Drop for RemoveOnDrop {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.0);
    }
}

fn deconvolve_pols<T: Real + Send + Sync>(
    args: &Args,
    built: PolBuild<T>,
    totals: &[f64],
    central: &[f64],
) -> Result<PolImages, String> {
    let n = args.size;
    let npol = args.pols.len();
    let kout = central.len();
    let PolBuild {
        measurements,
        mut beams,
        beam_of,
        shared_beam,
        restoring,
        fit_estimates,
        psfs,
        t_psf,
        ..
    } = built;
    let measurements: Vec<GridMeasurement<T>> = measurements
        .into_iter()
        .map(|m| m.ok_or("an entry was not built"))
        .collect::<Result<_, _>>()?;
    let ne = measurements.len();
    if ne != kout * npol {
        return Err("one entry per output channel and polarisation is needed".into());
    }
    // -reorder parked the exteriors while the PSFs were gridded; the steps
    // gather from them (research/iquv-memory.md).
    for b in &mut beams {
        b.unpark_exterior()?;
    }
    if memory::counting() {
        // Summed over the entries, by buffer (research/gemclean-memory.md).
        let mut sums: Vec<(String, usize)> = Vec::new();
        let mut add = |label: String, bytes: usize| match sums.iter_mut().find(|x| x.0 == label) {
            Some(x) => x.1 += bytes,
            None => sums.push((label, bytes)),
        };
        // A shared plan and its weights once.
        let mut plans = Vec::new();
        for m in &measurements {
            let key = m.plan_key();
            let shared = key != 0 && plans.contains(&key);
            plans.push(key);
            for (label, bytes) in m.memory() {
                if shared
                    && (label.starts_with("gridder:") || label.starts_with("measurement: weights"))
                {
                    continue;
                }
                add(format!("{label} ({} entries)", ne), bytes);
            }
        }
        for b in &beams {
            for (label, bytes) in b.memory() {
                add(format!("{label} ({} beams)", beams.len()), bytes);
            }
        }
        add(
            format!("psf n x n crops ({} channels)", psfs.len()),
            psfs.iter().map(Image::bytes).sum(),
        );
        for (label, bytes) in sums {
            memory::note(&label, bytes);
        }
        memory::note("one n x n f64 image", n * n * 8);
    }
    let settings = clean_settings(args);
    let pair = |e: usize| (&measurements[e], &beams[beam_of[e]]);
    let mut dirty = vec![Image::default(); ne];
    let mut model = vec![Image::default(); ne];
    let mut residual = vec![Image::default(); ne];
    let mut components = vec![0; ne];
    let mut majors = vec![0; ne];
    let mut runs_json = Vec::new();
    let mut reference_frequency = None;
    let joined_channels = args.join_channels && kout > 1;
    // Groups of entries deconvolved together, with their channel weights
    // (radler's `image_weight` of each channel's first entry in the group).
    let mut groups: Vec<(Vec<usize>, usize)> = Vec::new(); // (entries, npol in group)
    if args.join_pols {
        if joined_channels || kout == 1 {
            groups.push(((0..ne).collect(), npol));
        } else {
            for k in 0..kout {
                groups.push(((k * npol..(k + 1) * npol).collect(), npol));
            }
        }
    } else {
        for p in 0..npol {
            if joined_channels {
                groups.push(((0..kout).map(|k| k * npol + p).collect(), 1));
            } else {
                for k in 0..kout {
                    groups.push((vec![k * npol + p], 1));
                }
            }
        }
    }
    let masking = args.masking.is_active().then_some(&args.masking);
    if masking.is_some() && groups.iter().any(|(m, _)| m.len() == 1) {
        return Err("masks with several polarisations need -join-polarizations".into());
    }
    let mut autos: Vec<mask::AutoState> = Vec::new();
    let mut outcomes: Vec<gemclean::Outcome> = Vec::new();
    // With -reorder the dirty images stay in their files until the
    // measurements and beams are dropped (research/gemclean-memory2.md).
    let mut kept_dirty: Vec<(RemoveOnDrop, Vec<usize>)> = Vec::new();
    let mut lost = Vec::new();
    for (members, gpol) in groups {
        let label = format!("polarization group {members:?}");
        let log_group = |o: &gemclean::Outcome| {
            if o.stop != StopReason::Threshold {
                println!(
                    "polarization group {members:?}: {} components, {} major cycles, stop {:?}{}",
                    o.steps.len(),
                    o.cycles.len(),
                    o.stop,
                    budget_log(o)
                );
            }
        };
        if members.len() == 1 {
            let e = members[0];
            let (m, b) = pair(e);
            let o = gemclean::run(m, b, &settings, None)?;
            log_group(&o);
            lost.extend(o.lost_share().map(|l| (label, l)));
            components[e] = o.steps.len();
            majors[e] = o.cycles.len();
            runs_json.push(o.to_json(None));
            dirty[e] = Image::compact(o.dirty);
            model[e] = Image::compact(o.model);
            residual[e] = Image::compact(o.residual);
        } else {
            let pairs: Vec<(&GridMeasurement<T>, &Beam)> =
                members.iter().map(|&e| pair(e)).collect();
            let nch = members.len() / gpol;
            let w: Vec<f64> = (0..nch).map(|k| totals[members[k * gpol]]).collect();
            let cen: Vec<f64> = (0..nch)
                .map(|k| central[members[k * gpol] / npol])
                .collect();
            let fit = args
                .fit_spectral_pol
                .filter(|_| nch > 1)
                .map(|terms| PolynomialFit::new(terms, cen, w.clone()));
            let norm = if gpol > 1 {
                stokes::normalisation(&args.pols)
            } else {
                1.0
            };
            // The masks act on the group's integrated residual, and the
            // automatic mask is the union of every entry's nonzero model
            // pixels, as radler's (research/e2b-misses.md, arm A5).
            // The dirty images wait in a file beside the outputs
            // (research/gemclean-memory.md).
            let spill = spill_path(args, runs_json.len());
            let (integrated, auto, images) = if args.reorder {
                let j = run_joined_spill_kept(
                    &pairs,
                    gpol,
                    &w,
                    norm,
                    fit.as_ref(),
                    &settings,
                    masking,
                    &spill,
                );
                kept_dirty.push((RemoveOnDrop(spill), members.clone()));
                let j = j?;
                (j.integrated, j.auto, (j.dirty, j.model, j.residual))
            } else {
                let j = run_joined_spilling_compact(
                    &pairs,
                    gpol,
                    &w,
                    norm,
                    fit.as_ref(),
                    &settings,
                    masking,
                    Some(&spill),
                )?;
                // One image widened at a time, then compacted as before
                // (the same forms and values): widening them all at once
                // set the run's peak (issue #506).
                let compact = |v: Vec<Image>| -> Result<Vec<Image>, String> {
                    v.into_iter()
                        .map(|i| Ok(Image::compact(i.into_vec()?)))
                        .collect()
                };
                (
                    j.integrated,
                    j.auto,
                    (compact(j.dirty)?, compact(j.model)?, compact(j.residual)?),
                )
            };
            if let Some(f) = &fit {
                reference_frequency = Some(f.reference);
            }
            log_group(&integrated);
            lost.extend(integrated.lost_share().map(|l| (label, l)));
            runs_json.push(integrated.to_json(None));
            autos.extend(auto);
            let mut dirty_of = images.0.into_iter();
            for (e, (m, r)) in members.iter().zip(images.1.into_iter().zip(images.2)) {
                components[*e] = integrated.steps.len();
                majors[*e] = integrated.cycles.len();
                dirty[*e] = dirty_of.next().unwrap_or_default();
                model[*e] = m;
                residual[*e] = r;
            }
            outcomes.push(integrated);
        }
        memory::mark(&format!("group of {}: clean", runs_json.len()));
    }
    if let Some(w) = lost_share_warning(args.mgain_helps(), &lost, runs_json.len()) {
        warn(&w);
    }
    if !kept_dirty.is_empty() {
        drop(measurements);
        drop(beams);
        memory::mark("measurements and beams dropped");
        for (path, members) in kept_dirty {
            for (e, d) in members
                .iter()
                .zip(spill_read(&path.0, members.len(), n * n)?)
            {
                dirty[*e] = d;
            }
        }
    }
    if masking.is_some() {
        let a: Vec<Option<&mask::AutoState>> = autos.iter().map(Some).collect();
        let o: Vec<&gemclean::Outcome> = outcomes.iter().collect();
        report_masking(args, &a, &o)?;
    }
    Ok(PolImages {
        psf: psfs,
        restoring,
        fit_estimates,
        shared_beam,
        dirty,
        model,
        residual,
        components,
        majors,
        runs_json,
        reference_frequency,
        t_psf,
    })
}

/// Several polarisations: read each, weight them as WSClean's cache does
/// ([`stokes::weight_sources`]), deconvolve (joined or not, with or without
/// joined channels) and write WSClean's file names and header counters.
/// `-reorder`'s read (research/gemclean-memory2.md): every polarisation's
/// cells per output channel in a temporary file (chunk by chunk, in row
/// order), the rows' uvw and FLAG_ROW, and the finished imaging-weight grids.
struct Reordered {
    file: TempFile,
    /// `at[p][k]`: the chunks of polarisation `p`, output channel `k`:
    /// (offset of the visibilities, offset of the weights, rows).
    at: Vec<Vec<Vec<(u64, u64, usize)>>>,
    widths: Vec<usize>,
    groups: Vec<Vec<usize>>,
    uvw: Vec<f64>,
    flag_row: Vec<bool>,
    grids: Vec<(WeightKey, stokes::ImagingGrid)>,
}

impl Reordered {
    fn read(
        args: &Args,
        selection: &Selection,
        groups: &[Vec<usize>],
        all: &[usize],
        mf: bool,
        sources_of: &dyn Fn(usize) -> Vec<usize>,
    ) -> Result<Reordered, String> {
        let npol = args.pols.len();
        let b = input::band(&args.ms, selection)?;
        let mut grids: Vec<(WeightKey, stokes::ImagingGrid)> = Vec::new();
        for (k, group) in groups.iter().enumerate() {
            for p in 0..npol {
                let key = (sources_of(p), if mf { usize::MAX } else { k });
                if !grids.iter().any(|(c, _)| *c == key) {
                    let chans = if mf { all } else { &group[..] };
                    let g = stokes::ImagingGrid::new(
                        &b.freq,
                        chans,
                        args.weight,
                        args.size,
                        args.scale,
                        args.padding,
                        args.grid_options,
                    )?;
                    grids.push((key, g));
                }
            }
        }
        let file = TempFile::create(scratch::temp_path(
            args.temp_dir.as_deref(),
            &args.name,
            "read",
        ))?;
        let mut at = vec![vec![Vec::new(); groups.len()]; npol];
        let (mut uvw, mut flag_row) = (Vec::new(), Vec::new());
        let mut vis = Vec::new();
        let mut wgt = Vec::new();
        // One pass over the MS for every polarisation (issue #465): each
        // range of rows is read once and arrives formed as each
        // polarisation, in `args.pols`' order.
        let mut sink = |cs: &[input::StokesI]| -> Result<(), String> {
            let c0 = &cs[0];
            let r = c0.rows();
            uvw.extend_from_slice(&c0.uvw);
            flag_row.extend_from_slice(&c0.flag_row);
            for (p, c) in cs.iter().enumerate() {
                let nchan = c.freq.len();
                // A grid is filled source by source (polarisations in
                // order), rows in order, as imaging_weights fills it: here
                // its first source; the others are added from the file
                // after the pass.
                for (key, g) in grids.iter_mut() {
                    if key.0.first() == Some(&p) {
                        g.add(c)?;
                    }
                }
                for (k, group) in groups.iter().enumerate() {
                    vis.clear();
                    wgt.clear();
                    for row in 0..r {
                        for &ch in group {
                            vis.push(c.vis[row * nchan + ch]);
                            wgt.push(c.weight[row * nchan + ch]);
                        }
                    }
                    let ov = file.append_c32(&vis)?;
                    let ow = file.append_f32(&wgt)?;
                    at[p][k].push((ov, ow, r));
                }
            }
            Ok(())
        };
        let h = input::read_ms_chunks_pols(&args.ms, selection, &args.pols, &mut sink)?;
        if let Some(w) = input::nonfinite_warning(&args.ms, &h.nonfinite) {
            println!("warning: {w}");
        }
        if h.freq.len() != b.freq.len() {
            return Err("the polarisations differ in rows or channels".into());
        }
        // The grids' other sources, each over all its rows in order, from
        // the weights in the file (the channel groups cover the band).
        let nchan = b.freq.len();
        let mut covered = vec![false; nchan];
        for &ch in groups.iter().flatten() {
            covered[ch] = true;
        }
        for (key, g) in grids.iter_mut() {
            for &s in key.0.iter().skip(1) {
                if !covered.iter().all(|&c| c) {
                    return Err("-reorder: the output channels do not cover the band".into());
                }
                let mut row0 = 0;
                for (i, &(_, _, r)) in at[s][0].iter().enumerate() {
                    let mut weight = vec![0.0f32; r * nchan];
                    for (k, group) in groups.iter().enumerate() {
                        let (_, ow, rk) = at[s][k][i];
                        if rk != r {
                            return Err("the polarisations differ in rows or channels".into());
                        }
                        let w = file.read_f32(ow, r * group.len())?;
                        for row in 0..r {
                            for (j, &ch) in group.iter().enumerate() {
                                weight[row * nchan + ch] = w[row * group.len() + j];
                            }
                        }
                    }
                    let c = input::StokesI {
                        uvw: uvw[3 * row0..3 * (row0 + r)].to_vec(),
                        freq: b.freq.clone(),
                        vis: Vec::new(),
                        weight,
                        flag_row: flag_row[row0..row0 + r].to_vec(),
                        phase_dir: b.phase_dir,
                        rows_total: b.rows_total,
                        correlations: b.correlations.clone(),
                        weight_spectrum: h.weight_spectrum,
                        nonfinite: h.nonfinite,
                    };
                    g.add(&c)?;
                    row0 += r;
                }
                if row0 != flag_row.len() {
                    return Err("the polarisations differ in rows or channels".into());
                }
            }
        }
        for (_, g) in grids.iter_mut() {
            g.finish(&args.tapers)?;
        }
        Ok(Reordered {
            file,
            at,
            widths: groups.iter().map(Vec::len).collect(),
            groups: groups.to_vec(),
            uvw,
            flag_row,
            grids,
        })
    }

    /// Polarisation `p`'s cells of output channel `k` (`rows × m`): the
    /// visibilities, the weights and the imaging weights of the grid `key`.
    #[allow(clippy::type_complexity)]
    fn load(
        &self,
        p: usize,
        k: usize,
        key: &WeightKey,
    ) -> Result<(Vec<Complex<f32>>, Vec<f32>, Vec<f32>), String> {
        let m = self.widths[k];
        let rows = self.flag_row.len();
        let mut vis = Vec::with_capacity(rows * m);
        let mut wgt = Vec::with_capacity(rows * m);
        for &(ov, ow, r) in &self.at[p][k] {
            vis.extend(self.file.read_c32(ov, r * m)?);
            wgt.extend(self.file.read_f32(ow, r * m)?);
        }
        let (_, g) = self
            .grids
            .iter()
            .find(|(c, _)| c == key)
            .ok_or("no imaging-weight grid for an entry")?;
        // Looked up per cell at this channel's own band channels (with MF
        // weighting the grid holds every channel).
        let imaging = g.lookup(&self.uvw, &self.flag_row, &self.groups[k])?;
        Ok((vis, wgt, imaging))
    }
}

fn run_polarizations(
    args: &Args,
    raw: &[String],
    selection: &Selection,
    column: &str,
    wall: Instant,
) -> Result<(), String> {
    let n = args.size;
    let npol = args.pols.len();
    let spectral_sel = args.channel_range.is_some() || args.average_channels > 1;
    let read = |p: usize| -> Result<(input::StokesI, Vec<f64>), String> {
        let sel = Selection {
            polarization: args.pols[p],
            ..selection.clone()
        };
        let mut d = input::read_ms(&args.ms, &sel)?;
        if p == 0
            && let Some(w) = input::nonfinite_warning(&args.ms, &d.nonfinite)
        {
            println!("warning: {w}");
        }
        let mut w = input::channel_widths(&args.ms, &sel)?;
        if w.len() != d.freq.len() {
            return Err("CHAN_WIDTH and CHAN_FREQ differ in length".into());
        }
        if spectral_sel {
            (d, w) = select_and_average(d, w, args)?;
        }
        Ok((d, w))
    };
    let mf = args.mf_weighting.unwrap_or(args.join_channels);
    let sources_of = |p: usize| {
        stokes::weight_sources(
            npol,
            p,
            mf,
            args.join_pols,
            args.join_channels,
            args.channels_out,
        )
    };
    // -reorder (research/gemclean-memory2.md): each polarisation is read in
    // chunks into a temporary file per output channel, with the imaging-weight
    // grids filled from the same chunks; not with a channel selection.
    let reorder = args.reorder && !spectral_sel;
    let mut data: Vec<Option<input::StokesI>> = (0..npol).map(|_| None).collect();
    let mut widths = Vec::new();
    let mut t_read = 0.0;
    let (freq_all, phase_dir) = if reorder {
        let t = Instant::now();
        let b = input::band(&args.ms, selection)?;
        widths = input::channel_widths(&args.ms, selection)?;
        if widths.len() != b.freq.len() {
            return Err("CHAN_WIDTH and CHAN_FREQ differ in length".into());
        }
        t_read += t.elapsed().as_secs_f64();
        (b.freq, b.phase_dir)
    } else {
        // Read first the polarisations the imaging weights come from (with
        // joined polarisations the first alone); each other is read when its
        // entries are built, and each is dropped once they are
        // (research/gemclean-memory.md).
        let mut needed: Vec<usize> = (0..npol).flat_map(sources_of).collect();
        needed.sort_unstable();
        needed.dedup();
        for &s in &needed {
            let t = Instant::now();
            let (d, w) = read(s)?;
            t_read += t.elapsed().as_secs_f64();
            if s == 0 {
                widths = w;
            }
            data[s] = Some(d);
        }
        let first = data[0]
            .as_ref()
            .ok_or("the first polarisation is a weight source")?;
        (first.freq.clone(), first.phase_dir)
    };
    let nchan = freq_all.len();
    let groups: Vec<Vec<usize>> = if args.channels_out > 1 {
        spectral::channel_groups(&freq_all, None, args.channels_out)?
    } else {
        vec![(0..nchan).collect()]
    };
    let kout = groups.len();
    let all: Vec<usize> = (0..nchan).collect();
    let reordered = if reorder {
        let t = Instant::now();
        let r = Reordered::read(args, selection, &groups, &all, mf, &sources_of)?;
        t_read += t.elapsed().as_secs_f64();
        Some(r)
    } else {
        None
    };
    memory::mark("read");
    let t = Instant::now();
    let rows = match &reordered {
        Some(r) => r.flag_row.len(),
        None => data[0].as_ref().expect("read above").rows(),
    };
    // Imaging weights per (source set, channel group), computed once each.
    let mut cache: Vec<(WeightKey, Vec<f32>)> = Vec::new();
    for (k, group) in groups.iter().enumerate() {
        if reordered.is_some() {
            break;
        }
        for p in 0..npol {
            let sources = sources_of(p);
            // MF: one grid of all channels, sliced; else the group's own.
            let key = (sources.clone(), if mf { usize::MAX } else { k });
            if !cache.iter().any(|(c, _)| *c == key) {
                let src: Vec<&input::StokesI> = sources
                    .iter()
                    .map(|&s| data[s].as_ref().expect("weight sources are read first"))
                    .collect();
                let chans = if mf { &all } else { group };
                let w = stokes::imaging_weights(
                    &src,
                    chans,
                    args.weight,
                    n,
                    args.scale,
                    &args.tapers,
                    args.padding,
                    args.grid_options,
                )?;
                cache.push((key, w));
            }
        }
    }
    let mut freqs = Vec::with_capacity(kout);
    let mut bands = Vec::with_capacity(kout);
    for group in &groups {
        freqs.push(group.iter().map(|&c| freq_all[c]).collect::<Vec<f64>>());
        let low = group
            .iter()
            .map(|&c| freq_all[c] - 0.5 * widths[c])
            .fold(f64::INFINITY, f64::min);
        let high = group
            .iter()
            .map(|&c| freq_all[c] + 0.5 * widths[c])
            .fold(f64::NEG_INFINITY, f64::max);
        bands.push((low, high));
    }
    let t_weights = t.elapsed().as_secs_f64();
    memory::mark("weights");
    let central: Vec<f64> = bands.iter().map(|(l, h)| 0.5 * (l + h)).collect();
    let opts = Options {
        flip_v: true,
        flip_w: true,
        do_wgridding: args.wgridding,
        ..Options::default()
    };
    let mut meta: Vec<(u64, f64, f64, usize)> = vec![(0, 0.0, 0.0, 0); kout * npol];
    // The entries of one polarisation, each turned into its measurement
    // (and beam) as soon as it is formed.
    macro_rules! build {
        ($t:ty) => {{
            let vis_file = if args.reorder {
                Some(Arc::new(TempFile::create(scratch::temp_path(
                    args.temp_dir.as_deref(),
                    &args.name,
                    "vis",
                ))?))
            } else {
                None
            };
            let mut built = PolBuild::<$t>::new(kout, npol, vis_file);
            let mut t_entries = 0.0;
            for p in 0..npol {
                let d = match (&reordered, data[p].take()) {
                    (Some(_), _) => None,
                    (None, Some(d)) => Some(d),
                    (None, None) => {
                        let t = Instant::now();
                        let (d, _) = read(p)?;
                        t_read += t.elapsed().as_secs_f64();
                        Some(d)
                    }
                };
                if let Some(d) = &d
                    && (d.rows() != rows || d.freq.len() != nchan)
                {
                    return Err("the polarisations differ in rows or channels".into());
                }
                for (k, group) in groups.iter().enumerate() {
                    let t = Instant::now();
                    let m = group.len();
                    let key = (sources_of(p), if mf { usize::MAX } else { k });
                    // The band (stride nchan, the group's columns) or, with
                    // -reorder, the channel's own cells (stride m).
                    let own: Vec<usize> = (0..m).collect();
                    let loaded = match &reordered {
                        Some(r) => Some(r.load(p, k, &key)?),
                        None => None,
                    };
                    let (bvis, bweight, vstride, vcols, imaging, istride, icols, flag_row, uvw0) =
                        match (&d, &loaded, &reordered) {
                            (Some(d), _, _) => {
                                let imaging = &cache.iter().find(|(c, _)| *c == key).unwrap().1;
                                (
                                    &d.vis[..],
                                    &d.weight[..],
                                    nchan,
                                    &group[..],
                                    &imaging[..],
                                    if mf { nchan } else { m },
                                    if mf { &group[..] } else { &own[..] },
                                    &d.flag_row[..],
                                    &d.uvw[..],
                                )
                            }
                            (None, Some((v, w, im)), Some(r)) => (
                                &v[..],
                                &w[..],
                                m,
                                &own[..],
                                &im[..],
                                m,
                                &own[..],
                                &r.flag_row[..],
                                &r.uvw[..],
                            ),
                            _ => unreachable!("a band or a reordered read"),
                        };
                    let (mut vis, mut wgt) = (Vec::with_capacity(rows * m), Vec::with_capacity(rows * m));
                    let (mut count, mut total, mut vsum) = (0u64, 0.0, 0.0);
                    for row in 0..rows {
                        for j in 0..m {
                            vis.push(bvis[row * vstride + vcols[j]]);
                            let im = imaging[row * istride + icols[j]];
                            let w = bweight[row * vstride + vcols[j]];
                            let g = if flag_row[row] {
                                0.0
                            } else {
                                f64::from(w) * f64::from(im)
                            };
                            if g != 0.0 {
                                count += 1;
                                total += g;
                                vsum += f64::from(w);
                            }
                            wgt.push(g);
                        }
                    }
                    if total <= 0.0 {
                        return Err(format!(
                            "output channel {k}, polarisation {}: no weighted visibilities",
                            args.pols[p]
                        ));
                    }
                    let mut uvw = uvw0.to_vec();
                    drop(loaded);
                    let mut kept = 0;
                    for row in 0..rows {
                        let (a, b) = (row * m, (row + 1) * m);
                        if wgt[a..b].iter().any(|&x| x != 0.0) {
                            if kept != row {
                                uvw.copy_within(3 * row..3 * row + 3, 3 * kept);
                                vis.copy_within(a..b, kept * m);
                                wgt.copy_within(a..b, kept * m);
                            }
                            kept += 1;
                        }
                    }
                    uvw.truncate(3 * kept);
                    vis.truncate(kept * m);
                    wgt.truncate(kept * m);
                    uvw.shrink_to_fit();
                    vis.shrink_to_fit();
                    wgt.shrink_to_fit();
                    let entry = PolEntry { uvw, vis, wgt };
                    let e = k * npol + p;
                    meta[e] = (count, total, vsum, kept);
                    t_entries += t.elapsed().as_secs_f64();
                    built.add(args, e, entry, &freqs[k], opts)?;
                }
                drop(d);
            }
            drop(cache);
            drop(reordered);
            let totals: Vec<f64> = meta.iter().map(|x| x.1).collect();
            let t_weights = t_weights + t_entries;
            println!(
                "{}: {} rows ({column}, field {}), {} channels into {} output channels, polarisations {}{}, {} weighting{}, {:.2} s read, {:.2} s weights",
                args.ms.display(),
                rows,
                args.field,
                nchan,
                kout,
                args.pols
                    .iter()
                    .map(|p| p.name())
                    .collect::<Vec<_>>()
                    .join(","),
                if args.join_pols { " joined" } else { "" },
                if mf { "MF" } else { "per-channel" },
                if args.join_channels {
                    ", channels joined"
                } else {
                    ""
                },
                t_read,
                t_weights
            );
            deconvolve_pols::<$t>(args, built, &totals, &central)?
        }};
    }
    let out = if args.single {
        build!(f32)
    } else {
        build!(f64)
    };
    let t = Instant::now();
    let scale_deg = args.scale.to_degrees();
    let prefix = &args.name;
    let chan = |k: usize| {
        if kout > 1 {
            format!("-{k:04}")
        } else {
            String::new()
        }
    };
    // Header counters: dirty images their own entry's, the PSF the first
    // polarisation's, model, residual and restored image those of the last
    // entry imaged in the channel by the end of its deconvolution group
    // (WSClean's per-channel `OutputChannelInfo` holds it).
    let counters = |e: usize, components: usize, majors: usize| -> Vec<Card> {
        let (count, total, vsum, _) = meta[e];
        let mut c = vec![
            card(
                "WSCNVIS",
                Value::Float(count as f64),
                "visibilities with nonzero weight",
            ),
            card(
                "WSCIMGWG",
                Value::Float(total),
                "sum of the gridding weights",
            ),
            card("WSCVWSUM", Value::Float(vsum), ""),
            card("WSCNITER", Value::Float(components as f64), "components"),
            card("WSCMAJOR", Value::Float(majors as f64), "major cycles"),
            card("ORIGIN", Value::Str("gemclean (snelkat)".into()), ""),
        ];
        c.extend_from_slice(&args.obs_cards);
        c
    };
    let jy_pixel = |cards: &[Card]| -> Vec<Card> {
        let mut c: Vec<Card> = cards
            .iter()
            .filter(|(k, _, _)| k != "BUNIT")
            .cloned()
            .collect();
        c.push(card("BUNIT", Value::Str("JY/PIXEL".into()), ""));
        c
    };
    for (k, band) in bands.iter().enumerate() {
        let wcs = if kout > 1 {
            fits::wcs_cards_band(phase_dir.0, phase_dir.1, n, args.scale, band.0, band.1)
        } else {
            fits::wcs_cards(phase_dir.0, phase_dir.1, n, args.scale, &freq_all)
        };
        let header = |e: usize, pol: Pol| {
            let mut b = wcs.clone();
            stokes::set_stokes_card(&mut b, pol);
            b.extend(beam_cards(&out.restoring[k], scale_deg));
            b.extend(counters(e, out.components[e], out.majors[e]));
            b
        };
        let first = k * npol;
        let last = first + npol - 1;
        write_image(
            &PathBuf::from(format!("{prefix}{}-psf.fits", chan(k))),
            n,
            &out.psf[k].dense()?,
            args.bitpix,
            &header(first, args.pols[0]),
            &[],
        )?;
        for (p, &pol) in args.pols.iter().enumerate() {
            let e = first + p;
            let path = |kind: &str| PathBuf::from(format!("{prefix}{}-{pol}-{kind}.fits", chan(k)));
            write_image(
                &path("dirty"),
                n,
                &out.dirty[e].dense()?,
                args.bitpix,
                &header(e, pol),
                &[],
            )?;
            // WSClean writes these at the end of the deconvolution group: with
            // joined polarisations after the last entry of the channel is
            // imaged, otherwise after the entry itself.
            let mut late = header(if args.join_pols { last } else { e }, pol);
            // The iteration counters are the entry's own.
            late.retain(|(key, _, _)| key != "WSCNITER" && key != "WSCMAJOR");
            late.extend([
                card(
                    "WSCNITER",
                    Value::Float(out.components[e] as f64),
                    "components",
                ),
                card(
                    "WSCMAJOR",
                    Value::Float(out.majors[e] as f64),
                    "major cycles",
                ),
            ]);
            let (model, residual) = (out.model[e].dense()?, out.residual[e].dense()?);
            write_image(
                &path("model"),
                n,
                &model,
                args.bitpix,
                &jy_pixel(&late),
                &[],
            )?;
            write_image(&path("residual"), n, &residual, args.bitpix, &late, &[])?;
            if args.restore {
                let image = gemclean::restore(n, &model, &residual, &out.restoring[k]);
                write_image(&path("image"), n, &image, args.bitpix, &late, &[])?;
            }
        }
    }
    let mut restoring_mfs = None;
    if kout > 1 {
        // MFS: every polarisation's means use the channel weights WSClean's
        // per-channel info holds at the end, the last polarisation's.
        let wl: Vec<f64> = (0..kout).map(|k| meta[k * npol + npol - 1].1).collect();
        let psf_mfs = narrow::weighted_mean(&out.psf.iter().collect::<Vec<_>>(), &wl)?;
        let mfs_estimate = out
            .fit_estimates
            .iter()
            .copied()
            .fold(f64::INFINITY, f64::min);
        let r_mfs = gemclean::fit_restoring_beam(n, &embed_double(n, &psf_mfs), mfs_estimate);
        let low = bands.iter().map(|b| b.0).fold(f64::INFINITY, f64::min);
        let high = bands.iter().map(|b| b.1).fold(f64::NEG_INFINITY, f64::max);
        let lasts: Vec<usize> = (0..kout).map(|k| k * npol + npol - 1).collect();
        let header = |pol: Pol, components: usize, majors: usize| {
            let mut b = fits::wcs_cards_band(phase_dir.0, phase_dir.1, n, args.scale, low, high);
            stokes::set_stokes_card(&mut b, pol);
            b.extend(beam_cards(&r_mfs, scale_deg));
            b.extend([
                card(
                    "WSCNVIS",
                    Value::Float(lasts.iter().map(|&e| meta[e].0).sum::<u64>() as f64),
                    "visibilities with nonzero weight",
                ),
                card(
                    "WSCIMGWG",
                    Value::Float(wl.iter().sum()),
                    "sum of the gridding weights",
                ),
                card(
                    "WSCVWSUM",
                    Value::Float(lasts.iter().map(|&e| meta[e].2).sum()),
                    "",
                ),
                card("WSCNITER", Value::Float(components as f64), "components"),
                card("WSCMAJOR", Value::Float(majors as f64), "major cycles"),
                card("ORIGIN", Value::Str("gemclean (snelkat)".into()), ""),
            ]);
            b.extend_from_slice(&args.obs_cards);
            b
        };
        write_image(
            &PathBuf::from(format!("{prefix}-MFS-psf.fits")),
            n,
            &psf_mfs,
            args.bitpix,
            &header(args.pols[0], 0, 0),
            &[],
        )?;
        for (p, &pol) in args.pols.iter().enumerate() {
            let pick = |v: &[Image]| -> Result<Vec<f64>, String> {
                let of: Vec<&Image> = (0..kout).map(|k| &v[k * npol + p]).collect();
                narrow::weighted_mean(&of, &wl)
            };
            let comps: usize = (0..kout).map(|k| out.components[k * npol + p]).sum();
            let majors = (0..kout)
                .map(|k| out.majors[k * npol + p])
                .max()
                .unwrap_or(0);
            let h = header(pol, comps, majors);
            let path = |kind: &str| PathBuf::from(format!("{prefix}-MFS-{pol}-{kind}.fits"));
            let dirty = pick(&out.dirty)?;
            write_image(&path("dirty"), n, &dirty, args.bitpix, &h, &[])?;
            drop(dirty);
            let model = pick(&out.model)?;
            let residual = pick(&out.residual)?;
            write_image(&path("model"), n, &model, args.bitpix, &jy_pixel(&h), &[])?;
            write_image(&path("residual"), n, &residual, args.bitpix, &h, &[])?;
            if args.restore {
                let image = gemclean::restore(n, &model, &residual, &r_mfs);
                write_image(&path("image"), n, &image, args.bitpix, &h, &[])?;
            }
        }
        restoring_mfs = Some(r_mfs);
    }
    let t_write = t.elapsed().as_secs_f64();
    memory::mark("write");
    let memory_json = memory_section(args);
    let beam_json = |r: &gemclean::RestoringBeam| {
        obj(&[
            ("bmaj_deg", num(r.major * scale_deg)),
            ("bmin_deg", num(r.minor * scale_deg)),
            ("bpa_deg", num(r.pa.to_degrees())),
            ("fit_pixels", r.pixels.to_string()),
        ])
    };
    let entries_json: Vec<String> = meta
        .iter()
        .enumerate()
        .map(|(e, (count, total, _, rows))| {
            obj(&[
                ("channel", (e / npol).to_string()),
                ("polarization", text(args.pols[e % npol].name())),
                ("weight_sum", num(*total)),
                ("visibilities_weighted", count.to_string()),
                ("rows_gridded", rows.to_string()),
                ("beam_of_first_polarization", out.shared_beam[e].to_string()),
                ("components", out.components[e].to_string()),
                ("major_cycles", out.majors[e].to_string()),
            ])
        })
        .collect();
    let argv: Vec<String> = raw.iter().map(|s| text(s)).collect();
    let report = obj(&[
        ("tool", text("gemclean")),
        ("version", text(env!("CARGO_PKG_VERSION"))),
        ("argv", arr(&argv)),
        ("ms", text(&args.ms.display().to_string())),
        ("data_column", text(column)),
        ("field", args.field.to_string()),
        (
            "polarizations",
            arr(&args.pols.iter().map(|p| text(p.name())).collect::<Vec<_>>()),
        ),
        ("join_polarizations", args.join_pols.to_string()),
        (
            "polarization_normalisation",
            num(stokes::normalisation(&args.pols)),
        ),
        ("channels_read", nchan.to_string()),
        ("channels_out", kout.to_string()),
        ("join_channels", args.join_channels.to_string()),
        ("mf_weighting", mf.to_string()),
        (
            "fit_spectral_pol",
            args.fit_spectral_pol
                .map_or("null".into(), |t| t.to_string()),
        ),
        ("reference_frequency_hz", opt(out.reference_frequency)),
        ("size", n.to_string()),
        ("scale_arcsec", num(args.scale.to_degrees() * 3600.0)),
        ("gridder_single", args.single.to_string()),
        ("wgridder_accuracy", num(args.epsilon)),
        ("phase_dir_rad", arr(&[num(phase_dir.0), num(phase_dir.1)])),
        ("entries", arr(&entries_json)),
        (
            "restoring_beams",
            arr(&out.restoring.iter().map(beam_json).collect::<Vec<_>>()),
        ),
        (
            "mfs_restoring_beam",
            restoring_mfs.as_ref().map_or("null".into(), beam_json),
        ),
        ("runs", arr(&out.runs_json)),
        (
            "seconds",
            obj(&[
                ("read", num(t_read)),
                ("weights", num(t_weights)),
                ("psf_and_beams", num(out.t_psf)),
                ("write", num(t_write)),
                ("wall", num(wall.elapsed().as_secs_f64())),
            ]),
        ),
        ("threads", rayon::current_num_threads().to_string()),
        (
            "peak_memory_bytes",
            gemclean::peak_memory_bytes().map_or("null".into(), |b| b.to_string()),
        ),
        ("memory", memory_json),
    ]);
    std::fs::write(format!("{prefix}-report.json"), report + "\n").map_err(|e| e.to_string())?;
    println!(
        "{} groups deconvolved; wall {:.2} s",
        out.runs_json.len(),
        wall.elapsed().as_secs_f64()
    );
    Ok(())
}

/// The start images in the gridder's layout and the `CRVAL3` of each.
type StartImages = (Vec<Vec<f64>>, Vec<Option<f64>>);

/// `-start-model`: the model images of `prefix`, one per output channel in
/// the gridder's layout, on this run's grid (refused otherwise).
fn read_start_model(
    prefix: &str,
    args: &Args,
    phase_dir: (f64, f64),
) -> Result<StartImages, String> {
    let mut out = Vec::new();
    let mut frequencies = Vec::new();
    for path in predict::model_paths(prefix, args.channels_out) {
        if !path.is_file() {
            return Err(format!(
                "-start-model {prefix}: no model image {} (one per output channel is needed)",
                path.display()
            ));
        }
        let m = predict::read_model(&path)?;
        if m.n != args.size {
            return Err(format!(
                "-start-model: {} is {} pixels on a side, but -size {}",
                path.display(),
                m.n,
                args.size
            ));
        }
        if (m.scale - args.scale).abs() > 1e-9 * args.scale {
            return Err(format!(
                "-start-model: {} has pixels of {:.6} asec, but -scale {:.6} asec",
                path.display(),
                m.scale.to_degrees() * 3600.0,
                args.scale.to_degrees() * 3600.0
            ));
        }
        if predict::angle_gap(m.centre.0, phase_dir.0) > 1e-9
            || (m.centre.1 - phase_dir.1).abs() > 1e-9
        {
            return Err(format!(
                "-start-model: {} is centred on ({:.9}, {:.9}) deg, but the field's phase \
                 centre is ({:.9}, {:.9}) deg",
                path.display(),
                m.centre.0.to_degrees(),
                m.centre.1.to_degrees(),
                phase_dir.0.to_degrees(),
                phase_dir.1.to_degrees()
            ));
        }
        if m.pixels.iter().any(|v| !v.is_finite()) {
            return Err(format!(
                "-start-model: {} has pixels that are not finite",
                path.display()
            ));
        }
        frequencies.push(m.frequency);
        out.push(m.pixels);
    }
    memory::note("start model images", out.iter().map(bytes_of).sum());
    println!(
        "start model: {} image(s) from {prefix}, {:.6} Jy{}",
        out.len(),
        start_flux(&out, None),
        if out.len() > 1 {
            " (mean of the channels)"
        } else {
            ""
        }
    );
    Ok((out, frequencies))
}

/// `-start-model`: refuse start images of other frequencies than this run's
/// output channels (`centres`: the middle of each channel's band, Hz).
fn check_start_frequencies(args: &Args, centres: &[f64]) -> Result<(), String> {
    for (k, (f, c)) in args.start_frequencies.iter().zip(centres).enumerate() {
        if let Some(f) = f
            && (f - c).abs() > 1e3
        {
            return Err(format!(
                "-start-model: the model image of output channel {k} is at {:.6} MHz, but \
                 this run's channel is at {:.6} MHz (another channel selection?)",
                f / 1e6,
                c / 1e6
            ));
        }
    }
    Ok(())
}

/// `-start-model` with an automatic mask: the masks the earlier run saved
/// (`-save-masks`), or none with a warning.
fn read_start_masks(prefix: &str, args: &Args) -> Result<Option<mask::MaskSeed>, String> {
    let path = PathBuf::from(format!("{prefix}-masks.fits"));
    if args.channels_out > 1 && !args.join_channels {
        println!(
            "warning: -start-model: the automatic masks of channels cleaned one by one are \
             not carried; they start empty"
        );
        return Ok(None);
    }
    if !path.is_file() {
        println!(
            "warning: -start-model {prefix}: no {} (the earlier run's -save-masks); the \
             automatic masks start empty, so the masked phase covers this run's components only",
            path.display()
        );
        return Ok(None);
    }
    let seed = mask::read_masks(&path, args.size, args.scale, args.phase_dir)
        .map_err(|e| format!("-start-model: {e}"))?;
    println!(
        "start masks: {} plane(s) from {}, scales {:?} px, {:?} pixels",
        seed.planes.len(),
        path.display(),
        seed.scales,
        seed.planes
            .iter()
            .map(|p| p.iter().filter(|&&v| v).count())
            .collect::<Vec<_>>()
    );
    Ok(Some(seed))
}

/// `-save-masks`: write `<name>-masks.fits`.
fn save_masks(args: &Args, masks: mask::MaskSeed) -> Result<(), String> {
    let path = PathBuf::from(format!("{}-masks.fits", args.name));
    mask::write_masks(&path, args.size, args.scale, args.phase_dir, &masks)?;
    println!(
        "masks: {} plane(s) written to {}, {:?} pixels",
        masks.planes.len(),
        path.display(),
        masks
            .planes
            .iter()
            .map(|p| p.iter().filter(|&&v| v).count())
            .collect::<Vec<_>>()
    );
    Ok(())
}

/// The masks a multiscale run ends with.
fn scale_masks(out: &multiscale::Multiscale) -> mask::MaskSeed {
    mask::MaskSeed {
        scales: out.scales.iter().map(|s| s.scale).collect(),
        planes: out.auto_masks.clone(),
    }
}

/// The mask a run without scales ends with: the nonzero pixels of what it
/// added, with the masks it continued.
fn plain_masks(args: &Args, models: &[&[f64]]) -> Result<mask::MaskSeed, String> {
    let plane = mask::seeded(mask::from_models(models), args.masking.plain_seed()?);
    Ok(mask::MaskSeed {
        scales: vec![0.0],
        planes: vec![plane],
    })
}

/// The flux of the start model: the weighted mean of the channels' sums
/// (the MFS model's sum), unweighted without `weights`.
fn start_flux(images: &[Vec<f64>], weights: Option<&[f64]>) -> f64 {
    let sums = images.iter().map(|m| m.iter().sum::<f64>());
    match weights {
        Some(w) => sums.zip(w).map(|(s, w)| s * w).sum::<f64>() / w.iter().sum::<f64>(),
        None => sums.sum::<f64>() / images.len().max(1) as f64,
    }
}

/// The report's `start_model` (only with `-start-model`).
fn start_json(args: &Args, prefix: &str, weights: Option<&[f64]>) -> String {
    let images = &args.start_images;
    obj(&[
        ("prefix", text(prefix)),
        ("masks_continued", args.masking.seed.is_some().to_string()),
        ("flux", num(start_flux(images, weights))),
        (
            "channel_flux",
            arr(&images
                .iter()
                .map(|m| num(m.iter().sum()))
                .collect::<Vec<_>>()),
        ),
    ])
}

/// Predict `-name`'s model images into the model column (research/g6-predict.md).
fn write_model(args: &Args) -> Result<String, String> {
    if args.ms_list.len() <= 1 {
        let (w, seconds) = write_model_to(args, &args.ms, &mut None, None)?;
        return Ok(written_json(&w, seconds));
    }
    // Issue #135: the model column of each MS, from the same model images.
    // All are checked before the first is written (issue #669). The images
    // are read once, and each write takes the rows its check found.
    let mut models = None;
    let mut checked = Vec::new();
    for ms in &args.ms_list {
        let (sel, pred) = model_predictor(args, ms, &mut models)?;
        checked.push(
            predict::check_model_column(ms, &sel, &args.model_column, &pred)
                .map_err(|e| format!("{}: {e}", ms.display()))?,
        );
        models = Some(pred.models);
    }
    let mut out = Vec::new();
    for (ms, checked) in args.ms_list.iter().zip(checked) {
        let (w, seconds) = write_model_to(args, ms, &mut models, Some(checked))?;
        let one = written_json(&w, seconds);
        out.push(format!(
            "{{\"ms\": {}, {}",
            text(&ms.display().to_string()),
            &one[1..]
        ));
    }
    Ok(arr(&out))
}

/// The selection of the rows of `ms` the model is predicted for, and its
/// predictor, with the model images taken from `models` or read.
fn model_predictor(
    args: &Args,
    ms: &Path,
    models: &mut Option<Vec<predict::ModelImage>>,
) -> Result<(Selection, predict::Predictor), String> {
    let sel = Selection {
        field: args.field,
        scans: args.scans.clone(),
        min_uvw_m: args.min_uvw_m,
        max_uvw_m: args.max_uvw_m,
        ..Selection::default()
    };
    let band = input::band(ms, &sel)?;
    let models = match models.take() {
        Some(models) => models,
        None => predict::read_models(&args.name, args.channels_out)?,
    };
    let pred = predict::Predictor::for_channels(
        models,
        &band.freq,
        args.channels_out,
        args.channel_range,
        args.average_channels,
        args.epsilon,
        args.wgridding,
        args.single,
    )?;
    let m = &pred.models[0];
    if args.size != 0 && m.n != args.size {
        return Err(format!(
            "{}: {} pixels, but -size {}",
            m.path.display(),
            m.n,
            args.size
        ));
    }
    if args.scale > 0.0 && (m.scale - args.scale).abs() > 1e-9 * args.scale {
        return Err(format!(
            "{}: pixels of {:.6} asec, but -scale {:.6} asec",
            m.path.display(),
            m.scale.to_degrees() * 3600.0,
            args.scale.to_degrees() * 3600.0
        ));
    }
    Ok((sel, pred))
}

fn write_model_to(
    args: &Args,
    ms: &Path,
    models: &mut Option<Vec<predict::ModelImage>>,
    checked: Option<predict::Checked>,
) -> Result<(predict::Written, f64), String> {
    let t = Instant::now();
    let (sel, pred) = model_predictor(args, ms, models)?;
    let column = &args.model_column;
    let w = match checked {
        Some(checked) => predict::write_checked_column(ms, column, &pred, checked)?,
        None => predict::write_model_column(ms, &sel, column, &pred)?,
    };
    let seconds = t.elapsed().as_secs_f64();
    println!(
        "{}: {} of {} rows predicted into {} ({}{} channels from {} model image(s), {} blocks, {:.2} s)",
        ms.display(),
        w.rows_selected,
        w.rows_total,
        w.column,
        if w.added { "column added; " } else { "" },
        w.channels_predicted,
        pred.models.len(),
        w.blocks,
        seconds
    );
    *models = Some(pred.models);
    Ok((w, seconds))
}

fn written_json(w: &predict::Written, seconds: f64) -> String {
    obj(&[
        ("column", text(&w.column)),
        ("added", w.added.to_string()),
        ("rows_selected", w.rows_selected.to_string()),
        ("rows_total", w.rows_total.to_string()),
        ("channels_predicted", w.channels_predicted.to_string()),
        ("blocks", w.blocks.to_string()),
        ("seconds", num(seconds)),
    ])
}

/// Why `-model-column` may not be written, if it may not (E5-02,
/// research/e5-final.md): gemclean never writes DATA, the column the
/// observation came in, and never writes the column it images, which the
/// model would overwrite. `data` is the column being imaged, when known.
fn model_column_error(model: &str, data: Option<&str>) -> Option<String> {
    if model == "DATA" {
        return Some(
            "-model-column DATA: gemclean never writes the DATA column (the model column is \
             written after imaging unless -no-update-model-required, and by -predict); name \
             another column, such as MODEL_DATA"
                .into(),
        );
    }
    if data == Some(model) {
        return Some(format!(
            "-model-column {model} is the column being imaged (-data-column, or CORRECTED_DATA \
             when the MS has it), so the model would overwrite it; name another column, such as \
             MODEL_DATA, or add -no-update-model-required"
        ));
    }
    None
}

/// After imaging: the model column, unless -no-update-model-required.
fn update_model(args: &Args) -> Result<String, String> {
    if !args.update_model {
        return Ok("null".into());
    }
    write_model(args)
}

/// `-predict`: the model column from existing model images, no imaging.
fn predict_only(args: &Args, raw: &[String], wall: Instant) -> Result<(), String> {
    let written = write_model(args)?;
    let argv: Vec<String> = raw.iter().map(|s| text(s)).collect();
    let report = obj(&[
        ("tool", text("gemclean")),
        ("version", text(env!("CARGO_PKG_VERSION"))),
        ("argv", arr(&argv)),
        ("ms", text(&args.ms.display().to_string())),
        ("field", args.field.to_string()),
        (
            "scans",
            if args.scans.is_empty() {
                "null".into()
            } else {
                arr(&args.scans.iter().map(|x| x.to_string()).collect::<Vec<_>>())
            },
        ),
        ("unit_weights", args.unit_weights.to_string()),
        ("predict", written),
        ("wgridder_accuracy", num(args.epsilon)),
        ("gridder_single", args.single.to_string()),
        ("threads", rayon::current_num_threads().to_string()),
        (
            "peak_memory_bytes",
            gemclean::peak_memory_bytes().map_or("null".into(), |b| b.to_string()),
        ),
    ]);
    std::fs::write(format!("{}-predict-report.json", args.name), report + "\n")
        .map_err(|e| e.to_string())?;
    println!("wall {:.2} s", wall.elapsed().as_secs_f64());
    Ok(())
}

fn data_rows_total(ms: &Path) -> Option<u64> {
    input::rows_total(ms)
}

/// Run gemclean with `args` (without the program name); returns the exit
/// code: 0, or 2 after `gemclean: <error>` on stderr. A panic unwinds out
/// of it (the binary then exits with 101). Rust's stdout is flushed.
pub fn main(args: &[String]) -> i32 {
    crate::wgridder::set_default_plane_group(crate::wgridder::PLANE_GROUP);
    // Issue #56: one flushed line per major cycle, so a long run shows its progress.
    crate::gemclean::set_progress(true);
    let code = match run(args) {
        Ok(()) => 0,
        Err(e) => {
            eprintln!("gemclean: {e}");
            2
        }
    };
    let _ = std::io::Write::flush(&mut std::io::stdout());
    code
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Issue #57: a gemclean worker holds 8 MiB of frames, four times
    /// rayon's default stack, without overflowing.
    #[test]
    fn worker_pool_stacks_hold_deep_frames() {
        #[inline(never)]
        fn deep(level: usize) -> u64 {
            let mut frame = [0u8; 64 << 10];
            frame[level % frame.len()] = level as u8;
            let frame = std::hint::black_box(frame);
            let below = if level == 0 { 0 } else { deep(level - 1) };
            below + u64::from(frame[level % frame.len()])
        }
        let pool = worker_pool(Some(2)).build().unwrap();
        let sum = pool.install(|| rayon::join(|| deep(128), || deep(128)));
        assert_eq!(sum.0, sum.1);
    }

    /// The output-channel split before issue #496 (copy, compact, and the
    /// serial products and counters of the gridding weights), the reference
    /// of [`split_channels_equals_reference_bit_for_bit`].
    mod split_reference {
        use super::super::*;
        use crate::gemclean::input::GriddingWeights;
        use crate::weights::{GridOptions, UvTapers, WeightClass};

        pub fn gridding_weights_tapered(
            data: &input::StokesI,
            class: WeightClass,
            size: usize,
            scale: f64,
            tapers: &UvTapers,
            padding: f64,
            grid: GridOptions,
        ) -> Result<GriddingWeights, String> {
            let (imaging, padded) =
                input::imaging_weights_of(data, class, size, scale, tapers, padding, grid)?;
            let nchan = data.freq.len();
            let mut weights = vec![0.0; imaging.len()];
            let (mut count, mut total, mut vsum) = (0u64, 0.0, 0.0);
            for row in 0..data.rows() {
                if data.flag_row[row] {
                    continue;
                }
                for ch in 0..nchan {
                    let k = row * nchan + ch;
                    let g = f64::from(data.weight[k]) * f64::from(imaging[k]);
                    if g != 0.0 {
                        count += 1;
                        total += g;
                        vsum += f64::from(data.weight[k]);
                    }
                    weights[k] = g;
                }
            }
            Ok(GriddingWeights {
                weights,
                count,
                total,
                visibility_weight_sum: vsum,
                padded,
            })
        }

        pub fn split_channels(
            data: input::StokesI,
            widths: &[f64],
            args: &Args,
            mf: bool,
        ) -> Result<Vec<ChannelData>, String> {
            let groups = spectral::channel_groups(&data.freq, None, args.channels_out)?;
            let nchan = data.freq.len();
            let rows = data.rows();
            let full = if mf {
                Some(gridding_weights_tapered(
                    &data,
                    args.weight,
                    args.size,
                    args.scale,
                    &args.tapers,
                    args.padding,
                    args.grid_options,
                )?)
            } else {
                None
            };
            let mut out = Vec::with_capacity(groups.len());
            for (k, group) in groups.into_iter().enumerate() {
                let freq: Vec<f64> = group.iter().map(|&c| data.freq[c]).collect();
                let low = group
                    .iter()
                    .map(|&c| data.freq[c] - 0.5 * widths[c])
                    .fold(f64::INFINITY, f64::min);
                let high = group
                    .iter()
                    .map(|&c| data.freq[c] + 0.5 * widths[c])
                    .fold(f64::NEG_INFINITY, f64::max);
                let m = group.len();
                let mut vis = Vec::with_capacity(rows * m);
                let mut weight = Vec::with_capacity(rows * m);
                for row in 0..rows {
                    for &c in &group {
                        vis.push(data.vis[row * nchan + c]);
                        weight.push(data.weight[row * nchan + c]);
                    }
                }
                let mut wgt = match &full {
                    Some(w) => {
                        let mut g = Vec::with_capacity(rows * m);
                        for row in 0..rows {
                            for &c in &group {
                                g.push(w.weights[row * nchan + c]);
                            }
                        }
                        g
                    }
                    None => {
                        let sub = input::StokesI {
                            uvw: data.uvw.clone(),
                            freq: freq.clone(),
                            vis: Vec::new(),
                            weight: weight.clone(),
                            flag_row: data.flag_row.clone(),
                            phase_dir: data.phase_dir,
                            rows_total: data.rows_total,
                            correlations: data.correlations.clone(),
                            weight_spectrum: data.weight_spectrum,
                            nonfinite: data.nonfinite,
                        };
                        gridding_weights_tapered(
                            &sub,
                            args.weight,
                            args.size,
                            args.scale,
                            &args.tapers,
                            args.padding,
                            args.grid_options,
                        )?
                        .weights
                    }
                };
                // WSClean's counters over this channel's visibilities (flagged rows
                // carry zero gridding weight).
                let (mut count, mut total, mut vsum) = (0u64, 0.0, 0.0);
                for (g, w) in wgt.iter().zip(&weight) {
                    if *g != 0.0 {
                        count += 1;
                        total += g;
                        vsum += f64::from(*w);
                    }
                }
                if total <= 0.0 {
                    return Err(format!("output channel {k} has no weighted visibilities"));
                }
                drop(weight);
                let mut uvw = data.uvw.clone();
                let mut kept_rows = 0;
                for row in 0..rows {
                    let (a, b) = (row * m, (row + 1) * m);
                    if wgt[a..b].iter().any(|&x| x != 0.0) {
                        if kept_rows != row {
                            uvw.copy_within(3 * row..3 * row + 3, 3 * kept_rows);
                            vis.copy_within(a..b, kept_rows * m);
                            wgt.copy_within(a..b, kept_rows * m);
                        }
                        kept_rows += 1;
                    }
                }
                uvw.truncate(3 * kept_rows);
                vis.truncate(kept_rows * m);
                wgt.truncate(kept_rows * m);
                uvw.shrink_to_fit();
                vis.shrink_to_fit();
                wgt.shrink_to_fit();
                out.push(ChannelData {
                    channels: group,
                    freq,
                    low,
                    high,
                    uvw,
                    vis,
                    wgt,
                    rows: kept_rows,
                    count,
                    total,
                    visibility_weight_sum: vsum,
                });
            }
            Ok(out)
        }
    }

    /// Issue #496: split_channels (MF and per-channel weights) on pools of
    /// 1, 2 and 8 threads equals the earlier loop bit for bit: every kept
    /// row's uvw, visibility and gridding weight, the row count and the
    /// three counters, and the gridding_weights_tapered products and
    /// counters. Rows are flagged, zero in some output channels only,
    /// off the grid; channels run in falling frequency; a run with empty
    /// output channels fails at the first.
    #[test]
    fn split_channels_equals_reference_bit_for_bit() {
        let mut state = 0x9e37_79b9_7f4a_7c15u64;
        let mut rnd = move || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 11) as f64 / (1u64 << 53) as f64
        };
        let (nrow, nchan) = (701usize, 12usize);
        let freq: Vec<f64> = (0..nchan).map(|c| 1.6e9 - 2.0e7 * c as f64).collect();
        let widths = vec![2.0e7; nchan];
        let mut uvw = Vec::with_capacity(3 * nrow);
        let mut flag_row = Vec::with_capacity(nrow);
        let mut weight = Vec::with_capacity(nrow * nchan);
        let mut vis = Vec::with_capacity(nrow * nchan);
        for row in 0..nrow {
            let r = if row % 61 == 7 { 3.0e4 } else { 400.0 * rnd() };
            let a = std::f64::consts::TAU * rnd();
            uvw.extend_from_slice(&[r * a.cos(), r * a.sin(), 5.0 * rnd()]);
            flag_row.push(row % 19 == 4);
            for c in 0..nchan {
                // Rows 3 mod 10 have weight only in the lower half of the
                // channels; a few single cells are zero.
                let zero = (row % 10 == 3 && c < nchan / 2) || (row * nchan + c) % 29 == 0;
                weight.push(if zero {
                    0.0
                } else {
                    (0.2 + 2.0 * rnd()) as f32
                });
                vis.push(Complex::new(rnd() as f32 - 0.5, rnd() as f32 - 0.5));
            }
        }
        let data = input::StokesI {
            uvw,
            freq,
            vis,
            weight,
            flag_row,
            phase_dir: (0.1, -0.5),
            rows_total: nrow as u64,
            correlations: vec![9, 12],
            weight_spectrum: true,
            nonfinite: input::NonFinite::default(),
        };
        let b64 = |v: &[f64]| v.iter().map(|x| x.to_bits()).collect::<Vec<_>>();
        let key = |c: &ChannelData| {
            (
                c.channels.clone(),
                b64(&c.freq),
                c.low.to_bits(),
                c.high.to_bits(),
                b64(&c.uvw),
                c.vis
                    .iter()
                    .map(|v| (v.re.to_bits(), v.im.to_bits()))
                    .collect::<Vec<_>>(),
                b64(&c.wgt),
                c.rows,
                c.count,
                c.total.to_bits(),
                c.visibility_weight_sum.to_bits(),
            )
        };
        let lines = [
            "-size 64 64 -scale 20asec -weight briggs -0.3 -channels-out 3 x.ms",
            "-size 64 64 -scale 20asec -weight uniform -channels-out 4 x.ms",
            "-size 48 48 -scale 30asec -weight natural -channels-out 2 -taper-gaussian 60asec x.ms",
        ];
        for line in lines {
            let args = args_of(line);
            for mf in [true, false] {
                let want: Vec<_> =
                    split_reference::split_channels(data.clone(), &widths, &args, mf)
                        .unwrap()
                        .iter()
                        .map(key)
                        .collect();
                assert!(want.iter().all(|w| w.7 > 0 && w.7 < nrow), "{line}");
                let reference = {
                    let g = split_reference_gwt(&data, &args);
                    (
                        b64(&g.weights),
                        g.count,
                        g.total.to_bits(),
                        g.visibility_weight_sum.to_bits(),
                    )
                };
                for threads in [1, 2, 8] {
                    let pool = worker_pool(Some(threads)).build().unwrap();
                    pool.install(|| {
                        let got: Vec<_> = split_channels(data.clone(), &widths, &args, mf)
                            .unwrap()
                            .iter()
                            .map(key)
                            .collect();
                        assert!(got == want, "{line}, mf {mf}, {threads} threads");
                        let g = input::gridding_weights_tapered(
                            &data,
                            args.weight,
                            args.size,
                            args.scale,
                            &args.tapers,
                            args.padding,
                            args.grid_options,
                        )
                        .unwrap();
                        assert!(
                            (
                                b64(&g.weights),
                                g.count,
                                g.total.to_bits(),
                                g.visibility_weight_sum.to_bits()
                            ) == reference,
                            "gridding weights, {line}, {threads} threads"
                        );
                    });
                }
            }
        }
        // No weight in output channels 1 and 2 of 4: both fail at channel 1.
        let mut empty = data.clone();
        for row in 0..nrow {
            for c in 3..9 {
                empty.weight[row * nchan + c] = 0.0;
            }
        }
        let args = args_of("-size 64 64 -scale 20asec -channels-out 4 x.ms");
        for mf in [true, false] {
            let want = split_reference::split_channels(empty.clone(), &widths, &args, mf)
                .err()
                .unwrap();
            assert_eq!(want, "output channel 1 has no weighted visibilities");
            for threads in [1, 8] {
                let pool = worker_pool(Some(threads)).build().unwrap();
                let got = pool.install(|| split_channels(empty.clone(), &widths, &args, mf));
                assert_eq!(got.err().unwrap(), want, "mf {mf}, {threads} threads");
            }
        }
    }

    fn split_reference_gwt(data: &input::StokesI, args: &Args) -> input::GriddingWeights {
        split_reference::gridding_weights_tapered(
            data,
            args.weight,
            args.size,
            args.scale,
            &args.tapers,
            args.padding,
            args.grid_options,
        )
        .unwrap()
    }

    #[test]
    fn help_names_every_option_once_and_lists_the_refused_ones() {
        // Issue #164: no option appears twice in the help, and every
        // refused WSClean option is listed there and refused by the parser
        // with the same reason.
        let help = usage();
        let mut seen = std::collections::BTreeSet::new();
        for line in USAGE.lines() {
            let Some(first) = line.split_whitespace().next() else {
                continue;
            };
            // An option line starts with two spaces and the option.
            if line.starts_with("  -") && first.starts_with('-') {
                assert!(seen.insert(first.to_string()), "{first} twice in the help");
            }
        }
        assert!(seen.contains("-temp-dir") && seen.contains("-reorder"));
        let words: Vec<&str> = help.split_whitespace().collect();
        let has = |text: &str| {
            let want: Vec<&str> = text.split_whitespace().collect();
            words.windows(want.len()).any(|w| w == want.as_slice())
        };
        assert!(
            help[USAGE.len()..].lines().all(|l| l.len() <= 100),
            "a line of the refused options is too long"
        );
        for (flags, why) in NOT_IMPLEMENTED {
            assert!(has(&flags.join(", ")), "{flags:?}");
            assert!(has(&format!("not implemented{why}")), "{flags:?}");
            for flag in *flags {
                assert!(!seen.contains(*flag), "{flag} is both offered and refused");
                let raw: Vec<String> = [*flag, "x.ms"].iter().map(|s| s.to_string()).collect();
                let e = parse_args(&raw).err().unwrap();
                assert_eq!(e, format!("{flag} is not implemented{why}"));
            }
        }
        let raw: Vec<String> = ["-help".to_string()].to_vec();
        assert_eq!(parse_args(&raw).err().unwrap(), help);
    }

    fn args_of(line: &str) -> Args {
        let raw: Vec<String> = line.split(' ').map(String::from).collect();
        parse_args(&raw).unwrap()
    }

    #[test]
    fn fits_mask_after_auto_needs_both_masks() {
        // Issue #551: the flag orders the FITS mask after the automatic one.
        let refused = |line: &str| {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            parse_args(&raw).err().unwrap()
        };
        let base = "-size 64 64 -scale 2asec -mgain 0.9";
        for extra in [
            "-fits-mask-after-auto",
            "-fits-mask m.fits -fits-mask-after-auto",
            "-auto-mask 4 -fits-mask-after-auto",
        ] {
            assert!(refused(&format!("{base} {extra} x.ms")).contains("(#551)"));
        }
        for mask in ["-auto-mask 4", "-abs-auto-mask 0.1"] {
            let a = args_of(&format!(
                "{base} {mask} -fits-mask m.fits -fits-mask-after-auto x.ms"
            ));
            assert!(a.masking.fits_after_auto || a.fits_after_auto);
        }
        let a = args_of(&format!("{base} -auto-mask 4 -fits-mask m.fits x.ms"));
        assert!(!a.fits_after_auto);
    }

    #[test]
    fn super_weight_and_rank_filter_flags() {
        let a = args_of("-size 64 64 -scale 2asec x.ms");
        assert_eq!(a.grid_options, GridOptions::default());
        assert_eq!(
            (
                a.grid_options.super_weight,
                a.grid_options.rank_filter_level
            ),
            (1.0, 3.0)
        );
        assert_eq!(a.grid_options.rank_filter_size, 16);
        let a = args_of(
            "-size 64 64 -scale 2asec -super-weight 0.5 -weighting-rank-filter 0 \
             -weighting-rank-filter-size 8 x.ms",
        );
        assert_eq!(
            a.grid_options,
            GridOptions {
                super_weight: 0.5,
                rank_filter_level: 0.0,
                rank_filter_size: 8,
            }
        );
        let err = |line: &str| {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            parse_args(&raw).err().unwrap()
        };
        assert!(err("-super-weight 0 x.ms").contains("above 0"));
        assert!(err("-weighting-rank-filter -1 x.ms").contains("smaller than 0"));
        assert!(err("-weighting-rank-filter-size 0 x.ms").contains("at least 1"));
    }

    #[test]
    fn reorder_and_temp_dir_warn_where_they_do_not_act() {
        // v0.3.0 review B-12 (research/v030-review.md).
        let w = temp_warnings(&args_of("-size 64 64 -scale 2asec -reorder x.ms"));
        assert_eq!(w.len(), 1);
        assert!(w[0].contains("ignored with one polarisation"), "{w:?}");
        let w = temp_warnings(&args_of(
            "-size 64 64 -scale 2asec -pol iquv -no-update-model-required -join-polarizations -reorder \
             -channel-range 0 4 x.ms",
        ));
        assert_eq!(w.len(), 1);
        assert!(w[0].contains("read whole into memory first"), "{w:?}");
        let w = temp_warnings(&args_of("-size 64 64 -scale 2asec -temp-dir t x.ms"));
        assert_eq!(w.len(), 1);
        assert!(w[0].contains("-temp-dir has no effect"), "{w:?}");
        for line in [
            "-size 64 64 -scale 2asec x.ms",
            "-size 64 64 -scale 2asec -pol iquv -no-update-model-required -join-polarizations -reorder -temp-dir t x.ms",
            "-size 64 64 -scale 2asec -pol iquv -no-update-model-required -join-polarizations -temp-dir t x.ms",
        ] {
            assert!(temp_warnings(&args_of(line)).is_empty(), "{line}");
        }
    }

    #[test]
    fn padding_sets_the_weight_grid_only() {
        assert_eq!(args_of("-size 64 64 -scale 2asec x.ms").padding, 1.2);
        assert_eq!(
            args_of("-size 64 64 -scale 2asec -padding 1.3 x.ms").padding,
            1.3
        );
        let raw: Vec<String> = "-size 64 64 -scale 2asec -padding 0.9 x.ms"
            .split(' ')
            .map(String::from)
            .collect();
        assert!(parse_args(&raw).is_err());
    }

    #[test]
    fn spill_files_go_to_temp_dir_when_given() {
        // v0.3.0 review B-11: beside -name by default, else in -temp-dir.
        let a = args_of("-size 64 64 -scale 2asec -name out/img x.ms");
        assert_eq!(spill_path(&a, 2), PathBuf::from("out/img-dirty-2.spill"));
        let a = args_of("-size 64 64 -scale 2asec -name out/img -temp-dir scratch x.ms");
        assert_eq!(
            spill_path(&a, 0),
            Path::new("scratch").join("img-dirty-0.spill")
        );
    }

    #[test]
    fn angles_and_flags() {
        let asec = std::f64::consts::PI / 180.0 / 3600.0;
        assert!((parse_angle("8asec").unwrap() - 8.0 * asec).abs() < 1e-18);
        assert!((parse_angle("1.5amin").unwrap() - 90.0 * asec).abs() < 1e-16);
        assert!((parse_angle("500mas").unwrap() - 0.5 * asec).abs() < 1e-18);
        assert!((parse_angle("0.01").unwrap() - 36.0 * asec).abs() < 1e-16);
        let raw: Vec<String> = "-size 64 64 -scale 2asec -weight briggs -0.5 -niter 10 x.ms"
            .split(' ')
            .map(String::from)
            .collect();
        let a = parse_args(&raw).unwrap();
        assert_eq!(a.size, 64);
        assert_eq!(a.weight, WeightClass::Briggs(-0.5));
        assert_eq!(a.niter, 10);
        // -reorder is the default with joined polarisations only
        // (research/gemclean-memory3.md).
        for (line, want) in [
            ("-size 64 64 -scale 2asec x.ms", false),
            (
                "-size 64 64 -scale 2asec -no-update-model-required -pol IQUV x.ms",
                false,
            ),
            (
                "-size 64 64 -scale 2asec -no-update-model-required -pol IQUV -reorder x.ms",
                true,
            ),
            (
                "-size 64 64 -scale 2asec -no-update-model-required -pol IQUV -join-polarizations x.ms",
                true,
            ),
            (
                "-size 64 64 -scale 2asec -no-update-model-required -pol IQUV -join-polarizations -no-reorder x.ms",
                false,
            ),
        ] {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            assert_eq!(parse_args(&raw).unwrap().reorder, want, "{line}");
        }
        for (line, want) in [
            (
                "-size 64 64 -scale 2asec x.ms",
                CycleStop::MeasuredStale {
                    rho: 1.0,
                    g: 0.95,
                    floor: 0.01,
                },
            ),
            (
                "-size 64 64 -scale 2asec -stale-floor 0 x.ms",
                CycleStop::MeasuredStale {
                    rho: 1.0,
                    g: 0.95,
                    floor: 0.0,
                },
            ),
            (
                "-size 64 64 -scale 2asec -mgain 0.8 x.ms",
                CycleStop::PeakFraction(0.8),
            ),
            (
                "-size 64 64 -scale 2asec -stop-rule certified -mgain 0.8 x.ms",
                CycleStop::Certified { kappa: 0.5 },
            ),
            (
                "-size 64 64 -scale 2asec -stop-rule-kappa 0.9 -stop-rule certified x.ms",
                CycleStop::Certified { kappa: 0.9 },
            ),
            (
                "-size 64 64 -scale 2asec -stale-rule 2 -mgain 0.8 x.ms",
                CycleStop::MeasuredStale {
                    rho: 2.0,
                    g: 0.8,
                    floor: 0.01,
                },
            ),
            (
                "-size 64 64 -scale 2asec -mgain 0.8 -stale-rule 2 x.ms",
                CycleStop::MeasuredStale {
                    rho: 2.0,
                    g: 0.8,
                    floor: 0.01,
                },
            ),
            (
                "-size 64 64 -scale 2asec -mgain-misfit 0.5 -mgain 0.8 x.ms",
                CycleStop::MisfitFraction,
            ),
        ] {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            assert_eq!(parse_args(&raw).unwrap().cycle_stop, want, "{line}");
        }
        let bad: Vec<String> = "-size 64 32 -scale 2asec x.ms"
            .split(' ')
            .map(String::from)
            .collect();
        assert!(parse_args(&bad).is_err());
    }

    #[test]
    fn start_model_is_refused_where_it_is_not_implemented() {
        // research/selfcal-warm-start.md, section 3.
        let parse = |line: &str| {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            parse_args(&raw)
        };
        let base = "-size 64 64 -scale 2asec -start-model old/img";
        for more in [
            "-predict",
            "-replay",
            "-replay-dump d",
            "-no-update-model-required -pol Q",
            "-no-update-model-required -pol IQUV -join-polarizations",
            "-stop-rule certified",
            "-floor-iterations 5",
            "-audit",
        ] {
            let line = format!("{base} {more} x.ms");
            let e = parse(&line)
                .err()
                .unwrap_or_else(|| panic!("accepted: {line}"));
            assert!(
                e.starts_with("-start-model is not implemented with"),
                "{line}: {e}"
            );
        }
        for more in [
            "",
            "-multiscale -channels-out 4 -join-channels -fit-spectral-pol 2 ",
            "-channels-out 2 ",
        ] {
            let a = parse(&format!("{base} {more}x.ms")).unwrap();
            assert_eq!(a.start_model.as_deref(), Some("old/img"));
        }
        assert!(
            parse("-size 64 64 -scale 2asec x.ms")
                .unwrap()
                .start_model
                .is_none()
        );
    }

    #[test]
    fn the_model_column_is_never_data_nor_the_imaged_column() {
        // E5-02 (research/e5-final.md): refused at parsing, naming the option.
        let parse = |line: &str| {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            parse_args(&raw)
        };
        for line in [
            "-size 64 64 -scale 2asec -model-column DATA x.ms",
            "-size 64 64 -scale 2asec -predict -model-column DATA x.ms",
            "-size 64 64 -scale 2asec -data-column CORRECTED_DATA -model-column CORRECTED_DATA x.ms",
        ] {
            let e = parse(line)
                .err()
                .unwrap_or_else(|| panic!("accepted: {line}"));
            assert!(e.starts_with("-model-column "), "{line}: {e}");
        }
        for line in [
            "-size 64 64 -scale 2asec x.ms",
            "-size 64 64 -scale 2asec -model-column MODEL_2 x.ms",
            "-size 64 64 -scale 2asec -data-column DATA -model-column MODEL_DATA x.ms",
            // Nothing is written without the model update.
            "-size 64 64 -scale 2asec -no-update-model-required -model-column DATA x.ms",
        ] {
            assert!(parse(line).is_ok(), "{line}");
        }
        // The column chosen at run time (CORRECTED_DATA when present).
        assert!(model_column_error("CORRECTED_DATA", Some("CORRECTED_DATA")).is_some());
        assert!(model_column_error("MODEL_DATA", Some("CORRECTED_DATA")).is_none());
    }

    #[test]
    fn gridder_precision_defaults() {
        // Task G7 (research/g7-defaults.md): 1e-4 in single precision by default;
        // a finer accuracy alone gives double; -single and -double win.
        let parse = |line: &str| {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            parse_args(&raw).unwrap()
        };
        let a = parse("-size 64 64 -scale 2asec x.ms");
        assert!(a.single && a.epsilon == 1e-4);
        let a = parse("-size 64 64 -scale 2asec -wgridder-accuracy 1e-6 x.ms");
        assert!(!a.single && a.epsilon == 1e-6);
        assert!(!parse("-size 64 64 -scale 2asec -double x.ms").single);
        assert!(parse("-size 64 64 -scale 2asec -wgridder-accuracy 1e-6 -single x.ms").single);
        assert!(!parse("-size 64 64 -scale 2asec -single -double x.ms").single);
    }

    #[test]
    fn masks_take_joined_polarisations_only() {
        // research/e2b-misses.md, arm A5: radler's mask acts on the joined set.
        let parse = |line: &str| {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            parse_args(&raw)
        };
        let base = "-size 64 64 -scale 2asec -mgain 0.9 -auto-threshold 3 -auto-mask 5 \
                    -no-update-model-required";
        let a = parse(&format!("{base} -pol IQUV -join-polarizations x.ms")).unwrap();
        assert_eq!(a.auto_mask.map(|m| m.sigma), Some(Some(5.0)));
        assert!(
            parse(&format!("{base} -pol IQUV x.ms"))
                .err()
                .is_some_and(|e| e.contains("joined polarisations"))
        );
        assert!(parse(&format!("{base} -pol I x.ms")).is_ok());
        // A FITS mask on joined polarisations stays refused (not validated).
        let fits = "-size 64 64 -scale 2asec -fits-mask m.fits -pol IQUV -join-polarizations \
                    -no-update-model-required x.ms";
        assert!(parse(fits).is_err());
    }

    #[test]
    fn thresholds_are_finite_and_not_negative() {
        // Correctness audit 2026-11-13: a NaN threshold never ends the minor
        // cycle; NaN, infinite and negative thresholds are refused.
        let parse = |line: &str| {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            parse_args(&raw)
        };
        for flag in ["-threshold", "-abs-threshold", "-auto-threshold"] {
            for bad in ["nan", "-1", "inf"] {
                assert!(parse(&format!("-size 64 64 -scale 2asec {flag} {bad} x.ms")).is_err());
            }
            assert!(parse(&format!("-size 64 64 -scale 2asec {flag} 0.5 x.ms")).is_ok());
        }
    }

    #[test]
    fn radler_residual_needs_dual_auto_mask_without_multiscale() {
        // Issue #541, research/dual-gap-541.md amendment 1.
        let refused = |line: &str| {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            parse_args(&raw).err().unwrap()
        };
        let base = "-size 64 64 -scale 2asec -mgain 0.9";
        for extra in [
            "-radler-residual",
            "-auto-mask 4 -major-iteration-mode single -radler-residual",
            "-auto-mask 4 -multiscale -radler-residual",
        ] {
            let e = refused(&format!("{base} {extra} x.ms"));
            assert!(e.contains("dual-gap-541"), "{extra}: {e}");
        }
        for mask in ["-auto-mask 4", "-abs-auto-mask 0.1"] {
            let a = args_of(&format!("{base} {mask} -radler-residual x.ms"));
            assert!(a.radler_residual);
        }
        assert!(!args_of(&format!("{base} -auto-mask 4 x.ms")).radler_residual);
    }

    #[test]
    fn fast_subminor_flags() {
        // research/major-single-541.md sections 6-7: off by default and with
        // -no-fast-subminor; refused with -multiscale and without a
        // peak-fraction rule.
        let parse = |line: &str| {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            parse_args(&raw)
        };
        let base = "-size 64 64 -scale 2asec -no-update-model-required";
        assert!(!clean_settings(&parse(&format!("{base} -mgain 0.8 x.ms")).unwrap()).subminor_set);
        let a = parse(&format!("{base} -mgain 0.8 -fast-subminor x.ms")).unwrap();
        assert!(clean_settings(&a).subminor_set);
        let a = parse(&format!(
            "{base} -mgain 0.8 -fast-subminor -no-fast-subminor x.ms"
        ))
        .unwrap();
        assert!(!clean_settings(&a).subminor_set);
        let a = parse(&format!("{base} -minor-to-threshold -fast-subminor x.ms")).unwrap();
        assert!(clean_settings(&a).subminor_set);
        let e = parse(&format!("{base} -fast-subminor x.ms")).err().unwrap();
        assert!(e.contains("needs -mgain"), "{e}");
        let e = parse(&format!(
            "{base} -mgain 0.8 -multiscale -fast-subminor x.ms"
        ))
        .err()
        .unwrap();
        assert!(e.contains("Högbom"), "{e}");
    }

    #[test]
    fn stop_tolerance_flag() {
        // research/stop28-default.md: 0.02 by default where it applies, 0 the
        // exact stop, finite and not negative, and on the loops with their own
        // stop 0 by default and an explicit nonzero value refused.
        let parse = |line: &str| {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            parse_args(&raw)
        };
        let base = "-size 64 64 -scale 2asec -no-update-model-required";
        let a = parse(&format!("{base} x.ms")).unwrap();
        assert_eq!(a.stop_tolerance, 0.02);
        assert_eq!(clean_settings(&a).stop_tolerance, 0.02);
        for supported in ["-pol IQUV", "-channels-out 2", "-fits-mask m.fits"] {
            let line = format!("{base} {supported} x.ms");
            assert_eq!(parse(&line).unwrap().stop_tolerance, 0.02, "{line}");
        }
        let a = parse(&format!("{base} -stop-tolerance 0 x.ms")).unwrap();
        assert_eq!(a.stop_tolerance, 0.0);
        assert_eq!(clean_settings(&a).stop_tolerance, 0.0);
        let a = parse(&format!("{base} -stop-tolerance 0.05 x.ms")).unwrap();
        assert_eq!(a.stop_tolerance, 0.05);
        for bad in ["-0.1", "nan", "inf"] {
            assert!(
                parse(&format!("{base} -stop-tolerance {bad} x.ms")).is_err(),
                "{bad}"
            );
        }
        for other in [
            "-multiscale",
            "-mgain 0.9 -auto-threshold 1 -auto-mask 3",
            "-channels-out 2 -join-channels",
            "-pol IQUV -join-polarizations",
        ] {
            let line = format!("{base} {other} -stop-tolerance 0.02 x.ms");
            assert!(
                parse(&line)
                    .err()
                    .is_some_and(|e| e.contains("-stop-tolerance")),
                "{line}"
            );
            let line = format!("{base} {other} -stop-tolerance 0 x.ms");
            assert_eq!(parse(&line).unwrap().stop_tolerance, 0.0, "{line}");
            let line = format!("{base} {other} x.ms");
            assert_eq!(parse(&line).unwrap().stop_tolerance, 0.0, "{line}");
        }
    }

    #[test]
    fn multiscale_flags() {
        let parse = |line: &str| {
            let raw: Vec<String> = line.split(' ').map(String::from).collect();
            parse_args(&raw)
        };
        assert!(
            parse("-size 64 64 -scale 2asec x.ms")
                .unwrap()
                .multiscale
                .is_none()
        );
        let a = parse("-size 64 64 -scale 2asec -multiscale x.ms").unwrap();
        // The command line's default is the f32 minor loop; -multiscale-double
        // gives the library's f64 default (research/speed-research-2.md, 4e).
        let single = MultiscaleSettings {
            single: true,
            ..MultiscaleSettings::default()
        };
        assert_eq!(a.multiscale, Some(single.clone()));
        for value in ["n", "2n"] {
            let e = parse(&format!(
                "-size 64 64 -scale 2asec -multiscale -minor-psf {value} x.ms"
            ));
            assert!(e.err().unwrap().starts_with("-minor-psf was removed"));
        }
        let a = parse("-size 64 64 -scale 2asec -multiscale -multiscale-single x.ms").unwrap();
        assert_eq!(a.multiscale, Some(single));
        let a = parse("-size 64 64 -scale 2asec -multiscale -multiscale-double x.ms").unwrap();
        assert_eq!(a.multiscale, Some(MultiscaleSettings::default()));
        use multiscale::FourierResync::{Auto, Off, On};
        for (flags, want) in [
            ("", Auto),
            ("-multiscale-fourier-resync ", On),
            ("-no-multiscale-fourier-resync ", Off),
            (
                "-multiscale-fourier-resync -no-multiscale-fourier-resync ",
                Off,
            ),
        ] {
            let a = parse(&format!("-size 64 64 -scale 2asec -multiscale {flags}x.ms"));
            assert_eq!(a.unwrap().multiscale.unwrap().fourier_resync, want);
        }
        let a = parse("-size 64 64 -scale 2asec -multiscale -no-negative x.ms").unwrap();
        assert!(!a.multiscale.unwrap().allow_negative);
        let a = parse("-size 64 64 -scale 2asec -multiscale -no-negative-from-scale 4beams x.ms");
        let ms = a.unwrap().multiscale.unwrap();
        assert!(ms.allow_negative);
        assert_eq!(ms.positive_from, Some(multiscale::ScaleBound::Beams(4.0)));
        for bad in ["0", "-2", "xbeams"] {
            let line =
                format!("-size 64 64 -scale 2asec -multiscale -no-negative-from-scale {bad} x.ms");
            assert!(parse(&line).is_err(), "{bad}");
        }
        let a = parse(
            "-size 64 64 -scale 2asec -multiscale -multiscale-scales 0,5,12.5 \
             -multiscale-scale-bias 0.7 -multiscale-shape gaussian -multiscale-gain 0.1 \
             -multiscale-max-scales 3 -mgain 0.8 x.ms",
        )
        .unwrap();
        let ms = a.multiscale.unwrap();
        assert_eq!(ms.scales, vec![0.0, 5.0, 12.5]);
        assert_eq!(ms.scale_bias, 0.7);
        assert_eq!(ms.shape, multiscale::Shape::Gaussian);
        assert_eq!(ms.sub_minor_gain, 0.1);
        assert_eq!(ms.max_scales, 3);
        assert_eq!(a.cycle_stop, CycleStop::PeakFraction(0.8));
        for line in [
            "-size 64 64 -scale 2asec -multiscale-scales 0,5 x.ms",
            "-size 64 64 -scale 2asec -multiscale -multiscale-shape disc x.ms",
            "-size 64 64 -scale 2asec -multiscale -no-multiscale-fast-subminor x.ms",
            "-size 64 64 -scale 2asec -multiscale -multiscale-convolution-padding 1.2 x.ms",
            "-size 64 64 -scale 2asec -multiscale -stop-rule certified x.ms",
            "-size 64 64 -scale 2asec -multiscale -mgain-misfit 0.5 x.ms",
            "-size 64 64 -scale 2asec -multiscale -multiscale-gain 0 x.ms",
            "-size 64 64 -scale 2asec -no-negative x.ms",
            "-size 64 64 -scale 2asec -no-negative-from-scale 8 x.ms",
            "-size 64 64 -scale 2asec -no-multiscale-fourier-resync x.ms",
        ] {
            assert!(parse(line).is_err(), "{line}");
        }
    }
}
