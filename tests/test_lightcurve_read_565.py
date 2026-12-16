# SPDX-License-Identifier: MIT
"""Issue #565: `rang-core lightcurve` reads contiguous MS slabs across
consecutive intervals and selects cross-correlations in memory, and `snapshot()`
passes `complex64` visibilities and `float32` weights straight to the
double-precision `wgridder` (`single=False`) without `complex128`/`float64`
upcast copies, while keeping snapshot images and light curves bit-identical."""

import importlib.util
import math
import shutil
from pathlib import Path

import numpy as np
import pytest
from rang import core_ms, core_ms_write, core_wgridder
from rang import lightcurve as lc

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_writeback", ROOT / "examples/w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _assert_f64_bits_equal(got, ref, label=""):
    got_a = np.asarray(got, dtype=np.float64)
    ref_a = np.asarray(ref, dtype=np.float64)
    assert got_a.shape == ref_a.shape, label
    got_nan = np.isnan(got_a)
    ref_nan = np.isnan(ref_a)
    assert np.array_equal(got_nan, ref_nan), f"NaN mask mismatch ({label})"
    finite = ~got_nan
    assert np.array_equal(
        got_a[finite].view(np.uint64), ref_a[finite].view(np.uint64)
    ), f"float64 bit mismatch ({label})"


def _make_interleaved_ms(path, with_weight_spectrum=False):
    """Synthetic MS with interleaved autocorrelations (`a1 == a2`) and
    cross-correlations (`a1 < a2`), target scans separated by both a narrow
    calibrator gap (`<= SLAB_MAX_GAP`) and a wide calibrator gap
    (`> SLAB_MAX_GAP`), `MODEL_DATA`, flags, and one completely flagged dump."""
    nant = 4
    nchan = 16
    pairs = [(a1, a2) for a1 in range(nant) for a2 in range(a1, nant)]  # 10 rows/dump
    # Target dumps: 0..5 (6 dumps), cal gap: 6..7 (20 rows <= 256),
    # target dumps: 8..12 (5 dumps), wide cal gap: 13..42 (300 rows > 256),
    # target dumps: 43..46 (4 dumps; dump 45 all flagged).
    ndumps = 47
    nrows = ndumps * len(pairs)
    ms = w1.make_ms(path, nrows, nchan, ncorr=4, flag="tiled", nant=nant)

    rng = np.random.default_rng(56_501)
    ant1 = np.tile([p[0] for p in pairs], ndumps).astype(np.int32)
    ant2 = np.tile([p[1] for p in pairs], ndumps).astype(np.int32)
    dump_idx = np.repeat(np.arange(ndumps, dtype=np.int32), len(pairs))
    times = 5.0e9 + 8.0 * dump_idx.astype(np.float64)
    is_tgt = (dump_idx <= 5) | ((dump_idx >= 8) & (dump_idx <= 12)) | (dump_idx >= 43)
    field_id = is_tgt.astype(np.int32)
    scan = np.where(
        dump_idx <= 5,
        1,
        np.where(
            dump_idx <= 7,
            2,
            np.where(dump_idx <= 12, 3, np.where(dump_idx <= 42, 4, 5)),
        ),
    ).astype(np.int32)

    uvw = rng.normal(0.0, 450.0, size=(nrows, 3)).astype(np.float64)
    uvw[ant1 == ant2] = 0.0
    data = (
        rng.normal(0.0, 1.2, size=(nrows, nchan, 4))
        + 1j * rng.normal(0.0, 1.2, size=(nrows, nchan, 4))
    ).astype(np.complex64)
    model = (
        rng.normal(0.0, 0.4, size=(nrows, nchan, 4))
        + 1j * rng.normal(0.0, 0.4, size=(nrows, nchan, 4))
    ).astype(np.complex64)
    weight = rng.uniform(0.4, 2.5, size=(nrows, 4)).astype(np.float32)
    flags = rng.random((nrows, nchan, 4)) < 0.12
    flag_row = rng.random(nrows) < 0.06
    # Force dump 45 completely flagged to exercise the wsum == 0 NaN image path.
    flag_row[dump_idx == 45] = True

    base = np.array([5109224.0, 2006790.0, -3239100.0])
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as t:
        t.addrows(nant)
        t.putcol("POSITION", base + 180.0 * np.arange(nant)[:, None] * [1, 0.5, 0.2])
        t.putcol("NAME", [f"m{a:03d}" for a in range(nant)])
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(2)
        t.putcol("NAME", ["CAL", "TGT"])
        t.putcol("PHASE_DIR", np.array([[[0.0, -0.5]], [[0.25, -0.5]]]))
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("ANTENNA1", ant1)
        t.putcol("ANTENNA2", ant2)
        t.putcol("TIME", times)
        t.putcol("FIELD_ID", field_id)
        t.putcol("SCAN_NUMBER", scan)
        t.putcol("UVW", uvw)
        t.putcol("DATA", data)
        t.putcol("WEIGHT", weight)
        t.putcol("FLAG", flags)
        t.putcol("FLAG_ROW", flag_row)
        t.addcols(
            core_ms_write.makearrcoldesc(
                "MODEL_DATA", 0j, ndim=2, shape=[nchan, 4], valuetype="complex"
            )
        )
        t.putcol("MODEL_DATA", model)
        if with_weight_spectrum:
            ws = rng.uniform(0.25, 3.0, size=(nrows, nchan, 4)).astype(np.float32)
            t.addcols(
                core_ms_write.makearrcoldesc(
                    "WEIGHT_SPECTRUM", 0.0, ndim=2, shape=[nchan, 4], valuetype="float"
                )
            )
            t.putcol("WEIGHT_SPECTRUM", ws)
    return ms


def _pre_565_snapshot_wgrid(uvw, freq, vis, weight, size, scale_arcsec, epsilon=1e-6):
    """Pre-#565 `snapshot(..., gridder='wgrid')`: explicit `complex128`/`float64`
    copies passed through `core_wgridder.vis2dirty`."""
    wsum = float(np.sum(weight, dtype=np.float64))
    if wsum <= 0.0:
        return np.full((size, size), np.nan)
    pix = scale_arcsec * lc.ARCSEC
    dirty = core_wgridder.vis2dirty(
        uvw=uvw,
        freq=freq,
        vis=np.asarray(vis, np.complex128),
        wgt=np.asarray(weight, np.float64),
        npix_x=size,
        npix_y=size,
        pixsize_x=pix,
        pixsize_y=pix,
        epsilon=epsilon,
        flip_v=True,
        flip_w=True,
    )
    return dirty.T / wsum


def _pre_565_reference(
    ms,
    positions,
    *,
    field="TGT",
    model_column="MODEL_DATA",
    interval_steps=1,
    size=48,
    scale_arcsec=12.0,
    epsilon=1e-6,
    gridder="wgrid",
    weights="unit",
    polarization="I",
    channels_out=4,
    candidate_sigma=3.0,
):
    """Run the exact pre-#565 per-interval `getcol_rows` (`lc._residual`) and
    upcast `vis2dirty` snapshot path as an oracle."""
    field_id, _ = lc._field_id(ms, field)
    column, model_col, weight_col = lc._columns(ms, None, model_column, weights)
    if weights == "unit":
        weight_col = None
    freq, _, centre = lc.core_model.band(ms, field_id)
    groups = None if channels_out is None else lc.channel_groups(freq, channels_out)
    lm = np.array(
        [
            lc.lm_from_radec(math.radians(ra), math.radians(dec), *centre)
            for _, ra, dec in positions
        ]
    )
    pixels = [lc.pixel_of(x, y, size, scale_arcsec) for x, y in lm]
    rows = lc.core_model.selected_rows(ms, field_id)
    snapshots = []
    out = {
        "flux_jy": [],
        "flux_snapshot_jy": [],
        "sigma_meas_jy": [],
        "weight_sum": [],
        "samples": [],
        "rows": [],
        "outside_grid": [],
        "dynspec_flux_jy": [],
        "dynspec_weight_sum": [],
        "dynspec_samples": [],
        "candidates": [],
    }
    with core_ms.open_table(ms) as t:
        times = t.getcol_rows("TIME", rows)
        order = np.lexsort((rows, times))
        rows, times = rows[order], times[order]
        spans = lc.intervals(times, int(interval_steps))
        lo = 0
        for k, span in enumerate(spans):
            hi = int(np.searchsorted(times, span[-1], side="right"))
            sel = np.sort(rows[lo:hi])
            lo = hi
            uvw, vis, weight = lc._residual(
                t, sel, column, model_col, weight_col, len(freq), polarization
            )
            if groups is None:
                flux, wsum, samples = lc.dft(uvw, freq, vis, weight, lm)
            else:
                (flux, wsum, samples), (gflux, gw, gn) = lc.dft_with_groups(
                    uvw, freq, vis, weight, lm, len(groups)
                )
                out["dynspec_flux_jy"].append(gflux.tolist())
                out["dynspec_weight_sum"].append(gw.tolist())
                out["dynspec_samples"].append(gn.tolist())
            if gridder == "wgrid":
                img = _pre_565_snapshot_wgrid(
                    uvw, freq, vis, weight, size, scale_arcsec, epsilon
                )
            else:
                img = lc.snapshot(
                    uvw,
                    freq,
                    vis,
                    weight,
                    size,
                    scale_arcsec,
                    epsilon,
                    gridder=gridder,
                )
            snapshots.append(img)
            sigma = lc.robust_sigma(img)
            if candidate_sigma is not None:
                out["candidates"].extend(
                    lc.candidates(
                        img,
                        sigma,
                        candidate_sigma,
                        k,
                        float(np.mean(span)),
                        size,
                        scale_arcsec,
                        centre,
                    )
                )
            snap_flux = [None if p is None else float(img[p[1], p[0]]) for p in pixels]
            out["flux_jy"].append(flux.tolist())
            out["flux_snapshot_jy"].append(snap_flux)
            out["sigma_meas_jy"].append(sigma)
            out["weight_sum"].append(wsum)
            out["samples"].append(samples)
            out["rows"].append(len(sel))
            out["outside_grid"].append(lc.outside_grid(uvw, freq, weight, scale_arcsec))
    return out, snapshots


@pytest.mark.parametrize(
    "with_ws,weights,polarization,model_column,interval_steps,gridder",
    [
        (False, "unit", "I", "MODEL_DATA", 1, "wgrid"),
        (False, "ms", "I", "MODEL_DATA", 2, "wgrid"),
        (True, "ms", "V", None, 1, "wgrid"),
        (True, "ms", "I", "MODEL_DATA", 1, "wstack"),
    ],
)
def test_slab_reads_and_direct_wgridder_are_bit_identical(
    tmp_path,
    monkeypatch,
    with_ws,
    weights,
    polarization,
    model_column,
    interval_steps,
    gridder,
):
    ms = _make_interleaved_ms(
        tmp_path / f"lc_{with_ws}_{weights}_{polarization}_{gridder}.ms",
        with_weight_spectrum=with_ws,
    )
    ra0_deg = math.degrees(0.25)
    dec0_deg = math.degrees(-0.5)
    positions = [
        ("centre", ra0_deg, dec0_deg),
        ("offset", ra0_deg + 0.03, dec0_deg - 0.02),
    ]
    # Force multiple slabs across the first scan as well as bridging the short
    # calibrator gap on the default setting.
    monkeypatch.setattr(lc, "SLAB_CELLS", 35 * 16 * 4)

    ref_out, ref_snaps = _pre_565_reference(
        ms,
        positions,
        model_column=model_column,
        interval_steps=interval_steps,
        weights=weights,
        polarization=polarization,
        gridder=gridder,
    )

    got_snaps = []
    got = lc.light_curves(
        ms,
        positions,
        field="TGT",
        model_column=model_column,
        interval_steps=interval_steps,
        size=48,
        scale_arcsec=12.0,
        images=True,
        epsilon=1e-6,
        on_snapshot=lambda _k, img, _hdr: got_snaps.append(img.copy()),
        gridder=gridder,
        candidate_sigma=3.0,
        channels_out=4,
        weights=weights,
        polarization=polarization,
    )

    assert len(got_snaps) == len(ref_snaps) == got["intervals"]
    for k, (g_img, r_img) in enumerate(zip(got_snaps, ref_snaps)):
        _assert_f64_bits_equal(g_img, r_img, label=f"snapshot {k}")

    for key in (
        "flux_jy",
        "flux_snapshot_jy",
        "sigma_meas_jy",
        "weight_sum",
        "dynspec_flux_jy",
        "dynspec_weight_sum",
    ):
        _assert_f64_bits_equal(got[key], ref_out[key], label=key)
    for key in ("samples", "rows", "outside_grid", "dynspec_samples", "candidates"):
        assert got[key] == ref_out[key], f"mismatch on {key}"


def test_slab_batching_reduces_reads_and_snapshot_avoids_f64_vis_copy(
    tmp_path, monkeypatch
):
    ms = _make_interleaved_ms(tmp_path / "batch.ms", with_weight_spectrum=True)
    ra0_deg = math.degrees(0.25)
    dec0_deg = math.degrees(-0.5)
    positions = [("p0", ra0_deg, dec0_deg)]

    # Verify `snapshot(..., gridder='wgrid')` passes complex64 vis & float32
    # weight straight to `core_wgridder._gridding` with `single=False`.
    seen_calls = []
    orig_gridding = core_wgridder._gridding

    def spy_gridding(
        uvw, freq, vis, weight, dirty, shape, pix, eps, single, names, opts
    ):
        seen_calls.append((vis.dtype, None if weight is None else weight.dtype, single))
        return orig_gridding(
            uvw, freq, vis, weight, dirty, shape, pix, eps, single, names, opts
        )

    monkeypatch.setattr(core_wgridder, "_gridding", spy_gridding)

    # Count contiguous `getcol` vs scattered `getcol_rows` calls during the
    # main-table interval sweep.
    getcol_data_calls = 0
    getcol_rows_data_calls = 0
    orig_open = core_ms.open_table

    class CountingTable:
        def __init__(self, inner):
            self._inner = inner

        def __enter__(self):
            self._inner.__enter__()
            return self

        def __exit__(self, *exc):
            return self._inner.__exit__(*exc)

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def getcol(self, name, startrow=0, nrow=None, chans=None):
            nonlocal getcol_data_calls
            if name == "DATA" and nrow != 1:
                getcol_data_calls += 1
            return self._inner.getcol(name, startrow, nrow, chans)

        def getcol_rows(self, name, rows):
            nonlocal getcol_rows_data_calls
            if name == "DATA":
                getcol_rows_data_calls += 1
            return self._inner.getcol_rows(name, rows)

    def counting_open(path, *args, **kwargs):
        return CountingTable(orig_open(path, *args, **kwargs))

    monkeypatch.setattr(core_ms, "open_table", counting_open)

    got = lc.light_curves(
        ms,
        positions,
        field="TGT",
        model_column="MODEL_DATA",
        size=32,
        scale_arcsec=12.0,
        images=True,
        weights="ms",
    )
    # 15 target dumps separated only by one 300-row calibrator gap (> 256):
    # read in 2 contiguous slabs (`0..12` bridging the 20-row cal gap, and
    # `43..46`), with zero `getcol_rows("DATA", ...)` calls.
    assert got["intervals"] == 15
    assert getcol_data_calls == 2
    assert getcol_rows_data_calls == 0
    # 14 unflagged dumps reach `_gridding` (dump 45 has wsum == 0 -> NaN image).
    assert len(seen_calls) == 14
    assert all(
        vd == np.dtype(np.complex64) and wd == np.dtype(np.float32) and single is False
        for vd, wd, single in seen_calls
    )


def test_interleaved_non_zero_ddid_gap_splits_slab_cleanly(tmp_path):
    """If an unselected calibrator row inside a short gap belongs to another
    `DATA_DESC_ID` (which could have a different channel count in a general MS),
    `bad_ddid_prefix` prevents a contiguous `getcol` slab from spanning across
    that row while keeping outputs bit-identical."""
    base = _make_interleaved_ms(tmp_path / "ddid_gap.ms", with_weight_spectrum=False)
    other = tmp_path / "ddid_gap_other.ms"
    shutil.copytree(base, other)

    # Put one calibrator row inside the short gap (dumps 6..7 -> rows 60..79)
    # onto DATA_DESC_ID 1 after adding a second DATA_DESCRIPTION row.
    with core_ms_write.open_table(other / "DATA_DESCRIPTION", readonly=False) as t:
        spw0 = int(t.getcol("SPECTRAL_WINDOW_ID")[0])
        pol0 = int(t.getcol("POLARIZATION_ID")[0])
        t.addrows(1)
        t.putcol("SPECTRAL_WINDOW_ID", np.array([spw0, spw0], dtype=np.int32))
        t.putcol("POLARIZATION_ID", np.array([pol0, pol0], dtype=np.int32))
    with core_ms_write.open_table(other, readonly=False) as t:
        ddid = np.asarray(t.getcol("DATA_DESC_ID"), dtype=np.int32).copy()
        ddid[65] = 1  # calibrator row (FIELD_ID == 0), unselected for TGT
        t.putcol("DATA_DESC_ID", ddid)

    ra0_deg = math.degrees(0.25)
    dec0_deg = math.degrees(-0.5)
    positions = [("p0", ra0_deg, dec0_deg)]

    snaps_clean, snaps_split = [], []
    got_clean = lc.light_curves(
        base,
        positions,
        field="TGT",
        size=32,
        scale_arcsec=12.0,
        images=True,
        on_snapshot=lambda _k, img, _hdr: snaps_clean.append(img.copy()),
    )
    got_split = lc.light_curves(
        other,
        positions,
        field="TGT",
        size=32,
        scale_arcsec=12.0,
        images=True,
        on_snapshot=lambda _k, img, _hdr: snaps_split.append(img.copy()),
    )
    assert len(snaps_clean) == len(snaps_split) == 15
    for k, (a, b) in enumerate(zip(snaps_clean, snaps_split)):
        _assert_f64_bits_equal(a, b, label=f"ddid split snapshot {k}")
    for key in ("flux_jy", "flux_snapshot_jy", "sigma_meas_jy", "weight_sum"):
        _assert_f64_bits_equal(got_clean[key], got_split[key], label=key)
    assert got_clean["samples"] == got_split["samples"]
