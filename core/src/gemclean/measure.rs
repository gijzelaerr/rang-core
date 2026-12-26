// SPDX-License-Identifier: MIT
//! A measurement with reusable buffers, optionally gridding in single
//! precision, for gemclean's major cycles.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! [`GridMeasurement<f64>`] is the arithmetic of
//! [`crate::clean_certified::WgridMeasurement`] with the visibility buffer
//! kept between calls and the empty-model predict skipped.
//! [`GridMeasurement<f32>`] holds the data in `f32` and runs the same gridder
//! in single precision, as WSClean does: half the memory traffic, a coarser
//! floor. The misfit is still summed in `f64`, and the minor cycle's step is
//! still exact for the image-domain beam; the larger floor shows up in the
//! measured Gram gap, which the major cycle records. The default of the
//! binary stays `f64`.

use crate::clean_certified::{Complex, Measurement};
use crate::gemclean::scratch::{Parked, TempFile};
use crate::wgridder::{self, Options, Prepared, Real, VisData, Weights};
use rayon::prelude::*;
use std::sync::{Arc, Mutex, RwLock, RwLockReadGuard};

/// The visibilities, in precision `T` or, when they came in single precision
/// (as read from a Measurement Set), as they came: widening an `f32` to `f64`
/// is exact, so the `f64` arithmetic sees the same values at half the memory.
enum Data<T> {
    Single(Vec<Complex<f32>>),
    Native(Vec<Complex<T>>),
    /// Single precision, the active visibilities only, in the gridder's
    /// sorted order ([`GridMeasurement::compacted`]); `wgt` likewise.
    Sorted(Vec<Complex<f32>>),
    /// [`Data::Sorted`]'s values in a temporary file (`-reorder`,
    /// research/gemclean-memory2.md): `len` values at `offset`, read back for
    /// each residual with the bits they were written with.
    OnDisk {
        file: Arc<TempFile>,
        offset: u64,
        len: usize,
    },
}

impl<T> Data<T> {
    /// Only the active visibilities, in the plan's sorted order.
    fn sorted(&self) -> bool {
        matches!(self, Data::Sorted(_) | Data::OnDisk { .. })
    }
}

#[inline(always)]
fn widen_vis<T: Real>(v: Complex<f32>) -> Complex<T> {
    Complex::new(T::of(f64::from(v.re)), T::of(f64::from(v.im)))
}

/// The w-planes whose grids the PSF pass holds at a time (issue #498): the
/// PSF of a `2n` image grids on four times the image's grid, and with the
/// binary's plane group of four its grids set the run's peak heap (683 MB of
/// 1.79 GB on dev-smoke at 1536²). A few at a time, in the group's tasks,
/// gives the same bits ([`wgridder::vis2dirty_multi_held`]). Two, not one:
/// the same peak RSS on dev-smoke (the PSF phase no longer sets it) at about
/// half the extra PSF time (research/results/gemclean-psf-mem-498).
pub const PSF_GRIDS_HELD: usize = 2;

/// The w-planes whose grids the 2n PSF pass holds at a time under `-reorder`
/// (issue #503): with every entry's visibilities, plan and beam spectrum in
/// the temporary file, the two held grids of the 2n PSF (735 MB of the
/// 1.37 GB peak heap of IQUV `-reorder` on stop28 h5.ms at 2048²) set the
/// run's peak. One at a time, in the group's tasks, gives the same bits
/// ([`wgridder::vis2dirty_multi_held`]); a run without `-reorder` keeps
/// [`PSF_GRIDS_HELD`], where the major cycle is level with the PSF phase and
/// one grid fewer would buy no peak (research/results/gemclean-psf-peak-503).
pub const REORDER_PSF_GRIDS_HELD: usize = 1;

/// The w-planes whose grids the prepared passes of the major cycle hold at a
/// time (issue #500): with the 2n PSF's grids held two at a time, the residual
/// grid and predict passes' four grids set gemclean's peak heap. The prepared
/// plan grids its planes in the plane group's tasks and degrids them in plane
/// order, so every bit is the same ([`Prepared::holding`]).
pub const MAJOR_GRIDS_HELD: usize = 2;

/// The measurement operator in precision `T`.
pub struct GridMeasurement<T: Real> {
    uvw: Vec<f64>,
    freq: Vec<f64>,
    vis: Data<T>,
    /// Weights normalised to sum to one (shared by the measurements that
    /// share a plan, [`GridMeasurement::sharing_plan_of`]); parked with the
    /// plan between residuals ([`GridMeasurement::park`]).
    wgt: Arc<RwLock<Parked<T>>>,
    opts: Options,
    /// The plan and layout of the image grid, reused by every major cycle.
    prepared: Option<Arc<Prepared<T>>>,
    /// The plan is still to be made ([`GridMeasurement::prepare`]).
    pending: bool,
    buffer: Mutex<Vec<Complex<T>>>,
    /// Form residuals in the gridder's sorted values ([`Prepared::residual`]),
    /// with no visibility-sized buffer: set where that gives the same bits.
    sorted_residual: bool,
    /// Free the gridder's work grids after every residual
    /// ([`GridMeasurement::releasing_grids`]).
    release_grids: bool,
    /// The file the plan and weights are parked in between residuals
    /// ([`GridMeasurement::park`], research/iquv-mem.md).
    park_file: Option<Arc<TempFile>>,
}

/// The weights of a [`GridMeasurement`], held while they are read.
struct WgtRef<'a, T: Real>(RwLockReadGuard<'a, Parked<T>>);

impl<T: Real> std::ops::Deref for WgtRef<'_, T> {
    type Target = Vec<T>;
    fn deref(&self) -> &Vec<T> {
        self.0.get()
    }
}

fn shared<T: Real>(w: Vec<T>) -> Arc<RwLock<Parked<T>>> {
    Arc::new(RwLock::new(Parked::new(w)))
}

impl<T: Real + Send + Sync> GridMeasurement<T> {
    /// The bytes of the work space of one residual (0 where not known), held
    /// only while it runs (research/gemclean-memlimit.md, section 8): the
    /// plan's, also of a compacted measurement, whose weights no longer lie
    /// on the rows and channels (research/multiscale-memlimit.md).
    pub fn residual_grid_bytes(&self) -> usize {
        if let Some(p) = &self.prepared {
            return p.pass_bytes();
        }
        let wgt: Vec<f64> = self
            .wgt()
            .iter()
            .map(|w| w.to_f64().unwrap_or(0.0))
            .collect();
        crate::wgridder::gridding_footprint::<T>(&self.opts, &self.uvw, &self.freq, &wgt, 1)
            .map_or(0, |(_, bytes)| bytes)
    }

    /// `wgt` is normalised here; `vis` and `wgt` are `nrow × nchan`.
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        uvw: Vec<f64>,
        freq: Vec<f64>,
        vis: Vec<Complex<f64>>,
        wgt: Vec<f64>,
        side: usize,
        cell: f64,
        epsilon: f64,
        opts: Options,
    ) -> Result<GridMeasurement<T>, String> {
        if vis.len() != wgt.len() {
            return Err("vis and wgt must be nrow * nchan".into());
        }
        let mut m = GridMeasurement::build(uvw, freq, wgt, side, cell, epsilon, opts)?;
        // In place where `T` is `f64`: the same layout, so no second copy.
        m.vis = Data::Native(
            vis.into_iter()
                .map(|v| Complex::new(T::of(v.re), T::of(v.im)))
                .collect(),
        );
        m.sorted_residual = m.inactive_add_zero();
        m.prepare()
    }

    /// [`GridMeasurement::new`] with single-precision visibilities, held as
    /// they are and widened where they are used: the same results as `new` of
    /// the widened values, with half the memory for them when `T` is `f64`.
    #[allow(clippy::too_many_arguments)]
    pub fn from_single(
        uvw: Vec<f64>,
        freq: Vec<f64>,
        vis: Vec<Complex<f32>>,
        wgt: Vec<f64>,
        side: usize,
        cell: f64,
        epsilon: f64,
        opts: Options,
    ) -> Result<GridMeasurement<T>, String> {
        if vis.len() != wgt.len() {
            return Err("vis and wgt must be nrow * nchan".into());
        }
        GridMeasurement::from_single_unprepared(uvw, freq, vis, wgt, side, cell, epsilon, opts)?
            .prepare()
    }

    /// [`GridMeasurement::from_single`] without the plan of the image grid:
    /// the PSF can be formed first ([`GridMeasurement::psf_image_with`] does
    /// not use the plan), so that its pass does not hold the plan's sorted
    /// index beside its own. [`GridMeasurement::prepare`] (or
    /// [`GridMeasurement::without_plan_reuse`]) must follow before any
    /// residual; until then those calls fail.
    #[allow(clippy::too_many_arguments)]
    pub fn from_single_unprepared(
        uvw: Vec<f64>,
        freq: Vec<f64>,
        vis: Vec<Complex<f32>>,
        wgt: Vec<f64>,
        side: usize,
        cell: f64,
        epsilon: f64,
        opts: Options,
    ) -> Result<GridMeasurement<T>, String> {
        if vis.len() != wgt.len() {
            return Err("vis and wgt must be nrow * nchan".into());
        }
        let mut m = GridMeasurement::build(uvw, freq, wgt, side, cell, epsilon, opts)?;
        m.vis = Data::Single(vis);
        m.sorted_residual = m.inactive_add_zero();
        Ok(m)
    }

    /// Make the plan of the image grid, if it is still to be made.
    pub fn prepare(mut self) -> Result<GridMeasurement<T>, String> {
        if self.pending {
            let plan = Prepared::new(&self.opts, &self.uvw, &self.freq, T::weights(&self.wgt()))?
                .holding(MAJOR_GRIDS_HELD);
            self.prepared = Some(Arc::new(plan));
            self.pending = false;
        }
        Ok(self)
    }

    fn ready(&self) -> Result<(), String> {
        if self.pending {
            return Err("the measurement must be prepared before use".into());
        }
        Ok(())
    }

    /// Whether `other` (built earlier, compacted or not) has this unprepared
    /// measurement's rows, channels and normalised weights, bit for bit, so
    /// that their PSFs are the same (research/gemclean-memory.md).
    pub fn same_rows_and_weights(&self, other: &GridMeasurement<T>) -> bool {
        if self.uvw != other.uvw || self.freq != other.freq {
            return false;
        }
        let bits = |w: &T| w.to().to_bits();
        match (&self.vis, &other.vis) {
            (a, _) if a.sorted() => false,
            (_, b) if b.sorted() => {
                let Some(p) = &other.prepared else {
                    return false;
                };
                // The plan's active visibilities are those of nonzero weight.
                let nonzero = self.wgt().par_iter().filter(|w| w.to() != 0.0).count();
                nonzero == other.wgt().len()
                    && p.sorted(&self.wgt()).is_ok_and(|g| {
                        g.iter()
                            .zip(other.wgt().iter())
                            .all(|(a, b)| bits(a) == bits(b))
                    })
            }
            _ => {
                self.wgt().len() == other.wgt().len()
                    && self
                        .wgt()
                        .iter()
                        .zip(other.wgt().iter())
                        .all(|(a, b)| bits(a) == bits(b))
            }
        }
    }

    /// Operations on the visibility-sized arrays need them still held.
    fn dense(&self) -> Result<(), String> {
        if self.vis.sorted() {
            return Err("a compacted measurement has no visibility-sized arrays".into());
        }
        Ok(())
    }

    /// Keep only the active visibilities and their weights, in the sorted
    /// order of the gridder's plan, and drop the visibility-sized arrays
    /// (research/gemclean-memory.md): residuals read the same values from
    /// the same sorted places ([`Prepared::residual_sorted`]), so they keep
    /// their bits. Only where residuals already use the sorted values
    /// (single-precision data, a prepared plan, inactive visibilities that
    /// add zero); otherwise unchanged. After it, only
    /// [`Measurement::residual`] and the memory report work: the PSF,
    /// [`Measurement::gram_apply`] and the dense residual refuse.
    pub fn compacted(mut self) -> Result<Self, String> {
        let (Some(p), true, Data::Single(vis)) = (&self.prepared, self.sorted_residual, &self.vis)
        else {
            return Ok(self);
        };
        let vis = p.sorted(vis)?;
        let wgt = p.sorted(&self.wgt())?;
        self.vis = Data::Sorted(vis);
        self.wgt = shared(wgt);
        Ok(self)
    }

    /// [`GridMeasurement::prepare`] and [`GridMeasurement::compacted`] of an
    /// unprepared measurement whose rows, channels and normalised weights
    /// equal those of `other`, a compacted measurement
    /// ([`GridMeasurement::same_rows_and_weights`], which the caller has
    /// checked): the plan made here would be `other`'s, so `other`'s plan
    /// and sorted weights are shared and only the visibilities are this
    /// measurement's own (research/gemclean-memory.md). Where either cannot
    /// be compacted, or their gridder options (image, grid, kernel, w
    /// settings) differ and so would their plans (issue #663), this is
    /// [`GridMeasurement::prepare`].
    pub fn sharing_plan_of(mut self, other: &GridMeasurement<T>) -> Result<Self, String> {
        if self.opts != other.opts {
            return self.prepare();
        }
        let (Some(p), true, true, true, Data::Single(vis)) = (
            &other.prepared,
            other.vis.sorted(),
            self.pending,
            self.sorted_residual,
            &self.vis,
        ) else {
            return self.prepare();
        };
        let vis = p.sorted(vis)?;
        self.vis = Data::Sorted(vis);
        self.wgt = Arc::clone(&other.wgt);
        self.prepared = Some(Arc::clone(p));
        self.pending = false;
        Ok(self)
    }

    /// An identity of the plan and weights, equal for measurements that
    /// share them (0 without a plan), for the memory report.
    pub fn plan_key(&self) -> usize {
        self.prepared
            .as_ref()
            .map_or(0, |p| Arc::as_ptr(p) as *const () as usize)
    }

    /// Whether every visibility of zero weight adds exactly zero to the
    /// misfit's serial sum (`0 × |v|²` with `|v|²` finite), so that the sum
    /// over the active visibilities alone has the same bits.
    fn inactive_add_zero(&self) -> bool {
        let finite = |re: f64, im: f64| (re * re + im * im).is_finite();
        match &self.vis {
            Data::Single(vis) => vis.par_iter().zip(self.wgt().par_iter()).all(|(v, w)| {
                let v = widen_vis::<T>(*v);
                w.to() != 0.0 || finite(v.re.to(), v.im.to())
            }),
            Data::Native(vis) => vis
                .par_iter()
                .zip(self.wgt().par_iter())
                .all(|(v, w)| w.to() != 0.0 || finite(v.re.to(), v.im.to())),
            Data::Sorted(_) | Data::OnDisk { .. } => self.sorted_residual,
        }
    }

    /// Move a compacted measurement's visibilities to the temporary file
    /// `file` (`-reorder`, research/gemclean-memory2.md); each residual reads
    /// them back, so one measurement's visibilities are held at a time and
    /// the residuals keep their bits. Others are unchanged.
    pub fn on_disk(mut self, file: &Arc<TempFile>) -> Result<Self, String> {
        if let Data::Sorted(v) = &self.vis {
            let offset = file.append_c32(v)?;
            self.vis = Data::OnDisk {
                file: Arc::clone(file),
                offset,
                len: v.len(),
            };
        }
        Ok(self)
    }

    /// The weights; panics if they are parked (every residual restores them).
    fn wgt(&self) -> WgtRef<'_, T> {
        WgtRef(self.wgt.read().expect("no panic while weighting"))
    }

    /// Park a compacted measurement's plan and weights in `file` (`-reorder`,
    /// research/iquv-mem.md): between major cycles the minor cycles do not grid, so the
    /// plan's sorted index, visibility order and row coordinates and the
    /// sorted weights wait in the file. Each residual reads them back with
    /// the bits they were written with and [`Measurement::release`] frees
    /// them again, so the images do not change. Others are unchanged.
    pub fn park(&mut self, file: &Arc<TempFile>) -> Result<(), String> {
        let (Some(p), true) = (&self.prepared, self.vis.sorted()) else {
            return Ok(());
        };
        p.park(file)?;
        self.wgt
            .write()
            .expect("no panic while weighting")
            .park(file)?;
        self.park_file = Some(Arc::clone(file));
        Ok(())
    }

    /// Free the uvw of a compacted measurement (parked or not): its plan
    /// holds the row coordinates the residuals read, and only
    /// [`GridMeasurement::same_rows_and_weights`] reads this copy, when a
    /// later polarisation of its channel is built (research/iquv-mem.md;
    /// the joined channels, issue #504). Others keep it: their PSF, dense
    /// residual and unplanned passes read it.
    pub fn drop_uvw(&mut self) {
        if self.vis.sorted() {
            self.uvw = Vec::new();
        }
    }

    /// Read a parked plan and weights back ([`Measurement::release`] parks
    /// them again).
    pub fn unpark(&self) -> Result<(), String> {
        if let Some(p) = &self.prepared {
            p.restore()?;
        }
        self.restore()
    }

    /// Read parked weights back (the plan reads itself back).
    fn restore(&self) -> Result<(), String> {
        if self.park_file.is_some() {
            let resident = self
                .wgt
                .read()
                .expect("no panic while weighting")
                .is_resident();
            if !resident {
                self.wgt
                    .write()
                    .expect("no panic while weighting")
                    .restore()?;
            }
        }
        Ok(())
    }

    /// Form every residual through a visibility-sized buffer, as before
    /// [`Prepared::residual`] (for comparison: the same bits, more memory).
    pub fn with_dense_residual(mut self) -> Self {
        self.sorted_residual = false;
        self
    }

    /// Everything but the visibilities.
    fn build(
        uvw: Vec<f64>,
        freq: Vec<f64>,
        wgt: Vec<f64>,
        side: usize,
        cell: f64,
        epsilon: f64,
        opts: Options,
    ) -> Result<GridMeasurement<T>, String> {
        let nrow = uvw.len() / 3;
        if wgt.len() != nrow * freq.len() {
            return Err("vis and wgt must be nrow * nchan".into());
        }
        let sum: f64 = wgt.iter().sum();
        if sum <= 0.0 || sum.is_nan() {
            return Err("weights must have a positive sum".into());
        }
        // In place where `T` is `f64`.
        let wgt = shared(wgt.into_iter().map(|w| T::of(w / sum)).collect());
        let opts = Options {
            nx: side,
            ny: side,
            pixsize_x: cell,
            pixsize_y: cell,
            epsilon,
            ..opts
        };
        // Here for every way to a plan, one shared by another measurement too.
        opts.check_grid()?;
        Ok(GridMeasurement {
            uvw,
            freq,
            vis: Data::Native(Vec::new()),
            wgt,
            opts,
            prepared: None,
            pending: true,
            buffer: Mutex::new(Vec::new()),
            sorted_residual: false,
            release_grids: false,
            park_file: None,
        })
    }

    /// Free the gridder's work grids after every residual, so that several
    /// measurements used in turn (one per output channel) hold one set of
    /// grids at a time instead of one each. The grids are zero between passes
    /// and the next pass allocates zeroed ones, so the values do not change.
    pub fn releasing_grids(mut self) -> Self {
        self.release_grids = true;
        self
    }

    /// Plan every gridder call afresh (for comparison; the images agree to
    /// the rounding of the tile order at most).
    pub fn without_plan_reuse(mut self) -> Self {
        self.prepared = None;
        self.pending = false;
        self
    }

    /// Bytes held, by buffer (for the memory report).
    pub fn memory(&self) -> Vec<(&'static str, usize)> {
        use crate::gemclean::memory::bytes_of;
        let mut out = vec![
            (
                "measurement: visibilities",
                match &self.vis {
                    Data::Single(v) | Data::Sorted(v) => bytes_of(v),
                    Data::Native(v) => bytes_of(v),
                    Data::OnDisk { .. } => 0,
                },
            ),
            (
                "measurement: visibilities in the temporary file (not held)",
                match &self.vis {
                    Data::OnDisk { len, .. } => len * std::mem::size_of::<Complex<f32>>(),
                    _ => 0,
                },
            ),
            (
                "measurement: weights",
                self.wgt
                    .read()
                    .expect("no panic while weighting")
                    .held_bytes(),
            ),
            (
                "measurement: weights parked in the temporary file (not held)",
                self.wgt
                    .read()
                    .expect("no panic while weighting")
                    .parked_bytes(),
            ),
            ("measurement: uvw", bytes_of(&self.uvw)),
            (
                "measurement: residual visibilities",
                bytes_of(&self.buffer.lock().expect("no panic while predicting")),
            ),
        ];
        if let Some(p) = &self.prepared {
            out.extend(p.memory());
        }
        out
    }

    /// Half-spectrum columns of a `side × side` image of this cell that the
    /// measurement can reach: the longest baseline at the highest frequency,
    /// plus the most the w-term moves it at the corner of the image, plus a
    /// few columns for the window's edge.
    pub fn band_columns(&self, side: usize) -> usize {
        const MARGIN: usize = 8;
        const SPEED_OF_LIGHT: f64 = 299_792_458.0;
        let cell = self.opts.pixsize_x.max(self.opts.pixsize_y);
        let fmax = self.freq.iter().fold(0.0_f64, |a, &f| a.max(f.abs()));
        let (mut reach, mut wmax) = (0.0_f64, 0.0_f64);
        for c in self.uvw.as_chunks::<3>().0 {
            reach = reach.max(c[0].abs()).max(c[1].abs());
            wmax = wmax.max(c[2].abs());
        }
        if self.opts.do_wgridding {
            let l = std::f64::consts::SQRT_2 * 0.5 * side as f64 * cell;
            if l >= 1.0 {
                return side / 2 + 1;
            }
            reach += wmax * l / (1.0 - l * l).sqrt();
        }
        let columns = (reach * fmax / SPEED_OF_LIGHT * cell * side as f64).ceil() as usize;
        (columns + MARGIN).min(side / 2 + 1)
    }

    /// The PSF on a `side × side` grid of the same cell, centred on
    /// `(side/2, side/2)`, widened to `f64`.
    pub fn psf_image(&self, side: usize) -> Result<Vec<f64>, String> {
        self.psf_image_with(side, self.opts.do_wgridding)
    }

    /// [`GridMeasurement::psf_image`] with or without the w-term, holding
    /// [`PSF_GRIDS_HELD`] w-planes' grids at a time (the same bits).
    pub fn psf_image_with(&self, side: usize, wgridding: bool) -> Result<Vec<f64>, String> {
        self.psf_image_held(side, wgridding, PSF_GRIDS_HELD)
    }

    /// [`GridMeasurement::psf_image_with`] holding `held` w-planes' grids at
    /// a time (0: the plane group's); every `held` gives the same bits.
    pub fn psf_image_held(
        &self,
        side: usize,
        wgridding: bool,
        held: usize,
    ) -> Result<Vec<f64>, String> {
        self.dense()?;
        let mut out = vec![T::of(0.0); side * side];
        wgridder::vis2dirty_multi_held(
            &Options {
                nx: side,
                ny: side,
                do_wgridding: wgridding,
                ..self.opts
            },
            &self.uvw,
            &self.freq,
            VisData::Unit,
            T::weights(&self.wgt()),
            None,
            None::<&mut [T]>,
            Some(&mut out),
            held,
        )?;
        Ok(widen(&out))
    }

    fn image(&self, vis: &[Complex<T>]) -> Result<Vec<f64>, String> {
        self.ready()?;
        self.dense()?;
        let mut out = vec![T::of(0.0); self.opts.nx * self.opts.ny];
        match &self.prepared {
            Some(p) => {
                p.vis2dirty(T::vis_data(vis), T::weights(&self.wgt()), &mut out)?;
            }
            None => {
                wgridder::vis2dirty(
                    &self.opts,
                    &self.uvw,
                    &self.freq,
                    vis,
                    Some(&self.wgt()),
                    None,
                    &mut out,
                )?;
            }
        }
        Ok(widen(&out))
    }

    fn predict_into(&self, model: &[f64], out: &mut [Complex<T>]) -> Result<(), String> {
        self.ready()?;
        self.dense()?;
        let m: Vec<T> = model.par_iter().map(|&c| T::of(c)).collect();
        match &self.prepared {
            // Visibilities of zero weight are not predicted: nothing reads them.
            Some(p) => p.dirty2vis(&m, Weights::None, out)?,
            None => wgridder::dirty2vis(&self.opts, &self.uvw, &self.freq, &m, None, None, out)?,
        };
        Ok(())
    }
}

fn widen<T: Real + Send + Sync>(x: &[T]) -> Vec<f64> {
    x.par_iter().map(|v| v.to()).collect()
}

impl<T: Real + Send + Sync> Measurement for GridMeasurement<T> {
    fn side(&self) -> usize {
        self.opts.nx
    }

    fn residual(&self, model: &[f64]) -> Result<(Vec<f64>, f64), String> {
        self.restore()?;
        let out = self.residual_kept(model);
        if self.release_grids
            && let Some(p) = &self.prepared
        {
            p.release_grids();
        }
        out
    }

    /// Park the plan and weights again ([`GridMeasurement::park`]).
    fn release(&self) -> Result<(), String> {
        if let (Some(f), Some(p)) = (&self.park_file, &self.prepared) {
            p.park(f)?;
            self.wgt
                .write()
                .expect("no panic while weighting")
                .park(f)?;
        }
        Ok(())
    }

    fn shares_parked(&self, other: &Self) -> bool {
        self.park_file.is_some()
            && other.park_file.is_some()
            && Arc::ptr_eq(&self.wgt, &other.wgt)
            && self.plan_key() == other.plan_key()
    }

    fn gram_apply(&self, x: &[f64]) -> Result<Vec<f64>, String> {
        self.dense()?;
        let mut guard = self.buffer.lock().expect("no panic while predicting");
        guard.resize(self.wgt().len(), Complex::new(T::of(0.0), T::of(0.0)));
        self.predict_into(x, guard.as_mut_slice())?;
        self.image(guard.as_slice())
    }
}

/// A measurement whose residual is taken against `start + model`
/// (`-start-model`, research/selfcal-warm-start.md): the deconvolution works
/// on the increment and its first residual is that of the start model.
/// Without a start model every call is the inner one's, unchanged.
pub struct Started<'a, M: Measurement> {
    pub inner: &'a M,
    /// The start model in the gridder's layout (`side²` pixels).
    pub start: Option<&'a [f64]>,
}

impl<M: Measurement> Measurement for Started<'_, M> {
    fn side(&self) -> usize {
        self.inner.side()
    }

    fn residual(&self, model: &[f64]) -> Result<(Vec<f64>, f64), String> {
        match self.start {
            None => self.inner.residual(model),
            Some(start) => {
                let sum: Vec<f64> = start.iter().zip(model).map(|(s, m)| s + m).collect();
                self.inner.residual(&sum)
            }
        }
    }

    /// Linear in `x`: the start model plays no part.
    fn gram_apply(&self, x: &[f64]) -> Result<Vec<f64>, String> {
        self.inner.gram_apply(x)
    }

    fn release(&self) -> Result<(), String> {
        self.inner.release()
    }

    fn shares_parked(&self, other: &Self) -> bool {
        self.inner.shares_parked(other.inner)
    }
}

impl<T: Real + Send + Sync> GridMeasurement<T> {
    /// [`Measurement::residual`] with the work grids kept.
    fn residual_kept(&self, model: &[f64]) -> Result<(Vec<f64>, f64), String> {
        self.ready()?;
        if let (Some(p), true) = (&self.prepared, self.sorted_residual) {
            let m: Option<Vec<T>> = model
                .par_iter()
                .any(|&c| c != 0.0)
                .then(|| model.par_iter().map(|&c| T::of(c)).collect());
            let mut out = vec![T::of(0.0); self.opts.nx * self.opts.ny];
            let q = match &self.vis {
                Data::Single(v) => {
                    p.residual(VisData::C64(v), &self.wgt(), m.as_deref(), &mut out)?
                }
                Data::Native(v) => {
                    p.residual(T::vis_data(v), &self.wgt(), m.as_deref(), &mut out)?
                }
                Data::Sorted(v) => {
                    p.residual_sorted(VisData::C64(v), &self.wgt(), m.as_deref(), &mut out)?
                }
                Data::OnDisk { file, offset, len } => {
                    let v = file.read_c32(*offset, *len)?;
                    p.residual_sorted(VisData::C64(&v), &self.wgt(), m.as_deref(), &mut out)?
                }
            };
            drop(m);
            crate::gemclean::memory::mark("residual: grid");
            return Ok((widen(&out), 0.5 * q));
        }
        self.dense()?;
        let mut guard = self.buffer.lock().expect("no panic while predicting");
        guard.resize(self.wgt().len(), Complex::new(T::of(0.0), T::of(0.0)));
        let e = guard.as_mut_slice();
        let predicted = model.par_iter().any(|&c| c != 0.0);
        if predicted {
            self.predict_into(model, e)?;
        }
        match (&self.vis, predicted) {
            (Data::Native(vis), true) => e
                .par_iter_mut()
                .zip(vis.par_iter())
                .for_each(|(p, v)| *p = *v - *p),
            (Data::Native(vis), false) => e
                .par_iter_mut()
                .zip(vis.par_iter())
                .for_each(|(p, v)| *p = *v),
            (Data::Single(vis), true) => e
                .par_iter_mut()
                .zip(vis.par_iter())
                .for_each(|(p, v)| *p = widen_vis::<T>(*v) - *p),
            (Data::Single(vis), false) => e
                .par_iter_mut()
                .zip(vis.par_iter())
                .for_each(|(p, v)| *p = widen_vis::<T>(*v)),
            (Data::Sorted(_) | Data::OnDisk { .. }, _) => unreachable!("refused by dense()"),
        }
        // In f64, so the misfit keeps its digits in either precision; serial,
        // so it does not depend on the thread count.
        let mut q = 0.0;
        for (d, w) in e.iter().zip(self.wgt().iter()) {
            let (re, im) = (d.re.to(), d.im.to());
            q += w.to() * (re * re + im * im);
        }
        crate::gemclean::memory::mark("residual: predict");
        let image = self.image(e)?;
        crate::gemclean::memory::mark("residual: grid");
        Ok((image, 0.5 * q))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::clean_certified::WgridMeasurement;

    /// `-beam-band`: on oversampled pixels the columns from the geometry hold
    /// the PSF's spectrum. What the band drops is the slow tail that the edge
    /// of the 2n box spreads over every column, which more columns barely
    /// reduce, while ten fewer cut the beam itself. On coarse pixels the band
    /// is the whole half spectrum.
    #[test]
    fn band_columns_hold_the_psf_spectrum() {
        use crate::gemclean::Convolver;
        let mut state = 99u64;
        let mut next = || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
        };
        let nrow = 1200;
        let uvw: Vec<f64> = (0..3 * nrow)
            .map(|i| next() * if i % 3 == 2 { 50.0 } else { 3000.0 })
            .collect();
        let freq = vec![299_792_458.0];
        let opts = crate::gemclean::sim::imaging_options();
        let n = 48usize;
        let vis = vec![Complex::new(0.0, 0.0); nrow];
        let wgt = vec![1.0; nrow];
        let fine: GridMeasurement<f64> = GridMeasurement::new(
            uvw.clone(),
            freq.clone(),
            vis.clone(),
            wgt.clone(),
            n,
            5e-5,
            1e-7,
            opts,
        )
        .unwrap();
        let band = fine.band_columns(2 * n);
        // Longest baseline 1500 wavelengths: ceil(1500 × 5e-5 × 96) = 8, plus the margin.
        assert!((16..=17).contains(&band), "band {band}");
        let psf = fine.psf_image(2 * n).unwrap();
        let peak = psf.iter().fold(0.0_f64, |a, &v| a.max(v.abs()));
        let kept = Convolver::with_band(n, &psf, band).unwrap();
        assert_eq!(kept.columns(), (band, n + 1));
        let dropped = |k| Convolver::with_band(n, &psf, k).unwrap().dropped_rms();
        let (inside, wider) = (dropped(band - 10), dropped(band + 16));
        assert!(kept.dropped_rms() < 5e-3 * peak, "{}", kept.dropped_rms());
        assert!(inside > 10.0 * kept.dropped_rms(), "{inside}");
        assert!(kept.dropped_rms() < 2.0 * wider, "{wider}");
        let coarse: GridMeasurement<f64> =
            GridMeasurement::new(uvw, freq, vis, wgt, n, 4e-4, 1e-7, opts).unwrap();
        assert_eq!(coarse.band_columns(2 * n), n + 1);
    }

    /// The regression test of the reduced-precision path: with the gridder in
    /// `f32` every component's amplitude still comes from the exact value on
    /// the image-domain beam (lazy against brute force to rounding, in f64),
    /// so the one-step identity holds for that beam, each step predicts its
    /// exact decrease, and only the measured gap sees the coarser operator.
    /// The components and the misfit stay close to the f64 reference run.
    #[test]
    fn single_precision_keeps_the_amplitudes_exact() {
        use crate::gemclean::{Beam, Settings, run};
        let mut state = 321u64;
        let mut next = || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
        };
        let nrow = 1500;
        let uvw: Vec<f64> = (0..3 * nrow)
            .map(|i| next() * if i % 3 == 2 { 50.0 } else { 3000.0 })
            .collect();
        let freq = vec![299_792_458.0];
        let (n, cell, eps) = (48usize, 1.5e-4, 1e-5);
        let opts = crate::gemclean::sim::imaging_options();
        let wgt = vec![1.0; nrow];
        let mut truth = vec![0.0; n * n];
        truth[9 * n + 33] = 1.0;
        truth[31 * n + 7] = -0.4;
        truth[20 * n + 20] = 0.15;
        let vis = WgridMeasurement::new(
            uvw.clone(),
            freq.clone(),
            vec![Complex::new(0.0, 0.0); nrow],
            wgt.clone(),
            n,
            cell,
            1e-9,
            opts,
        )
        .unwrap()
        .predict(&truth)
        .unwrap();
        let settings = Settings {
            threshold: 2e-3,
            max_components: 2000,
            audit: true,
            ..Settings::default()
        };
        let double: GridMeasurement<f64> = GridMeasurement::new(
            uvw.clone(),
            freq.clone(),
            vis.clone(),
            wgt.clone(),
            n,
            cell,
            eps,
            opts,
        )
        .unwrap();
        let beam = Beam::from_double(n, &double.psf_image(2 * n).unwrap(), 6).unwrap();
        let reference = run(&double, &beam, &settings, None).unwrap();
        let single: GridMeasurement<f32> =
            GridMeasurement::new(uvw, freq, vis, wgt, n, cell, eps, opts).unwrap();
        let beam = Beam::from_double(n, &single.psf_image(2 * n).unwrap(), 6).unwrap();
        let reduced = run(&single, &beam, &settings, None).unwrap();
        assert!(reference.steps.len() > 30);
        for out in [&reference, &reduced] {
            assert!(out.audit_max_error.unwrap() < 1e-11);
            let decrease = 0.1 * 1.9 / 2.0;
            let predicted: f64 = out.steps.iter().map(|s| decrease * s.peak * s.peak).sum();
            let total: f64 = out.cycles.iter().map(|c| -c.dq_predicted).sum();
            assert!((predicted - total).abs() < 1e-3 * total);
            for c in &out.cycles {
                assert!(c.gap.abs() < 1e-3 * c.q_before.max(1e-3), "gap {}", c.gap);
            }
        }
        // The science, within the stated tolerance.
        assert!((reduced.q_final - reference.q_final).abs() < 1e-5 * reference.q0);
        let flux = |o: &crate::gemclean::Outcome| o.model.iter().sum::<f64>();
        assert!((flux(&reduced) - flux(&reference)).abs() < 2e-2);
    }

    /// G2: the residual formed in the gridder's sorted values
    /// ([`Prepared::residual`]) has the bits of the one formed through a
    /// visibility-sized buffer, in both precisions, with single- and
    /// double-precision data, zero weights, the w-term and a shifted centre,
    /// over repeated calls.
    #[test]
    fn sorted_residual_has_the_bits_of_the_dense_one() {
        fn check<T: Real + Send + Sync>(shift: f64) {
            let mut state = 2026u64;
            let mut next = || {
                state ^= state << 13;
                state ^= state >> 7;
                state ^= state << 17;
                (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
            };
            let (nrow, n, cell, eps) = (700, 48usize, 1.5e-4, 1e-6);
            let uvw: Vec<f64> = (0..3 * nrow)
                .map(|i| next() * if i % 3 == 2 { 80.0 } else { 3000.0 })
                .collect();
            let freq = vec![2.7e8, 3.0e8, 3.3e8];
            let cells = nrow * freq.len();
            let single: Vec<Complex<f32>> = (0..cells)
                .map(|_| Complex::new(next() as f32, next() as f32))
                .collect();
            let double: Vec<Complex<f64>> = single
                .iter()
                .map(|v| Complex::new(f64::from(v.re), f64::from(v.im)))
                .collect();
            // About a third of the weights zero, so inactive visibilities are present.
            let wgt: Vec<f64> = (0..cells)
                .map(|_| {
                    let x = next();
                    if x < -0.2 { 0.0 } else { 0.5 + x }
                })
                .collect();
            let opts = Options {
                center_x: shift,
                center_y: -0.5 * shift,
                ..crate::gemclean::sim::imaging_options()
            };
            let make = |v: Vec<Complex<f32>>| {
                GridMeasurement::<T>::from_single(
                    uvw.clone(),
                    freq.clone(),
                    v,
                    wgt.clone(),
                    n,
                    cell,
                    eps,
                    opts,
                )
                .unwrap()
            };
            let sorted = make(single.clone());
            assert!(sorted.sorted_residual);
            let dense = make(single.clone()).with_dense_residual();
            let native = GridMeasurement::<T>::new(
                uvw.clone(),
                freq.clone(),
                double,
                wgt.clone(),
                n,
                cell,
                eps,
                opts,
            )
            .unwrap();
            assert!(native.sorted_residual);
            let mut model = vec![0.0; n * n];
            let bits = |x: &[f64]| x.iter().map(|v| v.to_bits()).collect::<Vec<_>>();
            for round in 0..3 {
                if round > 0 {
                    model[(7 * round) * n + 11 + round] += 0.8;
                    model[30 * n + 40 - round] -= 0.25;
                }
                let (a, qa) = dense.residual(&model).unwrap();
                for m in [&sorted, &native] {
                    let (b, qb) = m.residual(&model).unwrap();
                    assert_eq!(bits(&a), bits(&b), "round {round}");
                    assert_eq!(qa.to_bits(), qb.to_bits(), "round {round}");
                }
            }
            // The other operations still agree after sorted residuals.
            let x: Vec<f64> = (0..n * n).map(|_| next()).collect();
            assert_eq!(
                bits(&dense.gram_apply(&x).unwrap()),
                bits(&sorted.gram_apply(&x).unwrap())
            );
            assert_eq!(
                bits(&dense.psf_image(2 * n).unwrap()),
                bits(&sorted.psf_image(2 * n).unwrap())
            );
        }
        for shift in [0.0, 2e-3] {
            check::<f64>(shift);
            check::<f32>(shift);
        }
    }

    /// research/gemclean-memory.md: a compacted measurement (the active
    /// visibilities and weights only, in the plan's sorted order), and one
    /// that shares another's plan and weights, give the residual images and
    /// misfits of the dense measurement, bit for bit, in both precisions;
    /// the comparison of rows and weights finds the twin and rejects a
    /// changed weight; the dense operations refuse once compacted.
    #[test]
    fn compacted_and_shared_measurements_keep_the_bits() {
        fn check<T: Real + Send + Sync>() {
            let mut state = 1115u64;
            let mut next = || {
                state ^= state << 13;
                state ^= state >> 7;
                state ^= state << 17;
                (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
            };
            let (nrow, n, cell, eps) = (600, 48usize, 1.5e-4, 1e-6);
            let uvw: Vec<f64> = (0..3 * nrow)
                .map(|i| next() * if i % 3 == 2 { 80.0 } else { 3000.0 })
                .collect();
            let freq = vec![2.7e8, 3.0e8, 3.3e8, 3.6e8];
            let cells = nrow * freq.len();
            let mut vis = || -> Vec<Complex<f32>> {
                (0..cells)
                    .map(|_| Complex::new(next() as f32, next() as f32))
                    .collect()
            };
            let (va, vb) = (vis(), vis());
            let (va2, vb2) = (va.clone(), vb.clone());
            let mut state2 = 77u64;
            let wgt: Vec<f64> = (0..cells)
                .map(|_| {
                    state2 ^= state2 << 13;
                    state2 ^= state2 >> 7;
                    state2 ^= state2 << 17;
                    let x = (state2 >> 11) as f64 / (1u64 << 53) as f64;
                    if x < 0.45 { 0.0 } else { x }
                })
                .collect();
            let opts = crate::gemclean::sim::imaging_options();
            let unprepared = |v: Vec<Complex<f32>>, w: Vec<f64>| {
                GridMeasurement::<T>::from_single_unprepared(
                    uvw.clone(),
                    freq.clone(),
                    v,
                    w,
                    n,
                    cell,
                    eps,
                    opts,
                )
                .unwrap()
            };
            let dense_a = unprepared(va.clone(), wgt.clone()).prepare().unwrap();
            let dense_b = unprepared(vb.clone(), wgt.clone()).prepare().unwrap();
            let a = unprepared(va, wgt.clone())
                .prepare()
                .unwrap()
                .compacted()
                .unwrap()
                .releasing_grids();
            assert!(matches!(a.vis, Data::Sorted(_)));
            let twin = unprepared(vb.clone(), wgt.clone());
            assert!(twin.same_rows_and_weights(&a));
            let mut other = wgt.clone();
            let i = other.iter().position(|&w| w != 0.0).unwrap();
            other[i] *= 1.5;
            assert!(!unprepared(vb.clone(), other.clone()).same_rows_and_weights(&a));
            other[i] = 0.0;
            assert!(!unprepared(vb, other).same_rows_and_weights(&a));
            // No measurement of an undersized explicit grid, prepared or not,
            // so none that could take another's plan (issue #655).
            let small = Options {
                kernel: Some(crate::wgridder::KernelChoice {
                    index: 0,
                    nu: 2 * n,
                    nv: n - 2,
                }),
                ..opts
            };
            let refused = GridMeasurement::<T>::from_single_unprepared(
                uvw.clone(),
                freq.clone(),
                vec![Complex::default(); wgt.len()],
                wgt.clone(),
                n,
                cell,
                eps,
                small,
            );
            assert!(refused.is_err());
            let mut b = twin.sharing_plan_of(&a).unwrap().releasing_grids();
            assert_eq!(a.plan_key(), b.plan_key());
            // Compacted, not parked (the joined channels, issue #504): the
            // uvw goes, the residuals below keep their bits.
            let mut a = a;
            a.drop_uvw();
            b.drop_uvw();
            assert!(a.uvw.is_empty() && b.uvw.is_empty());
            let mut kept = unprepared(vec![Complex::new(0.0, 0.0); wgt.len()], wgt.clone());
            kept.drop_uvw();
            assert!(!kept.uvw.is_empty());
            let bits = |x: &[f64]| x.iter().map(|v| v.to_bits()).collect::<Vec<_>>();
            let mut model = vec![0.0; n * n];
            for round in 0..3 {
                if round > 0 {
                    model[(9 * round) * n + 13 + round] += 0.7;
                    model[31 * n + 40 - round] -= 0.3;
                }
                for (dense, small) in [(&dense_a, &a), (&dense_b, &b)] {
                    let (x, qx) = dense.residual(&model).unwrap();
                    let (y, qy) = small.residual(&model).unwrap();
                    assert_eq!(bits(&x), bits(&y), "round {round}");
                    assert_eq!(qx.to_bits(), qy.to_bits(), "round {round}");
                }
            }
            assert!(a.psf_image(2 * n).is_err());
            assert!(b.gram_apply(&model).is_err());
            // Parked between residuals (research/iquv-mem.md): the same bits,
            // a plan shared by two measurements written once, nothing of the
            // plan and weights held after a release.
            let dir = std::env::temp_dir();
            let path = crate::gemclean::scratch::temp_path(Some(&dir), "park-test", "p");
            let file = Arc::new(TempFile::create(path.clone()).unwrap());
            let mut pa = unprepared(va2, wgt.clone());
            pa = pa.prepare().unwrap().compacted().unwrap().releasing_grids();
            pa.park(&file).unwrap();
            let twin = unprepared(vb2, wgt.clone());
            pa.unpark().unwrap();
            assert!(twin.same_rows_and_weights(&pa));
            let mut pb = twin.sharing_plan_of(&pa).unwrap().releasing_grids();
            pb.park(&file).unwrap();
            pa.drop_uvw();
            pb.drop_uvw();
            let mut written = file.len();
            let held = |m: &GridMeasurement<T>| {
                m.memory()
                    .iter()
                    .filter(|(l, _)| {
                        l.starts_with("gridder: sorted")
                            || l.starts_with("gridder: baselines")
                            || *l == "measurement: weights"
                    })
                    .map(|x| x.1)
                    .sum::<usize>()
                    // The channels' frequencies stay.
                    - 8 * freq.len()
            };
            assert_eq!(held(&pa), 0);
            let mut model = vec![0.0; n * n];
            for round in 0..3 {
                if round > 0 {
                    model[(9 * round) * n + 13 + round] += 0.7;
                    model[31 * n + 40 - round] -= 0.3;
                }
                for (dense, small) in [(&dense_a, &pa), (&dense_b, &pb)] {
                    let (x, qx) = dense.residual(&model).unwrap();
                    let (y, qy) = small.residual(&model).unwrap();
                    small.release().unwrap();
                    assert_eq!(bits(&x), bits(&y), "parked, round {round}");
                    assert_eq!(qx.to_bits(), qy.to_bits(), "parked, round {round}");
                    assert_eq!(held(small), 0);
                }
                // The visibility order, made by the first residual, is
                // written at the park after it; nothing is written later.
                if round == 0 {
                    assert!(file.len() > written);
                    written = file.len();
                }
            }
            assert_eq!(file.len(), written, "a parked plan is written once");
            drop((pa, pb, file));
            assert!(!path.exists());
        }
        check::<f64>();
        check::<f32>();
    }

    /// Issue #663: a plan is shared only between equal gridder options; with
    /// any other the residual is that of the measurement's own plan.
    #[test]
    fn a_plan_of_other_options_is_not_shared() {
        fn check<T: Real + Send + Sync>() {
            let (n, cell, eps) = (32usize, 1.5e-4, 1e-4);
            let uvw: Vec<f64> = (0..600)
                .map(|i| (i as f64 * 0.37).sin() * if i % 3 == 2 { 80.0 } else { 1500.0 })
                .collect();
            let freq = vec![2.7e8, 3.0e8];
            let vis: Vec<Complex<f32>> = (0..400)
                .map(|i| Complex::new((i as f32 * 0.7).cos(), (i as f32 * 0.3).sin()))
                .collect();
            let grid = |nu, nv| Some(crate::wgridder::KernelChoice { index: 0, nu, nv });
            let base = Options {
                kernel: grid(64, 64),
                ..crate::gemclean::sim::imaging_options()
            };
            let unprepared = |side, cell, eps, opts| {
                let (u, f, v) = (uvw.clone(), freq.clone(), vis.clone());
                let w = vec![1.0; v.len()];
                GridMeasurement::<T>::from_single_unprepared(u, f, v, w, side, cell, eps, opts)
                    .unwrap()
            };
            let with = |kernel| Options { kernel, ..base };
            let donor = unprepared(n, cell, eps, base)
                .prepare()
                .unwrap()
                .compacted()
                .unwrap();
            assert!(matches!(donor.vis, Data::Sorted(_)));
            let cases = [
                ("same", n, cell, eps, base),
                ("grid", n, cell, eps, with(grid(48, 64))),
                ("automatic grid", n, cell, eps, with(None)),
                ("image", 48, cell, eps, base),
                ("cell", n, 1.1 * cell, eps, base),
                ("epsilon", n, cell, 1e-3, base),
                (
                    "no w-term",
                    n,
                    cell,
                    eps,
                    Options {
                        do_wgridding: false,
                        ..base
                    },
                ),
                (
                    "flip",
                    n,
                    cell,
                    eps,
                    Options {
                        flip_w: !base.flip_w,
                        ..base
                    },
                ),
            ];
            for (name, side, cell, eps, opts) in cases {
                let own = unprepared(side, cell, eps, opts).prepare().unwrap();
                let got = unprepared(side, cell, eps, opts);
                assert!(got.same_rows_and_weights(&donor), "{name}");
                let got = got.sharing_plan_of(&donor).unwrap();
                assert_eq!(got.plan_key() == donor.plan_key(), name == "same", "{name}");
                let mut model = vec![0.0; side * side];
                model[9 * side + 13] = 0.7;
                let (x, qx) = own.residual(&model).unwrap();
                let (y, qy) = got.residual(&model).unwrap();
                assert!(x.iter().any(|&v| v != 0.0));
                let same = x.iter().zip(&y).all(|(a, b)| a.to_bits() == b.to_bits());
                assert!(same && qx.to_bits() == qy.to_bits(), "{name}");
            }
        }
        check::<f64>();
        check::<f32>();
    }

    #[test]
    fn f64_path_equals_the_certified_measurement_and_f32_is_close() {
        let mut state = 123u64;
        let mut next = || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
        };
        let nrow = 800;
        let uvw: Vec<f64> = (0..3 * nrow).map(|_| next() * 3000.0).collect();
        let freq = vec![299_792_458.0];
        let vis: Vec<Complex<f64>> = (0..nrow).map(|_| Complex::new(next(), next())).collect();
        let wgt: Vec<f64> = (0..nrow).map(|_| 0.5 + next().abs()).collect();
        let (n, cell, eps) = (48usize, 1.5e-4, 1e-5);
        let opts = crate::gemclean::sim::imaging_options();
        let reference = WgridMeasurement::new(
            uvw.clone(),
            freq.clone(),
            vis.clone(),
            wgt.clone(),
            n,
            cell,
            eps,
            opts,
        )
        .unwrap();
        let double: GridMeasurement<f64> = GridMeasurement::new(
            uvw.clone(),
            freq.clone(),
            vis.clone(),
            wgt.clone(),
            n,
            cell,
            eps,
            opts,
        )
        .unwrap();
        let single: GridMeasurement<f32> =
            GridMeasurement::new(uvw, freq, vis, wgt, n, cell, eps, opts).unwrap();
        let mut model = vec![0.0; n * n];
        model[5 * n + 30] = 1.25;
        model[40 * n + 2] = -0.5;
        for m in [vec![0.0; n * n], model] {
            let (a, qa) = reference.residual(&m).unwrap();
            let (b, qb) = double.residual(&m).unwrap();
            let (c, qc) = single.residual(&m).unwrap();
            assert_eq!(a, b);
            assert_eq!(qa.to_bits(), qb.to_bits());
            assert!((qa - qc).abs() <= 1e-5 * qa, "{qa} against {qc}");
            let peak = a.iter().fold(0.0_f64, |x, v| x.max(v.abs()));
            for (x, y) in a.iter().zip(&c) {
                assert!((x - y).abs() <= 2e-3 * peak, "{x} against {y}");
            }
        }
        assert_eq!(
            reference.psf_image(2 * n).unwrap(),
            double.psf_image(2 * n).unwrap()
        );
    }
}
