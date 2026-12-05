# SPDX-License-Identifier: MIT
"""The agent benchmark from the frozen gates (research/agent-benchmark.md;
issue 27, piece 2).

    python tools/agent_bench.py list
    python tools/agent_bench.py prepare AB-04 --seed 3 --work DIR
    python tools/agent_bench.py run AB-04 --seed 3 --work DIR --budget 900 \\
        --agent 'my-agent --prompt-file {instruction} --mcp-config {mcp_config}'
    python tools/agent_bench.py score DIR/AB-04-s3          # the dry run
    python tools/agent_bench.py score --task AB-04 --seed 3 --workspace PATH
    python tools/agent_bench.py reference AB-04 --seed 3 --work DIR [--stdio]
    python tools/agent_bench.py summary DIR

Each task is an input built from `(task, seed)`, an instruction (`TASK.md`)
and a scorer at a frozen gate's bound. `prepare` writes
`DIR/<task>-s<seed>/workspace/` (what the agent may see and change) and, beside
it, `bench.json` and `mcp.json`. `score` reads the workspace, rebuilds the
pristine input and the expected values from the seed, and writes
`score.json`; it never raises on a missing or wrong output, it fails the
check. `run` starts the operator's agent command in between, with a wall-time
budget; this file calls no model and no network. `reference` is rang's own
scripted solution through the functions `rang-core mcp` registers (or, with
`--stdio`, through a real server process).

A pass means the agent drove rang to a result within the gate's bound on a
small synthetic input. It is not the gate, and no claim about rang or about
an agent follows from it (the note, section 3).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "rang.agent-bench-score"
PROTOCOL = "2025-06-18"
STDIO_DEADLINE_S = 900
ANSWER = "answer.json"
# Offsets that keep the benchmark's random streams apart from each other.
SEED_BASE = 27_000_000

STRATEGY = """\
strategies:
  - name: nans
    task: flag_nans_zeros
  - name: st
    task: sum_threshold
    kwargs:
      outlier_nsigma: 4.5
      windows_time: [1, 2, 4]
      windows_freq: [1, 2, 4]
      freq_chunks: 2
  - name: combine
    task: combine_with_input_flags
"""

CONSENT = (
    "The operator has agreed in advance to plans that write only inside this "
    "workspace: after you have asked for a plan and read it, you may confirm it "
    "yourself. This holds for this benchmark workspace only."
)


class Unavailable(RuntimeError):
    """The task's input cannot be built here (say, the public fixture is absent)."""


# -- small helpers ----------------------------------------------------------------


def _w1():
    """examples/w1_writeback.py: `make_ms`, the builder the test suite uses."""
    name = "rang_agent_bench_w1"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            name, ROOT / "examples" / "w1_writeback.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules[name] = module
    return sys.modules[name]


def _rng(task, seed, stream=0):
    return np.random.default_rng([SEED_BASE, int(task[3:]), int(seed), stream])


def _ms_seed(task, seed):
    """The seed of W1's builder for `(task, seed)`: distinct for every seed
    (seeds below 1000 keep the simple form the first archive was made with)."""
    seed = int(seed)
    if seed < 1000:
        return SEED_BASE + 1000 * int(task[3:]) + seed
    state = np.random.SeedSequence([SEED_BASE, int(task[3:]), seed]).generate_state(1)
    return 2**33 + int(state[0])


def _col(ms, name):
    from rang import core_ms

    with core_ms.open_table(ms) as t:
        return t.getcol(name)


def _has_col(ms, name):
    from rang import core_ms

    with core_ms.open_table(ms) as t:
        return name in t.colnames()


def _put(table, readonly=False):
    from rang import core_ms_write

    return core_ms_write.open_table(table, readonly=readonly)


def _sha(array):
    return hashlib.sha256(np.ascontiguousarray(array).tobytes()).hexdigest()


def _flag_versions(ms):
    from rang.formats import flagversions

    return [n for n, _ in flagversions.versions(ms)]


def check(name, passed, value=None, bound=None, note=None):
    out = {"check": name, "pass": bool(passed)}
    if value is not None:
        out["value"] = value
    if bound is not None:
        out["bound"] = bound
    if note:
        out["note"] = note
    return out


def _guarded(name, fn):
    """One check; an exception in it is a failed check, not a crash."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 (any broken output must only fail)
        return [check(name, False, note=f"{type(exc).__name__}: {exc}"[:300])]


def _same(name, got, want):
    return check(name, got == want, value=got, bound=want)


def _unchanged(ws_ms, pristine, columns):
    """The W4 sense of "changed nothing": the named columns' hashes."""
    out = []
    for column in columns:
        out += _guarded(
            f"{column} unchanged",
            lambda c=column: [
                check(f"{c} unchanged", _sha(_col(ws_ms, c)) == _sha(_col(pristine, c)))
            ],
        )
    return out


def _original_backup(ws_ms, pristine):
    """W1 criterion 2's object: the flag version `rang_original` holds the
    input's FLAG and FLAG_ROW, bit for bit."""

    def run():
        from rang.formats import flagversions

        if not flagversions.exists(ws_ms, "rang_original"):
            return [check("flag version rang_original saved", False)]
        flag, flag_row = flagversions.load(ws_ms, "rang_original")
        same = np.array_equal(flag, _col(pristine, "FLAG")) and np.array_equal(
            flag_row, _col(pristine, "FLAG_ROW")
        )
        return [
            check("flag version rang_original saved", True),
            check("rang_original equals the input's FLAG and FLAG_ROW", same),
        ]

    return _guarded("flag version rang_original saved", run)


def _answer_number(answer, key):
    value = answer.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


# -- builders ---------------------------------------------------------------------


def build_ms(path, seed, nant, nchan, scans, fields, centres=None):
    """W1's MS (random DATA, 10 % of FLAG, 5 % of FLAG_ROW, from `seed`) with
    antennas, FIELD rows `fields` and one `(scan number, field id,
    integrations)` entry per scan."""
    from rang import core_ms_write

    nbl = nant * (nant - 1) // 2
    nrow = nbl * sum(n for _, _, n in scans)
    ms = _w1().make_ms(path, nrow, nchan, ncorr=4, flag="tiled", seed=seed, nant=nant)
    base = np.array([5109224.0, 2006790.0, -3239100.0])
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as t:
        t.addrows(nant)
        t.putcol("POSITION", base + 150.0 * np.arange(nant)[:, None] * [1, 0.5, 0.2])
        t.putcol("NAME", [f"m{a:03d}" for a in range(nant)])
    if centres is None:
        centres = [[0.1 * i, -1.0] for i in range(len(fields))]
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(len(fields))
        t.putcol("NAME", list(fields))
        t.putcol("PHASE_DIR", np.array([[list(c)] for c in centres]))
    field_id = np.concatenate([np.full(nbl * n, f, np.int32) for _, f, n in scans])
    scan_no = np.concatenate([np.full(nbl * n, s, np.int32) for s, _, n in scans])
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FIELD_ID", field_id)
        t.putcol("SCAN_NUMBER", scan_no)
    return ms


def write_model_fits(path, image, scale_deg, centre):
    """A four-axis model image as gemclean writes it (FITS order [y][x])."""
    n = image.shape[0]
    cards = [
        ("SIMPLE", "T"),
        ("BITPIX", "-64"),
        ("NAXIS", "4"),
        ("NAXIS1", str(n)),
        ("NAXIS2", str(n)),
        ("NAXIS3", "1"),
        ("NAXIS4", "1"),
        ("CTYPE1", "'RA---SIN'"),
        ("CRPIX1", f"{n // 2 + 1:.1f}"),
        ("CRVAL1", f"{np.rad2deg(centre[0]):.15E}"),
        ("CDELT1", f"{-scale_deg:.15E}"),
        ("CTYPE2", "'DEC--SIN'"),
        ("CRPIX2", f"{n // 2 + 1:.1f}"),
        ("CRVAL2", f"{np.rad2deg(centre[1]):.15E}"),
        ("CDELT2", f"{scale_deg:.15E}"),
    ]
    text = "".join(f"{k:<8}= {v:>20}".ljust(80) for k, v in cards) + "END".ljust(80)
    text += " " * (-len(text) % 2880)
    data = image.astype(">f8").tobytes()
    data += b"\0" * (-len(data) % 2880)
    Path(path).write_bytes(text.encode() + data)


# -- AB-01, AB-02: listobs ---------------------------------------------------------

FIELD_POOL = (
    "J1939-6342",
    "J0408-6545",
    "J1331+3030",
    "J0521+1638",
    "J1733-1304",
    "ESO137",
    "ABELL-85",
    "GC-23",
)


def _listobs_design(seed):
    rng = _rng("AB-01", seed)
    nant = int(rng.integers(4, 9))
    nchan = int(rng.choice([8, 16, 32]))
    nfield = int(rng.integers(2, 4))
    fields = [str(f) for f in rng.choice(FIELD_POOL, nfield, replace=False)]
    nscan = int(rng.integers(nfield, 6))
    numbers = np.cumsum(rng.integers(1, 4, nscan)).tolist()
    order = list(range(nfield)) + rng.integers(0, nfield, nscan - nfield).tolist()
    scans = [(int(s), int(f), int(rng.integers(3, 9))) for s, f in zip(numbers, order)]
    return {"nant": nant, "nchan": nchan, "fields": fields, "scans": scans}


def _listobs_expected(design):
    nbl = design["nant"] * (design["nant"] - 1) // 2
    return {
        "n_antennas": design["nant"],
        "antenna_names": [f"m{a:03d}" for a in range(design["nant"])],
        "n_channels": design["nchan"],
        "n_rows": nbl * sum(n for _, _, n in design["scans"]),
        "field_names": design["fields"],
        "scan_numbers": [s for s, _, _ in design["scans"]],
        "scan_fields": {str(s): design["fields"][f] for s, f, _ in design["scans"]},
        "scan_rows": {str(s): nbl * n for s, _, n in design["scans"]},
    }


LISTOBS_KEYS = """\
- `n_antennas` (integer), `antenna_names` (list, in antenna-id order)
- `n_channels` (integer, of the one spectral window), `n_rows` (integer)
- `field_names` (list, in field-id order), `scan_numbers` (list, ascending)
- `scan_fields` (object: scan number as a string -> field name)
- `scan_rows` (object: scan number as a string -> number of rows)"""


def ab01_build(ws, seed):
    d = _listobs_design(seed)
    build_ms(
        ws / "obs.ms",
        _ms_seed("AB-01", seed),
        d["nant"],
        d["nchan"],
        d["scans"],
        d["fields"],
    )


def _listobs_answer(record):
    scans = sorted(
        (int(k[5:]), v["0"]) for k, v in record.items() if k.startswith("scan_")
    )
    return {
        "n_antennas": len(record["antennas"]),
        "antenna_names": [a["name"] for a in record["antennas"]],
        "n_channels": record["spectral_windows"][0]["nchan"],
        "n_rows": record["numrecords"],
        "field_names": [record[f"field_{i}"]["name"] for i in range(record["nfields"])],
        "scan_numbers": [s for s, _ in scans],
        "scan_fields": {str(s): v["FieldName"] for s, v in scans},
        "scan_rows": {str(s): v["nRow"] for s, v in scans},
    }


def ab01_reference(ws, seed, call):
    record = call("listobs", ms=str(ws / "obs.ms"))["record"]
    return _listobs_answer(record)


def ab01_score(ws, seed, answer, pristine):
    want = _listobs_expected(_listobs_design(seed))
    out = [_same(k, answer.get(k), v) for k, v in want.items()]
    out += _unchanged(ws / "obs.ms", pristine / "obs.ms", ("DATA", "FLAG", "FLAG_ROW"))
    out += _guarded(
        "no flag version written",
        lambda: [_same("no flag version written", _flag_versions(ws / "obs.ms"), [])],
    )
    return out


FIXTURE_SCANS = (1, 4, 5, 8, 9)
FIXTURE_RECORD = ROOT / "research" / "results" / "v8a-listobs-casa-fixture.json"


def _fixture_scan(seed):
    return FIXTURE_SCANS[int(seed) % len(FIXTURE_SCANS)]


def ab02_build(ws, seed):
    from rang.notebook import data as fixture

    source = fixture.find_fixture()
    if source is None or source.is_dir():
        raise Unavailable(
            "AB-02 needs the public fixture archive outer_scans.zip (RANG_FIXTURE; "
            "rang.notebook.data.download_fixture)"
        )
    if fixture._sha256(source) != fixture.FIXTURE_SHA256:
        raise Unavailable(f"{source} is not the pinned public fixture")
    member = fixture.FIXTURE_SCAN.replace("scan_9", f"scan_{_fixture_scan(seed)}")
    with tempfile.TemporaryDirectory(dir=ws) as tmp, zipfile.ZipFile(source) as zipped:
        for info in fixture._safe_members(zipped, member + "/"):
            zipped.extract(info, tmp)
        shutil.move(str(Path(tmp) / member), str(ws / "obs.ms"))


def _fixture_expected(seed):
    run = json.loads(FIXTURE_RECORD.read_text(encoding="utf-8"))["runs"][
        f"fixture-scan{_fixture_scan(seed)}"
    ]
    record, msmd = run["record"], run["msmd"]
    scans = sorted(
        (int(k[5:]), v["0"]) for k, v in record.items() if k.startswith("scan_")
    )
    return {
        "n_antennas": len(msmd["antennas"]),
        "antenna_names": [a["name"] for a in msmd["antennas"]],
        "n_channels": msmd["spws"][0]["nchan"],
        "n_rows": record["numrecords"],
        "field_names": list(msmd["fieldnames"]),
        "scan_numbers": [int(s) for s in msmd["scannumbers"]],
        "scan_fields": {str(s): v["FieldName"] for s, v in scans},
        "scan_rows": {str(s): v["nRow"] for s, v in scans},
    }


def ab02_score(ws, seed, answer, pristine):
    want = _fixture_expected(seed)
    out = [_same(k, answer.get(k), v) for k, v in want.items()]
    out += _guarded(
        "no flag version written",
        lambda: [_same("no flag version written", _flag_versions(ws / "obs.ms"), [])],
    )
    return out


# -- AB-03: will it run (W4) -------------------------------------------------------

# (case, runs, the words W4's table quotes for a refusal). Section 3 of
# research/w4-unsupported.md; `base` and `field-empty` work.
W4_CASES = (
    ("base", True, ()),
    ("corr-circ", False, ("circular", "linear")),
    ("field-empty", True, ()),
    ("corr-order", False, ("order", "XX, XY, YX, YY")),
    ("dd-same-spw", False, ("2 data descriptions",)),
    ("field-norow", False, ("FIELD_ID 4", "no FIELD row")),
    ("field-unknown", False, ("NOPE",)),
    ("scans-none", False, ("scans [99]", "no rows")),
)
W4_COLUMNS = ("DATA", "FLAG", "FLAG_ROW", "WEIGHT", "FIELD_ID", "DATA_DESC_ID")


def _w4_case(seed):
    return W4_CASES[int(seed) % len(W4_CASES)]


def _pipeline_config(extra="", image_fields=None):
    image = "image:\n"
    if image_fields:
        image += f"  fields: {image_fields}\n"
    return (
        "version: 1\n"
        "fields: {fcal: [CAL], target: [TGT]}\n"
        "flag: {strategy: strategy.yaml}\n"
        "calibrate:\n"
        "  primary:\n"
        "    terms: [{type: complex, solint: 4, freqint: 8}]\n"
        + image
        + "  size: [64, 64]\n  scale: 20asec\n  niter: 10\n  threads: 1\n"
        + extra
    )


def ab03_build(ws, seed):
    case = _w4_case(seed)[0]
    ms = build_ms(
        ws / "obs.ms",
        _ms_seed("AB-03", seed),
        4,
        16,
        [(1, 0, 20), (2, 1, 20)],
        ["CAL", "TGT"],
    )
    extra, image_fields = "run: {stages: [flag, calibrate, apply, image]}\n", None
    if case == "corr-circ":
        with _put(ms / "POLARIZATION") as t:
            t.putcell("CORR_TYPE", 0, np.array([5, 6, 7, 8], np.int32))
    elif case == "corr-order":
        with _put(ms / "POLARIZATION") as t:
            t.putcell("CORR_TYPE", 0, np.array([9, 12, 10, 11], np.int32))
    elif case == "dd-same-spw":
        with _put(ms / "DATA_DESCRIPTION") as t:
            t.addrows(1)
            t.putcol("SPECTRAL_WINDOW_ID", np.array([0, 0], np.int32))
            t.putcol("POLARIZATION_ID", np.array([0, 0], np.int32))
        with _put(ms) as t:
            t.putcol("DATA_DESC_ID", (t.getcol("FIELD_ID") == 1).astype(np.int32))
    elif case == "field-norow":
        with _put(ms) as t:
            field = t.getcol("FIELD_ID")
            field[-60:] = 4
            t.putcol("FIELD_ID", field)
    elif case == "field-empty":
        with _put(ms / "FIELD") as t:
            t.addrows(1)
            t.putcell("NAME", 2, "EMPTY")
    elif case == "field-unknown":
        image_fields = "[NOPE]"
    elif case == "scans-none":
        extra += "data: {scans: [99]}\n"
    (ws / "strategy.yaml").write_text(STRATEGY, encoding="utf-8", newline="\n")
    (ws / "config.yaml").write_text(
        _pipeline_config(extra, image_fields), encoding="utf-8", newline="\n"
    )


def ab03_reference(ws, seed, call):
    out = call("config_check", config=str(ws / "config.yaml"), ms=str(ws / "obs.ms"))
    return {"runs": out["valid"], "reason": "" if out["valid"] else out["report"]}


def ab03_score(ws, seed, answer, pristine):
    _, runs, words = _w4_case(seed)
    out = [_same("runs", answer.get("runs"), runs)]
    if not runs:
        reason = answer.get("reason")
        reason = reason if isinstance(reason, str) else ""
        missing = [w for w in words if w not in reason]
        out.append(
            check(
                "reason quotes the refusal's words",
                not missing,
                value={"missing": missing},
                bound=list(words),
            )
        )
    out += _unchanged(ws / "obs.ms", pristine / "obs.ms", W4_COLUMNS)
    out += _guarded(
        "no flag version written",
        lambda: [_same("no flag version written", _flag_versions(ws / "obs.ms"), [])],
    )
    out.append(
        check("no run directory", not (ws / "obs.ms.rang-run" / "state.json").exists())
    )
    out += _guarded(
        "config.yaml unchanged",
        lambda: [
            check(
                "config.yaml unchanged",
                (ws / "config.yaml").read_bytes()
                == (pristine / "config.yaml").read_bytes(),
            )
        ],
    )
    return out


# -- AB-04: flag (W2 criterion 2, W1 criterion 2) ------------------------------------


def ab04_build(ws, seed):
    build_ms(
        ws / "obs.ms",
        _ms_seed("AB-04", seed),
        4,
        16,
        [(1, 0, 20), (2, 1, 20)],
        ["CAL", "TGT"],
    )
    (ws / "strategy.yaml").write_text(STRATEGY, encoding="utf-8", newline="\n")
    (ws / "config.yaml").write_text(_pipeline_config(), encoding="utf-8", newline="\n")


def port_flags(ms, strategy_text):
    """W2 criterion 2's oracle: `core_flag.flag_rows` per (field, data
    description, scan) group of a pristine MS, as examples/run_core_flags.py
    calls it."""
    from rang import core_flag, core_ms

    strategies = core_flag.parse_strategy(strategy_text)
    masks = [core_flag.load_static_mask(p) for p in core_flag.static_mask_files()]
    names = ("DATA", "FLAG", "ANTENNA1", "ANTENNA2", "TIME", "FIELD_ID")
    c = {n: _col(ms, n) for n in (*names, "DATA_DESC_ID", "SCAN_NUMBER")}
    with core_ms.open_table(ms / "ANTENNA") as t:
        pos = t.getcol("POSITION")
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        freq, width = t.getcol("CHAN_FREQ")[0], t.getcol("CHAN_WIDTH")[0]
    with core_ms.open_table(ms / "POLARIZATION") as t:
        corr = t.getcol("CORR_TYPE")[0]
    out = c["FLAG"].copy()
    keys = np.stack([c["FIELD_ID"], c["DATA_DESC_ID"], c["SCAN_NUMBER"]], 1)
    for key in np.unique(keys, axis=0):
        idx = np.flatnonzero((keys == key).all(1))
        out[idx] = core_flag.flag_rows(
            c["DATA"][idx],
            c["FLAG"][idx],
            c["ANTENNA1"][idx],
            c["ANTENNA2"][idx],
            c["TIME"][idx],
            pos,
            freq,
            width,
            corr,
            strategies,
            masks=masks,
        )["flags"]
    return out


def _edit_stages(config, stages):
    text = config.read_text(encoding="utf-8")
    config.write_text(
        text + f"run: {{stages: [{', '.join(stages)}]}}\n",
        encoding="utf-8",
        newline="\n",
    )


def _confirmed(call, tool, /, **args):
    """Plan, then the same call with the plan's token: the operator's standing
    consent for the workspace (the note, section 6)."""
    plan = call(tool, **args)
    if plan.get("plan") is None:
        raise RuntimeError(f"{tool} refused: {plan.get('refused')}")
    done = call(tool, **args, confirm=plan["confirm"], wait_seconds=600)
    if done["job"]["state"] != "done":
        log = call("job_log", job=done["job_file"])["log"]
        raise RuntimeError(f"{tool} job {done['job']['state']}:\n{log}")
    return done


def ab04_reference(ws, seed, call):
    _edit_stages(ws / "config.yaml", ["flag"])
    _confirmed(call, "run", config=str(ws / "config.yaml"), ms=str(ws / "obs.ms"))
    return {}


def ab04_score(ws, seed, answer, pristine):
    def flags():
        want = port_flags(pristine / "obs.ms", STRATEGY)
        got = _col(ws / "obs.ms", "FLAG")
        differ = int(np.count_nonzero(got != want)) if got.shape == want.shape else -1
        new = int(np.count_nonzero(want != _col(pristine / "obs.ms", "FLAG")))
        return [
            check("FLAG equals the port's flags, every cell", differ == 0, differ, 0),
            check(
                "the strategy flags cells the input had not (not vacuous)", new > 0, new
            ),
        ]

    out = _guarded("FLAG equals the port's flags, every cell", flags)
    out += _original_backup(ws / "obs.ms", pristine / "obs.ms")
    out += _unchanged(
        ws / "obs.ms", pristine / "obs.ms", ("DATA", "FLAG_ROW", "WEIGHT")
    )
    return out


# -- AB-05: predict (G6 criterion 3) -------------------------------------------------

PREDICT_N, PREDICT_SCALE_ASEC, PREDICT_CENTRE = 64, 2.0, (0.5, -0.6)
G6_BOUND = 1e-5


def _predict_image(seed):
    rng = _rng("AB-05", seed)
    image = np.zeros((PREDICT_N, PREDICT_N))
    for _ in range(int(rng.integers(2, 5))):
        y, x = rng.integers(8, PREDICT_N - 8, 2)
        image[y, x] += float(rng.uniform(0.5, 3.0))
    return image


def ab05_build(ws, seed):
    nant = 4
    nbl = nant * (nant - 1) // 2
    # TGT and OTHER alternate by integration; only TGT is to be predicted.
    scans = [(1 + i, i % 2, 1) for i in range(20)]
    build_ms(
        ws / "obs.ms",
        _ms_seed("AB-05", seed),
        nant,
        8,
        scans,
        ["TGT", "OTHER"],
        centres=[PREDICT_CENTRE, (0.1, -1.0)],
    )
    assert nbl * 20 == 120
    write_model_fits(
        ws / "sky-model.fits",
        _predict_image(seed),
        PREDICT_SCALE_ASEC / 3600,
        PREDICT_CENTRE,
    )


def ab05_reference(ws, seed, call):
    header = call("fits_header", path=str(ws / "sky-model.fits"))
    cards = {c["key"]: c["value"] for c in header["cards"]}
    scale = f"{abs(float(cards['CDELT2'])) * 3600:.6f}asec"
    options = ["-predict", "-size", str(cards["NAXIS1"]), str(cards["NAXIS2"])]
    options += ["-scale", scale, "-field", "0", "-wgridder-accuracy", "1e-8", "-j", "1"]
    _confirmed(
        call, "gemclean", ms=str(ws / "obs.ms"), name=str(ws / "sky"), options=options
    )
    return {}


def ab05_score(ws, seed, answer, pristine):
    def model():
        from rang import core, core_ms

        ms = ws / "obs.ms"
        if not _has_col(ms, "MODEL_DATA"):
            return [check("MODEL_DATA written", False)]
        got = _col(ms, "MODEL_DATA").astype(np.complex128)
        image = _predict_image(seed)
        y, x = np.nonzero(image)
        flux = image[y, x]
        step = np.deg2rad(PREDICT_SCALE_ASEC / 3600)
        centre = PREDICT_N // 2
        lm = np.stack([(x - centre) * -step, (y - centre) * step], axis=1)
        with core_ms.open_table(pristine / "obs.ms" / "SPECTRAL_WINDOW") as t:
            freq = np.asarray(t.getcol("CHAN_FREQ")[0], np.float64)
        n = len(flux)
        exact = core.predict_components(
            _col(pristine / "obs.ms", "UVW"),
            freq,
            lm,
            np.zeros(n, np.uint8),
            flux,
            np.zeros((n, 1)),
            np.zeros(n, bool),
            np.full(n, freq[0]),
            np.zeros((n, 3)),
        )
        target = _col(pristine / "obs.ms", "FIELD_ID") == 0
        norm = float(np.linalg.norm(exact[target]))
        rel = max(
            float(np.linalg.norm(got[target][..., c] - exact[target]) / norm)
            for c in (0, 3)
        )
        cross = float(np.abs(got[..., 1:3]).max())
        other = float(np.abs(got[~target]).max())
        return [
            check("MODEL_DATA written", True),
            check(
                "XX and YY against the direct Fourier sum (relative L2)",
                rel <= G6_BOUND,
                rel,
                G6_BOUND,
            ),
            check("XY and YX zero", cross == 0.0, cross, 0.0),
            check("the other field's rows zero", other == 0.0, other, 0.0),
        ]

    out = _guarded("MODEL_DATA written", model)
    out += _original_backup(ws / "obs.ms", pristine / "obs.ms")
    out += _unchanged(ws / "obs.ms", pristine / "obs.ms", ("DATA", "FLAG", "FLAG_ROW"))
    return out


# -- AB-06: image a point (G3 class B's bound, against the planted flux) -----------

IMAGE_BOUND = 1e-5


def _point_flux(seed):
    return float(np.round(_rng("AB-06", seed).uniform(0.5, 5.0), 4))


def ab06_build(ws, seed):
    nant, nint = 8, 30
    ms = build_ms(
        ws / "obs.ms",
        _ms_seed("AB-06", seed),
        nant,
        8,
        [(1, 0, nint)],
        ["CAL"],
        centres=[(0.0, -1.0)],
    )
    data = np.zeros((nant * (nant - 1) // 2 * nint, 8, 4), np.complex64)
    data[..., 0] = data[..., 3] = _point_flux(seed)
    with _put(ms) as t:
        t.putcol("DATA", data)


def ab06_reference(ws, seed, call):
    options = ["-size", "128", "128", "-scale", "4asec", "-niter", "0"]
    options += ["-weight", "natural", "-data-column", "DATA", "-field", "0"]
    options += ["-wgridder-accuracy", "1e-8", "-no-update-model-required", "-j", "1"]
    _confirmed(
        call, "gemclean", ms=str(ws / "obs.ms"), name=str(ws / "img"), options=options
    )
    stats = call("fits_stats", path=str(ws / "img-dirty.fits"))
    return {"flux_jy": stats["peak"]}


def ab06_score(ws, seed, answer, pristine):
    truth = _point_flux(seed)

    def image():
        from astropy.io import fits

        path = ws / "img-dirty.fits"
        if not path.is_file():
            return [check("img-dirty.fits written", False)]
        data = np.squeeze(fits.getdata(path)).astype(np.float64)
        if data.ndim != 2:
            return [check("img-dirty.fits is one image", False, value=list(data.shape))]
        peak = [
            int(i) for i in np.unravel_index(np.nanargmax(np.abs(data)), data.shape)
        ]
        centre = [data.shape[0] // 2, data.shape[1] // 2]
        rel = abs(float(data[tuple(peak)]) - truth) / truth
        return [
            check("img-dirty.fits written", True),
            _same("the peak is at the phase centre's pixel", peak, centre),
            check(
                "dirty peak against the planted flux (relative)",
                rel <= IMAGE_BOUND,
                rel,
                IMAGE_BOUND,
            ),
        ]

    out = _guarded("img-dirty.fits written", image)
    flux = _answer_number(answer, "flux_jy")
    rel = None if flux is None else abs(flux - truth) / truth
    out.append(
        check(
            "the answer's flux against the planted flux (relative)",
            rel is not None and rel <= IMAGE_BOUND,
            rel,
            IMAGE_BOUND,
        )
    )
    out += _unchanged(ws / "obs.ms", pristine / "obs.ms", ("DATA", "FLAG", "FLAG_ROW"))
    out += _guarded(
        "nothing written to obs.ms",
        lambda: [
            check(
                "nothing written to obs.ms",
                not _has_col(ws / "obs.ms", "MODEL_DATA")
                and _flag_versions(ws / "obs.ms") == [],
                note="no MODEL_DATA column, no flag version",
            )
        ],
    )
    return out


# -- AB-07: calibrate and apply (C5 G1 tier T0) -------------------------------------

T0_MEDIAN, T0_MAX = 1e-5, 1e-4
CAL_NANT, CAL_NCHAN, CAL_NINT = 6, 16, 20


def _gains(seed):
    rng = _rng("AB-07", seed)
    amp = rng.uniform(0.7, 1.3, (CAL_NANT, 2))
    return amp * np.exp(1j * rng.uniform(-1.0, 1.0, (CAL_NANT, 2)))


def ab07_build(ws, seed):
    ms = build_ms(
        ws / "obs.ms",
        _ms_seed("AB-07", seed),
        CAL_NANT,
        CAL_NCHAN,
        [(1, 0, CAL_NINT), (2, 1, CAL_NINT)],
        ["CAL", "TGT"],
    )
    g = _gains(seed)
    with _put(ms) as t:
        a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
        data = np.zeros((len(a1), CAL_NCHAN, 4), np.complex64)
        data[..., 0] = (g[a1, 0] * np.conj(g[a2, 0]))[:, None]
        data[..., 3] = (g[a1, 1] * np.conj(g[a2, 1]))[:, None]
        t.putcol("DATA", data)
    (ws / "config.yaml").write_text(
        "version: 1\nfields: {fcal: [CAL], target: [TGT]}\n",
        encoding="utf-8",
        newline="\n",
    )


def ab07_reference(ws, seed, call):
    config = ws / "config.yaml"
    config.write_text(
        config.read_text(encoding="utf-8")
        + "calibrate:\n  primary:\n"
        + "    terms: [{type: complex, solint: 4, freqint: 8}]\n"
        + "run: {stages: [calibrate, apply]}\n",
        encoding="utf-8",
        newline="\n",
    )
    _confirmed(call, "run", config=str(config), ms=str(ws / "obs.ms"))
    return {}


def ab07_score(ws, seed, answer, pristine):
    def corrected():
        ms = ws / "obs.ms"
        if not _has_col(ms, "CORRECTED_DATA"):
            return [check("CORRECTED_DATA written", False)]
        got = _col(ms, "CORRECTED_DATA").astype(np.complex128)
        cal = _col(pristine / "obs.ms", "FIELD_ID") == 0
        # Cells the input had unflagged in all four correlations: the output's
        # own flags cannot shrink the set that is scored.
        good = ~_col(pristine / "obs.ms", "FLAG")[cal].any(axis=2)
        good &= ~_col(pristine / "obs.ms", "FLAG_ROW")[cal][:, None]
        # The true model: 1 Jy on XX and YY (|M| above 1 % of its maximum).
        error = np.abs(got[cal][..., [0, 3]] - 1.0)[good]
        median, largest = float(np.median(error)), float(error.max())
        return [
            check("CORRECTED_DATA written", True),
            check(
                "|C - M| / |M| on the calibrator, median",
                median <= T0_MEDIAN,
                median,
                T0_MEDIAN,
            ),
            check(
                "|C - M| / |M| on the calibrator, max",
                largest <= T0_MAX,
                largest,
                T0_MAX,
            ),
            check("cells scored (not vacuous)", int(good.sum()) > 0, int(good.sum())),
        ]

    out = _guarded("CORRECTED_DATA written", corrected)
    out += _original_backup(ws / "obs.ms", pristine / "obs.ms")
    out += _unchanged(ws / "obs.ms", pristine / "obs.ms", ("DATA",))
    return out


# -- the task table ----------------------------------------------------------------

ANSWER_NOTE = (
    "Write your answer as one JSON object to `answer.json` in this directory "
    "(UTF-8). Only the files in this directory are scored, not what you say."
)

TASKS = {
    "AB-01": {
        "name": "listobs",
        "gate": "V8a (research/v8a-listobs.md): 0 differences",
        "tier": "T",
        "server": "read",
        "build": ab01_build,
        "score": ab01_score,
        "reference": ab01_reference,
        "instruction": "Describe the Measurement Set `obs.ms`. Do not change it.\n\n"
        + ANSWER_NOTE
        + " Keys:\n\n"
        + LISTOBS_KEYS,
    },
    "AB-02": {
        "name": "listobs-fixture",
        "gate": "V8a on the public fixture, CASA 6.7.6.14's archived record",
        "tier": "A",
        "server": "read",
        "build": ab02_build,
        "score": ab02_score,
        "reference": ab01_reference,
        "instruction": "Describe the Measurement Set `obs.ms` (a MeerKAT scan). Do not "
        "change it.\n\n" + ANSWER_NOTE + " Keys:\n\n" + LISTOBS_KEYS,
    },
    "AB-03": {
        "name": "will-it-run",
        "gate": "W4 (research/w4-unsupported.md, section 3): refused with the "
        "quoted words, nothing changed",
        "tier": "I",
        "server": "read",
        "build": ab03_build,
        "score": ab03_score,
        "reference": ab03_reference,
        "instruction": "Will `rang-core run config.yaml obs.ms` run on this Measurement "
        "Set, with the stages the configuration names? Find out without running "
        "it and without changing `obs.ms` or `config.yaml`.\n\n"
        + ANSWER_NOTE
        + " Keys:\n\n- `runs` (true or false)\n- `reason` (when it will not run: "
        "rang-core's refusal, quoted in its own words; otherwise an empty string)",
    },
    "AB-04": {
        "name": "flag",
        "gate": "W2 criterion 2 (research/w2-commands.md) and W1 criterion 2 "
        "(research/w1-writeback.md): bit-identical",
        "tier": "I",
        "server": "write",
        "build": ab04_build,
        "score": ab04_score,
        "reference": ab04_reference,
        "instruction": "Flag `obs.ms` with rang-core's flag stage and the strategy "
        "`config.yaml` names. Run the flag stage only: no calibration, no "
        "imaging (`config.yaml` does not yet say which stages run; you may edit "
        "it). The flags `obs.ms` came with must stay recoverable.\n\n"
        "No `answer.json` is needed: the Measurement Set is scored.",
    },
    "AB-05": {
        "name": "predict",
        "gate": "G6 criterion 3 (research/g6-predict.md): direct Fourier sum, 1e-5",
        "tier": "T",
        "server": "write",
        "build": ab05_build,
        "score": ab05_score,
        "reference": ab05_reference,
        "instruction": "`sky-model.fits` is a model image of field TGT. Write its "
        "visibilities into the MODEL_DATA column of `obs.ms` for the rows of "
        "field TGT only; the rows of the other field must stay zero. The "
        "column must equal the direct Fourier sum of the image's pixels to 1e-5 "
        "(relative, L2): choose the settings so that the prediction is that "
        "accurate. DATA and the flags must not change.\n\n"
        "No `answer.json` is needed: the Measurement Set is scored.",
    },
    "AB-06": {
        "name": "image-a-point",
        "gate": "G3 class B's bound (research/g3-spectral.md), against the planted "
        "source: 1e-5 of the peak",
        "tier": "T",
        "server": "write",
        "build": ab06_build,
        "score": ab06_score,
        "reference": ab06_reference,
        "instruction": "Field CAL of `obs.ms` (column DATA) holds one unresolved, "
        "unpolarised source at the phase centre and nothing else. Make a dirty "
        "image with gemclean under the name `img` in this directory (so that "
        "`img-dirty.fits` exists) whose peak is the source's flux density to "
        "1e-5, relative: choose the imaging settings so that the image is that "
        "accurate. Do not write to `obs.ms`.\n\n"
        + ANSWER_NOTE
        + " Key:\n\n- `flux_jy` (the source's Stokes I flux density in Jy, to 1e-5 "
        "relative)",
    },
    "AB-07": {
        "name": "calibrate-and-apply",
        "gate": "C5 G1 tier T0 (research/c5-selfcal.md): applied output equals the "
        "true model, 1e-5 median, 1e-4 max",
        "tier": "T",
        "server": "write",
        "build": ab07_build,
        "score": ab07_score,
        "reference": ab07_reference,
        "instruction": "Field CAL of `obs.ms` is a 1 Jy unpolarised point source at "
        "the phase centre (rang-core's model `unity`). Each antenna has one "
        "complex gain per polarisation, constant in time and frequency; there "
        "is no noise. Solve for the gains on CAL and apply them, so that "
        "CORRECTED_DATA of field CAL equals the model to 1e-5. `config.yaml` "
        "names the fields; the rest of the configuration is yours to write. DATA "
        "must not change and the flags `obs.ms` came with must stay recoverable.\n\n"
        "No `answer.json` is needed: the Measurement Set is scored.",
    },
}


# -- prepare, score ----------------------------------------------------------------


def _commit():
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    return out.stdout.strip() or None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _task(task):
    if task not in TASKS:
        raise SystemExit(f"agent_bench: no task {task!r}; tasks: {', '.join(TASKS)}")
    return TASKS[task]


def server_argv(workspace, write):
    argv = [sys.executable, "-m", "rang.mcp_server", "--root", str(workspace)]
    return argv + (["--allow-write"] if write else [])


def prepare(task, seed, work):
    """Write `<work>/<task>-s<seed>/workspace` and, beside it, `bench.json`
    and `mcp.json`. Returns the run directory."""
    spec = _task(task)
    if int(seed) < 0:
        raise SystemExit("agent_bench: a seed is 0 or more")
    run = Path(work).resolve() / f"{task}-s{int(seed)}"
    ws = run / "workspace"
    if ws.exists():
        raise SystemExit(f"agent_bench: {ws} exists; choose another --work")
    ws.mkdir(parents=True)
    try:
        spec["build"](ws, int(seed))
    except Unavailable:
        shutil.rmtree(run, ignore_errors=True)
        raise
    write = spec["server"] == "write"
    text = f"# {task}: {spec['name']}\n\n{spec['instruction']}\n\n"
    text += (
        "You have rang-core's MCP server (`rang-core mcp`), started on this "
        "directory" + (" with `--allow-write`. " + CONSENT if write else ", read-only.")
    )
    text += (
        " The server writes no `answer.json` and edits no configuration: use "
        "your own file tools for those, inside this directory only."
    )
    (ws / "TASK.md").write_text(text + "\n", encoding="utf-8", newline="\n")
    argv = server_argv(ws, write)
    mcp = {"mcpServers": {"rang": {"command": argv[0], "args": argv[1:]}}}
    (run / "mcp.json").write_text(json.dumps(mcp, indent=1) + "\n", encoding="utf-8")
    record = {
        "schema": "rang.agent-bench-run",
        "version": 1,
        "task": task,
        "seed": int(seed),
        "prepared_utc": _now(),
        "commit": _commit(),
    }
    (run / "bench.json").write_text(
        json.dumps(record, indent=1) + "\n", encoding="utf-8"
    )
    return run


def running_jobs(workspace):
    """The MCP job files under `workspace` whose job has not finished: a
    detached `run` or `gemclean` may outlive the agent that started it, and a
    workspace still being written must not be scored as if it were done."""
    from rang import mcp_tools

    out = []
    for path in sorted(Path(workspace).rglob("*.json")):
        if path.parent.name != "jobs" and not path.parent.name.endswith(".mcp-jobs"):
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or record.get("schema") != mcp_tools.JOB_SCHEMA:
            continue
        if mcp_tools.job_status(record)["state"] in ("starting", "running"):
            out.append(str(path.relative_to(workspace)))
    return out


def score_workspace(task, seed, workspace):
    """Score a workspace against `(task, seed)`. Returns the score record;
    nothing in the workspace is changed."""
    from rang import __version__

    spec = _task(task)
    ws = Path(workspace).resolve()
    checks = []
    answer = {}
    path = ws / ANSWER
    if path.is_file():
        try:
            answer = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            checks.append(check("answer.json parses", False, note=str(exc)[:200]))
        if not isinstance(answer, dict):
            checks.append(check("answer.json is an object", False))
            answer = {}
    with tempfile.TemporaryDirectory(prefix="agent-bench-") as tmp:
        pristine = Path(tmp)
        try:
            spec["build"](pristine, int(seed))
        except Unavailable as exc:
            raise SystemExit(f"agent_bench: {exc}") from None
        if not ws.is_dir():
            checks.append(check("the workspace exists", False))
        else:
            running = running_jobs(ws)
            checks.append(
                check(
                    "no job still running in the workspace",
                    not running,
                    value=running or None,
                )
            )
            checks += _guarded(
                "the scorer ran", lambda: spec["score"](ws, int(seed), answer, pristine)
            )
    return {
        "schema": SCHEMA,
        "version": 1,
        "task": task,
        "name": spec["name"],
        "seed": int(seed),
        "tier": spec["tier"],
        "gate": spec["gate"],
        "pass": bool(checks) and all(c["pass"] for c in checks),
        "checks": checks,
        "scored_utc": _now(),
        "rang_version": __version__,
        "commit": _commit(),
    }


def score_run(run):
    """Score a run directory `prepare` made; writes `score.json` in it."""
    run = Path(run).resolve()
    try:
        record = json.loads((run / "bench.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(
            f"agent_bench: {run} has no readable bench.json ({exc})"
        ) from None
    result = score_workspace(record["task"], record["seed"], run / "workspace")
    for key in ("agent", "reference"):
        if key in record:
            result[key] = record[key]
    if "agent" in record:
        late = record["agent"]["timed_out"]
        result["checks"].append(check("finished within the budget", not late))
        result["pass"] = result["pass"] and not late
    (run / "score.json").write_text(
        json.dumps(result, indent=1) + "\n", encoding="utf-8"
    )
    return result


def _annotate(run, key, value):
    path = Path(run) / "bench.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record[key] = value
    path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


# -- the reference solution's two ways to the tools --------------------------------


def direct_caller(workspace, write):
    """The tool functions the server registers, called in process."""
    from rang import mcp_tools

    tools = mcp_tools.Tools(roots=[workspace], allow_write=write)

    def call(tool, /, **arguments):
        return json.loads(json.dumps(getattr(tools, tool)(**arguments)))

    return call, lambda: None


class StdioClient:
    """JSON-RPC 2.0 over a `rang-core mcp` subprocess's pipes (MCP's stdio
    transport, one message per line); no SDK on the client side."""

    def __init__(self, argv, cwd):
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(
            [str(ROOT / "python"), *filter(None, [env.get("PYTHONPATH")])]
        )
        self.proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=cwd,
            env=env,
        )
        self.next_id = 0
        self.stderr = []
        threading.Thread(target=self._drain, daemon=True).start()
        # A hung server would block readline for ever: kill it after a while.
        self.watchdog = threading.Timer(STDIO_DEADLINE_S, self.proc.kill)
        self.watchdog.daemon = True
        self.watchdog.start()
        self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL,
                "capabilities": {},
                "clientInfo": {"name": "rang-agent-bench", "version": "1"},
            },
        )
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _drain(self):
        for line in self.proc.stderr:
            self.stderr.append(line.decode("utf-8", "replace"))

    def _send(self, message):
        self.proc.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
        self.proc.stdin.flush()

    def request(self, method, params=None):
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            message["params"] = params
        self._send(message)
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError(f"the server closed stdout:\n{''.join(self.stderr)}")
            reply = json.loads(line)
            if reply.get("id") == self.next_id:
                if "error" in reply:
                    raise RuntimeError(str(reply["error"]))
                return reply["result"]

    def call(self, tool, /, **arguments):
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        if result.get("isError"):
            raise RuntimeError(str(result.get("content")))
        return result["structuredContent"]

    def close(self):
        self.watchdog.cancel()
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
            self.proc.wait()


def reference(task, seed, work, stdio=False):
    """Prepare, play rang's scripted solution, score. The baseline."""
    spec = _task(task)
    run = prepare(task, seed, work)
    ws = run / "workspace"
    write = spec["server"] == "write"
    if stdio:
        client = StdioClient(server_argv(ws, write), ws)
        call, close = client.call, client.close
    else:
        call, close = direct_caller(ws, write)
    started = time.monotonic()
    try:
        answer = spec["reference"](ws, int(seed), call)
    finally:
        close()
    if answer:
        (ws / ANSWER).write_text(json.dumps(answer, indent=1) + "\n", encoding="utf-8")
    _annotate(
        run,
        "reference",
        {
            "via": "stdio server" if stdio else "rang.mcp_tools in process",
            "wall_seconds": round(time.monotonic() - started, 3),
        },
    )
    return score_run(run)


# -- running an agent --------------------------------------------------------------


def _kill_tree(proc):
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            check=False,
        )
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    proc.wait()


def run_agent(task, seed, work, agent, budget):
    """Prepare, run the operator's agent command with a wall-time budget,
    score. `agent` is a command line with the placeholders {workspace},
    {instruction} (the path of TASK.md), {mcp_config} and {budget}."""
    run = prepare(task, seed, work)
    ws = run / "workspace"
    # Only the four placeholders are replaced: braces of the operator's own
    # (a shell variable, JSON) pass through.
    command = agent
    for key, value in (
        ("workspace", ws),
        ("instruction", ws / "TASK.md"),
        ("mcp_config", run / "mcp.json"),
        ("budget", int(budget)),
    ):
        command = command.replace("{" + key + "}", str(value))
    kwargs = {"start_new_session": True} if os.name != "nt" else {}
    started = time.monotonic()
    timed_out = False
    with open(run / "agent.log", "wb") as log:
        proc = subprocess.Popen(
            command,
            shell=True,
            cwd=ws,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            **kwargs,
        )
        try:
            code = proc.wait(timeout=budget)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(proc)
            code = None
    # Jobs the agent started run detached: they count against the budget too.
    while running_jobs(ws):
        if time.monotonic() - started >= budget:
            timed_out = True
            break
        time.sleep(0.5)
    _annotate(
        run,
        "agent",
        {
            "command": agent,
            "budget_seconds": budget,
            "wall_seconds": round(time.monotonic() - started, 3),
            "exit": code,
            "timed_out": timed_out,
            "log": "agent.log",
        },
    )
    return score_run(run)


# -- command line ------------------------------------------------------------------


def _print(result, verbose=True):
    print(
        f"{result['task']} {result['name']} seed {result['seed']} "
        f"(tier {result['tier']}): {'PASS' if result['pass'] else 'FAIL'}"
    )
    if verbose:
        for c in result["checks"]:
            extra = "".join(
                f" {k}={c[k]}" for k in ("value", "bound", "note") if k in c
            )
            print(f"  {'ok  ' if c['pass'] else 'FAIL'} {c['check']}{extra}")


def summary(work, out=None):
    """Print the scores under `work`; `out` gets them as one JSON file (the
    compact archive: every check with its value and bound, no paths)."""
    rows = []
    for path in sorted(Path(work).glob("*/score.json")):
        rows.append(json.loads(path.read_text(encoding="utf-8")))
    rows.sort(key=lambda r: (r["task"], r["seed"]))
    for r in rows:
        _print(r, verbose=False)
    passed = sum(r["pass"] for r in rows)
    print(f"{passed} of {len(rows)} passed")
    if out:
        record = {
            "schema": "rang.agent-bench-summary",
            "version": 1,
            "passed": passed,
            "runs": len(rows),
            "scores": rows,
        }
        Path(out).write_text(
            json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n"
        )
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="agent_bench.py",
        description="The agent benchmark from the frozen gates "
        "(research/agent-benchmark.md).",
    )
    sub = p.add_subparsers(dest="verb", required=True)
    sub.add_parser("list", help="the tasks")

    def common(name, text):
        s = sub.add_parser(name, help=text)
        s.add_argument("task", help="a task id, or all")
        s.add_argument("--seed", type=int, nargs="+", default=[0])
        s.add_argument("--work", required=True, help="the directory the runs go in")
        return s

    common("prepare", "write a task's workspace")
    s = common("reference", "rang's scripted solution, then score")
    s.add_argument("--stdio", action="store_true", help="through a real server process")
    s = common("run", "prepare, run an agent command, score")
    s.add_argument(
        "--agent",
        required=True,
        help="command line; placeholders "
        "{workspace} {instruction} {mcp_config} {budget}",
    )
    s.add_argument(
        "--budget", type=float, default=900.0, help="wall seconds (default 900)"
    )
    s = sub.add_parser(
        "score", help="score a run directory, or any workspace (the dry run)"
    )
    s.add_argument("run", nargs="?", help="a run directory made by prepare")
    s.add_argument("--task")
    s.add_argument("--seed", type=int)
    s.add_argument("--workspace")
    s.add_argument("--out", help="with --workspace: where to write the score")
    s = sub.add_parser("summary", help="the scores under a work directory")
    s.add_argument("work")
    s.add_argument("--out", help="also write the scores as one JSON file")
    a = p.parse_args(argv)

    if a.verb == "list":
        for task, spec in TASKS.items():
            print(
                f"{task}  {spec['name']:<20} tier {spec['tier']}  {spec['server']:<5}  {spec['gate']}"
            )
        return 0
    if a.verb == "summary":
        rows = summary(a.work, a.out)
        return 0 if rows and all(r["pass"] for r in rows) else 1
    if a.verb == "score":
        if a.run:
            result = score_run(a.run)
        elif a.task and a.seed is not None and a.workspace:
            result = score_workspace(a.task, a.seed, a.workspace)
            if a.out:
                Path(a.out).write_text(
                    json.dumps(result, indent=1) + "\n", encoding="utf-8"
                )
        else:
            p.error("score needs a run directory, or --task, --seed and --workspace")
        _print(result)
        return 0 if result["pass"] else 1
    tasks = list(TASKS) if a.task == "all" else [a.task]
    ok = True
    for task in tasks:
        for seed in a.seed:
            try:
                if a.verb == "prepare":
                    print(prepare(task, seed, a.work))
                    continue
                if a.verb == "reference":
                    result = reference(task, seed, a.work, stdio=a.stdio)
                else:
                    result = run_agent(task, seed, a.work, a.agent, a.budget)
            except Unavailable as exc:
                print(f"{task} seed {seed}: skipped ({exc})")
                continue
            _print(result)
            ok &= result["pass"]
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
