// SPDX-License-Identifier: MIT
//! GeMClean's FFT convolutions on the GPU (speed-research P12,
//! `research/p12-gpu-conv.md`): the linear convolution of one or two real
//! `n × n` images with the half spectrum of a [`crate::gemclean::Convolver`]
//! on its own `m × m` grid, through the Stockham passes of the gridder
//! (`fft.rs`, `shader::FFT`).
//!
//! Two real images travel as one complex grid `z = a + i b`. With one
//! kernel for both, `conv(z) = conv(a) + i conv(b)` exactly (the kernel is
//! real). With two kernels the spectra of `a` and `b` are separated by
//! Hermitian symmetry, `A(k) = (Z(k) + Z*(-k)) / 2` and
//! `B(k) = (Z(k) - Z*(-k)) / 2i`, and `Y = A K_a + i B K_b`. Per image this
//! is the work of the CPU's real-input transform.
//!
//! The kernel spectra are the CPU convolver's own (the same f64 values);
//! the differences from the CPU are the FFT algorithm, the order of the
//! additions, the full complex transform in place of the CPU's half
//! spectrum, and any fused multiply-adds of the driver's compiler.

use super::context::{self, Context};
use super::invert::{bind, bytes_of, storage, uniform, wait};
use super::{Precision, fft, shader};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::Instant;

const MAX_WORKGROUPS: u32 = 65535;

const CONV: &str = r#"
struct ConvParams {
    n: u32,
    m: u32,
    keep: u32,
    mode: u32,
    pair: u32,
    row_threads: u32,
    _p0: u32,
    _p1: u32,
}
"#;

const LOAD: &str = r#"
@group(0) @binding(0) var<uniform> cp: ConvParams;
@group(0) @binding(1) var<storage, read> img: array<real>;
@group(0) @binding(2) var<storage, read_write> grid: array<cplx>;

// Rows 0..n of the grid: (a, b) in columns 0..n, zero beyond.
@compute @workgroup_size(64, 1, 1)
fn load(@builtin(global_invocation_id) id: vec3<u32>) {
    let t = id.x + id.y * cp.row_threads;
    if (t >= cp.n * cp.m) {
        return;
    }
    let y = t / cp.m;
    let x = t % cp.m;
    var v = cplx(real(0.0), real(0.0));
    if (x < cp.n) {
        let i = y * cp.n + x;
        v.x = img[i];
        if (cp.pair == 1u) {
            v.y = img[cp.n * cp.n + i];
        }
    }
    grid[t] = v;
}
"#;

const MULTIPLY: &str = r#"
@group(0) @binding(0) var<uniform> cp: ConvParams;
@group(0) @binding(1) var<storage, read> ka: array<cplx>;
@group(0) @binding(2) var<storage, read> kb: array<cplx>;
@group(0) @binding(3) var<storage, read> scale: array<real>;
@group(0) @binding(4) var<storage, read> src: array<cplx>;
@group(0) @binding(5) var<storage, read_write> dst: array<cplx>;

// The half spectrum is stored [kx][ky], kx < keep; the upper half of kx is
// the conjugate of the mirrored lower half (a real kernel).
fn ka_at(ky: u32, kx: u32) -> cplx {
    let m = cp.m;
    if (kx <= m / 2u) {
        if (kx >= cp.keep) {
            return cplx(real(0.0), real(0.0));
        }
        return ka[kx * m + ky];
    }
    let cx = m - kx;
    if (cx >= cp.keep) {
        return cplx(real(0.0), real(0.0));
    }
    let v = ka[cx * m + (m - ky) % m];
    return cplx(v.x, -v.y);
}

fn kb_at(ky: u32, kx: u32) -> cplx {
    let m = cp.m;
    if (kx <= m / 2u) {
        if (kx >= cp.keep) {
            return cplx(real(0.0), real(0.0));
        }
        return kb[kx * m + ky];
    }
    let cx = m - kx;
    if (cx >= cp.keep) {
        return cplx(real(0.0), real(0.0));
    }
    let v = kb[cx * m + (m - ky) % m];
    return cplx(v.x, -v.y);
}

@compute @workgroup_size(64, 1, 1)
fn multiply(@builtin(global_invocation_id) id: vec3<u32>) {
    let t = id.x + id.y * cp.row_threads;
    let m = cp.m;
    if (t >= m * m) {
        return;
    }
    let ky = t / m;
    let kx = t % m;
    let s = scale[0];
    let z = src[t];
    if (cp.mode == 0u) {
        dst[t] = cmul(z, ka_at(ky, kx) * s);
        return;
    }
    let w = src[((m - ky) % m) * m + (m - kx) % m];
    let wc = cplx(w.x, -w.y);
    let a = (z + wc) * real(0.5);
    let d = (z - wc) * real(0.5);
    // b = d / i
    let b = cplx(d.y, -d.x);
    let ya = cmul(a, ka_at(ky, kx) * s);
    let yb = cmul(b, kb_at(ky, kx) * s);
    // ya + i yb
    dst[t] = cplx(ya.x - yb.y, ya.y + yb.x);
}
"#;

const STORE: &str = r#"
@group(0) @binding(0) var<uniform> cp: ConvParams;
@group(0) @binding(1) var<storage, read> grid: array<cplx>;
@group(0) @binding(2) var<storage, read_write> out: array<real>;

@compute @workgroup_size(64, 1, 1)
fn store(@builtin(global_invocation_id) id: vec3<u32>) {
    let t = id.x + id.y * cp.row_threads;
    let n = cp.n;
    if (t >= n * n) {
        return;
    }
    let v = grid[(t / n) * cp.m + t % n];
    out[t] = v.x;
    if (cp.pair == 1u) {
        out[n * n + t] = v.y;
    }
}
"#;

/// The convolver's Stockham pass: the index scheme of `shader::FFT`
/// (fft.rs), with the radix-`r` DFT done by butterflies instead of the
/// `r²` products: radix 2 and 4 directly, 8 = 4 × 2 and 16 = 4 × 4 in
/// registers, odd radices by the symmetric pairs `u[s]`, `u[r - s]`. Every
/// root of unity comes from the twiddle table (`tw[e * n / r]`).
const FFT_FAST: &str = r#"
struct FftParams {
    n: u32,
    radix: u32,
    ns: u32,
    tw_step: u32,
    elem_stride: u32,
    line_count: u32,
    lines_per_grid: u32,
    line_stride: u32,
    grid_stride: u32,
    lines_fast: u32,
    row_threads: u32,
    _pad0: u32,
}

@group(0) @binding(0) var<uniform> fp: FftParams;
@group(0) @binding(1) var<storage, read> tw: array<cplx>;
@group(0) @binding(2) var<storage, read> src: array<cplx>;
@group(0) @binding(3) var<storage, read_write> dst: array<cplx>;

// i * z
fn ti(z: cplx) -> cplx {
    return cplx(-z.y, z.x);
}

// In place: positions i0..i3 hold u[0..3] of the 4-point DFT with root w
// (w = ±i exactly, so the product is a swap and a sign).
fn bf4(p: ptr<function, array<cplx, 16>>, i0: u32, i1: u32, i2: u32, i3: u32, w: cplx) {
    let a = (*p)[i0] + (*p)[i2];
    let b = (*p)[i0] - (*p)[i2];
    let c = (*p)[i1] + (*p)[i3];
    let e = (*p)[i1] - (*p)[i3];
    let d = cplx(-e.y * w.y, e.x * w.y);
    (*p)[i0] = a + c;
    (*p)[i1] = b + d;
    (*p)[i2] = a - c;
    (*p)[i3] = b - d;
}

@compute @workgroup_size(64, 1, 1)
fn fft_pass(@builtin(global_invocation_id) id: vec3<u32>) {
    let t = id.x + id.y * fp.row_threads;
    let r = fp.radix;
    let m = fp.n / r;
    if (t >= fp.line_count * m) {
        return;
    }
    var line: u32;
    var j: u32;
    if (fp.lines_fast == 1u) {
        line = t % fp.line_count;
        j = t / fp.line_count;
    } else {
        j = t % m;
        line = t / m;
    }
    let base = (line / fp.lines_per_grid) * fp.grid_stride + (line % fp.lines_per_grid) * fp.line_stride;
    let es = fp.elem_stride;
    let k = j % fp.ns;
    var v: array<cplx, 16>;
    v[0] = src[base + j * es];
    for (var q = 1u; q < r; q++) {
        v[q] = cmul(src[base + (j + q * m) * es], tw[q * k * fp.tw_step]);
    }
    let first = (j / fp.ns) * fp.ns * r + k;
    // The root of the r-point DFT: w_r^e = tw[e * m].
    if (r == 2u) {
        let a = v[0];
        v[0] = a + v[1];
        v[1] = a - v[1];
        dst[base + first * es] = v[0];
        dst[base + (first + fp.ns) * es] = v[1];
        return;
    }
    if (r == 4u) {
        bf4(&v, 0u, 1u, 2u, 3u, tw[m]);
        for (var s = 0u; s < 4u; s++) {
            dst[base + (first + s * fp.ns) * es] = v[s];
        }
        return;
    }
    if (r == 8u) {
        // q = 2 q1 + q2: 4-point DFTs over q1, then w8^(q2 k1), then
        // 2-point DFTs over q2; u[k1 + 4 k2] lands at 2 k1 + k2.
        let w4 = tw[2u * m];
        bf4(&v, 0u, 2u, 4u, 6u, w4);
        bf4(&v, 1u, 3u, 5u, 7u, w4);
        for (var k1 = 1u; k1 < 4u; k1++) {
            v[2u * k1 + 1u] = cmul(v[2u * k1 + 1u], tw[k1 * m]);
        }
        for (var k1 = 0u; k1 < 4u; k1++) {
            let a = v[2u * k1];
            let b = v[2u * k1 + 1u];
            v[2u * k1] = a + b;
            v[2u * k1 + 1u] = a - b;
        }
        for (var s = 0u; s < 8u; s++) {
            dst[base + (first + s * fp.ns) * es] = v[2u * (s % 4u) + s / 4u];
        }
        return;
    }
    if (r == 16u) {
        // q = 4 q1 + q2: 4-point DFTs over q1, then w16^(q2 k1), then
        // 4-point DFTs over q2; u[k1 + 4 k2] lands at 4 k1 + k2.
        let w4 = tw[4u * m];
        for (var q2 = 0u; q2 < 4u; q2++) {
            bf4(&v, q2, q2 + 4u, q2 + 8u, q2 + 12u, w4);
        }
        for (var k1 = 1u; k1 < 4u; k1++) {
            for (var q2 = 1u; q2 < 4u; q2++) {
                v[4u * k1 + q2] = cmul(v[4u * k1 + q2], tw[q2 * k1 * m]);
            }
        }
        for (var k1 = 0u; k1 < 4u; k1++) {
            bf4(&v, 4u * k1, 4u * k1 + 1u, 4u * k1 + 2u, 4u * k1 + 3u, w4);
        }
        for (var s = 0u; s < 16u; s++) {
            dst[base + (first + s * fp.ns) * es] = v[4u * (s % 4u) + s / 4u];
        }
        return;
    }
    // Odd r: u[s] = v0 + sum_q (v_q + v_{r-q}) cos + i (v_q - v_{r-q}) sin,
    // u[r - s] the same with -i.
    let h = r / 2u;
    var sums: array<cplx, 8>;
    var difs: array<cplx, 8>;
    var total = v[0];
    for (var q = 1u; q <= h; q++) {
        sums[q] = v[q] + v[r - q];
        difs[q] = v[q] - v[r - q];
        total += sums[q];
    }
    dst[base + first * es] = total;
    for (var s = 1u; s <= h; s++) {
        var c = v[0];
        var d = cplx(real(0.0), real(0.0));
        var e = s;
        for (var q = 1u; q <= h; q++) {
            let w = tw[e * m];
            c += sums[q] * w.x;
            d += difs[q] * w.y;
            e += s;
            if (e >= r) {
                e -= r;
            }
        }
        dst[base + (first + s * fp.ns) * es] = c + ti(d);
        dst[base + (first + (r - s) * fp.ns) * es] = c - ti(d);
    }
}
"#;

/// Radices of the convolver's passes: 16s, then an 8, 4 or 2, then the odd
/// part as products of odd factors up to 15 (9 = 3 · 3, 15 = 3 · 5), each
/// one pass. `None` when a prime factor exceeds 13.
pub(crate) fn radices(n: usize) -> Option<Vec<usize>> {
    let mut rest = n;
    let mut out = Vec::new();
    while rest.is_multiple_of(16) {
        out.push(16);
        rest /= 16;
    }
    for r in [8, 4, 2] {
        if rest.is_multiple_of(r) {
            out.push(r);
            rest /= r;
            break;
        }
    }
    let mut odd = Vec::new();
    let mut p = 3;
    while rest > 1 {
        if p > 13 {
            return None;
        }
        while rest.is_multiple_of(p) {
            odd.push(p);
            rest /= p;
        }
        p += 2;
    }
    // Greedy: join the largest with the smallest while the product ≤ 15.
    odd.sort_unstable();
    while let Some(big) = odd.pop() {
        let mut r = big;
        while let Some(&small) = odd.first() {
            if r * small <= 15 {
                r *= small;
                odd.remove(0);
            } else {
                break;
            }
        }
        out.push(r);
    }
    Some(out)
}

/// The passes of a length-`n` transform with [`radices`].
pub(crate) fn plan(n: usize) -> Option<Vec<fft::Pass>> {
    let mut ns = 1;
    let mut passes = Vec::new();
    for radix in radices(n)? {
        passes.push(fft::Pass { radix, ns });
        ns *= radix;
    }
    Some(passes)
}

struct Pipelines {
    fft: wgpu::ComputePipeline,
    load: wgpu::ComputePipeline,
    multiply: wgpu::ComputePipeline,
    store: wgpu::ComputePipeline,
}

static PIPELINES: OnceLock<Mutex<[Option<Arc<Pipelines>>; 2]>> = OnceLock::new();

fn pipelines(ctx: &Context, precision: Precision) -> Result<Arc<Pipelines>, String> {
    if precision == Precision::F64 && !ctx.f64 {
        return Err(format!(
            "the adapter {} ({:?}) has no SHADER_F64",
            ctx.info.name, ctx.info.backend
        ));
    }
    let slot = usize::from(precision == Precision::F32);
    let cache = PIPELINES.get_or_init(|| Mutex::new([None, None]));
    let mut cache = cache.lock().unwrap_or_else(|e| e.into_inner());
    if let Some(p) = &cache[slot] {
        return Ok(p.clone());
    }
    let common = shader::common(precision);
    let make = |label: &str, source: String, entry: &str| {
        let module = ctx
            .device
            .create_shader_module(wgpu::ShaderModuleDescriptor {
                label: Some(label),
                source: wgpu::ShaderSource::Wgsl(source.into()),
            });
        ctx.device
            .create_compute_pipeline(&wgpu::ComputePipelineDescriptor {
                label: Some(label),
                layout: None,
                module: &module,
                entry_point: Some(entry),
                compilation_options: Default::default(),
                cache: None,
            })
    };
    let scope = ctx.device.push_error_scope(wgpu::ErrorFilter::Validation);
    let p = Pipelines {
        fft: make("conv fft", format!("{common}{FFT_FAST}"), "fft_pass"),
        load: make("conv load", format!("{common}{CONV}{LOAD}"), "load"),
        multiply: make(
            "conv multiply",
            format!("{common}{CONV}{MULTIPLY}"),
            "multiply",
        ),
        store: make("conv store", format!("{common}{CONV}{STORE}"), "store"),
    };
    if let Some(error) = pollster::block_on(scope.pop()) {
        return Err(format!(
            "compiling the {precision:?} convolution shaders: {error}"
        ));
    }
    let p = Arc::new(p);
    cache[slot] = Some(p.clone());
    Ok(p)
}

fn linear_dispatch(threads: usize) -> (u32, u32, u32) {
    let groups = threads.div_ceil(64) as u32;
    let x = groups.clamp(1, MAX_WORKGROUPS);
    let y = groups.div_ceil(x).max(1);
    (x, y, x * 64)
}

fn to_device(values: &[f64], precision: Precision) -> Vec<u8> {
    match precision {
        Precision::F64 => bytes_of(values).to_vec(),
        Precision::F32 => {
            let narrow: Vec<f32> = values.iter().map(|&v| v as f32).collect();
            bytes_of(&narrow).to_vec()
        }
    }
}

/// A kernel's half spectrum on the device: `keep × m` complex values,
/// `[kx][ky]`, as [`crate::gemclean::Convolver`] holds it.
pub struct Spectrum {
    buffer: wgpu::Buffer,
    pub(crate) n: usize,
    pub(crate) m: usize,
    pub(crate) keep: usize,
    pub bytes: usize,
}

/// Where a convolution's time went (seconds), summed over calls.
#[derive(Clone, Copy, Debug, Default)]
pub struct ConvTimings {
    pub upload_s: f64,
    pub compute_s: f64,
    pub download_s: f64,
    pub calls: u64,
}

struct Work {
    grid_a: wgpu::Buffer,
    grid_b: wgpu::Buffer,
    grid_bytes: usize,
    input: wgpu::Buffer,
    output: wgpu::Buffer,
    staging: wgpu::Buffer,
    io_bytes: usize,
    tw: Vec<(usize, wgpu::Buffer, wgpu::Buffer)>,
}

/// The GPU convolution engine of one process: the device, the compiled
/// pipelines and the work grids, reused by every call.
pub struct Engine {
    ctx: Arc<Context>,
    precision: Precision,
    pipes: Arc<Pipelines>,
    work: Mutex<Option<Work>>,
    timings: Mutex<ConvTimings>,
}

impl Engine {
    pub fn new(precision: Precision) -> Result<Engine, String> {
        let (ctx, _) = context::get()?;
        let pipes = pipelines(&ctx, precision)?;
        Ok(Engine {
            ctx,
            precision,
            pipes,
            work: Mutex::new(None),
            timings: Mutex::new(ConvTimings::default()),
        })
    }

    /// The adapter's buffer limits, for the log.
    pub fn limits(&self) -> String {
        format!(
            "max_storage_buffer_binding_size {} B, max_buffer_size {} B",
            self.ctx.limits.max_storage_buffer_binding_size, self.ctx.limits.max_buffer_size
        )
    }

    pub fn precision(&self) -> Precision {
        self.precision
    }

    pub fn timings(&self) -> ConvTimings {
        *self.timings.lock().unwrap_or_else(|e| e.into_inner())
    }

    /// Whether a grid of side `m` can be transformed (prime factors ≤ 13
    /// within the kernel's radix limit, and within the device's limits).
    pub fn supports(&self, m: usize) -> bool {
        let grid = m * m * 2 * self.precision.bytes();
        plan(m).is_some()
            && (m * m) < u32::MAX as usize
            && grid as u64 <= self.ctx.limits.max_storage_buffer_binding_size as u64
            && grid as u64 <= self.ctx.limits.max_buffer_size
    }

    /// Upload a half spectrum (`keep × m` complex values `[kx][ky]`, as
    /// (re, im) pairs) for images of side `n`.
    pub fn spectrum(
        &self,
        n: usize,
        m: usize,
        keep: usize,
        values: &[[f64; 2]],
    ) -> Result<Spectrum, String> {
        if values.len() != keep * m || keep == 0 || keep > m / 2 + 1 || n > m {
            return Err("a half spectrum must be keep × m with keep ≤ m/2 + 1".into());
        }
        if !self.supports(m) {
            return Err(format!("no GPU transform of side {m}"));
        }
        let flat: &[f64] = bytemuck_flat(values);
        let bytes = to_device(flat, self.precision);
        let buffer = storage(
            &self.ctx,
            "conv spectrum",
            bytes.len(),
            wgpu::BufferUsages::COPY_DST,
        );
        self.ctx.queue.write_buffer(&buffer, 0, &bytes);
        Ok(Spectrum {
            buffer,
            n,
            m,
            keep,
            bytes: bytes.len(),
        })
    }

    fn ensure_work(&self, work: &mut Option<Work>, m: usize, n: usize) -> Result<(), String> {
        let real = self.precision.bytes();
        let grid_bytes = m * m * 2 * real;
        let io_bytes = 2 * n * n * real;
        let fits = work
            .as_ref()
            .is_some_and(|w| w.grid_bytes >= grid_bytes && w.io_bytes >= io_bytes);
        if fits {
            return Ok(());
        }
        let (grid_bytes, io_bytes, tw) = match work.take() {
            Some(w) => (w.grid_bytes.max(grid_bytes), w.io_bytes.max(io_bytes), w.tw),
            None => (grid_bytes, io_bytes, Vec::new()),
        };
        let ctx = &self.ctx;
        let grid_usage = wgpu::BufferUsages::COPY_DST;
        *work = Some(Work {
            grid_a: storage(ctx, "conv grid a", grid_bytes, grid_usage),
            grid_b: storage(ctx, "conv grid b", grid_bytes, grid_usage),
            grid_bytes,
            input: storage(ctx, "conv input", io_bytes, wgpu::BufferUsages::COPY_DST),
            output: storage(ctx, "conv output", io_bytes, wgpu::BufferUsages::COPY_SRC),
            staging: ctx.device.create_buffer(&wgpu::BufferDescriptor {
                label: Some("conv staging"),
                size: io_bytes as u64,
                usage: wgpu::BufferUsages::MAP_READ | wgpu::BufferUsages::COPY_DST,
                mapped_at_creation: false,
            }),
            io_bytes,
            tw,
        });
        Ok(())
    }

    /// `a` (and `b`) convolved with `ka` (and `kb`, else `ka`), each `n × n`.
    /// Returns the convolved `a` and, when given, `b`.
    pub fn convolve(
        &self,
        ka: &Spectrum,
        kb: Option<&Spectrum>,
        a: &[f64],
        b: Option<&[f64]>,
    ) -> Result<(Vec<f64>, Option<Vec<f64>>), String> {
        let (n, m, keep) = (ka.n, ka.m, ka.keep);
        if let Some(kb) = kb
            && (kb.n, kb.m, kb.keep) != (n, m, keep)
        {
            return Err("both spectra must be on the same grid".into());
        }
        if a.len() != n * n || b.is_some_and(|b| b.len() != n * n) {
            return Err("the images must be n × n".into());
        }
        let pair = b.is_some();
        let two_kernels = kb.is_some_and(|kb| !std::ptr::eq(kb, ka));
        if two_kernels && !pair {
            return Err("a second kernel needs a second image".into());
        }
        let ctx = &self.ctx;
        let real = self.precision.bytes();
        let mut guard = self.work.lock().unwrap_or_else(|e| e.into_inner());
        self.ensure_work(&mut guard, m, n)?;
        let work = guard.as_mut().expect("made above");
        let up = Instant::now();
        let second = (n * n * real) as u64;
        match self.precision {
            Precision::F64 => {
                ctx.queue.write_buffer(&work.input, 0, bytes_of(a));
                if let Some(b) = b {
                    ctx.queue.write_buffer(&work.input, second, bytes_of(b));
                }
            }
            Precision::F32 => {
                ctx.queue
                    .write_buffer(&work.input, 0, &to_device(a, self.precision));
                if let Some(b) = b {
                    ctx.queue
                        .write_buffer(&work.input, second, &to_device(b, self.precision));
                }
            }
        }
        let tw_index = match work.tw.iter().position(|t| t.0 == m) {
            Some(i) => i,
            None => {
                let inverse: Vec<f64> = fft::twiddles(m).into_iter().flatten().collect();
                let forward: Vec<f64> = fft::twiddles(m)
                    .into_iter()
                    .flat_map(|[re, im]| [re, -im])
                    .collect();
                let make = |values: &[f64]| {
                    let bytes = to_device(values, self.precision);
                    let buf = storage(ctx, "conv tw", bytes.len(), wgpu::BufferUsages::COPY_DST);
                    ctx.queue.write_buffer(&buf, 0, &bytes);
                    buf
                };
                work.tw.push((m, make(&forward), make(&inverse)));
                work.tw.len() - 1
            }
        };
        let scale_value = [1.0 / (m * m) as f64];
        let scale_bytes = to_device(&scale_value, self.precision);
        let scale = storage(ctx, "conv scale", 16, wgpu::BufferUsages::COPY_DST);
        ctx.queue.write_buffer(&scale, 0, &scale_bytes);
        let upload_s = up.elapsed().as_secs_f64();

        let compute = Instant::now();
        let plan = plan(m).ok_or_else(|| format!("no GPU transform of side {m}"))?;
        let (_, tw_fwd, tw_inv) = &work.tw[tw_index];
        let params = |threads: usize| -> (wgpu::Buffer, (u32, u32)) {
            let (x, y, row_threads) = linear_dispatch(threads);
            let words = [
                n as u32,
                m as u32,
                keep as u32,
                u32::from(two_kernels),
                u32::from(pair),
                row_threads,
                0,
                0,
            ];
            (uniform(ctx, &words), (x, y))
        };
        // One FFT pass's uniform words: over `lines` rows (`rows`) or all
        // columns.
        let pass_words = |p: &fft::Pass, rows: Option<usize>| -> ([u32; 12], (u32, u32)) {
            let (line_count, line_stride, elem_stride, lines_fast) = match rows {
                Some(r) => (r, m, 1, 0u32),
                None => (m, 1, m, 1u32),
            };
            let (x, y, row_threads) = linear_dispatch(line_count * (m / p.radix));
            (
                [
                    m as u32,
                    p.radix as u32,
                    p.ns as u32,
                    (m / (p.ns * p.radix)) as u32,
                    elem_stride as u32,
                    line_count as u32,
                    line_count as u32,
                    line_stride as u32,
                    (m * m) as u32,
                    lines_fast,
                    row_threads,
                    0,
                ],
                (x, y),
            )
        };
        let bufs = [&work.grid_a, &work.grid_b];
        let mut cur = 0usize;
        let mut encoder = ctx.device.create_command_encoder(&Default::default());
        let row_bytes = (m * 2 * real) as u64;
        // Rows n..m are zero in both grids for the column passes.
        if m > n {
            for g in bufs {
                encoder.clear_buffer(g, n as u64 * row_bytes, Some((m - n) as u64 * row_bytes));
            }
        }
        let (load_params, load_groups) = params(n * m);
        let load_bind = bind(ctx, &self.pipes.load, &[&load_params, &work.input, bufs[0]]);
        // FFT passes: forward rows (n lines), forward columns, multiply,
        // inverse columns, inverse rows (n lines).
        let mut fft_steps: Vec<(wgpu::Buffer, (u32, u32), usize, bool)> = Vec::new();
        for (rows, forward) in [(Some(n), true), (None, true)] {
            for p in &plan {
                let (words, groups) = pass_words(p, rows);
                fft_steps.push((uniform(ctx, &words), groups, 0, forward));
            }
        }
        let n_forward = fft_steps.len();
        for (rows, forward) in [(None, false), (Some(n), false)] {
            for p in &plan {
                let (words, groups) = pass_words(p, rows);
                fft_steps.push((uniform(ctx, &words), groups, 0, forward));
            }
        }
        let (mul_params, mul_groups) = params(m * m);
        let kb_buf = kb.map_or(&ka.buffer, |k| &k.buffer);
        let mut binds = Vec::with_capacity(fft_steps.len());
        for (i, (p, _, _, forward)) in fft_steps.iter().enumerate() {
            if i == n_forward {
                // The multiply between the forward and inverse passes.
                cur ^= 1;
            }
            let tw = if *forward { tw_fwd } else { tw_inv };
            binds.push(bind(
                ctx,
                &self.pipes.fft,
                &[p, tw, bufs[cur], bufs[cur ^ 1]],
            ));
            cur ^= 1;
        }
        let after_forward = n_forward % 2; // the grid holding the spectrum
        let mul_bind = bind(
            ctx,
            &self.pipes.multiply,
            &[
                &mul_params,
                &ka.buffer,
                kb_buf,
                &scale,
                bufs[after_forward],
                bufs[after_forward ^ 1],
            ],
        );
        let (store_params, store_groups) = params(n * n);
        let store_bind = bind(
            ctx,
            &self.pipes.store,
            &[&store_params, bufs[cur], &work.output],
        );
        {
            let mut pass = encoder.begin_compute_pass(&Default::default());
            pass.set_pipeline(&self.pipes.load);
            pass.set_bind_group(0, &load_bind, &[]);
            pass.dispatch_workgroups(load_groups.0, load_groups.1, 1);
            pass.set_pipeline(&self.pipes.fft);
            for (i, (step, group)) in fft_steps.iter().zip(&binds).enumerate() {
                if i == n_forward {
                    pass.set_pipeline(&self.pipes.multiply);
                    pass.set_bind_group(0, &mul_bind, &[]);
                    pass.dispatch_workgroups(mul_groups.0, mul_groups.1, 1);
                    pass.set_pipeline(&self.pipes.fft);
                }
                pass.set_bind_group(0, group, &[]);
                pass.dispatch_workgroups(step.1.0, step.1.1, 1);
            }
            pass.set_pipeline(&self.pipes.store);
            pass.set_bind_group(0, &store_bind, &[]);
            pass.dispatch_workgroups(store_groups.0, store_groups.1, 1);
        }
        let out_bytes = (if pair { 2 } else { 1 }) * n * n * real;
        encoder.copy_buffer_to_buffer(&work.output, 0, &work.staging, 0, out_bytes as u64);
        ctx.queue.submit([encoder.finish()]);
        wait(ctx)?;
        let compute_s = compute.elapsed().as_secs_f64();

        let down = Instant::now();
        let slice = work.staging.slice(..out_bytes as u64);
        let mapped = Arc::new(Mutex::new(None));
        let sink = mapped.clone();
        slice.map_async(wgpu::MapMode::Read, move |r| {
            *sink.lock().unwrap_or_else(|e| e.into_inner()) = Some(r);
        });
        wait(ctx)?;
        match mapped.lock().unwrap_or_else(|e| e.into_inner()).take() {
            Some(Ok(())) => {}
            Some(Err(e)) => return Err(format!("mapping the convolution: {e}")),
            None => return Err("the convolution was not mapped".into()),
        }
        let values: Vec<f64> = {
            let view = slice
                .get_mapped_range()
                .map_err(|e| format!("reading the convolution: {e}"))?;
            match self.precision {
                Precision::F64 => {
                    let mut out = vec![0.0_f64; view.len() / 8];
                    // SAFETY: plain f64 data, little-endian on every target
                    // wgpu runs on here.
                    unsafe {
                        std::ptr::copy_nonoverlapping(
                            view.as_ptr(),
                            out.as_mut_ptr().cast::<u8>(),
                            out.len() * 8,
                        );
                    }
                    out
                }
                Precision::F32 => view
                    .chunks_exact(4)
                    .map(|c| f32::from_le_bytes(c.try_into().unwrap()) as f64)
                    .collect(),
            }
        };
        work.staging.unmap();
        let mut first = values;
        let second = pair.then(|| first.split_off(n * n));
        let download_s = down.elapsed().as_secs_f64();
        let mut t = self.timings.lock().unwrap_or_else(|e| e.into_inner());
        t.upload_s += upload_s;
        t.compute_s += compute_s;
        t.download_s += download_s;
        t.calls += 1;
        Ok((first, second))
    }
}

fn bytemuck_flat(values: &[[f64; 2]]) -> &[f64] {
    // SAFETY: [f64; 2] is two contiguous f64 without padding.
    unsafe { std::slice::from_raw_parts(values.as_ptr().cast::<f64>(), values.len() * 2) }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::gemclean::Convolver;

    /// Skips (returns `None`) without a usable adapter or without f64.
    fn engine(precision: Precision) -> Option<Engine> {
        match Engine::new(precision) {
            Ok(e) => Some(e),
            Err(reason) => {
                eprintln!("skipped: {reason}");
                None
            }
        }
    }

    fn image(n: usize, seed: u64) -> Vec<f64> {
        let mut s = seed;
        (0..n * n)
            .map(|_| {
                s = s
                    .wrapping_mul(6364136223846793005)
                    .wrapping_add(1442695040888963407);
                ((s >> 11) as f64 / (1u64 << 53) as f64) - 0.5
            })
            .collect()
    }

    /// A real 2n × 2n "beam" centred on (n, n), not symmetric.
    fn beam2n(n: usize, seed: u64) -> Vec<f64> {
        let m = 2 * n;
        let noise = image(m, seed);
        (0..m * m)
            .map(|i| {
                let (y, x) = ((i / m) as f64 - n as f64, (i % m) as f64 - n as f64);
                (-(x * x + 2.0 * y * y + x * y) / 6.0).exp() + 0.01 * noise[i]
            })
            .collect()
    }

    fn max_rel(a: &[f64], b: &[f64]) -> f64 {
        let peak = b.iter().fold(0.0_f64, |m, v| m.max(v.abs()));
        a.iter()
            .zip(b)
            .fold(0.0_f64, |m, (x, y)| m.max((x - y).abs()))
            / peak
    }

    fn upload(e: &Engine, c: &Convolver) -> Spectrum {
        let (half, keep) = c.half_spectrum();
        e.spectrum(c.side(), c.grid(), keep, half).unwrap()
    }

    /// One-, two-image and two-kernel convolutions against the CPU.
    fn check(e: &Engine, n: usize, bound: f64) {
        let (a, b) = (image(n, 1), image(n, 2));
        let side = 11;
        let shape: Vec<f64> = (0..side * side)
            .map(|i| 1.0 + ((i * 7) % 5) as f64)
            .collect();
        let compact = Convolver::compact(n, side, &shape).unwrap();
        let beam_a = Convolver::new(n, &beam2n(n, 3)).unwrap();
        let beam_b = Convolver::new(n, &beam2n(n, 4)).unwrap();
        let band = Convolver::with_band(n, &beam2n(n, 5), n / 3).unwrap();
        for c in [&compact, &beam_a, &band] {
            let s = upload(e, c);
            let (one, none) = e.convolve(&s, None, &a, None).unwrap();
            assert!(none.is_none());
            let err = max_rel(&one, &c.apply(&a));
            assert!(err <= bound, "one image, n {n}, grid {}: {err:e}", c.grid());
            let (pa, pb) = e.convolve(&s, None, &a, Some(&b)).unwrap();
            let (ea, eb) = (
                max_rel(&pa, &c.apply(&a)),
                max_rel(&pb.unwrap(), &c.apply(&b)),
            );
            assert!(
                ea <= bound && eb <= bound,
                "pair, n {n}, grid {}: {ea:e} {eb:e}",
                c.grid()
            );
        }
        let (sa, sb) = (upload(e, &beam_a), upload(e, &beam_b));
        let (pa, pb) = e.convolve(&sa, Some(&sb), &a, Some(&b)).unwrap();
        let ea = max_rel(&pa, &beam_a.apply(&a));
        let eb = max_rel(&pb.unwrap(), &beam_b.apply(&b));
        assert!(
            ea <= bound && eb <= bound,
            "two kernels, n {n}: {ea:e} {eb:e}"
        );
    }

    #[test]
    fn f64_matches_the_cpu_convolver() {
        let Some(e) = engine(Precision::F64) else {
            return;
        };
        // 2n grids of radices [8, 15], [16, 8], [16, 9], [16, 2, 3],
        // [4, 11, 3], [4, 13, 3]; compact grids of 2, 3, 5 and 7.
        for n in [60, 64, 72, 48, 66, 78] {
            check(&e, n, 1e-12);
        }
    }

    #[test]
    fn radices_join_odd_factors_and_take_sixteens_first() {
        assert_eq!(radices(4096), Some(vec![16, 16, 16]));
        assert_eq!(radices(8192), Some(vec![16, 16, 16, 2]));
        assert_eq!(radices(6174), Some(vec![2, 7, 7, 7, 9]));
        assert_eq!(radices(120), Some(vec![8, 15]));
        assert_eq!(radices(132), Some(vec![4, 11, 3]));
        assert_eq!(radices(17), None);
        for n in [4096, 8192, 6174, 120, 132, 156, 12288, 4116, 1] {
            let r = radices(n).unwrap();
            assert_eq!(r.iter().product::<usize>(), n);
            assert!(r.iter().all(|&x| x <= fft::MAX_RADIX));
        }
    }

    #[test]
    fn f32_is_close_to_the_cpu_convolver() {
        let Some(e) = engine(Precision::F32) else {
            return;
        };
        let n = 40;
        let a = image(n, 7);
        let c = Convolver::new(n, &beam2n(n, 8)).unwrap();
        let s = upload(&e, &c);
        let err = max_rel(&e.convolve(&s, None, &a, None).unwrap().0, &c.apply(&a));
        assert!(err <= 1e-5, "f32: {err:e}");
    }

    #[test]
    fn mismatched_inputs_are_refused() {
        let Some(e) = engine(Precision::F32) else {
            return;
        };
        let c = Convolver::new(8, &beam2n(8, 1)).unwrap();
        let s = upload(&e, &c);
        assert!(e.convolve(&s, None, &[0.0; 10], None).is_err());
        assert!(
            e.convolve(&s, Some(&upload(&e, &c)), &[0.0; 64], None)
                .is_err()
        );
    }
}
