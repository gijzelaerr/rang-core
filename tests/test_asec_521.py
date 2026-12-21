# SPDX-License-Identifier: MIT
"""Issue #521 (research/results/asec-521/README.md): an A step's flagger fed
from `applycal`'s chunks (`cal_chain.FlagAhead`) gives the flags, the
column, the summaries and the MS files of main's path (apply, then read the
column back and flag the groups one after the other), whatever the chunk
size, the number of worker threads, the selection and the memory allowance;
a group it cannot hold is read and flagged as before; the chain is the same
with `SNEL_FLAG_AHEAD` on and off."""

import hashlib
import shutil
import threading
from pathlib import Path

import numpy as np
import pytest
from snel import (
    applycal,
    cal_chain,
    core,
    core_chunks,
    core_flag,
    core_ms,
    core_ms_write,
    core_profile,
    core_writeback,
)
from test_c2e_calibrate import calibrator_ms, reference_terms
from test_c6w_polwire import _with_feed
from test_cal_concurrent import _terms
from test_w2_commands import STRATEGY

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

STRATEGIES = core_flag.parse_strategy(STRATEGY)


def main_flag_corrected(
    ms,
    fields,
    strategies,
    *,
    masks=None,
    scan=None,
    column="CORRECTED_DATA",
    chunk_rows=None,
    flag_backup=core_writeback.DEFAULT_BACKUP,
    stage="calibrate",
    max_rows=None,
):
    """`cal_chain.flag_corrected` of main a2abba07, word for word: the
    reference."""
    ms = Path(ms)
    lay = core_writeback.layout(ms)
    with core_ms.open_table(ms / "ANTENNA") as t:
        positions = np.asarray(t.getcol("POSITION"), np.float64)
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        chan_freq = np.asarray(t.getcol("CHAN_FREQ", 0, 1)[0], np.float64)
        chan_width = np.asarray(t.getcol("CHAN_WIDTH", 0, 1)[0], np.float64)
    corr = np.asarray(lay["corr_type"], np.int32)
    cells = int(np.prod(lay["cell"]))
    names = ("FIELD_ID", "DATA_DESC_ID", "SCAN_NUMBER", "ANTENNA1", "ANTENNA2", "TIME")
    groups, blocks = [], []
    total_before = total_after = 0
    with core_writeback.WriteBack(
        ms, flag_backup=flag_backup, stage=stage, chunk_rows=chunk_rows
    ) as w:
        spans = list(w.chunks(chunk_rows))
        meta = {k: np.concatenate([w.read(k, s, n) for s, n in spans]) for k in names}
        keep = np.isin(meta["FIELD_ID"], list(fields))
        if scan is not None:
            keep &= np.isin(meta["SCAN_NUMBER"], [int(s) for s in np.atleast_1d(scan)])
        rows = np.flatnonzero(keep)
        key = np.stack(
            [
                meta["FIELD_ID"][rows],
                meta["DATA_DESC_ID"][rows],
                meta["SCAN_NUMBER"][rows],
            ],
            axis=1,
        )
        uniq, inverse = (
            np.unique(key, axis=0, return_inverse=True)
            if len(rows)
            else (np.zeros((0, 3), int), np.zeros(0, int))
        )
        inverse = np.asarray(inverse).reshape(-1)
        for i, (fid, ddid, sc) in enumerate(uniq):
            idx = rows[inverse == i]
            time_grid = None
            if max_rows is None or len(idx) <= max_rows:
                parts = [idx]
            else:
                time_grid = np.unique(meta["TIME"][idx])
                ubl = core_flag.unique_baselines(
                    meta["ANTENNA1"][idx], meta["ANTENNA2"][idx]
                )
                lookup = {(int(a), int(b)): k for k, (a, b) in enumerate(ubl)}
                bl = np.array(
                    [
                        lookup[(int(a), int(b))]
                        for a, b in zip(meta["ANTENNA1"][idx], meta["ANTENNA2"][idx])
                    ],
                    np.int64,
                )
                parts = [
                    idx[np.isin(bl, chosen)]
                    for chosen in core_chunks.baseline_blocks(bl, len(ubl), max_rows)
                ]
            before = after = 0
            for block in parts:
                data = core_chunks.read_rows(w, column, block)
                flag = np.asarray(core_chunks.read_rows(w, "FLAG", block), bool)
                result = core_flag.flag_rows(
                    data,
                    flag,
                    meta["ANTENNA1"][block],
                    meta["ANTENNA2"][block],
                    meta["TIME"][block],
                    positions,
                    chan_freq,
                    chan_width,
                    corr,
                    strategies,
                    masks=masks,
                    want_intensity=False,
                    want_stages=False,
                    time_grid=time_grid,
                )
                del data
                new = flag | result["flags"]
                before += int(flag.sum())
                after += int(new.sum())
                core_chunks.write_rows(w, "FLAG", block, new)
                del flag, new, result
            blocks.append(len(parts))
            total_before += before
            total_after += after
            groups.append(
                {
                    "field_id": int(fid),
                    "ddid": int(ddid),
                    "scan": int(sc),
                    "rows": len(idx),
                    "flagged_before": before / (len(idx) * cells),
                    "flagged_after": after / (len(idx) * cells),
                }
            )
    digest = hashlib.sha256()
    step = max(1, int(chunk_rows or len(rows) or 1))
    with core_ms.open_table(ms) as t:
        for b in range(0, len(rows), step):
            for start, n in core_chunks.runs(rows[b : b + step]):
                digest.update(
                    np.ascontiguousarray(t.getcol("FLAG", start, n)).tobytes()
                )
    n_cells = len(rows) * cells
    out = {
        "column": column,
        "fields": sorted(int(f) for f in fields),
        "rows": len(rows),
        "flagged_before": total_before / n_cells if len(rows) else 0.0,
        "flagged_after": total_after / n_cells if len(rows) else 0.0,
        "groups": groups,
        "flag_sha256": digest.hexdigest(),
    }
    if max_rows is not None:
        out["chunking"] = {"max_rows": int(max_rows), "blocks": blocks}
    return out


@pytest.fixture(scope="module")
def src(tmp_path_factory):
    """The calibrator MS with eight scans of 30 rows (five integrations of
    six baselines; scans 1 to 4 on field 0, 5 to 8 on field 1), some RFI for
    the flagger, and K and G tables of field 0."""
    root = tmp_path_factory.mktemp("asec521")
    ms = calibrator_ms(root / "x.ms")
    with core_ms_write.open_table(ms, readonly=False) as t:
        old = t.getcol("SCAN_NUMBER")
        scans = (1 + np.arange(len(old)) // 30).astype(old.dtype)
        t.putcol("SCAN_NUMBER", scans)
    # without the RFI, with FEED rows: for the chain
    _with_feed(Path(shutil.copytree(ms, root / "chain" / "x.ms")))
    with core_ms_write.open_table(ms, readonly=False) as t:
        data = t.getcol("DATA")
        rng = np.random.default_rng(521)
        hit = rng.random(data.shape[:2]) < 0.03
        data[hit] *= 40.0
        t.putcol("DATA", data)
    solved = Path(shutil.copytree(ms, root / "solve" / "x.ms"))
    k, g = reference_terms()[:2]
    cal_chain.run(solved, [k, g], out_dir=root / "tables", weight_column="WEIGHT")
    return ms, [root / "tables" / "K", root / "tables" / "G"]


def a_step(ms, tables, how, *, fields=(0,), scan=None, chunk_rows=None, max_rows=None,
           between=None, **ahead_kw):  # fmt: skip
    """The A step of `cal_chain.run` on `ms`: `how` is `main` (applycal,
    then main's `flag_corrected`), `off` (the branch's functions without a
    `FlagAhead`) or `ahead`. `between(ms)` runs after the apply. Returns the
    two summaries and the `FlagAhead`."""
    apply_kw = {
        "interp": ["linear"] * len(tables),
        "gainfield": ["0"] * len(tables),
        "calwt": [False],
        "field": list(fields),
        "applymode": "calflag",
        "column": "CORRECTED_DATA",
        "chunk_rows": chunk_rows,
        "stage": "calibrate",
        "scan": scan,
    }
    flag_kw = {
        "masks": [],
        "scan": scan,
        "chunk_rows": chunk_rows,
        "max_rows": max_rows,
    }
    ahead = None
    if how == "ahead":
        ahead = cal_chain.FlagAhead(
            ms, fields, STRATEGIES, masks=[], scan=scan, chunk_rows=chunk_rows,
            max_rows=max_rows, **ahead_kw,
        )  # fmt: skip
        if ahead.enabled:  # as `cal_chain.run`
            apply_kw.update(pass_rows=ahead.chunk_rows, tap=ahead.tap)
            flag_kw["ahead"] = ahead
    try:
        applied = applycal.applycal(ms, tables, **apply_kw)
        if between is not None:
            between(ms)
        flagger = main_flag_corrected if how == "main" else cal_chain.flag_corrected
        flagged = flagger(ms, list(fields), STRATEGIES, **flag_kw)
    finally:
        if ahead is not None:
            ahead.close()
    return applied, flagged, ahead


def same_ms(a, b):
    """Every column of the two main tables, every file of the two MSs
    (subtables too) and of their flag versions (the flag backup the step's
    first write-back saves) equal, the lock files and the journal apart."""
    with core_ms.open_table(a) as ta, core_ms.open_table(b) as tb:
        assert ta.colnames() == tb.colnames()
        for name in ta.colnames():
            try:
                x = ta.getcol(name)
            except OSError:  # a column without cells (FLAG_CATEGORY)
                with pytest.raises(OSError):
                    tb.getcol(name)
                continue
            y = tb.getcol(name)
            if x.dtype == object:
                assert x.tolist() == y.tolist(), name
            else:
                assert x.dtype == y.dtype and x.tobytes() == y.tobytes(), name
    fv_a = Path(a).with_name(Path(a).name + ".flagversions")
    fv_b = Path(b).with_name(Path(b).name + ".flagversions")
    assert fv_a.is_dir() and fv_b.is_dir()
    for root_a, root_b in ((Path(a), Path(b)), (fv_a, fv_b)):
        names = sorted(
            str(p.relative_to(root_a)) for p in root_a.rglob("*") if p.is_file()
        )
        assert names == sorted(
            str(p.relative_to(root_b)) for p in root_b.rglob("*") if p.is_file()
        )
        for f in names:
            if Path(f).name in ("table.lock", "snel-writeback.json"):
                continue  # the journal holds times and the process id
            assert (root_a / f).read_bytes() == (root_b / f).read_bytes(), f


def stable(summary, root):
    return repr(summary).replace(repr(str(root))[1:-1], "<arm>")


# 64 cells a row: a row in the flagger counts 2,048 bytes, a row of an apply
# chunk 4,096, a finished row's packed flags 2.
CASES = {
    "defaults": ({}, {}, 4, None),
    "three workers": ({}, {"workers": 3}, 4, None),
    "chunks of 7 rows": ({"chunk_rows": 7}, {}, 4, 7),
    "chunks of 64 rows": ({"chunk_rows": 64}, {"workers": 3}, 4, 64),
    "both fields": ({"fields": (0, 1), "chunk_rows": 50}, {}, 8, 50),
    "two scans": ({"scan": [2, 3], "chunk_rows": 11}, {}, 2, 11),
    "no scan": ({"scan": [77]}, {}, 0, None),
    # 60 rows of the flag stage: one group of 30 rows in the flagger, the
    # packed flags of the four and an apply chunk of up to 14 rows; `tap`
    # waits for the group before
    "memory for one group": ({"chunk_rows": 7, "max_rows": 60}, {"workers": 3}, 4, 7),
    # ... 35 rows: the apply's chunks are cut from 7 rows to 2
    "the apply's chunks cut": ({"chunk_rows": 7, "max_rows": 35}, {}, 4, 2),
    # ... 31 rows: nothing left for the apply, so the step runs as on main
    "memory for none": ({"chunk_rows": 7, "max_rows": 31}, {}, 0, 7),
    # a group of more rows than `max_rows` is flagged in baseline blocks
    "baseline blocks": ({"chunk_rows": 7, "max_rows": 13}, {}, 0, 7),
}


@pytest.mark.parametrize("case", list(CASES))
def test_flag_ahead_equals_mains_a_step(src, tmp_path, case):
    ms0, tables = src
    kw, ahead_kw, taken, chunk_rows = CASES[case]
    out = {}
    for how in ("main", "off", "ahead"):
        ms = Path(shutil.copytree(ms0, tmp_path / how / "x.ms"))
        extra = ahead_kw if how == "ahead" else {}
        applied, flagged, ahead = a_step(ms, tables, how, **kw, **extra)
        out[how] = (ms, stable((applied, flagged), tmp_path / how), ahead)
    for how in ("off", "ahead"):
        assert out[how][1] == out["main"][1], how
        same_ms(out["main"][0], out[how][0])
    assert out["ahead"][2].taken == taken
    assert out["ahead"][2].enabled == bool(taken)
    assert out["ahead"][2].chunk_rows == chunk_rows
    with core_ms.open_table(out["main"][0]) as t, core_ms.open_table(ms0) as t0:
        if taken:  # the flagger flagged something beyond the apply's flags
            assert t.getcol("FLAG").sum() > t0.getcol("FLAG").sum()
        assert "CORRECTED_DATA" in t.colnames()


def test_the_flag_calls_run_at_once_and_off_the_profile(src, tmp_path, monkeypatch):
    """Two groups are in the flagger together (the second call starts
    before the first returns), on worker threads, and the step's profile
    still adds up: no timer of the workers reaches it."""
    ms0, tables = src
    ms = Path(shutil.copytree(ms0, tmp_path / "x.ms"))
    kernel = core_flag.flag_rows_untimed
    gate, seen, lock = threading.Barrier(2, timeout=60), [], threading.Lock()

    def slow(*args, **kwargs):
        with lock:
            seen.append(threading.current_thread().name)
            first = len(seen) <= 2
        if first:
            gate.wait()  # passes only when two calls are in here together
        return kernel(*args, **kwargs)

    monkeypatch.setattr(core_flag, "flag_rows_untimed", slow)
    with core_profile.profile() as prof:
        _, _, ahead = a_step(ms, tables, "ahead", workers=2)
    assert ahead.taken == 4 and len(seen) == 4
    assert all(name.startswith("snel-flag") for name in seen)
    sec = prof.record()["seconds"]
    assert sec["read"] + sec["solve"] + sec["write"] <= sec["total"] + 1e-6
    ref = Path(shutil.copytree(ms0, tmp_path / "ref" / "x.ms"))
    a_step(ref, tables, "main")
    same_ms(ref, ms)


def test_a_group_the_tap_did_not_complete_is_read_back(src, tmp_path):
    """Chunks that never reach `tap`, reach it twice or come again after
    the flagger started leave the group to `flag_corrected`'s own read."""
    ms0, tables = src
    ref = Path(shutil.copytree(ms0, tmp_path / "ref" / "x.ms"))
    want = a_step(ref, tables, "main", chunk_rows=15)[:2]
    for name in ("skipped", "twice", "late"):
        ms = Path(shutil.copytree(ms0, tmp_path / name / "x.ms"))
        ahead = cal_chain.FlagAhead(ms, [0], STRATEGIES, masks=[], chunk_rows=15)
        calls = []

        def tap(start, out, flag, name=name, ahead=ahead, calls=calls):
            calls.append(start)
            if name == "skipped" and start == 15:  # scan 1's second half
                return
            ahead.tap(start, out, flag)
            if name == "twice" and start == 30:  # scan 2's first half again
                ahead.tap(start, out, flag)
            if name == "late" and start == 90:  # scan 1 is with the flagger
                ahead.tap(0, out, flag)

        try:
            applied = applycal.applycal(
                ms, tables, interp=["linear"] * 2, gainfield=["0"] * 2, calwt=[False],
                field=[0], applymode="calflag", chunk_rows=15, stage="calibrate",
                tap=tap,
            )  # fmt: skip
            flagged = cal_chain.flag_corrected(
                ms, [0], STRATEGIES, masks=[], chunk_rows=15, ahead=ahead
            )
        finally:
            ahead.close()
        # a new column: every chunk is written, field 1's with DATA's values
        assert calls == list(range(0, 240, 15))
        assert ahead.taken == 3, name
        assert stable((applied, flagged), tmp_path / name) == stable(
            want, tmp_path / "ref"
        )
        same_ms(ref, ms)


def test_a_failed_flag_call_fails_the_step(src, tmp_path, monkeypatch):
    ms0, tables = src
    ms = Path(shutil.copytree(ms0, tmp_path / "x.ms"))

    def broken(*args, **kwargs):
        raise RuntimeError("snelkat_core_flag_rows failed with code 521")

    monkeypatch.setattr(core_flag, "flag_rows_untimed", broken)
    with pytest.raises(RuntimeError, match="code 521"):
        a_step(ms, tables, "ahead")


def test_the_held_bytes_stay_under_the_allowance(src, tmp_path):
    ms0, tables = src
    ms = Path(shutil.copytree(ms0, tmp_path / "x.ms"))
    _, _, ahead = a_step(ms, tables, "ahead", chunk_rows=7, max_rows=60, workers=3)
    cells = 16 * 4
    flight = core_chunks.CELL_BYTES["flag"] * cells
    limit = 30 * flight + 4 * 30 * 2  # a group in flight, four groups' packed flags
    assert ahead._limit == limit
    assert limit + 7 * core_chunks.CELL_BYTES["apply"] * cells <= 60 * flight
    assert 30 * flight <= ahead.peak_bytes <= limit
    assert ahead._held == 0  # all taken


def test_a_group_whose_flag_changed_is_read_back(src, tmp_path):
    """FLAG written by something else between the apply and the flagger's
    write: the flagger's call was given other flags than the MS holds, so
    that group is read and flagged again, as on main."""
    ms0, tables = src

    def between(ms):
        with core_ms_write.open_table(ms, readonly=False) as t:
            flag = t.getcol("FLAG", 30, 30)  # scan 2
            flag[3, 5:9] = ~flag[3, 5:9]
            t.putcol("FLAG", flag, 30)

    out = {}
    for how in ("main", "ahead"):
        ms = Path(shutil.copytree(ms0, tmp_path / how / "x.ms"))
        applied, flagged, ahead = a_step(ms, tables, how, between=between)
        out[how] = (ms, stable((applied, flagged), tmp_path / how), ahead)
    assert out["ahead"][1] == out["main"][1]
    same_ms(out["main"][0], out["ahead"][0])
    assert out["ahead"][2].taken == 3


def test_flags_that_differ_between_correlations_are_held_unpacked(
    src, tmp_path, monkeypatch
):
    """A flagger whose flags are not the same in every correlation of a
    channel (not the Tricolour port's): held as they are."""
    ms0, tables = src
    kernel = core_flag.flag_rows_untimed
    timed = core_flag.flag_rows

    def odd(call):
        def inner(*args, **kwargs):
            result = call(*args, **kwargs)
            flags = result["flags"].copy()
            flags[::3, 1::4, 2] ^= True
            return {**result, "flags": flags}

        return inner

    monkeypatch.setattr(core_flag, "flag_rows_untimed", odd(kernel))
    monkeypatch.setattr(core_flag, "flag_rows", odd(timed))
    out = {}
    for how in ("main", "ahead"):
        ms = Path(shutil.copytree(ms0, tmp_path / how / "x.ms"))
        applied, flagged, ahead = a_step(ms, tables, how)
        out[how] = (ms, stable((applied, flagged), tmp_path / how), ahead)
    assert out["ahead"][1] == out["main"][1]
    same_ms(out["main"][0], out["ahead"][0])
    assert out["ahead"][2].taken == 4
    with core_ms.open_table(out["main"][0]) as t:
        flag = t.getcol("FLAG", 0, 120)
    assert (flag != flag[:, :, :1]).any()


def test_the_chain_is_the_same_with_and_without_flag_ahead(src, tmp_path, monkeypatch):
    """`cal_chain.run` with the A step in this process and in the child
    (issue #82): tables, step records, FLAG writes and MS files."""
    pytest.importorskip("astropy")  # the polarisation terms' angles
    ms0 = src[0].parent / "chain" / "x.ms"
    assert cal_chain.flag_ahead({}) and not cal_chain.flag_ahead(
        {"SNEL_FLAG_AHEAD": "0"}
    )
    assert "SNEL_FLAG_AHEAD" in {v.name for v in core.ENVIRONMENT}
    out, took = {}, []
    take = cal_chain.FlagAhead.take

    def counted(self, index, block, flag):
        found = take(self, index, block, flag)
        took.append(found is not None)
        return found

    monkeypatch.setattr(cal_chain.FlagAhead, "take", counted)
    for arm in ("off-serial", "on-serial", "off-child", "on-child"):
        monkeypatch.setenv("SNEL_FLAG_AHEAD", "1" if arm.startswith("on") else "0")
        monkeypatch.setenv("SNEL_CAL_CONCURRENT", "1" if arm.endswith("child") else "0")
        ms = Path(shutil.copytree(ms0, tmp_path / arm / "x.ms"))
        lines = []
        before = core_writeback.flag_writes()
        result = cal_chain.run(
            ms, _terms(), out_dir=tmp_path / arm / "tables", weight_column="WEIGHT",
            log=lines.append,
        )  # fmt: skip
        drop = ("seconds", "io", "path", "append_table")
        steps = [{k: v for k, v in s.items() if k not in drop} for s in result["steps"]]
        files = {
            str(p.relative_to(tmp_path / arm / "tables")).replace("\\", "/"): (
                hashlib.sha256(p.read_bytes()).hexdigest()
            )
            for p in sorted((tmp_path / arm / "tables").rglob("*"))
            if p.is_file() and p.name != "table.lock" and p.suffix != ".json"
        }
        out[arm] = (
            ms,
            stable(steps, tmp_path / arm),
            files,
            core_writeback.flag_writes() - before,
            any("in a child process" in line for line in lines),
        )
    assert out["on-child"][4] and not out["on-serial"][4]
    # in this process (on-serial): the secondary's four scans came from the
    # apply's chunks, the field cache holding the step's FLAG writes
    assert took == [True] * 4
    for arm in ("on-serial", "off-child", "on-child"):
        assert out[arm][1] == out["off-serial"][1], arm
        assert out[arm][2] == out["off-serial"][2] and out[arm][2], arm
        assert out[arm][3] == out["off-serial"][3] > 0, arm
        same_ms(out["off-serial"][0], out[arm][0])
