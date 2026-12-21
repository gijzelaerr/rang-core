# SPDX-License-Identifier: MIT
"""Issue #395: `snel sdp-cal` writes SDP's `sdp.cal` K, B, G solutions
as CASA tables; applied by snelkat they reproduce katdal 0.24's own
`applycal` on a synthetic MVFv4 archive with a `cal` stream (split B,
flux-scaled G, an invalid bandpass channel, a cal channelisation coarser
than the data's). Skipped without the `[meerkat]` extra."""

import json

import numpy as np
import pytest
from snel import applycal, core_ms, meerkat, sdp_cal
from snel.core_cli import main
from snel.formats import caltable

NA, NCH, NCAL = 4, 24, 12


def _spec():
    rng = np.random.default_rng(395)

    def cg(*shape):
        amp = rng.uniform(0.5, 2.0, shape)
        return (amp * np.exp(1j * rng.uniform(-3, 3, shape))).astype(np.complex64)

    b0 = cg(NCAL // 2, 2, NA)
    b0[2, 1, 3] = np.nan  # one invalid cal channel: katdal bridges it
    return {
        "n_chans": NCAL,
        "products": {
            "K": [(1, rng.normal(0, 2e-9, (2, NA)))],
            "B0": [(1, b0), (7, cg(NCAL // 2, 2, NA))],
            "B1": [(1, cg(NCAL // 2, 2, NA)), (7, cg(NCAL // 2, 2, NA))],
            "G": [(1, cg(2, NA)), (5, cg(2, NA)), (9, cg(2, NA))],
        },
        "measured_flux": {"J1331+3030": 14.9},
    }


@pytest.fixture(scope="module")
def archive(tmp_path_factory):
    pytest.importorskip("katdal", reason="needs the [meerkat] extra")
    root = tmp_path_factory.mktemp("mvf395")
    fx = meerkat.write_synthetic_mvf(
        root, n_ants=NA, n_dumps=12, n_chans=NCH, dump_chunk=4, chan_chunk=8,
        cal_products=_spec(), drop_chunk=False,
    )  # fmt: skip
    ms = root / "x.ms"
    main(["ingest", fx["rdb"], str(ms), "--quack", "0"])
    return fx, ms


def _read(ms, cols):
    with core_ms.open_table(str(ms)) as t:
        return {c: t.getcol(c) for c in cols}


def test_the_tables_reproduce_katdal_applycal(archive, tmp_path):
    fx, ms = archive
    out = tmp_path / "sdp"
    assert main(["sdp-cal", fx["rdb"], str(ms), str(out)]) == 0
    summary = json.loads((tmp_path / "sdp.json").read_text(encoding="utf-8"))
    assert summary["products"] == ["B", "G", "K"]
    assert summary["G_solutions"] == 3 and summary["G_channels"] == 1
    # katdal holds the first K and B back to dump 0; B changes at dump 7:
    # spans 0-6 and 7-11, a row at each end.
    assert summary["KB_rows_per_antenna"] == 4
    assert len(summary["K_ns"]) == NA
    kb = caltable.read(tmp_path / "sdp.KB")
    g = caltable.read(tmp_path / "sdp.G")
    assert kb.vis_cal == "B Jones" and g.vis_cal == "G Jones"
    assert kb.params.shape[1:] == (NCH, 2)
    applycal.applycal(ms, [kb, g], interp=["linear", "linear"])
    got = _read(ms, ("CORRECTED_DATA", "FLAG", "ANTENNA1", "ANTENNA2", "TIME"))
    ref = meerkat.open_mvf(fx["rdb"], applycal="l1").select(autos=True).read()
    for c in ("ANTENNA1", "ANTENNA2", "TIME"):
        assert np.array_equal(got[c], ref[c]), c
    ok = ~got["FLAG"] & ~ref["FLAG"]
    assert ok.sum() > 3000
    den = np.abs(ref["DATA"][ok])
    rel = np.abs(got["CORRECTED_DATA"][ok] - ref["DATA"][ok]) / den
    assert np.median(rel) < 1e-6 and rel.max() < 1e-5
    # Flags: snelkat's are a subset of katdal's; the rest are the channels
    # katdal flags (POSTPROC) and a 'linear' table bridges, listed.
    assert not (got["FLAG"] & ~ref["FLAG"]).any()
    extra = np.unique(np.nonzero(~got["FLAG"] & ref["FLAG"])[1])
    listed = {c for chans in summary["KB_flagged_channels"].values() for c in chans}
    assert set(extra.tolist()) <= listed


def test_refusals(archive, tmp_path):
    fx, ms = archive
    avg = tmp_path / "avg.ms"
    main(["ingest", fx["rdb"], str(avg), "--chanbin", "2"])
    with pytest.raises(SystemExit, match="not the archive's"):
        main(["sdp-cal", fx["rdb"], str(avg), str(tmp_path / "a")])
    with pytest.raises(SystemExit, match="products"):
        main(["sdp-cal", fx["rdb"], str(ms), str(tmp_path / "b"), "--products", "X"])
    main(["sdp-cal", fx["rdb"], str(ms), str(tmp_path / "c"), "--products", "G"])
    assert (tmp_path / "c.G").is_dir() and not (tmp_path / "c.KB").exists()
    with pytest.raises(SystemExit, match="exists"):
        main(["sdp-cal", fx["rdb"], str(ms), str(tmp_path / "c"), "--products", "G"])
    plain = meerkat.write_synthetic_mvf(tmp_path / "plain", n_ants=NA, n_dumps=12,
                                        n_chans=NCH, drop_chunk=False)  # fmt: skip
    with pytest.raises(SystemExit, match="no l1 calibration products"):
        main(["sdp-cal", plain["rdb"], str(ms), str(tmp_path / "d")])


def test_a_channel_subset_maps_to_the_archive(archive, tmp_path):
    fx, _ = archive
    sub = tmp_path / "sub.ms"
    main(["ingest", fx["rdb"], str(sub), "--channels", "4:20", "--quack", "0"])
    tables, _ = sdp_cal.solutions(sdp_cal.open_source(fx["rdb"]), sub)
    full, _ = sdp_cal.solutions(sdp_cal.open_source(fx["rdb"]), archive[1])
    assert np.array_equal(tables["KB"].params, full["KB"].params[:, 4:20])
    assert np.array_equal(tables["G"].params, full["G"].params)


def test_open_source_normalises_windows_drive_paths(monkeypatch):
    # katdal 0.24 reads "C:\\..." as a URL with scheme "c" (glacier, #395).
    import sys
    import types

    seen = []
    monkeypatch.setitem(sys.modules, "katdal", types.SimpleNamespace(open=seen.append))
    sdp_cal.open_source(r"C:\d\1_sdp_l0.rdb")
    sdp_cal.open_source("/d/1_sdp_l0.rdb")
    assert seen == [r"file:C:\d\1_sdp_l0.rdb", "/d/1_sdp_l0.rdb"]
