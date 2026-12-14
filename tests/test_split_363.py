# SPDX-License-Identifier: MIT
"""Issue #363: `rang-core split`, against a reference written loop by loop."""

import subprocess
import sys

import numpy as np
import pytest
from rang import core_ms, core_ms_write, split
from rang.core_cli import main


@pytest.fixture(scope="module")
def a1(tmp_path_factory):
    # A fresh process, as tests/test_a1_simtruth.py: the generator forks a
    # pool, and a fork from a threaded pytest-xdist worker can hang on Linux.
    out = tmp_path_factory.mktemp("a1")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "rang.simtruth_ms",
            "generate",
            "small",
            str(out),
            "--workers",
            "1",
        ],
        check=True,
        capture_output=True,
        timeout=600,
    )
    ms = out / "a1-small.ms"
    # flags and uneven weights, so the averaging rule is exercised
    with core_ms_write.open_table(str(ms), readonly=False) as t:
        rng = np.random.default_rng(363)
        flag = t.getcol("FLAG")
        flag |= rng.random(flag.shape) < 0.3
        flag[:5, :8] = True  # whole bins flagged
        t.putcol("FLAG", flag)
        ws = t.getcol("WEIGHT_SPECTRUM")
        t.putcol(
            "WEIGHT_SPECTRUM", (ws * rng.uniform(0.5, 2.0, ws.shape)).astype(ws.dtype)
        )
    return ms


def cols(ms, *names):
    with core_ms.open_table(str(ms)) as t:
        return {n: t.getcol(n) for n in names}


def reference_cell(d, f, w):
    """The rule for one output cell from its samples (1-D arrays)."""
    good = ~f
    if good.any():
        wg = w[good]
        mean = (wg * d[good]).sum() / wg.sum() if wg.sum() > 0 else d[good].mean()
        return mean, False, wg.sum()
    return ((w * d).sum() / w.sum() if w.sum() > 0 else d.mean()), True, w.sum()


def test_no_averaging_copies_the_selected_rows(a1, tmp_path):
    out = tmp_path / "t.ms"
    main(["split", str(a1), str(out), "--field", "SIM-TARGET"])
    names = ("DATA", "FLAG", "WEIGHT", "SIGMA", "WEIGHT_SPECTRUM", "TIME", "UVW",
             "ANTENNA1", "ANTENNA2", "SCAN_NUMBER")  # fmt: skip
    src, dst = cols(a1, "FIELD_ID", *names), cols(out, "FIELD_ID", *names)
    rows = src["FIELD_ID"] == 3
    for n in names:
        assert np.array_equal(src[n][rows], dst[n]), n
    with core_ms.open_table(str(out / "FIELD")) as t:
        assert len(t.getcol("NAME")) == 4  # not reindexed


@pytest.mark.parametrize("chanbin", [4, 5])
def test_channel_averaging_follows_the_rule(a1, tmp_path, chanbin):
    out = tmp_path / "c.ms"
    summary = split.split(a1, out, chanbin=chanbin)
    src = cols(a1, "DATA", "FLAG", "WEIGHT_SPECTRUM")
    dst = cols(out, "DATA", "FLAG", "WEIGHT_SPECTRUM", "WEIGHT", "SIGMA")
    starts = np.arange(0, 64, chanbin)
    assert summary["channels_out"] == len(starts) == dst["DATA"].shape[1]
    for row in (0, 1, 2, 3, 4, 777, 12479):
        for k, c0 in enumerate(starts):
            for corr in range(4):
                sl = slice(c0, c0 + chanbin)
                d, f, w = reference_cell(
                    src["DATA"][row, sl, corr].astype(np.complex128),
                    src["FLAG"][row, sl, corr],
                    src["WEIGHT_SPECTRUM"][row, sl, corr].astype(np.float64),
                )
                assert dst["DATA"][row, k, corr] == pytest.approx(d, rel=1e-6)
                assert dst["FLAG"][row, k, corr] == f
                assert dst["WEIGHT_SPECTRUM"][row, k, corr] == pytest.approx(
                    w, rel=1e-6
                )
    ws, fl = dst["WEIGHT_SPECTRUM"][0], dst["FLAG"][0]
    for corr in range(4):
        good = ~fl[:, corr]
        expect = ws[good, corr].mean() if good.any() else ws[:, corr].mean()
        assert dst["WEIGHT"][0, corr] == pytest.approx(expect, rel=1e-6)
        assert dst["SIGMA"][0, corr] == pytest.approx(expect**-0.5, rel=1e-6)
    with core_ms.open_table(str(a1 / "SPECTRAL_WINDOW")) as t:
        freq, width = t.getcol("CHAN_FREQ")[0], t.getcol("CHAN_WIDTH")[0]
    with core_ms.open_table(str(out / "SPECTRAL_WINDOW")) as t:
        assert t.getcol("NUM_CHAN")[0] == len(starts)
        assert np.allclose(
            t.getcol("CHAN_FREQ")[0], [freq[s : s + chanbin].mean() for s in starts]
        )
        assert np.allclose(
            t.getcol("CHAN_WIDTH")[0], [width[s : s + chanbin].sum() for s in starts]
        )


def test_time_averaging_within_scans(a1, tmp_path):
    out = tmp_path / "t.ms"
    split.split(a1, out, timebin=16.0, chanbin=8)
    src = cols(a1, "DATA", "FLAG", "WEIGHT_SPECTRUM", "TIME", "INTERVAL", "SCAN_NUMBER",
               "ANTENNA1", "ANTENNA2", "EXPOSURE")  # fmt: skip
    dst = cols(out, "DATA", "FLAG", "WEIGHT_SPECTRUM", "TIME", "INTERVAL", "SCAN_NUMBER",
               "ANTENNA1", "ANTENNA2", "EXPOSURE")  # fmt: skip
    # scans of 2, 4, 6, 8 integrations of 8 s: every bin holds two
    assert len(dst["TIME"]) == len(src["TIME"]) // 2
    assert np.all(np.diff(dst["TIME"]) >= 0)  # time-ordered
    a, b = 3, 9  # one baseline
    sel = np.flatnonzero(
        (src["ANTENNA1"] == a) & (src["ANTENNA2"] == b) & (src["SCAN_NUMBER"] == 1)
    )
    out_rows = np.flatnonzero(
        (dst["ANTENNA1"] == a) & (dst["ANTENNA2"] == b) & (dst["SCAN_NUMBER"] == 1)
    )
    assert len(sel) == 2 * len(out_rows)
    for k, orow in enumerate(out_rows):
        pair = sel[2 * k : 2 * k + 2]
        lo = (src["TIME"][pair] - src["INTERVAL"][pair] / 2).min()
        hi = (src["TIME"][pair] + src["INTERVAL"][pair] / 2).max()
        assert dst["TIME"][orow] == pytest.approx((lo + hi) / 2)
        assert dst["INTERVAL"][orow] == pytest.approx(hi - lo)
        assert dst["EXPOSURE"][orow] == pytest.approx(src["EXPOSURE"][pair].sum())
        for c in range(8):
            for corr in range(4):
                sl = slice(8 * c, 8 * c + 8)
                d, f, w = reference_cell(
                    src["DATA"][pair, sl, corr].ravel().astype(np.complex128),
                    src["FLAG"][pair, sl, corr].ravel(),
                    src["WEIGHT_SPECTRUM"][pair, sl, corr].ravel().astype(np.float64),
                )
                assert dst["DATA"][orow, c, corr] == pytest.approx(d, rel=1e-6)
                assert dst["FLAG"][orow, c, corr] == f
                assert dst["WEIGHT_SPECTRUM"][orow, c, corr] == pytest.approx(
                    w, rel=1e-6
                )


def test_blocks_do_not_change_the_result(a1, tmp_path, monkeypatch):
    split.split(a1, tmp_path / "one.ms", chanbin=4, timebin=16.0)
    monkeypatch.setattr(split, "BLOCK_BYTES", 64 * 4 * 21 * 7)  # 7 rows a block
    split.split(a1, tmp_path / "many.ms", chanbin=4, timebin=16.0)
    names = ("DATA", "FLAG", "WEIGHT_SPECTRUM", "WEIGHT", "TIME", "UVW", "ANTENNA1")
    one, many = cols(tmp_path / "one.ms", *names), cols(tmp_path / "many.ms", *names)
    for n in names:
        assert np.array_equal(one[n], many[n]), n


def test_the_chain_runs_on_a_split(a1, tmp_path):
    from rang import core_pipeline

    out = tmp_path / "s.ms"
    split.split(a1, out, chanbin=4)
    from pathlib import Path

    config = (
        Path(__file__).resolve().parents[1] / "examples" / "ms-to-image" / "config.yaml"
    )
    core_pipeline.check_config(str(config), str(out), [])


def test_refusals(a1, tmp_path, capsys):
    out = tmp_path / "x.ms"
    out.mkdir()
    for argv, text in (
        ([str(a1), str(out)], "exists"),
        ([str(a1), str(tmp_path / "y.ms"), "--field", "NOPE"], "no such field"),
        (
            [str(a1), str(tmp_path / "y.ms"), "--datacolumn", "corrected"],
            "no CORRECTED_DATA",
        ),
        ([str(a1), str(tmp_path / "y.ms"), "--scan", "999"], "no rows"),
    ):
        with pytest.raises(SystemExit) as exc:
            main(["split", *argv])
        assert exc.value.code == 2
        assert text in capsys.readouterr().err
    assert not (tmp_path / "y.ms").exists()
