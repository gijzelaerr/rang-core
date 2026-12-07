# SPDX-License-Identifier: MIT
"""Issue #75 on two synthetic fixtures (research/cal-select.md section 4):
which calibrate tables move when KCROSS and Xf combine scans by default.

Fixture `one`: C2e's calibrator MS (tests/test_c2e_calibrate.py, seed 75)
with C6w's FEED; field 1 (the polarisation calibrator, one scan) holds the
P-rotated polarised point model (I, Q, U, V) = (1, 0.05, 0.08, 0), corrupted
by the same antenna gains as field 0, with a cross-hand delay of 10 ns and a
cross-hand phase of 0.7 rad. Fixture `two`: the same, with field 1's last 10
of 20 times moved 3 h later as scan 9 and the delay there 40 ns. MODEL_DATA
is the unrotated point model on every row.

Each arm resolves one configuration (K, G on field 0; Gpol, KCROSS, Xf on
field 1; Df on field 0) with `rang.core_config` and runs
`rang.core_pipeline.chain_terms` through `rang.cal_chain.run` on a fresh
copy of the fixture, with the code on `sys.path` (main's or the branch's
`python/`). The KCROSS and Xf terms give no `combine` (arm `default`) or
`combine: ''` (arm `explicit`). Writes `<out>/<label>.json`: per fixture
and arm the SHA-256 of every table's cells (`table_sha256`) and of every
file of the written tables, and the KCROSS delays.

    PYTHONPATH=<tree>/python:<branch>/tests python fixtures.py <label> <out>
"""

import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np

POL = (1.0, 0.05, 0.08, 0.0)
TAU_NS = {2: 10.0, 9: 40.0}
XF = 0.7


def _gains(ms, seed):
    """The antenna gains `calibrator_ms(seed=seed)` put into DATA (its draws,
    in its order)."""
    from rang import core_ms

    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        freq = t.getcol("CHAN_FREQ")[0]
    with core_ms.open_table(ms) as t:
        nchan = t.getcol("DATA").shape[1]
    rng = np.random.default_rng(seed)
    nant = 4
    tau = rng.uniform(-2e-9, 2e-9, (nant, 2))
    tau[0] = 0
    phase = rng.uniform(-np.pi, np.pi, (nant, 2))
    amp = rng.uniform(0.8, 1.2, (nant, 2))
    bp = 1 + 0.05 * rng.standard_normal((nant, nchan, 2))
    nu = freq - freq[nchan // 2]
    g = (amp * np.exp(1j * phase))[:, None, :] * bp
    return g * np.exp(2j * np.pi * tau[:, None, :] * nu[None, :, None]), freq


def build(path, split, seed=75):
    from rang import cal_fluxscale, cal_pol, core_ms, core_ms_write
    from rang import core_writeback as wb
    from test_c2e_calibrate import calibrator_ms
    from test_c6w_polwire import _with_feed

    ms = _with_feed(calibrator_ms(path, seed=seed))
    g, freq = _gains(ms, seed)
    with core_ms.open_table(ms) as t:
        field = t.getcol("FIELD_ID")
        time = t.getcol("TIME")
        scan = t.getcol("SCAN_NUMBER")
        data = t.getcol("DATA")
        a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
    rows = np.flatnonzero(field == 1)
    if split:
        late = rows[time[rows] >= np.unique(time[rows])[10]]
        time[late] += 3 * 3600.0
        scan[late] = 9
        with core_ms_write.open_table(ms, readonly=False) as t:
            t.putcol("TIME", time)
            t.putcol("SCAN_NUMBER", scan)
    nchan = len(freq)
    model = np.array(cal_fluxscale.smodel_view(len(field), nchan, POL), np.complex64)
    w = wb.WriteBack(ms, stage="fixture")
    w.begin()
    try:
        w.ensure_column("MODEL_DATA", init=lambda start, n: model[start : start + n])
    finally:
        w.close()
    v = np.array(
        cal_pol.rotate(
            model[rows], *cal_pol.row_angles(ms, time[rows], a1[rows], a2[rows], 1)
        ),
        np.complex128,
    )
    tau = np.array([TAU_NS[s] for s in scan[rows]])[:, None] * 1e-9
    x = np.exp(1j * XF) * np.exp(2j * np.pi * tau * (freq - freq.mean())[None, :])
    v[..., 1] *= x
    v[..., 2] *= np.conj(x)
    p, q = a1[rows], a2[rows]
    for c, (h1, h2) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
        v[..., c] *= g[p, :, h1] * np.conj(g[q, :, h2])
    data[rows] = v.astype(np.complex64)
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("DATA", data)
    return ms


RAW = {
    "version": 1,
    "fields": {"fcal": ["CAL"], "xcal": ["TGT"]},
    "calibrate": {
        "refant": "m000",
        "minblperant": 2,
        "model": {"source": "unity"},
        "primary": {"terms": [{"type": "K"}, {"type": "G", "preapply": ["K"]}]},
        "polcal": {
            "model": {"source": "column", "column": "MODEL_DATA"},
            "terms": [
                {"type": "Gpol", "solint": "60s", "preapply": ["K", "G"]},
                {"type": "KCROSS", "name": "Kc", "preapply": ["K", "G", "Gpol"]},
                {"type": "Xf", "preapply": ["K", "G", "Gpol", "Kc"]},
                {"type": "Df", "field": ["fcal"], "combine": "scan",
                 "preapply": ["K", "G", "Kc", "Xf"]},
            ],
        },
    },
}  # fmt: skip


def run_arm(ms, explicit, out):
    from rang import cal_chain, core_config, core_pipeline

    raw = copy.deepcopy(RAW)
    if explicit:
        for t in raw["calibrate"]["polcal"]["terms"][1:3]:
            t["combine"] = ""
    config, errors = core_config.resolve(raw)
    if errors:
        raise SystemExit(f"configuration: {errors}")
    info = core_pipeline.inspect_ms(ms)
    terms = core_pipeline.chain_terms(config, info, out / "config.yaml")
    got = cal_chain.run(ms, terms, out_dir=out / "tables", weight_column="WEIGHT")
    record = {
        "combine": {t["name"]: t["combine"] for t in terms if "combine" in t},
        "tables": {s["name"]: s["table_sha256"] for s in got["steps"] if "path" in s},
    }
    files = {}
    for f in sorted((out / "tables").rglob("*")):
        if f.is_file():
            rel = f.relative_to(out / "tables").as_posix()
            files[rel] = hashlib.sha256(f.read_bytes()).hexdigest()
    record["files"] = files
    for s in got["steps"]:
        if s["type"] == "KCROSS":
            record["kcross_ns"] = [v for sol in s["solutions"] for v in sol["delay_ns"]]
    return record


def main(label, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    result = {}
    for name, split in (("one", False), ("two", True)):
        result[name] = {}
        for arm, explicit in (("default", False), ("explicit", True)):
            work = out / label / name / arm
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir(parents=True)
            ms = build(work / "f.ms", split)
            result[name][arm] = run_arm(ms, explicit, work)
            shutil.rmtree(ms, ignore_errors=True)
    (out / f"{label}.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
