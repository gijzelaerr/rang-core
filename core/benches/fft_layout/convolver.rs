// SPDX-License-Identifier: MIT
// The convolver body is instantiated twice. Only conv64 is called.
#[allow(dead_code)]
pub(crate) fn bench_convolver(run: &mut crate::Run, n: usize) -> std::io::Result<()> {
    let m = 2 * n;
    let mut stream = crate::samples();
    let input: Vec<_> = stream.by_ref().take(n * n).collect();
    let conv = {
        let mut kernel: Vec<_> = stream.take(m * m).map(|x| x / m as f64).collect();
        kernel[n * m + n] = 1.;
        Convolver::new(n, &kernel).unwrap()
    };
    assert_eq!((conv.grid(), conv.keep), (m, n + 1));
    let mut buffers = ConvolverBuffers::default();
    run.measure("spectral_pass", n, m, || {
        let ns = crate::timed(|| conv.spectral_pass(&input, &mut buffers, None));
        std::hint::black_box(&buffers.rows);
        ns
    });
    assert_eq!(buffers.rows.len(), n * (n + 1));
    assert!(buffers.rows.iter().any(|z| z.re != 0. || z.im != 0.));
    run.capture(buffers.rows.iter().flat_map(|z| {
        assert!(z.re.is_finite() && z.im.is_finite());
        [z.re.to_le_bytes(), z.im.to_le_bytes()]
    }))
}
