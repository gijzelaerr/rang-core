# SPDX-License-Identifier: MIT
"""Issue #262: `rang-core ingest`, an MVF archive into an MS with rang's
writer. The katdal tests skip without the `[meerkat]` extra; the mvftoms
comparison also needs python-casacore (for mvftoms.py itself)."""

import importlib.util
import subprocess
import sys

import numpy as np
import pytest
from rang import core_ms, meerkat, split
from rang.core_cli import main

MAIN = (
    "ANTENNA1", "ANTENNA2", "TIME", "TIME_CENTROID", "INTERVAL", "EXPOSURE", "UVW",
    "DATA", "FLAG", "WEIGHT_SPECTRUM", "SIGMA_SPECTRUM", "WEIGHT", "SIGMA",
    "SCAN_NUMBER", "FIELD_ID", "STATE_ID", "FLAG_ROW", "DATA_DESC_ID",
    "OBSERVATION_ID", "ARRAY_ID", "PROCESSOR_ID", "FEED1", "FEED2",
)  # fmt: skip
SUBTABLES = {
    "ANTENNA": ("NAME", "STATION", "POSITION", "DISH_DIAMETER", "MOUNT", "TYPE"),
    "FEED": ("ANTENNA_ID", "BEAM_ID", "RECEPTOR_ANGLE", "POLARIZATION_TYPE"),
    "SPECTRAL_WINDOW": ("CHAN_FREQ", "CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION",
                        "REF_FREQUENCY", "NUM_CHAN", "TOTAL_BANDWIDTH", "NAME"),
    "POLARIZATION": ("CORR_TYPE", "CORR_PRODUCT", "NUM_CORR"),
    "FIELD": ("NAME", "PHASE_DIR", "DELAY_DIR", "REFERENCE_DIR", "TIME", "CODE"),
    "SOURCE": ("NAME", "DIRECTION", "TIME", "SOURCE_ID"),
    "STATE": ("OBS_MODE", "SIG", "REF"),
    "OBSERVATION": ("TELESCOPE_NAME", "OBSERVER", "PROJECT", "TIME_RANGE"),
}  # fmt: skip


@pytest.fixture(scope="module")
def archive(tmp_path_factory):
    pytest.importorskip("katdal", reason="needs the [meerkat] extra")
    root = tmp_path_factory.mktemp("mvf")
    return meerkat.write_synthetic_mvf(
        root, n_ants=4, n_dumps=12, n_chans=24, dump_chunk=4, chan_chunk=8
    )


def read(ms, names, sub=None):
    path = ms if sub is None else ms / sub
    with core_ms.open_table(str(path)) as t:
        return {n: t.getcol(n) for n in names}


def test_ingest_equals_the_loader(archive, tmp_path):
    out = tmp_path / "x.ms"
    main(["ingest", archive["rdb"], str(out), "--quack", "0"])
    got = read(out, MAIN)
    rows = meerkat.open_mvf(archive["rdb"]).select(autos=True).read()
    for name in ("ANTENNA1", "ANTENNA2", "TIME", "UVW", "DATA", "FLAG", "WEIGHT_SPECTRUM",
                 "SCAN_NUMBER", "FIELD_ID"):  # fmt: skip
        assert np.array_equal(got[name], rows[name]), name
    ws = got["WEIGHT_SPECTRUM"]
    assert np.array_equal(got["WEIGHT"], ws.mean(1))
    assert not got["FLAG_ROW"].any()
    assert np.all(got["PROCESSOR_ID"] == -1)
    sub = read(out, ("NAME",), "FIELD")["NAME"].tolist()
    assert sub == ["J1939-6342", "J1331+3030"]
    modes = read(out, ("OBS_MODE",), "STATE")["OBS_MODE"].tolist()
    assert modes == ["UNKNOWN", "CALIBRATE_BANDPASS,CALIBRATE_FLUX",
                     "CALIBRATE_PHASE,CALIBRATE_AMPLI"]  # fmt: skip
    assert set(got["STATE_ID"].tolist()) == {1, 2}
    freq = read(out, ("CHAN_FREQ",), "SPECTRAL_WINDOW")["CHAN_FREQ"][0]
    assert np.array_equal(freq, meerkat.open_mvf(archive["rdb"]).dataset.channel_freqs)


def test_selection_and_refusals(archive, tmp_path, capsys):
    out = tmp_path / "t.ms"
    main(["ingest", archive["rdb"], str(out), "--targets", "J1331+3030",
          "--channels", "4:20", "--no-auto"])  # fmt: skip
    got = read(out, ("FIELD_ID", "ANTENNA1", "ANTENNA2", "DATA"))
    assert set(got["FIELD_ID"].tolist()) == {0}
    assert (got["ANTENNA1"] != got["ANTENNA2"]).all()
    assert got["DATA"].shape[1] == 16
    assert read(out, ("NAME",), "FIELD")["NAME"].tolist() == ["J1331+3030"]
    lean = tmp_path / "lean.ms"
    main(["ingest", archive["rdb"], str(lean), "--no-sigma-spectrum",
          "--flags", "static,cam"])  # fmt: skip
    with core_ms.open_table(str(lean)) as t:
        assert "SIGMA_SPECTRUM" not in t.colnames()
        flag = t.getcol("FLAG")
    bits = meerkat.open_mvf(archive["rdb"]).select(autos=True).read()["FLAG_BITS"]
    assert np.array_equal(flag, (bits & 0b110) != 0)
    with pytest.raises(SystemExit) as exc:
        main(["ingest", archive["rdb"], str(out)])
    assert exc.value.code == 2
    assert "exists" in capsys.readouterr().err


def test_averaging_equals_ingest_then_split(archive, tmp_path):
    dump = float(meerkat.open_mvf(archive["rdb"]).dataset.dump_period)
    main(["ingest", archive["rdb"], str(tmp_path / "a.ms"), "--chanbin", "5",
          "--timebin", str(2 * dump)])  # fmt: skip
    main(["ingest", archive["rdb"], str(tmp_path / "n.ms")])
    split.split(tmp_path / "n.ms", tmp_path / "s.ms", chanbin=5, timebin=2 * dump)
    names = [n for n in MAIN if n != "SIGMA_SPECTRUM"]
    a, s = read(tmp_path / "a.ms", names), read(tmp_path / "s.ms", names)
    for name in names:
        assert np.array_equal(a[name], s[name]), name
    sub = ("CHAN_FREQ", "CHAN_WIDTH", "NUM_CHAN")
    a = read(tmp_path / "a.ms", sub, "SPECTRAL_WINDOW")
    s = read(tmp_path / "s.ms", sub, "SPECTRAL_WINDOW")
    for name in sub:
        assert np.allclose(a[name], s[name]), name


@pytest.mark.skipif(
    importlib.util.find_spec("casacore") is None
    or importlib.util.find_spec("katdal") is None,
    reason="mvftoms needs the [meerkat] extra and python-casacore",
)
@pytest.mark.parametrize(
    ("ours", "theirs"),
    [
        ([], []),
        (["--no-auto"], ["--no-auto"]),
        (["--antennas", "m001,m003", "--channels", "2:18"],
         ["--ant", "m001", "--ant", "m003", "--channel-range", "2,17"]),
        (["--targets", "J1331+3030"], ["--target", "J1331+3030"]),
        (["--flags", "static,cam,data_lost"], ["--flags", "static,cam,data_lost"]),
    ],
)  # fmt: skip
def test_ingest_equals_mvftoms(archive, tmp_path, ours, theirs):
    """Column for column, rows matched by (TIME, ANTENNA1, ANTENNA2); the
    known differences are row order and FLAG_CATEGORY (rang.ingest)."""
    theirs_ms, ours_ms = tmp_path / "mvftoms.ms", tmp_path / "rang.ms"
    subprocess.run(
        [sys.executable, "-m", "katdal.scripts.mvftoms", "-f", *theirs,
         "-o", str(theirs_ms), archive["rdb"]],
        check=True, capture_output=True,
    )  # fmt: skip
    main(["ingest", archive["rdb"], str(ours_ms), *ours])
    a, b = read(theirs_ms, MAIN), read(ours_ms, MAIN)
    ka = list(zip(a["TIME"], a["ANTENNA1"], a["ANTENNA2"]))
    kb = {k: n for n, k in enumerate(zip(b["TIME"], b["ANTENNA1"], b["ANTENNA2"]))}
    order = [kb[k] for k in ka]
    assert len(order) == len(kb)
    for name in MAIN:
        assert np.array_equal(a[name], b[name][order], equal_nan=name != "FLAG"), name
    for sub, names in SUBTABLES.items():
        x, y = read(theirs_ms, names, sub), read(ours_ms, names, sub)
        for name in names:
            assert np.array_equal(x[name], y[name]), f"{sub}.{name}"
