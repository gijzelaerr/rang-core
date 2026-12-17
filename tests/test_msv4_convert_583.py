# SPDX-License-Identifier: MIT
"""Issue #583: `msv4_convert.ms_to_store` enforces issue #382's
`WEIGHT_SPECTRUM` check instead of swallowing chunk errors, and `store_to_ms`
enforces `uint8` `FLAG` in `{0, 1}` and `FIELD_PHASE_CENTER_DIRECTION` units."""

import shutil
import zipfile
from pathlib import Path

import numpy as np
import pytest
from rang import core_ms, core_ms_write, msv4, msv4_convert

pytestmark = [
    pytest.mark.skipif(not msv4.has_msv4(), reason="the [msv4] extra is absent"),
    pytest.mark.skipif(
        not (core_ms.has_reader() and core_ms_write.has_creator()),
        reason="the extension's table reader and writer are absent",
    ),
]

DATA = Path(__file__).resolve().parent / "data" / "msv4"


def _make_var_ws_ms(path, nchan=4, ncorr=2, nrow=6, ws_mode="partial"):
    """Build a minimal valid MSv2 whose WEIGHT_SPECTRUM is variable-shaped:
    `partial` writes row 0 only; `wrong_shape` writes `(2, ncorr)` on every row;
    `unwritten` declares the column without writing any cell."""
    desc = [
        core_ms_write.makearrcoldesc(
            "DATA", 0j, shape=[nchan, ncorr], valuetype="complex"
        ),
        core_ms_write.makearrcoldesc("FLAG", False, shape=[nchan, ncorr]),
        core_ms_write.makearrcoldesc("WEIGHT_SPECTRUM", 0.0, ndim=2, valuetype="float"),
    ]
    w = core_ms_write.default_ms(str(path), desc, {})
    try:
        w.addrows(nrow)
        times = 4.9e9 + 8.0 * np.repeat(np.arange(nrow // 2), 2)
        a1 = np.tile(np.array([0, 0], np.int32), nrow // 2)
        a2 = np.tile(np.array([1, 2], np.int32), nrow // 2)
        w.putcol("TIME", times)
        w.putcol("TIME_CENTROID", times)
        w.putcol("INTERVAL", np.full(nrow, 8.0))
        w.putcol("EXPOSURE", np.full(nrow, 8.0))
        w.putcol("ANTENNA1", a1)
        w.putcol("ANTENNA2", a2)
        w.putcol("DATA_DESC_ID", np.zeros(nrow, np.int32))
        w.putcol("FIELD_ID", np.zeros(nrow, np.int32))
        w.putcol("OBSERVATION_ID", np.zeros(nrow, np.int32))
        w.putcol("SCAN_NUMBER", np.ones(nrow, np.int32))
        w.putcol("ARRAY_ID", np.zeros(nrow, np.int32))
        w.putcol("FEED1", np.zeros(nrow, np.int32))
        w.putcol("FEED2", np.zeros(nrow, np.int32))
        w.putcol("FLAG_ROW", np.zeros(nrow, bool))
        w.putcol("UVW", np.ones((nrow, 3), np.float64))
        w.putcol("DATA", np.ones((nrow, nchan, ncorr), np.complex64))
        w.putcol("FLAG", np.zeros((nrow, nchan, ncorr), bool))
        w.putcol("WEIGHT", np.full((nrow, ncorr), 2.0, np.float32))
        w.putcol("SIGMA", np.full((nrow, ncorr), 1.0, np.float32))
        if ws_mode == "partial":
            w.putcell("WEIGHT_SPECTRUM", 0, np.full((nchan, ncorr), 5.0, np.float32))
        elif ws_mode == "wrong_shape":
            for r in range(nrow):
                w.putcell("WEIGHT_SPECTRUM", r, np.full((2, ncorr), 5.0, np.float32))
    finally:
        w.close()

    with core_ms_write.table(str(path / "ANTENNA"), readonly=False) as t:
        t.addrows(3)
        t.putcol("NAME", np.asarray(["m000", "m001", "m002"]))
        t.putcol("STATION", np.asarray(["s0", "s1", "s2"]))
        t.putcol("TYPE", np.asarray(["GROUND-BASED"] * 3))
        t.putcol("MOUNT", np.asarray(["ALT-AZ"] * 3))
        t.putcol("POSITION", np.ones((3, 3)))
        t.putcol("OFFSET", np.zeros((3, 3)))
        t.putcol("DISH_DIAMETER", np.full(3, 13.5))
        t.putcol("FLAG_ROW", np.zeros(3, bool))
    with core_ms_write.table(str(path / "FEED"), readonly=False) as t:
        t.addrows(3)
        t.putcol("ANTENNA_ID", np.arange(3, dtype=np.int32))
        t.putcol("FEED_ID", np.zeros(3, np.int32))
        t.putcol("SPECTRAL_WINDOW_ID", np.full(3, -1, np.int32))
        t.putcol("TIME", np.zeros(3))
        t.putcol("INTERVAL", np.zeros(3))
        t.putcol("NUM_RECEPTORS", np.full(3, 2, np.int32))
        t.putcol("BEAM_ID", np.full(3, -1, np.int32))
        for i in range(3):
            t.putcell("BEAM_OFFSET", i, np.zeros((2, 2)))
            t.putcell("POLARIZATION_TYPE", i, np.asarray(["X", "Y"]))
            t.putcell("POL_RESPONSE", i, np.eye(2, dtype=np.complex64))
            t.putcell("RECEPTOR_ANGLE", i, np.zeros(2))
        t.putcol("POSITION", np.zeros((3, 3)))
    with core_ms_write.table(str(path / "SPECTRAL_WINDOW"), readonly=False) as t:
        t.addrows(1)
        freq = 1.0e9 + 1.0e6 * np.arange(nchan, dtype=np.float64)
        width = np.full(nchan, 1.0e6, np.float64)
        t.putcell("CHAN_FREQ", 0, freq)
        t.putcell("CHAN_WIDTH", 0, width)
        t.putcell("EFFECTIVE_BW", 0, width)
        t.putcell("RESOLUTION", 0, width)
        t.putcell("REF_FREQUENCY", 0, float(freq[0]))
        t.putcell("NUM_CHAN", 0, np.int32(nchan))
        t.putcell("TOTAL_BANDWIDTH", 0, float(width.sum()))
        t.putcell("MEAS_FREQ_REF", 0, np.int32(5))
        t.putcell("NAME", 0, "spw0")
        t.putcell("NET_SIDEBAND", 0, np.int32(1))
        t.putcell("FREQ_GROUP", 0, np.int32(0))
        t.putcell("FREQ_GROUP_NAME", 0, "")
        t.putcell("IF_CONV_CHAIN", 0, np.int32(0))
        t.putcell("FLAG_ROW", 0, False)
    with core_ms_write.table(str(path / "POLARIZATION"), readonly=False) as t:
        t.addrows(1)
        t.putcell("NUM_CORR", 0, np.int32(ncorr))
        t.putcell("CORR_TYPE", 0, np.asarray([9, 12][:ncorr], np.int32))
        t.putcell("CORR_PRODUCT", 0, np.asarray([[0, 0], [1, 1]][:ncorr], np.int32))
        t.putcell("FLAG_ROW", 0, False)
    with core_ms_write.table(str(path / "DATA_DESCRIPTION"), readonly=False) as t:
        t.addrows(1)
        t.putcell("SPECTRAL_WINDOW_ID", 0, np.int32(0))
        t.putcell("POLARIZATION_ID", 0, np.int32(0))
        t.putcell("FLAG_ROW", 0, False)
    with core_ms_write.table(str(path / "FIELD"), readonly=False) as t:
        t.addrows(1)
        for col in ("DELAY_DIR", "PHASE_DIR", "REFERENCE_DIR"):
            t.putcell(col, 0, np.asarray([[0.5, -0.5]]))
        t.putcol("NAME", np.asarray(["F0"]))
        t.putcol("CODE", np.asarray([""]))
        t.putcol("TIME", np.zeros(1))
        t.putcol("NUM_POLY", np.zeros(1, np.int32))
        t.putcol("SOURCE_ID", np.zeros(1, np.int32))
        t.putcol("FLAG_ROW", np.zeros(1, bool))
    with core_ms_write.table(str(path / "OBSERVATION"), readonly=False) as t:
        t.addrows(1)
        t.putcol("TELESCOPE_NAME", np.asarray(["MeerKAT"]))
        t.putcell("TIME_RANGE", 0, np.zeros(2))
        t.putcell("LOG", 0, np.asarray([""]))
    return path


@pytest.mark.parametrize("ws_mode", ["partial", "wrong_shape"])
def test_ms_to_store_refuses_partial_or_wrong_shape_weight_spectrum(tmp_path, ws_mode):
    ms = _make_var_ws_ms(tmp_path / f"{ws_mode}.ms", ws_mode=ws_mode)
    store = tmp_path / f"{ws_mode}.ps.zarr"
    with pytest.raises(ValueError, match="WEIGHT_SPECTRUM.*#382"):
        msv4_convert.ms_to_store(ms, store, time_rows=1)
    assert not store.exists()


def test_ms_to_store_falls_back_to_weight_when_weight_spectrum_is_all_unwritten(
    tmp_path,
):
    ms = _make_var_ws_ms(tmp_path / "unwritten.ms", ws_mode="unwritten")
    store = tmp_path / "unwritten.ps.zarr"
    msv4_convert.ms_to_store(ms, store, time_rows=1)
    part = msv4.open_processing_set(store).partitions()[0]
    w = part.rows()["WEIGHT_SPECTRUM"]
    assert np.all(w == 2.0)


def test_store_to_ms_refuses_uint8_flag_above_one(tmp_path):
    import zarr

    with zipfile.ZipFile(DATA / "m05.zip") as z:
        z.extractall(tmp_path)
    store = tmp_path / "bad_flag.ps.zarr"
    msv4_convert.ms_to_store(tmp_path / "m05.ms", store)

    rewritten = tmp_path / "rewritten.ps.zarr"
    shutil.copytree(store, rewritten)
    old = zarr.open_array(str(rewritten / "m05_0" / "FLAG"), mode="r")
    bad_flag = np.asarray(old[:], dtype=np.uint8)
    bad_flag[0, 0, 0, 0] = 2
    attrs = dict(old.attrs)
    chunks = old.chunks
    dim_names = old.metadata.dimension_names
    shutil.rmtree(rewritten / "m05_0" / "FLAG")
    arr = zarr.open_array(
        str(rewritten / "m05_0" / "FLAG"),
        mode="w",
        zarr_format=3,
        shape=bad_flag.shape,
        chunks=chunks,
        dtype="uint8",
        attributes=attrs,
        dimension_names=dim_names,
    )
    arr[:] = bad_flag
    zarr.consolidate_metadata(str(rewritten))

    with pytest.raises(ValueError, match=r"uint8 with values \[2\]"):
        msv4_convert.store_to_ms(rewritten, tmp_path / "out.ms")


def test_store_to_ms_converts_deg_and_refuses_unknown_phase_center_units(tmp_path):
    import xarray as xr
    import zarr

    with zipfile.ZipFile(DATA / "m05.zip") as z:
        z.extractall(tmp_path)
    src_ms = tmp_path / "m05.ms"
    store = tmp_path / "src.ps.zarr"
    msv4_convert.ms_to_store(src_ms, store)
    want_dir = np.asarray(
        core_ms_write.read_cells(src_ms / "FIELD", "PHASE_DIR", 0, 1)[0]
    )

    # Rewrite FIELD_PHASE_CENTER_DIRECTION in degrees on both partitions.
    deg_store = tmp_path / "deg.ps.zarr"
    shutil.copytree(store, deg_store)
    tree = xr.open_datatree(str(deg_store), engine="zarr", consolidated=False)
    for pname in ("m05_0", "m05_1"):
        fds = tree[pname]["field_and_source_base_xds"].to_dataset().load()
        rad_vals = np.asarray(fds["FIELD_PHASE_CENTER_DIRECTION"].values, np.float64)
        attrs = dict(fds["FIELD_PHASE_CENTER_DIRECTION"].attrs)
        attrs["units"] = "deg"
        fds["FIELD_PHASE_CENTER_DIRECTION"] = (
            fds["FIELD_PHASE_CENTER_DIRECTION"].dims,
            np.rad2deg(rad_vals),
            attrs,
        )
        shutil.rmtree(deg_store / pname / "field_and_source_base_xds")
        fds.to_zarr(
            str(deg_store),
            group=f"{pname}/field_and_source_base_xds",
            mode="w",
            zarr_format=3,
            consolidated=False,
        )
    zarr.consolidate_metadata(str(deg_store))

    back_deg = tmp_path / "back_deg.ms"
    msv4_convert.store_to_ms(deg_store, back_deg)
    got_dir = np.asarray(
        core_ms_write.read_cells(back_deg / "FIELD", "PHASE_DIR", 0, 1)[0]
    )
    assert np.allclose(got_dir, want_dir, rtol=0, atol=1e-14)

    # Unknown units must be refused with ValueError.
    bad_store = tmp_path / "bad_units.ps.zarr"
    shutil.copytree(store, bad_store)
    for pname in ("m05_0", "m05_1"):
        fds = tree[pname]["field_and_source_base_xds"].to_dataset().load()
        attrs = dict(fds["FIELD_PHASE_CENTER_DIRECTION"].attrs)
        attrs["units"] = "arcsec"
        fds["FIELD_PHASE_CENTER_DIRECTION"] = (
            fds["FIELD_PHASE_CENTER_DIRECTION"].dims,
            np.asarray(fds["FIELD_PHASE_CENTER_DIRECTION"].values, np.float64),
            attrs,
        )
        shutil.rmtree(bad_store / pname / "field_and_source_base_xds")
        fds.to_zarr(
            str(bad_store),
            group=f"{pname}/field_and_source_base_xds",
            mode="w",
            zarr_format=3,
            consolidated=False,
        )
    zarr.consolidate_metadata(str(bad_store))

    with pytest.raises(ValueError, match="FIELD_PHASE_CENTER_DIRECTION.*arcsec"):
        msv4_convert.store_to_ms(bad_store, tmp_path / "back_bad.ms")
