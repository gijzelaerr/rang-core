# SPDX-License-Identifier: MIT
"""Byte-identical unit tests for `core_pipeline._groups` run-boundary /
`lexsort` grouping and zero-copy `FLAG` / `gains` SHA-256 + row flag counting.
"""

import hashlib

import numpy as np
from snel import core_pipeline as pipe


def _groups_reference(columns, rows):
    keys = np.stack(
        [
            columns["FIELD_ID"][rows],
            columns["DATA_DESC_ID"][rows],
            columns["SCAN_NUMBER"][rows],
        ],
        axis=1,
    )
    unique, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    return {
        tuple(int(v) for v in key): rows[inverse == i] for i, key in enumerate(unique)
    }


def _assert_same_groups(got, want):
    assert list(got.keys()) == list(want.keys())
    for k in want:
        assert all(isinstance(v, int) for v in k)
        assert got[k].dtype == want[k].dtype
        assert np.array_equal(got[k], want[k])
        assert got[k].flags.owndata


def test_groups_empty_and_single_row():
    cols = {
        "FIELD_ID": np.array([2], dtype=np.int32),
        "DATA_DESC_ID": np.array([0], dtype=np.int32),
        "SCAN_NUMBER": np.array([5], dtype=np.int32),
    }
    empty = np.zeros(0, dtype=np.int64)
    assert pipe._groups(cols, empty) == {}
    one = np.array([0], dtype=np.int64)
    _assert_same_groups(pipe._groups(cols, one), _groups_reference(cols, one))


def test_groups_scan_runs_and_interleaved_repeats():
    rng = np.random.default_rng(576)
    # Realistic scan-major MS layout with repeated (field, ddid, scan) blocks.
    fields = np.repeat(rng.integers(0, 6, size=80, dtype=np.int32), 250)
    ddids = np.repeat(rng.integers(0, 2, size=80, dtype=np.int32), 250)
    scans = np.repeat(rng.integers(1, 30, size=80, dtype=np.int32), 250)
    cols = {"FIELD_ID": fields, "DATA_DESC_ID": ddids, "SCAN_NUMBER": scans}

    all_rows = np.arange(len(fields), dtype=np.int64)
    _assert_same_groups(pipe._groups(cols, all_rows), _groups_reference(cols, all_rows))

    subset = np.flatnonzero(rng.random(len(fields)) < 0.65)
    _assert_same_groups(pipe._groups(cols, subset), _groups_reference(cols, subset))


def test_groups_high_run_count_lexsort_fallback():
    # Force n_runs > 4096 and n_runs > (n >> 2) so the lexsort path is exercised.
    rng = np.random.default_rng(20261216)
    n = 12_000
    cols = {
        "FIELD_ID": rng.integers(-3, 15, size=n, dtype=np.int32),
        "DATA_DESC_ID": rng.integers(0, 4, size=n, dtype=np.int32),
        "SCAN_NUMBER": rng.integers(1, 80, size=n, dtype=np.int32),
    }
    rows = np.arange(0, n, 2, dtype=np.int64)
    _assert_same_groups(pipe._groups(cols, rows), _groups_reference(cols, rows))


def test_zero_copy_sha256_and_flag_chunk_counts_match_reference():
    rng = np.random.default_rng(42)
    nrows, nchan, ncorr = 300, 64, 4
    flags = rng.random((nrows, nchan, ncorr)) < 0.17

    for sel_mode in ("all", "none", "mixed"):
        if sel_mode == "all":
            rows = np.arange(nrows, dtype=np.int64)
        elif sel_mode == "none":
            rows = np.zeros(0, dtype=np.int64)
        else:
            rows = np.flatnonzero(rng.random(nrows) < 0.4)

        # Reference calculation (old stage_flag post-read loop).
        ref_selected = np.zeros(nrows, bool)
        ref_selected[rows] = True
        ref_digest = hashlib.sha256()
        ref_total = ref_unsel = 0
        for start in range(0, nrows, 77):
            n = min(77, nrows - start)
            part = np.ascontiguousarray(flags[start : start + n])
            ref_digest.update(part.tobytes())
            ref_total += int(part.sum())
            ref_unsel += int(part[~ref_selected[start : start + n]].sum())

        # New calculation.
        all_selected = len(rows) == nrows
        selected = None
        if not all_selected:
            selected = np.zeros(nrows, bool)
            selected[rows] = True
        digest = hashlib.sha256()
        total_after = unselected = 0
        for start in range(0, nrows, 77):
            n = min(77, nrows - start)
            part = np.ascontiguousarray(flags[start : start + n])
            digest.update(memoryview(part))
            if all_selected:
                total_after += int(np.count_nonzero(part))
            else:
                sel_chunk = selected[start : start + n]
                if sel_chunk.all():
                    total_after += int(np.count_nonzero(part))
                elif not sel_chunk.any():
                    chunk_flagged = int(np.count_nonzero(part))
                    total_after += chunk_flagged
                    unselected += chunk_flagged
                else:
                    row_counts = np.count_nonzero(part.reshape(n, -1), axis=1)
                    total_after += int(row_counts.sum())
                    unselected += int(row_counts[~sel_chunk].sum())

        assert digest.hexdigest() == ref_digest.hexdigest()
        assert total_after == ref_total
        assert unselected == ref_unsel

    # Also verify complex128 / transposed gains memoryview SHA-256 parity.
    gains = (
        rng.standard_normal((16, 8, 24, 2)) + 1j * rng.standard_normal((16, 8, 24, 2))
    ).transpose(2, 0, 1, 3)
    got_sha = hashlib.sha256(memoryview(np.ascontiguousarray(gains))).hexdigest()
    want_sha = hashlib.sha256(np.ascontiguousarray(gains).tobytes()).hexdigest()
    assert got_sha == want_sha
