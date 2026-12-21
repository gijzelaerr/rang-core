# SPDX-License-Identifier: MIT
"""Issue #226 (research/gridder-doppler-226.md): gemclean's Doppler
correction in the gridder. With unit factors and the grid on the input
channels, `bin` and `split` give plain `-channels-out N` exactly (check P0);
a grid one channel up takes the next input channel; the
factor sidecar holds `row_factors`; the refused combinations exit 2."""

import json
import math
from pathlib import Path

import numpy as np
import pytest
from snel import core_ms_write as tables
from snel import gemclean, line_regrid

pytestmark = pytest.mark.skipif(
    not tables.has_creator(), reason="extension built without the table writer"
)
NANT, NDUMP, NCHAN = 5, 12, 8
F0, WIDTH = 1.4204e9, 26123.046875
DEC, RA = math.radians(-30.0), 1.0
CENTRE = np.array([5109224.29, 2006790.35, -3239100.86])
IMAGE = [
    "-size", "32", "32", "-scale", "30asec", "-niter", "0", "-weight", "natural",
    "-wgridder-accuracy", "1e-6", "-data-column", "DATA",
]  # fmt: skip


def make_ms(path, data=None):
    rng = np.random.default_rng(226)
    a1, a2 = np.triu_indices(NANT, 1)
    pairs = len(a1)
    nrow = pairs * NDUMP
    enu = rng.uniform(-400, 400, (NANT, 3)) * [1, 1, 0.01]
    uvw = []
    for h in np.linspace(-1.0, 1.0, NDUMP):
        d = enu[a2] - enu[a1]
        u = math.sin(h) * d[:, 0] + math.cos(h) * d[:, 1]
        v = (
            -math.sin(DEC) * math.cos(h) * d[:, 0]
            + math.sin(DEC) * math.sin(h) * d[:, 1]
        )
        uvw.append(np.stack([u, v, 0.01 * u], axis=1))
    uvw = np.concatenate(uvw)
    times = 5.06e9 + 600.0 * (np.arange(nrow) // pairs)
    freq = F0 + WIDTH * np.arange(NCHAN)
    if data is None:
        vis = rng.standard_normal((nrow, NCHAN)) + 1j * rng.standard_normal(
            (nrow, NCHAN)
        )
        data = np.stack([vis, vis], axis=-1)
    desc = [
        tables.makearrcoldesc("DATA", 0j, shape=[NCHAN, 2], valuetype="complex"),
        tables.makearrcoldesc("FLAG", False, shape=[NCHAN, 2]),
        tables.makearrcoldesc("WEIGHT", 0.0, shape=[2], valuetype="float"),
        tables.makearrcoldesc("SIGMA", 0.0, shape=[2], valuetype="float"),
    ]
    t = tables.default_ms(str(path), desc)
    t.addrows(nrow)
    t.putcol("UVW", uvw)
    t.putcol("ANTENNA1", np.tile(a1, NDUMP).astype(np.int32))
    t.putcol("ANTENNA2", np.tile(a2, NDUMP).astype(np.int32))
    t.putcol("TIME", times)
    t.putcol("TIME_CENTROID", times)
    t.putcol("INTERVAL", np.full(nrow, 600.0))
    t.putcol("EXPOSURE", np.full(nrow, 600.0))
    t.putcol("DATA", data.astype(np.complex64))
    t.putcol("FLAG", np.zeros((nrow, NCHAN, 2), bool))
    t.putcol("WEIGHT", np.ones((nrow, 2), np.float32))
    t.putcol("SIGMA", np.ones((nrow, 2), np.float32))
    t.close()

    def sub(name, n):
        s = tables.table(str(Path(path) / name), readonly=False)
        s.addrows(n)
        return s

    with sub("ANTENNA", NANT) as s:
        s.putcol("NAME", np.array([f"m{i:03d}" for i in range(NANT)]))
        s.putcol("POSITION", CENTRE + enu)
        s.putcol("DISH_DIAMETER", np.full(NANT, 13.5))
    with sub("SPECTRAL_WINDOW", 1) as s:
        s.putcell("CHAN_FREQ", 0, freq)
        for col in ("CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"):
            s.putcell(col, 0, np.full(NCHAN, WIDTH))
        s.putcol("REF_FREQUENCY", np.array([F0]))
        s.putcol("NUM_CHAN", np.array([NCHAN], np.int32))
        s.putcol("TOTAL_BANDWIDTH", np.array([WIDTH * NCHAN]))
        s.putcol("MEAS_FREQ_REF", np.array([5], np.int32))
    with sub("POLARIZATION", 1) as s:
        s.putcol("NUM_CORR", np.array([2], np.int32))
        s.putcell("CORR_TYPE", 0, np.array([9, 12], np.int32))
        s.putcell("CORR_PRODUCT", 0, np.array([[0, 0], [1, 1]], np.int32))
    with sub("DATA_DESCRIPTION", 1) as s:
        s.putcol("SPECTRAL_WINDOW_ID", np.array([0], np.int32))
        s.putcol("POLARIZATION_ID", np.array([0], np.int32))
    with sub("FIELD", 1) as s:
        for col in ("DELAY_DIR", "PHASE_DIR", "REFERENCE_DIR"):
            s.putcell(col, 0, np.array([[RA, DEC]]))
        s.putcol("NAME", np.array(["F"]))
    return Path(path), freq, nrow


def write_factors(path, k, frame=b"BARY    "):
    with open(path, "wb") as f:
        f.write(line_regrid.DOPPLER_MAGIC)
        f.write(np.uint64(len(k)).astype("<u8").tobytes())
        f.write(frame)
        f.write(np.asarray(k, "<f8").tobytes())
    return path


def run(prefix, ms, extra):
    return gemclean.main(["-name", str(prefix), *IMAGE, *extra, str(ms)])


def dirty(prefix, n):
    from astropy.io import fits

    return np.stack(
        [fits.getdata(f"{prefix}-{j:04d}-dirty.fits")[0, 0] for j in range(n)]
    )


def doppler(side, start, width, n, mode):
    return [
        "-doppler-factors", str(side), "-doppler-grid", repr(start), repr(width),
        str(n), "-doppler-mode", mode, "-no-update-model-required",
    ]  # fmt: skip


def test_unit_factors_equal_plain_channels(tmp_path):
    ms, freq, nrow = make_ms(tmp_path / "a.ms")
    side = write_factors(tmp_path / "k.bin", np.ones(nrow))
    assert run(tmp_path / "plain", ms, ["-channels-out", str(NCHAN)]) == 0
    want = dirty(tmp_path / "plain", NCHAN)
    for mode in ("bin", "split"):
        prefix = tmp_path / mode
        assert run(prefix, ms, doppler(side, float(freq[0]), WIDTH, NCHAN, mode)) == 0
        np.testing.assert_array_equal(dirty(prefix, NCHAN), want)
        report = json.loads(Path(f"{prefix}-report.json").read_text())
        assert report["doppler"]["mode"] == mode
        assert report["doppler"]["frame"] == "BARY"
        from astropy.io import fits

        assert fits.getheader(f"{prefix}-0000-dirty.fits")["SPECSYS"] == "BARYCENT"


def test_a_grid_one_channel_up_takes_the_next_input_channel(tmp_path):
    # k = 1 and a grid starting one channel above f0: output channel j holds
    # input channel j + 1 (input channel 0 is below the grid).
    ms, freq, nrow = make_ms(tmp_path / "a.ms")
    side = write_factors(tmp_path / "k.bin", np.ones(nrow))
    assert run(tmp_path / "plain", ms, ["-channels-out", str(NCHAN)]) == 0
    want = dirty(tmp_path / "plain", NCHAN)
    prefix = tmp_path / "up"
    start = float(freq[1])
    assert run(prefix, ms, doppler(side, start, WIDTH, NCHAN - 1, "bin")) == 0
    got = dirty(prefix, NCHAN - 1)
    np.testing.assert_allclose(got, want[1:], rtol=0, atol=1e-6 * np.abs(want).max())


def test_factor_sidecar_holds_row_factors(tmp_path):
    ms, _, nrow = make_ms(tmp_path / "a.ms")
    out = tmp_path / "k.bin"
    summary = line_regrid.write_doppler_factors(str(ms), out, "LSRK")
    raw = out.read_bytes()
    assert raw[:8] == b"RANGDPF1"
    assert int.from_bytes(raw[8:16], "little") == nrow
    assert raw[16:24] == b"LSRK    "
    k = np.frombuffer(raw[24:], "<f8")
    np.testing.assert_array_equal(k, line_regrid.row_factors(str(ms), "LSRK"))
    assert summary["grid"]["width_hz"] > 0 and summary["grid"]["nchan"] >= 1
    assert summary["gemclean"].startswith(f"-doppler-factors {out} -doppler-grid ")


@pytest.mark.parametrize(
    "extra, message",
    [
        (["-channels-out", "4"], "-channels-out"),
        (["-average-channels", "2"], "-average-channels"),
        (["-pol", "Q"], "-pol"),
    ],
)
def test_refused_combinations(tmp_path, capfd, extra, message):
    ms, freq, nrow = make_ms(tmp_path / "a.ms")
    side = write_factors(tmp_path / "k.bin", np.ones(nrow))
    args = doppler(side, float(freq[0]), WIDTH, NCHAN, "bin") + extra
    assert run(tmp_path / "x", ms, args) == 2
    assert message in capfd.readouterr().err


def test_model_update_and_missing_parts_are_refused(tmp_path, capfd):
    ms, freq, nrow = make_ms(tmp_path / "a.ms")
    side = write_factors(tmp_path / "k.bin", np.ones(nrow))
    grid = ["-doppler-grid", repr(float(freq[0])), repr(WIDTH), str(NCHAN)]
    assert run(tmp_path / "x", ms, ["-doppler-factors", str(side), *grid]) == 2
    assert "-no-update-model-required" in capfd.readouterr().err
    assert run(tmp_path / "x", ms, grid + ["-no-update-model-required"]) == 2
    assert "-doppler-grid needs -doppler-factors" in capfd.readouterr().err
    short = write_factors(tmp_path / "short.bin", np.ones(nrow - 1))
    args = doppler(short, float(freq[0]), WIDTH, NCHAN, "bin")
    assert run(tmp_path / "x", ms, args) == 2
    assert "rows" in capfd.readouterr().err
