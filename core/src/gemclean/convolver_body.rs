// SPDX-License-Identifier: MIT
// The 2n FFT convolver's body, compiled once per transform precision: the
// including module (`conv64`, `conv32` in gemclean.rs) names the real type
// `R`. Images and real factors are `f64` on both; with `R = f64` every cast
// here is the identity and the values are the ones this code gave before it
// was shared (research/speed-research-2.md, N3).
//
// Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
// see `LICENSES/MIT.txt`.

type C64 = Complex<R>;

const ZERO: C64 = Complex { re: 0.0, im: 0.0 };

// ---------------------------------------------------------------------------
// The 2n FFT convolver.

/// `dst[c * dst_stride + r] = src[r * src_stride + c]` for `r < rows`,
/// `c < cols`; the rest of each `dst` row (`dst_stride > rows`) becomes zero.
/// Blocked over destination rows, so the source is read along its rows.
fn transpose_into(
    src: &[C64],
    src_stride: usize,
    rows: usize,
    cols: usize,
    dst: &mut [C64],
    dst_stride: usize,
) {
    const BLOCK: usize = 16;
    dst[..cols * dst_stride]
        .par_chunks_mut(BLOCK * dst_stride)
        .enumerate()
        .for_each(|(block, chunk)| {
            let c0 = block * BLOCK;
            let h = chunk.len() / dst_stride;
            for r in 0..rows {
                let s = &src[r * src_stride + c0..r * src_stride + c0 + h];
                for (dc, v) in s.iter().enumerate() {
                    chunk[dc * dst_stride + r] = *v;
                }
            }
            if dst_stride > rows {
                for row in chunk.chunks_exact_mut(dst_stride) {
                    row[rows..].fill(ZERO);
                }
            }
        });
}

/// The reusable work space of a [`Convolver`]. One can serve several
/// convolvers used one after another ([`Convolver::apply_into_with`]): every
/// call rewrites what it reads (research/gemclean-memory3.md, arm A).
#[derive(Default)]
pub(crate) struct ConvolverBuffers {
    /// `rows × keep`: half spectra of the rows, as far as the kernel reaches.
    rows: Vec<C64>,
    /// Per row of the input: not all zero. A zero row's spectrum is not stored.
    nonzero: Vec<bool>,
    /// Accumulated forward-row and column seconds for the #632 microbenchmark.
    #[cfg(test)]
    pub(super) spectral_seconds: [f64; 2],
}

/// Columns of the half spectrum transformed together: a task's work space then
/// stays in the second-level cache, and its rows are read and written whole.
const COLUMN_BLOCK: usize = 8;

/// Stride of a column in the work space: `m + COLUMN_PAD`, so that with `m` a
/// power of two the columns do not all fall in the same cache sets.
const COLUMN_PAD: usize = 16;

/// Per thread: a block of columns, the FFT's scratch, and one column of a
/// spectrum read from a temporary file.
type ConvolverWork = (Vec<C64>, Vec<C64>, Vec<C64>);

/// A convolver's spectrum while one convolution reads it.
#[derive(Clone, Copy)]
enum Spectrum<'a> {
    Own(&'a [C64]),
    /// In a temporary file from this offset on.
    Filed(&'a scratch::TempFile, u64),
}

impl Spectrum<'_> {
    /// Values `at..at + m`: the slice itself, or read into `buffer` (a
    /// column of 64 KiB at `m` = 4,096, which stays in the thread's cache,
    /// with the bits it was written with).
    fn column<'b>(&'b self, at: usize, m: usize, buffer: &'b mut Vec<C64>) -> &'b [C64] {
        match self {
            Spectrum::Own(v) => &v[at..at + m],
            Spectrum::Filed(file, offset) => {
                buffer.resize(m, ZERO);
                let from = offset + (at * std::mem::size_of::<C64>()) as u64;
                file.read_at_into(from, buffer)
                    .unwrap_or_else(|e| panic!("a parked beam spectrum: {e}"));
                buffer
            }
        }
    }
}

/// Linear convolution of an `n × n` image with a kernel given on the
/// `2n × 2n` grid centred on pixel `(n, n)`, by one real FFT pair on the `2n`
/// grid: `out(y, x) = Σ in(y', x') k(y − y', x − x')` for every output pixel
/// of the `n × n` image (offsets up to `±(n − 1)` never wrap). Row-major,
/// rows are the slow index (`dy`).
///
/// Real input means half the spectrum: two real rows travel as one complex
/// row (`z = a + i b`) and only `m/2 + 1` columns are transformed. Input rows
/// `n..2n` are zero and output rows `n..2n` are dropped, and an all-zero pair
/// of rows skips its transform. Columns beyond the kernel's band need not be
/// transformed or stored: a PSF is band-limited by the longest baseline, so an
/// image with oversampled pixels can drop the outer columns
/// ([`Convolver::with_band`]). Work space is kept between calls.
pub struct Convolver {
    n: usize,
    /// The grid side: `2n`, or for a compact kernel the smaller grid of
    /// [`Convolver::compact`].
    m: usize,
    /// The kernel's half spectrum, `[kx][ky]`, `keep × m`; empty once it is
    /// in a temporary file ([`Convolver::park_spectrum`]).
    spectrum: Vec<C64>,
    /// The spectrum's place in a temporary file: (file, offset, values).
    parked: Option<(Arc<scratch::TempFile>, u64, usize)>,
    /// Half-spectrum columns kept, the lowest `kx`, at most `m/2 + 1`.
    keep: usize,
    /// The rms over the `2n` grid of the part of the kernel left out.
    dropped_rms: f64,
    forward: Arc<dyn Fft<R>>,
    inverse: Arc<dyn Fft<R>>,
    scratch: usize,
    buffers: std::sync::Mutex<ConvolverBuffers>,
    work: Pool<ConvolverWork>,
}

impl Convolver {
    /// `kernel` is `2n × 2n`, centred on `(n, n)`.
    pub fn new(n: usize, kernel: &[f64]) -> Result<Convolver, String> {
        Convolver::with_band(n, kernel, n + 1)
    }

    /// [`Convolver::new`] with only the lowest `columns` of the `n + 1` columns
    /// of the half spectrum. The result's error is the part of the kernel left
    /// out, whose rms is [`Convolver::dropped_rms`], convolved with the input.
    pub fn with_band(n: usize, kernel: &[f64], columns: usize) -> Result<Convolver, String> {
        let m = 2 * n;
        if n == 0 || kernel.len() != m * m {
            return Err("the kernel must be 2n × 2n".into());
        }
        // Shift the centre to index 0: row r holds kernel[(r + n) % m][(· + n) % m].
        Convolver::on_grid(
            n,
            m,
            |r, x| kernel[((r + n) % m) * m + (x + n) % m],
            m,
            columns,
        )
    }

    /// The linear convolution with a `side × side` kernel `values` (odd
    /// side, centred) on the smallest grid of 2, 3, 5 and 7 factors from
    /// `n + side / 2 + 1` up to `2n` (research/run-speed.md P2, as WSClean
    /// pads by a factor, not to `2n`): offsets reach at most `side / 2`, so
    /// nothing wraps into the `n × n` result. The same convolution as
    /// [`Convolver::new`] on the kernel embedded in `2n × 2n`, up to rounding.
    pub fn compact(n: usize, side: usize, values: &[f64]) -> Result<Convolver, String> {
        if n == 0 || side == 0 || side.is_multiple_of(2) || values.len() != side * side {
            return Err("the kernel must be side × side with an odd side".into());
        }
        let h = side / 2;
        let m = Convolver::compact_side(n, side);
        let value = move |r: usize, x: usize| -> f64 {
            // Grid index to offset: 0..=h, then -(m - r).
            let off = |i: usize| -> Option<usize> {
                if i <= h {
                    Some(h + i)
                } else if m - i <= h {
                    Some(h - (m - i))
                } else {
                    None
                }
            };
            match (off(r), off(x)) {
                (Some(ky), Some(kx)) => values[ky * side + kx],
                _ => 0.0,
            }
        };
        Convolver::on_grid(n, m, value, h, m / 2 + 1)
    }

    /// The grid side of [`Convolver::compact`].
    pub fn compact_side(n: usize, side: usize) -> usize {
        smooth_at_least(n + side / 2 + 1).min(2 * n)
    }

    /// `-minor-psf n` (issue #158, research/minor-psf-158.md): the `2n` PSF
    /// `psf2n` (centred on `(n, n)`) restricted to offsets `−n/2 ..= n/2 − 1`
    /// on both axes, as radler's `CorrectResidualDirty` takes it, convolved
    /// circularly on the `m × m` grid of [`Convolver::window_side`]. The image
    /// sits at the grid's corner, not its centre: a circular convolution
    /// commutes with the shift, so what wraps back into the image is the same.
    pub fn circular_window(n: usize, psf2n: &[f64]) -> Result<Convolver, String> {
        let w = 2 * n;
        if n < 2 || psf2n.len() != w * w {
            return Err("the PSF must be 2n × 2n with n ≥ 2".into());
        }
        let m = Convolver::window_side(n);
        let half = (n / 2) as isize;
        // Grid index to offset: 0..m/2 forward, the rest backward.
        let off = move |i: usize| -> Option<isize> {
            let o = if i < m / 2 { i as isize } else { i as isize - m as isize };
            (-half..half).contains(&o).then_some(o)
        };
        let value = move |r: usize, x: usize| -> f64 {
            match (off(r), off(x)) {
                (Some(dy), Some(dx)) => {
                    psf2n[(n as isize + dy) as usize * w + (n as isize + dx) as usize]
                }
                _ => 0.0,
            }
        };
        Convolver::on_grid(n, m, value, n / 2, m / 2 + 1)
    }

    /// The grid side of [`Convolver::circular_window`]: the smallest even size
    /// with no prime factor above 7 that is at least `ceil(1.1 n)` (radler's
    /// padding, made a fast FFT size).
    pub fn window_side(n: usize) -> usize {
        let mut at = (1.1 * n as f64).ceil() as usize;
        loop {
            let m = smooth_at_least(at);
            if m.is_multiple_of(2) {
                return m;
            }
            at = m + 1;
        }
    }

    /// The grid side this convolver transforms on.
    pub fn grid(&self) -> usize {
        self.m
    }

    /// The FFT plans of an `m × m` grid, without a kernel.
    fn planned(n: usize, m: usize) -> Result<Convolver, String> {
        if n == 0 || m < n {
            return Err("the grid must hold the image".into());
        }
        let mut planner = FftPlanner::new();
        let forward = planner.plan_fft_forward(m);
        let inverse = planner.plan_fft_inverse(m);
        let scratch = forward
            .get_inplace_scratch_len()
            .max(inverse.get_inplace_scratch_len());
        Ok(Convolver {
            n,
            m,
            spectrum: Vec::new(),
            parked: None,
            keep: m / 2 + 1,
            dropped_rms: 0.0,
            forward,
            inverse,
            scratch,
            buffers: std::sync::Mutex::new(ConvolverBuffers::default()),
            work: Pool::new(),
        })
    }

    /// The half spectrum of `kernel`, whose rows further than `reach` from
    /// row 0 (around the grid) are zero, handed out column by column:
    /// `put(column of out, values)` with `out` in columns of `m`. Only the
    /// rows within `reach` are held, in the pairs the forward pass would make
    /// of them on the whole grid, so the values are those of the whole grid
    /// (research/multiscale-memlimit.md).
    fn kernel_columns<F, V, P>(&self, kernel: F, reach: usize, out: &mut [V], put: P)
    where
        F: Fn(usize, usize) -> f64 + Sync,
        V: Send,
        P: Fn(&mut [V], &[C64]) + Sync,
    {
        let m = self.m;
        let half = m / 2 + 1;
        let held: Vec<usize> = (0..m.div_ceil(2))
            .map(|p| [2 * p, 2 * p + 1])
            .filter(|pair| pair.iter().any(|&r| r < m && r.min(m - r) <= reach))
            .flatten()
            .filter(|&r| r < m)
            .collect();
        let mut rows = vec![ZERO; held.len() * half];
        self.forward_rows(
            held.len(),
            |y, x| kernel(held[y], x),
            m,
            &mut rows,
            &mut vec![false; held.len()],
        );
        const BLOCK: usize = 16;
        out.par_chunks_mut(BLOCK * m).enumerate().for_each_init(
            || (vec![ZERO; BLOCK * m], vec![ZERO; self.scratch]),
            |(columns, s), (block, chunk)| {
                let c0 = block * BLOCK;
                let h = chunk.len() / m;
                let columns = &mut columns[..h * m];
                columns.fill(ZERO);
                for (line, &r) in rows.chunks_exact(half).zip(&held) {
                    for (c, v) in line[c0..c0 + h].iter().enumerate() {
                        columns[c * m + r] = *v;
                    }
                }
                for (col, o) in columns.chunks_exact_mut(m).zip(chunk.chunks_exact_mut(m)) {
                    self.forward.process_with_scratch(col, s);
                    put(o, col);
                }
            },
        );
    }

    /// `reach`: the kernel's rows further than this from row 0 (around the
    /// grid) are zero.
    pub(super) fn on_grid<F>(
        n: usize,
        m: usize,
        kernel: F,
        reach: usize,
        columns: usize,
    ) -> Result<Convolver, String>
    where
        F: Fn(usize, usize) -> f64 + Sync,
    {
        let mut c = Convolver::planned(n, m)?;
        let half = m / 2 + 1;
        let mut spectrum = vec![ZERO; half * m];
        c.kernel_columns(kernel, reach, &mut spectrum, |o, col| {
            o.copy_from_slice(col)
        });
        c.keep = columns.clamp(1, half);
        c.dropped_rms = dropped_rms(&spectrum, m, c.keep);
        spectrum.truncate(c.keep * m);
        spectrum.shrink_to_fit();
        c.spectrum = spectrum;
        Ok(c)
    }

    /// Half-spectrum columns kept and their number without the band limit.
    pub fn columns(&self) -> (usize, usize) {
        (self.keep, self.n + 1)
    }

    /// Move the spectrum to `file` (research/iquv-mem2.md): it is written
    /// once, as its bytes, and each convolution then reads it a column at a
    /// time ([`scratch::TempFile::read_at_into`]), so the values and
    /// everything computed from them keep their bits.
    pub fn park_spectrum(&mut self, file: &Arc<scratch::TempFile>) -> Result<(), String> {
        if self.parked.is_none() && !self.spectrum.is_empty() {
            let offset = file.append_plain(&self.spectrum)?;
            self.parked = Some((Arc::clone(file), offset, self.spectrum.len()));
            self.spectrum = Vec::new();
        }
        Ok(())
    }

    /// Bytes of the spectrum in a temporary file.
    pub fn parked_bytes(&self) -> usize {
        self.parked
            .as_ref()
            .map_or(0, |p| p.2 * std::mem::size_of::<C64>())
    }

    /// The spectrum for one convolution: its own vector, or its place in
    /// the temporary file.
    fn spectrum(&self) -> Spectrum<'_> {
        match &self.parked {
            None => Spectrum::Own(&self.spectrum),
            Some((file, offset, _)) => Spectrum::Filed(file, *offset),
        }
    }

    /// The rms over the `2n` grid of the part of the kernel left out.
    pub fn dropped_rms(&self) -> f64 {
        self.dropped_rms
    }

    /// Half spectra of `rows` real rows of width `width` (padded to `m`):
    /// `out[y][kx]`, `kx < keep`. A pair of zero rows leaves `out` as it was and
    /// is marked in `nonzero`.
    fn forward_rows<F>(
        &self,
        rows: usize,
        value: F,
        width: usize,
        out: &mut [C64],
        nonzero: &mut [bool],
    ) where
        F: Fn(usize, usize) -> f64 + Sync,
    {
        let m = self.m;
        let keep = self.keep;
        out[..rows * keep]
            .par_chunks_mut(2 * keep)
            .zip(nonzero[..rows].par_chunks_mut(2))
            .enumerate()
            .for_each_init(
                || self.lease(),
                |work, (pair, (chunk, marks))| {
                    let (z, s, _) = &mut **work;
                    let z = &mut z[..m];
                    let (ya, yb) = (2 * pair, 2 * pair + 1);
                    let two = chunk.len() == 2 * keep;
                    let mut any = false;
                    for (x, cell) in z.iter_mut().enumerate().take(width) {
                        let a = value(ya, x);
                        let b = if two { value(yb, x) } else { 0.0 };
                        any |= a != 0.0 || b != 0.0;
                        *cell = Complex::new(a as R, b as R);
                    }
                    marks.fill(any);
                    if !any {
                        return;
                    }
                    z[width..].fill(ZERO);
                    self.forward.process_with_scratch(z, s);
                    let (first, second) = chunk.split_at_mut(keep);
                    for k in 0..keep {
                        let p = z[k];
                        let q = z[(m - k) % m].conj();
                        first[k] = (p + q) * 0.5;
                        if two {
                            // (p − q) / 2i
                            let d = (p - q) * 0.5;
                            second[k] = Complex::new(d.im, -d.re);
                        }
                    }
                },
            );
    }

    fn lease(&self) -> Lease<'_, ConvolverWork> {
        let m = self.m;
        self.work.lease(|| {
            (
                vec![ZERO; (m + COLUMN_PAD) * COLUMN_BLOCK],
                vec![ZERO; self.scratch],
                Vec::new(),
            )
        })
    }

    pub fn side(&self) -> usize {
        self.n
    }

    /// Bytes of the spectrum held, and of this convolver's own work space.
    pub(crate) fn held_bytes(&self) -> (usize, usize) {
        use memory::bytes_of;
        let buffers = self.buffers.lock().expect("no panic while convolving");
        (
            bytes_of(&self.spectrum),
            bytes_of(&buffers.rows) + bytes_of(&buffers.nonzero),
        )
    }

    /// The kernel convolved with `input` (`n × n`), on the `n × n` image.
    pub fn apply(&self, input: &[f64]) -> Vec<f64> {
        let mut out = vec![0.0; self.n * self.n];
        self.apply_into(input, &mut out);
        out
    }

    /// [`Convolver::apply`] into `out`, without allocating after the first
    /// call (rayon's per-thread scratch aside).
    pub fn apply_into(&self, input: &[f64], out: &mut [f64]) {
        let mut guard = self.buffers.lock().expect("no panic while convolving");
        self.apply_into_with(input, out, &mut guard);
    }

    /// [`Convolver::apply_into`] with the caller's work space `buffers`
    /// instead of this convolver's own: the same values. The rows the
    /// forward pass leaves as they were are marked zero and not read, and
    /// the column pass rewrites every row it hands on, so what `buffers`
    /// held before (another convolver's work) changes nothing.
    pub(crate) fn apply_into_with(
        &self,
        input: &[f64],
        out: &mut [f64],
        buffers: &mut ConvolverBuffers,
    ) {
        self.apply_core(input, out, buffers, None);
    }

    /// [`Convolver::apply_into_with`] for the output rows `y` with
    /// `needed[y]` only (`n` values): a pair of output rows neither of which
    /// is needed skips its inverse row transform and keeps what `out` held,
    /// and every row written has the bits of the full convolution
    /// (`find_maxima` under a mask, issue #412). The forward and column passes
    /// are the full ones: each output row is its own inverse transform of
    /// their result.
    pub(crate) fn apply_rows_into_with(
        &self,
        input: &[f64],
        out: &mut [f64],
        buffers: &mut ConvolverBuffers,
        needed: &[bool],
    ) {
        let n = self.n;
        assert_eq!(input.len(), n * n, "input must be n × n");
        assert_eq!(out.len(), n * n, "output must be n × n");
        assert_eq!(needed.len(), n, "needed must have n rows");
        self.spectral_pass(input, buffers, None);
        self.rows_to_image(&buffers.rows[..n * self.keep], out, Combine::Set, Some(needed));
    }

    /// [`Convolver::apply_into`] with the kernel's spectrum times the real
    /// `factor` (a second kernel's half spectrum on this grid, `[kx][ky]`,
    /// at least `keep × m` values; [`Convolver::real_spectrum`]): the
    /// convolution with both kernels in one FFT pair
    /// (research/p10-fourier-minor.md).
    pub fn apply_scaled_into(&self, input: &[f64], factor: &[f64], out: &mut [f64]) {
        assert!(
            factor.len() >= self.keep * self.m,
            "factor must be keep × m"
        );
        let mut guard = self.buffers.lock().expect("no panic while convolving");
        self.apply_core(input, out, &mut guard, Some(factor));
    }

    /// The real part of the half spectrum, `[kx][ky]`, all `n + 1` columns,
    /// of a `side × side` kernel (odd side, centred) on the `2n` grid, for
    /// [`Convolver::apply_scaled_into`] with a `2n` convolver (the beam's);
    /// and the largest magnitude of the imaginary part left out. An even
    /// kernel (radler's shapes) has a real spectrum, so that part is rounding.
    pub fn real_spectrum(n: usize, side: usize, values: &[f64]) -> Result<(Vec<f64>, f64), String> {
        Convolver::real_spectrum_on(n, 2 * n, side, values)
    }

    /// [`Convolver::real_spectrum`] on an `m × m` grid (`m ≥ n`, even), all
    /// `m/2 + 1` columns: for a convolver on that grid
    /// ([`Convolver::circular_window`]). On `m = 2n` the same values.
    pub fn real_spectrum_on(
        n: usize,
        m: usize,
        side: usize,
        values: &[f64],
    ) -> Result<(Vec<f64>, f64), String> {
        if n == 0 || side == 0 || side.is_multiple_of(2) || values.len() != side * side {
            return Err("the kernel must be side × side with an odd side".into());
        }
        let h = side / 2;
        if h >= n || 2 * h >= m || m < n || !m.is_multiple_of(2) {
            return Err("the kernel must be narrower than the image".into());
        }
        let value = move |r: usize, x: usize| -> f64 {
            // Grid index to offset, as in `compact`.
            let off = |i: usize| -> Option<usize> {
                if i <= h {
                    Some(h + i)
                } else if m - i <= h {
                    Some(h - (m - i))
                } else {
                    None
                }
            };
            match (off(r), off(x)) {
                (Some(ky), Some(kx)) => values[ky * side + kx],
                _ => 0.0,
            }
        };
        let c = Convolver::planned(n, m)?;
        let mut spectrum = vec![0.0; (m / 2 + 1) * m];
        let im = std::sync::Mutex::new(0.0_f64);
        c.kernel_columns(value, h, &mut spectrum, |o, col| {
            let mut top = 0.0_f64;
            for (o, v) in o.iter_mut().zip(col) {
                *o = v.re as f64;
                top = top.max(v.im.abs() as f64);
            }
            let mut im = im.lock().expect("no panic under the lock");
            *im = im.max(top);
        });
        Ok((spectrum, im.into_inner().expect("no panic under the lock")))
    }

    fn apply_core(
        &self,
        input: &[f64],
        out: &mut [f64],
        buffers: &mut ConvolverBuffers,
        factor: Option<&[f64]>,
    ) {
        let n = self.n;
        assert_eq!(input.len(), n * n, "input must be n × n");
        assert_eq!(out.len(), n * n, "output must be n × n");
        self.spectral_pass(input, buffers, factor.map(Factor::Double));
        self.rows_to_image(&buffers.rows[..self.n * self.keep], out, Combine::Set, None);
    }

    /// [`Convolver::apply_into_with`] (with `factor`, [`Convolver::apply_scaled_into`])
    /// combined into `out` by `mode`: `out = r`, `out += r` or `out −= r` for
    /// the result `r`, each the one rounding of a separate output followed by
    /// that update, without the separate image (research/conv-channel-parallel.md).
    pub(crate) fn apply_combine_with(
        &self,
        input: &[f64],
        out: &mut [f64],
        buffers: &mut ConvolverBuffers,
        factor: Option<Factor<'_>>,
        mode: Combine,
    ) {
        let n = self.n;
        assert_eq!(input.len(), n * n, "input must be n × n");
        assert_eq!(out.len(), n * n, "output must be n × n");
        if let Some(f) = factor {
            assert!(f.len() >= self.keep * self.m, "factor must be keep × m");
        }
        self.spectral_pass(input, buffers, factor);
        self.rows_to_image(&buffers.rows[..n * self.keep], out, mode, None);
    }

    /// [`Convolver::apply_into_with`] (with `factor`, [`Convolver::apply_scaled_into`])
    /// in place: `buf` is the input and receives the result, the same values
    /// as with a separate output (the forward pass reads all of `buf` before
    /// the last pass writes it). For per-channel convolutions run at once
    /// (research/conv-channel-parallel.md): each channel brings its own `buf`
    /// and `buffers`, and no lock is taken.
    pub(crate) fn apply_in_place_with(
        &self,
        buf: &mut [f64],
        buffers: &mut ConvolverBuffers,
        factor: Option<&[f64]>,
    ) {
        assert_eq!(buf.len(), self.n * self.n, "input must be n × n");
        if let Some(f) = factor {
            assert!(f.len() >= self.keep * self.m, "factor must be keep × m");
        }
        self.spectral_pass(buf, buffers, factor.map(Factor::Double));
        self.rows_to_image(&buffers.rows[..self.n * self.keep], buf, Combine::Set, None);
    }

    /// The forward row pass and the column pass of a convolution of `input`;
    /// [`Convolver::rows_to_image`] finishes it from `buffers.rows`.
    fn spectral_pass(
        &self,
        input: &[f64],
        buffers: &mut ConvolverBuffers,
        factor: Option<Factor<'_>>,
    ) {
        let n = self.n;
        let m = self.m;
        let keep = self.keep;
        let ConvolverBuffers { rows, nonzero, .. } = buffers;
        // Grown, never shrunk: a work space shared by convolvers of several
        // grids (a channel's lane, research/conv-channel-parallel.md) is not
        // zero-filled again each time a wider one follows a narrower one.
        // Only the first `n × keep` values are used, and every one read is
        // written first (the forward pass or the column pass's zero rows).
        if rows.len() < n * keep {
            rows.resize(n * keep, ZERO);
        }
        nonzero.resize(n, false);
        #[cfg(test)]
        let start = std::time::Instant::now();
        self.forward_rows(n, |y, x| input[y * n + x], n, rows, nonzero);
        #[cfg(test)]
        let columns = std::time::Instant::now();
        let (forward, inverse) = (&self.forward, &self.inverse);
        let scale = (1.0 / (m * m) as f64) as R;
        let stride = m + COLUMN_PAD;
        let nonzero: &[bool] = nonzero;
        let spectrum = self.spectrum();
        let shared = SyncPtr(rows.as_mut_ptr());
        // Each task takes a block of columns out of the half spectra of the
        // rows, convolves them, and puts the first n rows of the result back.
        (0..keep.div_ceil(COLUMN_BLOCK))
            .into_par_iter()
            .for_each_init(
                || self.lease(),
                |work, block| {
                    let (columns, s, kept) = &mut **work;
                    let c0 = block * COLUMN_BLOCK;
                    let h = COLUMN_BLOCK.min(keep - c0);
                    let at = |r: usize| shared.get().wrapping_add(r * keep + c0);
                    for (r, &hit) in nonzero.iter().enumerate() {
                        if !hit {
                            for c in 0..h {
                                columns[c * stride + r] = ZERO;
                            }
                            continue;
                        }
                        // SAFETY: inside `rows`; this task alone touches these
                        // columns.
                        let line = unsafe { std::slice::from_raw_parts(at(r), h) };
                        for (c, v) in line.iter().enumerate() {
                            columns[c * stride + r] = *v;
                        }
                    }
                    for c in 0..h {
                        let col = &mut columns[c * stride..c * stride + m];
                        col[n..].fill(ZERO);
                        forward.process_with_scratch(col, s);
                        let spec = spectrum.column((c0 + c) * m, m, kept);
                        match factor {
                            None => {
                                for (v, k) in col.iter_mut().zip(spec) {
                                    *v *= k * scale;
                                }
                            }
                            Some(Factor::Double(f)) => {
                                let f = &f[(c0 + c) * m..(c0 + c + 1) * m];
                                for ((v, k), g) in col.iter_mut().zip(spec).zip(f) {
                                    *v *= k * (*g as R * scale);
                                }
                            }
                            // The values of the arm above with `f32`
                            // transforms: each `g` was rounded to `f32` once
                            // when the factor was stored (issue #157).
                            Some(Factor::Single(f)) => {
                                let f = &f[(c0 + c) * m..(c0 + c + 1) * m];
                                #[allow(clippy::unnecessary_cast)]
                                for ((v, k), g) in col.iter_mut().zip(spec).zip(f) {
                                    *v *= k * (*g as R * scale);
                                }
                            }
                        }
                        inverse.process_with_scratch(col, s);
                    }
                    for r in 0..n {
                        // SAFETY: as above.
                        let line = unsafe { std::slice::from_raw_parts_mut(at(r), h) };
                        for (c, v) in line.iter_mut().enumerate() {
                            *v = columns[c * stride + r];
                        }
                    }
                },
            );
        #[cfg(test)]
        {
            buffers.spectral_seconds[0] += (columns - start).as_secs_f64();
            buffers.spectral_seconds[1] += columns.elapsed().as_secs_f64();
        }
    }

    /// Invert two real rows together, including the final unpaired row.
    /// The real and imaginary parts stay in the thread's scratch until used.
    fn inverse_pair<'a>(&self, chunk: &[C64], work: &'a mut ConvolverWork) -> &'a [C64] {
        let (m, keep) = (self.m, self.keep);
        let half = m / 2 + 1;
        let (z, s, _) = work;
        let z = &mut z[..m];
        let two = chunk.len() == 2 * keep;
        let (a, b) = chunk.split_at(keep);
        for (k, cell) in z.iter_mut().enumerate() {
            let (ka, conj) = if k < half { (k, false) } else { (m - k, true) };
            if ka >= keep {
                *cell = ZERO;
                continue;
            }
            let mut p = a[ka];
            let mut q = if two { b[ka] } else { ZERO };
            if conj {
                p = p.conj();
                q = q.conj();
            }
            // z = p + i q
            *cell = Complex::new(p.re - q.im, p.im + q.re);
        }
        self.inverse.process_with_scratch(z, s);
        &z[..self.n]
    }

    /// Compact kernels on the same grid see the same input in a scale
    /// search. Transform it once, retaining only a block of forward columns
    /// per worker. Each kernel still has its own complex product and inverse.
    pub(super) fn compact_pass(input: &[f64], group: &mut [(&Self, &mut ConvolverBuffers)]) {
        let first = group[0].0;
        let (n, m, keep) = (first.n, first.m, first.keep);
        assert_eq!(input.len(), n * n);
        if group.len() == 1 {
            first.spectral_pass(input, group[0].1, None);
            return;
        }

        // All buffers are distinct. Gather each block from the first and
        // overwrite its columns only after saving the whole block in scratch.
        for (conv, buf) in group.iter_mut() {
            assert_eq!((conv.n, conv.m, conv.keep), (n, m, keep));
            assert_eq!(conv.spectrum.len(), keep * m);
            if buf.rows.len() < n * keep {
                buf.rows.resize(n * keep, ZERO);
            }
        }
        let buf = &mut *group[0].1;
        buf.nonzero.resize(n, false);
        first.forward_rows(
            n,
            |y, x| input[y * n + x],
            n,
            &mut buf.rows,
            &mut buf.nonzero,
        );
        let outputs: Vec<_> = group
            .iter_mut()
            .map(|(conv, buf)| (*conv, SyncPtr(buf.rows.as_mut_ptr())))
            .collect();
        let marks = &group[0].1.nonzero;
        let stride = m + COLUMN_PAD;
        let scale = (1.0 / (m * m) as f64) as R;
        (0..keep.div_ceil(COLUMN_BLOCK))
            .into_par_iter()
            .for_each_init(
                || (first.lease(), outputs[1].0.lease()),
                |(work, saved), block| {
                    let (columns, scratch, _) = &mut **work;
                    let forward = &mut saved.0;
                    let c0 = block * COLUMN_BLOCK;
                    let h = COLUMN_BLOCK.min(keep - c0);
                    for (r, &hit) in marks.iter().enumerate() {
                        if !hit {
                            for j in 0..h {
                                forward[j * stride + r] = ZERO;
                            }
                            continue;
                        }
                        // SAFETY: the n rows have keep entries each. This task
                        // alone accesses columns c0..c0+h, including on writeback.
                        let line = unsafe {
                            std::slice::from_raw_parts(outputs[0].1.get().add(r * keep + c0), h)
                        };
                        for (j, v) in line.iter().enumerate() {
                            forward[j * stride + r] = *v;
                        }
                    }
                    for j in 0..h {
                        let col = &mut forward[j * stride..j * stride + m];
                        col[n..].fill(ZERO);
                        first.forward.process_with_scratch(col, scratch);
                    }
                    for (conv, ptr) in &outputs {
                        for j in 0..h {
                            let src = &forward[j * stride..j * stride + m];
                            let col = &mut columns[j * stride..j * stride + m];
                            let spec = &conv.spectrum[(c0 + j) * m..(c0 + j + 1) * m];
                            for ((v, u), k) in col.iter_mut().zip(src).zip(spec) {
                                *v = *u * (k * scale);
                            }
                            conv.inverse.process_with_scratch(col, scratch);
                        }
                        for r in 0..n {
                            // SAFETY: same disjoint columns as in the gather.
                            // The buffers cannot resize until the parallel loop joins.
                            let line = unsafe {
                                std::slice::from_raw_parts_mut(ptr.get().add(r * keep + c0), h)
                            };
                            for (j, v) in line.iter_mut().enumerate() {
                                *v = columns[j * stride + r];
                            }
                        }
                    }
                },
            );
    }

    /// Consume the real and imaginary rows of each inverse pair in scratch,
    /// before widening to a full f64 image. Skip pairs outside the requested
    /// rows. The last imaginary row is padding when n is odd.
    pub(super) fn inverse_pairs<T: Send>(
        &self,
        buf: &ConvolverBuffers,
        needed: Option<&[bool]>,
        read: impl Fn(usize, &[C64]) -> T + Sync + Send,
    ) -> impl ParallelIterator<Item = T> {
        let n = self.n;
        buf.rows[..n * self.keep]
            .par_chunks(2 * self.keep)
            .enumerate()
            .map_init(
                move || self.lease(),
                move |work, (i, pair)| {
                    let y = 2 * i;
                    if let Some(rows) = needed
                        && !rows[y..(y + 2).min(n)].contains(&true)
                    {
                        return None;
                    }
                    Some(read(y, self.inverse_pair(pair, work)))
                },
            )
            .filter_map(std::convert::identity)
    }

    /// Hand each inverse pair directly to its output band, in row order.
    /// An even band height keeps the same FFT pairs as `rows_to_image`.
    pub(super) fn apply_bands<B: Send>(
        &self,
        input: &[f64],
        buffers: &mut ConvolverBuffers,
        height: usize,
        bands: impl IndexedParallelIterator<Item = Result<B, String>>,
        put: impl Fn(&mut B, usize, &[C64]) + Sync,
    ) -> Result<(), String> {
        assert_eq!(input.len(), self.n * self.n);
        assert!(height.is_multiple_of(2));
        assert_eq!(bands.len(), self.n.div_ceil(height));
        self.spectral_pass(input, buffers, None);
        buffers.rows[..self.n * self.keep]
            .par_chunks(height * self.keep)
            .zip(bands)
            .try_for_each_init(
                || self.lease(),
                |work, (rows, band)| {
                    let mut band = band?;
                    for (i, pair) in rows.chunks(2 * self.keep).enumerate() {
                        put(&mut band, 2 * i, self.inverse_pair(pair, work));
                    }
                    Ok(())
                },
            )
    }

    /// The last pass of a convolution: `rows` (`n × keep`, the first `n` rows
    /// of the column-inverted half spectra) to the `n × n` image. With
    /// `needed` (`n` values), a pair of rows neither of which is needed is
    /// left as it was in `out`.
    fn rows_to_image(&self, rows: &[C64], out: &mut [f64], mode: Combine, needed: Option<&[bool]>) {
        let n = self.n;
        let keep = self.keep;
        rows.par_chunks(2 * keep)
            .zip(out.par_chunks_mut(2 * n))
            .enumerate()
            .for_each_init(
                || self.lease(),
                |work, (pair, (chunk, o))| {
                    if let Some(needed) = needed {
                        let y = 2 * pair;
                        if !needed[y..(y + 2).min(n)].iter().any(|&v| v) {
                            return;
                        }
                    }
                    let z = self.inverse_pair(chunk, work);
                    let (first, second) = o.split_at_mut(n);
                    match mode {
                        Combine::Set => {
                            for x in 0..n {
                                first[x] = z[x].re as f64;
                            }
                            for (x, v) in second.iter_mut().enumerate() {
                                *v = z[x].im as f64;
                            }
                        }
                        Combine::Add => {
                            for x in 0..n {
                                first[x] += z[x].re as f64;
                            }
                            for (x, v) in second.iter_mut().enumerate() {
                                *v += z[x].im as f64;
                            }
                        }
                        Combine::Sub => {
                            for x in 0..n {
                                first[x] -= z[x].re as f64;
                            }
                            for (x, v) in second.iter_mut().enumerate() {
                                *v -= z[x].im as f64;
                            }
                        }
                    }
                },
            );
    }

    /// The forward half of a convolution: the half spectrum of the `n × n`
    /// `input` on this grid, `[kx][ky]`, `keep × m` (research/p10-fourier-minor.md,
    /// find_maxima form (b)). [`Convolver::inverse_scaled`] takes it back.
    pub fn spectrum_of(&self, input: &[f64]) -> Vec<C64> {
        let (n, m, keep) = (self.n, self.m, self.keep);
        assert_eq!(input.len(), n * n, "input must be n × n");
        let mut rows = vec![ZERO; n * keep];
        let mut nonzero = vec![false; n];
        self.forward_rows(n, |y, x| input[y * n + x], n, &mut rows, &mut nonzero);
        let mut spec = vec![ZERO; keep * m];
        transpose_into(&rows, keep, n, keep, &mut spec, m);
        drop(rows);
        let forward = &self.forward;
        let scratch = self.scratch;
        spec.par_chunks_mut(m).for_each_init(
            || vec![ZERO; scratch],
            |s, col| forward.process_with_scratch(col, s),
        );
        spec
    }

    /// The inverse half: the `n × n` image of the half spectrum `spec`
    /// ([`Convolver::spectrum_of`]) times the real `factor` (`keep × m` at
    /// least), not times this convolver's own kernel. The rows between the
    /// two passes are this convolver's own work space, kept between calls,
    /// and a task inverts [`COLUMN_BLOCK`] columns and writes each row's
    /// values as one run, as the column pass of a convolution does
    /// (issue #480; the values are those of one column per task).
    pub fn inverse_scaled(&self, spec: &[C64], factor: &[f64], out: &mut [f64]) {
        let (n, m, keep) = (self.n, self.m, self.keep);
        assert_eq!(spec.len(), keep * m, "spec must be keep × m");
        assert!(factor.len() >= keep * m, "factor must be keep × m");
        assert_eq!(out.len(), n * n, "output must be n × n");
        let scale = (1.0 / (m * m) as f64) as R;
        let mut guard = self.buffers.lock().expect("no panic while convolving");
        let rows = &mut guard.rows;
        // Grown, never shrunk, and not cleared: every one of the first
        // `n × keep` values is written below before it is read.
        if rows.len() < n * keep {
            rows.resize(n * keep, ZERO);
        }
        let stride = m + COLUMN_PAD;
        let shared = SyncPtr(rows.as_mut_ptr());
        let inverse = &self.inverse;
        (0..keep.div_ceil(COLUMN_BLOCK))
            .into_par_iter()
            .for_each_init(
                || self.lease(),
                |work, block| {
                    let (columns, s, _) = &mut **work;
                    let c0 = block * COLUMN_BLOCK;
                    let h = COLUMN_BLOCK.min(keep - c0);
                    for c in 0..h {
                        let at = (c0 + c) * m;
                        let col = &mut columns[c * stride..c * stride + m];
                        for ((v, z), g) in col
                            .iter_mut()
                            .zip(&spec[at..at + m])
                            .zip(&factor[at..at + m])
                        {
                            *v = z * (*g as R * scale);
                        }
                        inverse.process_with_scratch(col, s);
                    }
                    for r in 0..n {
                        // SAFETY: inside `rows`; this task alone touches
                        // these columns.
                        let line = unsafe {
                            std::slice::from_raw_parts_mut(
                                shared.get().wrapping_add(r * keep + c0),
                                h,
                            )
                        };
                        for (c, v) in line.iter_mut().enumerate() {
                            *v = columns[c * stride + r];
                        }
                    }
                },
            );
        self.rows_to_image(&rows[..n * keep], out, Combine::Set, None);
    }

    /// [`Convolver::inverse_scaled`] as it was before issue #480: fresh rows
    /// every call, one column per task. The reference of the identity test.
    #[cfg(test)]
    fn inverse_scaled_reference(&self, spec: &[C64], factor: &[f64], out: &mut [f64]) {
        let (n, m, keep) = (self.n, self.m, self.keep);
        let scale = (1.0 / (m * m) as f64) as R;
        let mut rows = vec![ZERO; n * keep];
        let shared = SyncPtr(rows.as_mut_ptr());
        let inverse = &self.inverse;
        (0..keep).into_par_iter().for_each_init(
            || (vec![ZERO; m], vec![ZERO; self.scratch]),
            |(col, s), c| {
                for ((v, z), g) in col
                    .iter_mut()
                    .zip(&spec[c * m..(c + 1) * m])
                    .zip(&factor[c * m..(c + 1) * m])
                {
                    *v = z * (*g as R * scale);
                }
                inverse.process_with_scratch(col, s);
                for (r, v) in col.iter().take(n).enumerate() {
                    // SAFETY: column c of `rows` is this task's alone.
                    unsafe { *shared.get().wrapping_add(r * keep + c) = *v };
                }
            },
        );
        self.rows_to_image(&rows, out, Combine::Set, None);
    }
}

/// The rms over the `m × m` grid of the columns from `keep` of a half spectrum
/// `[kx][ky]` (Parseval; each column but the self-conjugate last one stands for
/// its mirror too).
fn dropped_rms(spectrum: &[C64], m: usize, keep: usize) -> f64 {
    let power: f64 = spectrum
        .par_chunks(m)
        .enumerate()
        .skip(keep)
        .map(|(k, column)| {
            let weight = if k == m / 2 { 1.0 } else { 2.0 };
            weight * column.iter().map(|v| v.norm_sqr() as f64).sum::<f64>()
        })
        .sum();
    power.sqrt() / (m * m) as f64
}

#[cfg(test)]
mod inverse_scaled_tests {
    use super::*;

    /// Issue #480: the blocked `inverse_scaled` on kept rows gives the bits
    /// of the old one, at 1, 2 and 8 threads, on a first call, on a repeated
    /// call and after a convolution left other values in the work space;
    /// with a column count that is and is not a multiple of the block.
    #[test]
    fn inverse_scaled_keeps_its_bits() {
        let mut state = 0x480_u64;
        let mut next = move || {
            state = state
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
        };
        // (n, columns): keep = 25 (one over three blocks), 18, 16, 5.
        for (n, columns) in [(24usize, 25usize), (17, 18), (24, 16), (17, 5)] {
            let m = 2 * n;
            let kernel: Vec<f64> = (0..m * m).map(|_| next()).collect();
            let input: Vec<f64> = (0..n * n).map(|_| next()).collect();
            let conv = Convolver::with_band(n, &kernel, columns).unwrap();
            assert_eq!(conv.keep, columns);
            let spec = conv.spectrum_of(&input);
            let factor: Vec<f64> = (0..columns * m).map(|_| next()).collect();
            let single = rayon::ThreadPoolBuilder::new()
                .num_threads(1)
                .build()
                .unwrap();
            let mut want = vec![0.0; n * n];
            single.install(|| conv.inverse_scaled_reference(&spec, &factor, &mut want));
            assert!(want.iter().any(|v| *v != 0.0));
            let same =
                |a: &[f64], b: &[f64]| a.iter().zip(b).all(|(x, y)| x.to_bits() == y.to_bits());
            for threads in [1usize, 2, 8] {
                let pool = rayon::ThreadPoolBuilder::new()
                    .num_threads(threads)
                    .build()
                    .unwrap();
                pool.install(|| {
                    let mut old = vec![0.0; n * n];
                    conv.inverse_scaled_reference(&spec, &factor, &mut old);
                    assert!(
                        same(&old, &want),
                        "n {n}, {columns} columns, {threads} threads: old"
                    );
                    for call in 0..3 {
                        if call == 2 {
                            // Other values in the kept rows.
                            let _ = conv.apply(&kernel[..n * n]);
                        }
                        let mut got = vec![f64::NAN; n * n];
                        conv.inverse_scaled(&spec, &factor, &mut got);
                        assert!(
                            same(&got, &want),
                            "n {n}, {columns} columns, {threads} threads, call {call}"
                        );
                    }
                });
            }
        }
    }
}
