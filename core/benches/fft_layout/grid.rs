// SPDX-License-Identifier: MIT
// Included in the gridder module of the benchmark build.
pub(crate) fn bench_grid(run: &mut crate::Run, n: usize, m: usize) -> std::io::Result<()> {
    let cell = (2.0_f64 / 3600.0).to_radians();
    let opts = Options {
        nx: n,
        ny: n,
        pixsize_x: cell,
        pixsize_y: cell,
        epsilon: 1e-4,
        do_wgridding: true,
        ..Options::default()
    };
    // Only the geometry and tables enter these passes. Pin the FFT length
    // independently of the plan cost model and its visibility counts.
    let index = Setup::new::<f32>(&opts, 1, 0., 1000., 0., 0., true)
        .unwrap()
        .plan
        .kernel_index;
    let opts = Options {
        kernel: Some(KernelChoice {
            index,
            nu: m,
            nv: m,
        }),
        ..opts
    };
    let setup = Setup::new::<f32>(&opts, 1, 0., 1000., 0., 0., true).unwrap();
    assert_eq!((setup.nu, setup.nv), (m, m));
    let tables = Tables::<f32>::new(&setup);
    let mut screen = Vec::new();
    let selected = vec![true; m];
    let mut grid = zeroed_grid::<f32>(&setup);
    let mut image = vec![0_f32; n * n];

    screen_par(&tables.table, 321., true, &mut screen);
    {
        let mut stream = crate::samples();
        let original: Vec<_> = (0..m * m)
            .map(|_| Complex::new(stream.next().unwrap() as f32, stream.next().unwrap() as f32))
            .collect();
        run.measure("grid_to_image", n, m, || {
            grid.copy_from_slice(&original);
            image.fill(0.);
            let ns = crate::timed(|| {
                grid_to_image(
                    &setup,
                    &tables.ffts,
                    &mut grid,
                    &selected,
                    &screen,
                    &tables.rows,
                    &tables.cols,
                    &mut image,
                )
            });
            std::hint::black_box(&image);
            ns
        });
    }
    assert!(image.iter().any(|&x| x != 0.));
    run.capture(image.iter().map(|x| {
        assert!(x.is_finite());
        x.to_le_bytes()
    }))?;

    screen_par(&tables.table, 321., false, &mut screen);
    for (x, sample) in image.iter_mut().zip(crate::samples()) {
        *x = sample as f32;
    }
    let from = Columns::Dense {
        image: &image,
        screen: &screen,
        source: None,
    };
    run.measure("image_to_grid", n, m, || {
        grid.fill(Complex::default());
        let ns = crate::timed(|| {
            image_to_grid(&setup, &tables, &from, &tables.cols, &selected, &mut grid)
        });
        std::hint::black_box(&grid);
        ns
    });
    assert!(grid.iter().any(|z| z.re != 0. || z.im != 0.));
    run.capture(grid.iter().flat_map(|z| {
        assert!(z.re.is_finite() && z.im.is_finite());
        [z.re.to_le_bytes(), z.im.to_le_bytes()]
    }))
}
