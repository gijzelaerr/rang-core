# SPDX-License-Identifier: GPL-3.0-or-later
"""The stages of `snel flag | calibrate | apply | image | selfcal | run`
on a user's Measurement Set (task W2, research/w2-commands.md).

    from snel import core_config, core_pipeline
    config = core_config.validate_file("config.yaml", ["flag", "calibrate"])
    core_pipeline.execute(config, "config.yaml", "my.ms", ["flag", "calibrate"])

A run directory (default `<ms>.snel-run` beside the MS) holds `state.json`:
for each stage its status (`running`, `done`, `failed`, `stale`), the hash of
the configuration sections it depends on (`core_config.stage_hash`), times,
the flag version saved before it wrote, a summary and any error. `execute`
skips a finished stage whose hash is unchanged, refuses one whose
configuration changed unless it is forced, and runs a failed, interrupted or
stale one again. A stage that finishes marks every later finished stage
stale. The directory is bound to one MS and locked (fcntl on POSIX, msvcrt
on Windows) while a command runs.

Flag backups: before the first write ever made to the MS, its flags are
saved as the CASA flag version `snel_original`; before each stage writes
flags, they are saved again as `snel_<stage>_<UTC time>`
(`core_writeback.WriteBack`). The MODEL_DATA writes of image and selfcal
leave FLAG alone and save no version (E5-43, research/e5-prereview.md). A stage that ran before and is run again (it
failed, was killed, or is forced) first gets the flags back from the version
its last attempt saved, so its input is the same each time.

What runs: `flag` (the Tricolour port, per field, data description and scan,
as Tricolour groups rows), `calibrate` (calibrator models into MODEL_DATA
through `snel.calmodels` when `model.source` is setjy, manual or lsm; then
either the `complex` term, `core.solve_complex`, one solve per field and
scan, written as a QuartiCal gain store, or CARACal's K, G, B, A and F terms
in C1's order through `snel.cal_chain.run`, written as CASA tables, with
the A steps writing CORRECTED_DATA and FLAG of the calibrators; task C2e,
research/c2e-calibrate.md), `apply` (the complex terms on their own
solution bins, `snel.applycal.apply_complex`, or the CASA tables through
`snel.applycal.applycal`, into CORRECTED_DATA with FLAG OR'd; tasks W2b and
C2e), `image` (`gemclean` on a data column) and `selfcal` (task C5,
research/c5-selfcal.md: CARACal's rounds of image, model (predicted inside
the solve, or into MODEL_DATA with `selfcal.write_model`; P9), solve and
apply, one Sp, Sa or Sd term per round through
`snel.cal_selfcal`, then a final image).

Data a stage cannot run on (task W4, research/w4-unsupported.md) is refused
by `check_data` and `preflight` before anything is written, every problem at
once: several data descriptions in use, circular or single correlations, two
correlations for calibrate and apply, missing FLAG or FLAG_ROW, missing
weights, FIELD_IDs without a FIELD row, empty selections, ambiguous image
fields, and image when `data.scans` leaves out a scan of an imaged field or
on a data description other than 0.
Autocorrelations are flagged and corrected but left out of the solve.

An MSv4 store (`snel.msv4.is_store`, research/msv4-cli.md) takes the flag
stage and the calibrate stage with `complex` terms and a `unity` or `column`
model (research/msv4-calibrate.md; weights by research/msv4-weights.md,
rows in the store's order): the same run directory, with flag versions and
the journal in `<store>.flagversions/` (`snel.msv4_flags`), the apply
stage into the store's `corrected` group (research/msv4-apply.md), and the
image stage, GeMClean reading the store through `snel.msv4.ImageSource` in
the store's row order and writing nothing into it (research/msv4-image.md).
selfcal refuses a store.

Memory (task W3, research/w3-chunking.md): `flag`, `calibrate` and `apply`
read no visibility column whole. Chunk sizes follow from
`data.memory_limit_gb` (`snel.core_chunks`): `flag` takes blocks of
baselines of a group on the group's time grid, the `complex` solve chunks of
whole solution intervals with the stop test replayed (bit-identical to one
call), `apply` and the models row chunks. A limit below the smallest chunk is
refused by `preflight` (`memory_problems`) before anything is written.
"""

import contextlib
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from . import (
    cal_chain,
    cal_chunks,
    cal_gain,
    cal_refant,
    core,
    core_chunks,
    core_config,
    core_flag,
    core_malloc,
    core_model,
    core_ms,
    core_stage_profile,
    core_tasks,
    core_writeback,
    learned,
    legacy,
    meerkat,
)
from .formats import flagversions, quartical_store, weightversions

STATE_SCHEMA = "snel.run-state"
STATE_VERSION = 1
LINEAR = (9, 10, 11, 12)  # CORR_TYPE XX, XY, YX, YY
ORIGINAL = core_writeback.DEFAULT_BACKUP


class StageFailed(RuntimeError):
    """A stage ran and failed; the state file records it."""


class Refused(RuntimeError):
    """The data, the run directory or the configuration cannot be run."""


def _now():
    return _dt.datetime.now(_dt.timezone.utc)


def _iso(t=None):
    return (t or _now()).isoformat(timespec="seconds")


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path, payload):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, indent=1, sort_keys=True, default=str)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    _replace(tmp, path)


# On Windows os.replace onto a file another process has open fails with
# PermissionError (a sharing violation). `snel mcp`'s run_status reads
# state.json while the run writes it, which made the run itself fail after a
# finished stage (research/v030-review.md R-01; the job-file form was issue 30).
# Retry for a short while; elsewhere, or after the deadline, raise as before.
_SHARING_RETRY_S = 10.0


def _replace(tmp, path):
    deadline = time.monotonic() + _SHARING_RETRY_S
    delay = 0.001
    while True:
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= deadline:
                raise
            time.sleep(delay)
            delay = min(2 * delay, 0.05)


def default_run_dir(ms):
    ms = Path(ms).resolve()
    return legacy.run_dir(ms)


# -- the Measurement Set ---------------------------------------------------------


UNSUPPORTED = "(unsupported data, task W4: research/w4-unsupported.md)"
CORR_NAMES = {
    1: "I",
    2: "Q",
    3: "U",
    4: "V",
    5: "RR",
    6: "RL",
    7: "LR",
    8: "LL",
    9: "XX",
    10: "XY",
    11: "YX",
    12: "YY",
}
ALL_STAGES = frozenset(core_config.STAGES)
# Read whole by `inspect_ms` and kept for the stages (TIME for the solve
# grids and the flagger's time axis, task W3): counted in core_chunks.ROW_BYTES.
ROW_COLUMNS = (
    "FIELD_ID",
    "DATA_DESC_ID",
    "SCAN_NUMBER",
    "ANTENNA1",
    "ANTENNA2",
    "TIME",
)


# Rows of WEIGHT_SPECTRUM read by `_weight_spectrum_state` besides row 0, the
# first and last row of each data description (issue #382).
WEIGHT_SPECTRUM_SAMPLES = 16


def _cell_state(table, name, row, cell, *, ms=None):
    return core_writeback._spectrum_cell_state(
        table.path if ms is None else ms, table.getcol, name, row, cell
    )


def _weight_spectrum_state(ms, table, ddid, cell):
    """Whether WEIGHT_SPECTRUM is used (issue #382): its cells are read on
    row 0, the first and last row of each data description (`ddid`, per
    row) and `WEIGHT_SPECTRUM_SAMPLES` rows spread over the MS. Every one
    of the DATA shape: used. None written: not used, and the stages read
    WEIGHT, as WSClean does when row 0 is undefined (`isDefined(0)`, task
    W6). A mix, or a cell of another shape, is refused: judged on row 0
    alone, a column written on every row but the first was dropped
    silently, and one written on row 0 only was taken as present."""
    if len(ddid) == 0:
        return False
    rows = _sample_rows(ddid)
    states = {
        int(r): _cell_state(table, "WEIGHT_SPECTRUM", r, cell, ms=ms) for r in rows
    }
    found = set(states.values())
    if found == {"defined"}:
        return True
    if found == {"absent"}:
        core_ms.check_fallback(table, "WEIGHT_SPECTRUM")
        return False
    by = {k: [r for r, v in states.items() if v == k] for k in sorted(found)}
    text = "; ".join(f"{k} on rows {v[:5]}" for k, v in by.items())
    raise Refused(
        f"{ms}: WEIGHT_SPECTRUM cells are not all of the DATA shape {tuple(cell)} "
        f"or all unwritten in the rows read ({text}; 'shape' is a cell of "
        "another shape); rewrite the column on every row, or remove it so "
        f"WEIGHT is read (issue #382) {UNSUPPORTED}"
    )


def _sample_rows(ddid):
    """Row 0, the first and last row of each data description and
    `WEIGHT_SPECTRUM_SAMPLES` rows spread over the MS (issue #382)."""
    n = len(ddid)
    _, first = np.unique(ddid, return_index=True)
    _, last = np.unique(ddid[::-1], return_index=True)
    spread = np.linspace(0, n - 1, min(n, WEIGHT_SPECTRUM_SAMPLES)).astype(np.int64)
    return np.unique(np.concatenate([[0], first, n - 1 - last, spread]))


def _negative_weights(table, ddid, weight_spectrum):
    """The rows read by `_sample_rows` that hold a negative weight in the
    weight column the stages use (issue #507, research/owner-calls-2026-12-15.md
    option B): {"column", "rows", "sampled"}, or None. A sample, not a
    count: it costs a few rows per command; nothing is changed."""
    if len(ddid) == 0:
        return None
    column = "WEIGHT_SPECTRUM" if weight_spectrum else "WEIGHT"
    rows = []
    sampled = _sample_rows(ddid)
    for r in sampled:
        value = core_ms.read_array(table.path, table.getcol, column, r, 1)
        if (value < 0).any():
            rows.append(int(r))
    return {"column": column, "rows": rows, "sampled": len(sampled)} if rows else None


def negative_weight_warning(info):
    """The warning for `inspect_ms`'s `negative_weights`, or None."""
    found = info.get("negative_weights")
    if not found:
        return None
    return (
        f"{info['ms']}: {found['column']} holds negative weights (in "
        f"{len(found['rows'])} of the {found['sampled']} rows sampled, e.g. row "
        f"{found['rows'][0]}). snelkat uses them as given, as WSClean does; CASA's "
        "G and B solves skip them, its K solve uses them. Check how the MS was "
        "made (issue #507)"
    )


def corr_names(corr):
    return ", ".join(CORR_NAMES.get(int(c), str(int(c))) for c in corr)


def inspect_ms(ms):
    """What the stages need to know of `ms`. Refused only for what no stage
    can read (not an MS, no rows, no DATA, DATA cells of different shapes);
    what some stages cannot run is reported by `check_data`."""
    ms = Path(ms)
    if not (ms / "table.dat").is_file():
        raise Refused(f"{ms} is not a Measurement Set (no table.dat)")
    try:
        layout = core_writeback.layout(ms)
    except core_writeback.UnsupportedLayout as exc:
        raise Refused(f"{exc} {UNSUPPORTED}") from exc
    present = set(layout["columns"])
    with core_ms.open_table(ms) as t:
        rows = {name: np.asarray(t.getcol(name)) for name in ROW_COLUMNS}
        if "WEIGHT_SPECTRUM" not in present:
            core_ms.check_fallback(t, "WEIGHT_SPECTRUM")
        weight_spectrum = "WEIGHT_SPECTRUM" in present and _weight_spectrum_state(
            ms, t, rows["DATA_DESC_ID"], layout["cell"]
        )
        negative = (
            _negative_weights(t, rows["DATA_DESC_ID"], weight_spectrum)
            if weight_spectrum or "WEIGHT" in present
            else None
        )
    ddids = np.unique(rows["DATA_DESC_ID"])
    with core_ms.open_table(ms / "DATA_DESCRIPTION") as dd:
        spw_of = [int(s) for s in dd.getcol("SPECTRAL_WINDOW_ID")]
    ddid = int(ddids[0])
    spw = spw_of[ddid]
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as sw:
        chan_freq = np.asarray(sw.getcol("CHAN_FREQ", spw, 1)[0], np.float64)
        chan_width = np.asarray(sw.getcol("CHAN_WIDTH", spw, 1)[0], np.float64)
    with core_ms.open_table(ms / "ANTENNA") as an:
        positions = np.asarray(an.getcol("POSITION"), np.float64)
        antennas = [str(n) for n in an.getcol("NAME")]
    with core_ms.open_table(ms / "FIELD") as fd:
        names = [str(n) for n in fd.getcol("NAME")]
    telescope = ""
    if (ms / "OBSERVATION" / "table.dat").is_file():
        with core_ms.open_table(ms / "OBSERVATION") as ob:
            if ob.nrows and "TELESCOPE_NAME" in ob.colnames():
                telescope = str(ob.getcol("TELESCOPE_NAME")[0]).strip()
    corr = tuple(int(c) for c in layout["corr_type"])
    auto = rows["ANTENNA1"] == rows["ANTENNA2"]
    return {
        "ms": ms,
        "nrows": layout["nrows"],
        "cell": layout["cell"],
        "columns": sorted(present),
        "ddid": ddid,
        "ddids": ddids.tolist(),
        "spws": sorted({spw_of[int(d)] for d in ddids}),
        "spw": spw,
        "chan_freq": chan_freq,
        "chan_width": chan_width,
        "corr_type": np.asarray(corr, np.int32),
        "antenna_position": positions,
        "antennas": antennas,
        "fields": names,
        "telescope": telescope,
        "field_ids_in_use": np.unique(rows["FIELD_ID"]).tolist(),
        "scans": np.unique(rows["SCAN_NUMBER"]).tolist(),
        "weight_spectrum": weight_spectrum,
        "negative_weights": negative,  # issue #507: a sample
        "autocorrelations": int(auto.sum()),
        "rows": rows,
    }


def scope_warnings(info):
    """[message] for data outside the tested scope that snelkat still runs on
    (E5-39, research/e5-prereview.md): snelkat is tested on MeerKAT only
    (research/meerkat-scope.md), and its defaults (Tricolour's static masks,
    `feed_angle_rotation`, CARACal's refant rules) are MeerKAT's. Not refused,
    so that other telescopes (LOFAR) can be tried."""
    name = info.get("telescope", "")
    if name and not name.upper().startswith("MEERKAT"):
        text = (
            f"{info['ms']} is from {name}, not MeerKAT: snelkat is tested on MeerKAT "
            "only and its defaults (Tricolour's static masks, feed_angle_rotation, "
            f"refant: auto) are MeerKAT's; check every stage's output {UNSUPPORTED}"
        )
        out = [text]
    else:
        out = []
    band = band_warning(info.get("chan_freq"))
    if band:
        out.append(band)
    negative = negative_weight_warning(info)
    if negative:
        out.append(negative)
    return out


def image_warnings(config, info, stages):
    """[message] for an image whose pixels undersample the synthesised beam
    (pixel scale coarser than a third of lambda/B at the top frequency, B the
    longest baseline between the antennas in use) or whose field of view is
    wider than twice the primary beam FWHM (1.13 lambda/D at the bottom
    frequency) (issue #328). Warnings, not refusals; both use the antenna
    positions, so the beam is the finest any projection gives."""
    if not ({"image", "selfcal"} & set(stages)):
        return []
    img = config["image"]
    if img["scale"] is None or img["size"] is None:
        return []
    try:
        scale = core_config.parse_angle(img["scale"])
    except ValueError:
        return []
    if info.get("antenna_position") is None or info.get("chan_freq") is None:
        return []
    pos = np.asarray(info["antenna_position"], np.float64)
    rows = info.get("rows") or {}
    used = np.arange(len(pos))
    if "ANTENNA1" in rows:
        used = np.unique(np.concatenate([rows["ANTENNA1"], rows["ANTENNA2"]]))
    pos = pos[used]
    freq = np.asarray(info["chan_freq"], np.float64)
    if len(pos) < 2 or not len(freq) or freq.min() <= 0:
        return []
    out = []
    diff = pos[:, None, :] - pos[None, :, :]
    longest = float(np.sqrt((diff**2).sum(axis=-1)).max())
    asec = np.degrees(1.0) * 3600.0
    if longest > 0:
        beam = 299_792_458.0 / freq.max() / longest
        if scale > beam / 3:
            out.append(
                f"image.scale {img['scale']} is coarser than a third of the "
                f"synthesised beam ({beam * asec:.3g} asec at {freq.max() / 1e6:.0f} MHz "
                f"on the {longest / 1000:.3g} km longest baseline): the image "
                f"undersamples the beam; use {beam * asec / 4:.2g}asec or finer"
            )
    try:
        with core_ms.open_table(Path(info["ms"]) / "ANTENNA") as t:
            dish = float(np.median(np.asarray(t.getcol("DISH_DIAMETER"))[used]))
    except (OSError, KeyError, IndexError, ValueError):
        dish = 0.0
    if dish > 0:
        fwhm = 1.13 * 299_792_458.0 / freq.min() / dish
        size = img["size"]
        width = max(size) * scale if isinstance(size, list) else size * scale
        if width > 2 * fwhm:
            out.append(
                f"image.size x image.scale is {np.degrees(width):.3g} deg, more than "
                f"twice the primary beam FWHM ({np.degrees(fwhm):.3g} deg at "
                f"{freq.min() / 1e6:.0f} MHz for {dish:g} m dishes)"
            )
    return out


def strategy_width_warnings(config, config_path, info, stages):
    """[message] for a Tricolour strategy that runs on channels more than
    twice as wide as the ones it was written for (issue #203). A strategy's
    frequency windows count channels, so on 8x averaged data each is 8x wider
    in MHz: the dominant cause of 96-97 % flagged on the ESO 137-006
    showcase's averaged calibrators (research/cal-avg-flag.md section 2).
    Only strategies whose width snelkat knows are checked
    (`strategies.written_for`). Narrower channels are not warned about: no
    measurement shows harm there. A warning, not a refusal; nothing else
    changes."""
    from . import strategies

    width = np.abs(np.asarray(info.get("chan_width", ()), np.float64)).ravel()
    width = width[width > 0]
    if not width.size:
        return []
    have = float(np.median(width))
    values = {}  # strategy value -> where it is set
    if "flag" in stages:
        value = config["flag"].get("strategy")
        if isinstance(value, dict):
            for key, v in value.items():
                values.setdefault(v, f"flag.strategy.{key}")
        elif value is not None:
            values.setdefault(value, "flag.strategy")
    if "calibrate" in stages:
        default = config["flag"].get("strategy")
        for section in ("primary", "secondary"):
            for term in config["calibrate"][section]["terms"]:
                if term.get("type") != "A":
                    continue
                v = term.get("strategy") or default
                if isinstance(v, str):
                    values.setdefault(v, f"calibrate.{section} {term['name']}.strategy")
    out = []
    for value, where in values.items():
        if not isinstance(value, str):
            continue
        file = None if strategies.is_name(value) else _resolve_path(value, config_path)
        want, label = strategies.written_for(value, file)
        if want is None or have <= 2 * want:
            continue
        ratio = have / want
        out.append(
            f"{where}: {label} was written for {want / 1e3:.6g} kHz channels "
            f"(MeerKAT 4k L band) and {info['ms']} has {have / 1e3:.6g} kHz, "
            f"{ratio:.3g}x wider: its frequency windows count channels, so each "
            f"spans {ratio:.3g}x more MHz than it was tuned for (8x averaged "
            "calibrators flagged 96-97 % this way, research/cal-avg-flag.md). "
            "Flag at the native resolution first, then average with `snel "
            "split --chanbin N` (an averaged cell is flagged when every cell in "
            "it is)"
        )
    return out


# MeerKAT L band, the only band snelkat is validated on (research/uhf-scope.md,
# decision D6; research/meerkat-scope.md). Channel centres outside it (UHF
# 544-1088 MHz, S band) are warned about, not refused; the band is named
# (`meerkat.band`, issue #11).
L_BAND_HZ = meerkat.BANDS_HZ["L"]
_BAND_SLACK_HZ = meerkat.BAND_SLACK_HZ
# The note of each band's gate, which lists the rows it misses (issue #341).
BAND_GATE_NOTES = {
    "UHF": "research/uhf-gate.md",
    "S": "research/sband-gate.md",
}


def band_warning(chan_freq):
    """One warning when any channel centre lies outside MeerKAT L band, or
    None."""
    if chan_freq is None:
        return None
    freq = np.asarray(chan_freq, np.float64).ravel()
    if freq.size == 0:
        return None
    lo, hi = float(freq.min()), float(freq.max())
    if lo >= L_BAND_HZ[0] - _BAND_SLACK_HZ and hi <= L_BAND_HZ[1] + _BAND_SLACK_HZ:
        return None
    name = meerkat.band(freq)
    which = f"MeerKAT {name} band" if name else "no single MeerKAT band"
    gate = BAND_GATE_NOTES.get(name)
    runs = (
        f"{name} band runs but is not validated; the gate rows it misses are in "
        f"{gate} and docs/limits.md"
        if gate
        else "see docs/limits.md"
    )
    return (
        f"channels at {lo / 1e6:.1f}-{hi / 1e6:.1f} MHz ({which}) reach outside MeerKAT "
        f"L band ({L_BAND_HZ[0] / 1e6:.0f}-{L_BAND_HZ[1] / 1e6:.0f} MHz): only L band "
        f"is validated; {runs}"
    )


def check_data(config, info, stages):
    """[message] for every property of the MS that one of `stages` cannot
    run on (task W4, research/w4-unsupported.md), all at once."""
    stages = [s for s in core_config.STAGES if s in stages]
    ms, out = info["ms"], []

    def no(which, text):
        hit = [s for s in stages if s in which]
        if hit:
            out.append(f"{', '.join(hit)}: {text} {UNSUPPORTED}")

    columns = set(info["columns"])
    for name in ("FLAG", "FLAG_ROW"):
        if name not in columns:
            no(
                ALL_STAGES,
                f"{ms} has no {name} column; it is required by the Measurement Set "
                "definition, every stage reads it and every flag version saves it",
            )
    nfield = len(info["fields"])
    stray = [f for f in info["field_ids_in_use"] if not 0 <= f < nfield]
    if stray:
        counts = [int((info["rows"]["FIELD_ID"] == f).sum()) for f in stray]
        no(
            ALL_STAGES,
            f"FIELD_ID {', '.join(map(str, stray))} ({sum(counts)} rows) has no FIELD "
            f"row (the FIELD table has {nfield} rows)",
        )
    if len(info["ddids"]) > 1:
        no(
            ALL_STAGES,
            f"{ms} uses {len(info['ddids'])} data descriptions {info['ddids']} "
            f"(spectral windows {info['spws']}); snelkat reads one: write-back, the "
            "solves and gemclean take one window and one correlation setup. Split one "
            "window out first, for example with CASA split or mstransform (spw=...)",
        )
    corr = tuple(int(c) for c in info["corr_type"])
    names = corr_names(corr)
    if any(c in (5, 6, 7, 8) for c in corr):
        no(
            ALL_STAGES,
            f"correlations {names}: circular feeds; snelkat handles MeerKAT's "
            "linear feeds only (research/meerkat-scope.md)",
        )
    elif len(corr) == 1:
        no(
            ALL_STAGES,
            f"one correlation ({names}): the flagger needs polarised intensity and "
            "Stokes I needs XX and YY",
        )
    elif sorted(corr) == list(LINEAR) and corr != LINEAR:
        no(
            ALL_STAGES,
            f"correlations in the order {names}; snelkat needs the order "
            "XX, XY, YX, YY",
        )
    elif corr == (9, 12):
        no(
            ("calibrate", "apply", "selfcal"),
            f"correlations {names}: the solves and the apply kernel take four "
            "correlations (XX, XY, YX, YY), including the diagonal K, G and B "
            "terms",
        )
        try:
            pols = core_config.parse_pol(config["image"]["pol"])
        except ValueError:
            pols = []
        if {"U", "V"} & set(pols):
            no(
                ("image",),
                f"correlations {names}: image.pol {config['image']['pol']!r} needs "
                "XY and YX for Stokes U and V (task G9)",
            )
    elif corr != LINEAR:
        no(
            ALL_STAGES,
            f"correlations {names}: snelkat needs XX, XY, YX, YY (flag and image "
            "also take XX, YY)",
        )
    weights = info["weight_spectrum"] or "WEIGHT" in columns
    if not weights and config["data"]["weights"] == "as_is":
        no(
            ("calibrate",),
            f"{ms} has no WEIGHT_SPECTRUM or WEIGHT (data.weights: as_is reads them); "
            "set data.weights: uniform to solve with unit weights",
        )
    # gemclean reads WEIGHT where row 0 of WEIGHT_SPECTRUM holds no cell, as
    # WSClean does, and no weights with data.weights: uniform (task W6).
    if not weights and config["data"]["weights"] == "as_is":
        no(
            ("image", "selfcal"),
            f"{ms} has no WEIGHT_SPECTRUM or WEIGHT (data.weights: as_is reads them); "
            "set data.weights: uniform to image with unit weights",
        )
    if len(info["ddids"]) == 1 and info["ddid"] != 0:
        no(
            ("image", "selfcal"),
            f"every row is on DATA_DESC_ID {info['ddid']}; gemclean images data "
            "description 0 only",
        )
    return out


def resolve_fields(tokens, config, info, where):
    """FIELD ids of a list of tokens: `all`, role names (expanded through
    `fields`), FIELD names or ids."""
    out, missing = set(), []
    names = info["fields"]
    for token in tokens or []:
        if token == "all":
            out.update(range(len(names)))
        elif isinstance(token, str) and token in core_config.ROLES:
            members = config["fields"][token]
            if token == "bpcal" and not members:
                members = config["fields"]["fcal"]
            if not members:
                missing.append(f"role {token!r} has no fields (set fields.{token})")
            for member in members:
                out.update(resolve_fields([member], config, info, where))
        elif isinstance(token, int) and info.get("kind") == "msv4":
            missing.append(
                f"field id {token}: an MSv4 store takes all, roles and field names "
                "(research/msv4-calibrate.md)"
            )
        elif isinstance(token, str) and token in info.get("field_aliases", {}):
            out.add(info["field_aliases"][token])  # xradio's <name>_<id>
        elif isinstance(token, int):
            if 0 <= token < len(names):
                out.add(token)
            else:
                missing.append(f"field id {token} (the MS has {len(names)})")
        elif token in names:
            out.update(i for i, n in enumerate(names) if n == token)
        else:
            missing.append(f"field {token!r} (the MS has {names})")
    if missing:
        raise Refused(f"{where}: " + "; ".join(missing))
    return sorted(out)


def _leaves(tokens, config):
    """Each FIELD name or id a field list names, roles expanded (not `all`)."""
    for token in tokens or []:
        if token == "all":
            continue
        if isinstance(token, str) and token in core_config.ROLES:
            members = config["fields"][token]
            if token == "bpcal" and not members:
                members = config["fields"]["fcal"]
            yield from _leaves(members, config)
        else:
            yield token


def count_rows(info, field_ids, scans=(), cross=False):
    """Rows of `field_ids` (in `scans`, when given; cross-correlations only
    with `cross`)."""
    rows = info["rows"]
    keep = np.isin(rows["FIELD_ID"], list(field_ids))
    if scans:
        keep &= np.isin(rows["SCAN_NUMBER"], list(scans))
    if cross:
        keep &= rows["ANTENNA1"] != rows["ANTENNA2"]
    return int(keep.sum())


def _selection_problems(config, info, lists):
    """Empty selections and ambiguous image fields (task W4): a named field
    with no rows, a stage or term whose fields have no rows in `data.scans`,
    and a FIELD name of several fields in image.fields."""
    problems = []
    scans = config["data"]["scans"]
    for where, tokens, stage in lists:
        for leaf in _leaves(tokens, config):
            ids = resolve_fields([leaf], config, info, where)
            if not count_rows(info, ids):
                problems.append(f"{where}: field {leaf!r} has no rows")
            elif stage == "image" and isinstance(leaf, str) and len(ids) > 1:
                problems.append(
                    f"{where}: the name {leaf!r} is used by field ids {ids}; give the "
                    "field id (one image per field)"
                )
        ids = resolve_fields(tokens, config, info, where)
        if stage == "image" and scans:
            # One image per field: each needs cross-correlation rows in the scans.
            for f in ids:
                if not count_rows(info, [f], scans, cross=True):
                    problems.append(
                        f"{where}, data.scans: no rows of field {info['fields'][f]!r} "
                        f"in scans {scans} (the MS has scans {info['scans']})"
                    )
        if stage in ("flag", "calibrate") and ids and scans:
            cross = stage == "calibrate"
            if not count_rows(info, ids, scans, cross=cross):
                names = [info["fields"][f] for f in ids]
                problems.append(
                    f"{where}, data.scans: no rows of fields {names} in scans {scans} "
                    f"(the MS has scans {info['scans']})"
                )
        if stage == "line":
            if len(ids) != 1:
                problems.append(f"{where}: one field, not {len(ids)} ({ids})")
            elif tokens == ["all"] and not count_rows(info, ids):
                problems.append(
                    f"{where}: field {info['fields'][ids[0]]!r} has no rows"
                )
    return problems


def preflight(config, info, stages):
    """Check the data for the stages (`check_data`) and resolve every field
    list they use, before anything is written."""
    problems = check_data(config, info, stages)
    problems += core_tasks.problems(config)  # research/chunk-task-api.md
    lists = []
    if "flag" in stages:
        lists.append(("flag.fields", config["flag"]["fields"], "flag"))
    if "calibrate" in stages:
        for section in core_config.CALIBRATE_SECTIONS:
            block = config["calibrate"][section]
            for i, term in enumerate(block["terms"]):
                lists.append(
                    (
                        f"calibrate.{section}.terms[{i}].field",
                        term["field"] or block["field"],
                        "calibrate",
                    )
                )
    if "image" in stages or "selfcal" in stages:  # selfcal images (task C5)
        lists.append(("image.fields", config["image"]["fields"], "image"))
    if "apply" in stages:
        for i, target in enumerate(config["apply"]["targets"]):
            lists.append((f"apply.targets[{i}].field", target["field"], "apply"))
    if "line" in stages:
        lists.append(("line.field", config["line"]["field"], "line"))
    resolved = []
    for item in lists:
        try:
            resolve_fields(item[1], config, info, item[0])
        except Refused as exc:
            problems.append(str(exc))
        else:
            resolved.append(item)
    strategy = config["flag"]["strategy"]
    if any(item[0] == "flag.fields" for item in resolved) and isinstance(
        strategy, dict
    ):  # issue #199: every flagged field has one strategy
        try:
            fields = resolve_fields(config["flag"]["fields"], config, info, "")
            strategy_by_field(strategy, config, info, fields)
        except Refused as exc:
            problems.append(str(exc))
    if "flag" in stages and config["flag"]["pre"]:  # issue #201
        if info.get("kind") == "msv4":
            problems.append("flag.pre: Measurement Sets only, not an MSv4 store")
        else:
            problems += flag_pre_plans(config, info["ms"])[1]
    problems += _selection_problems(config, info, resolved)
    # Every check that needs only the configuration and the MS's tables runs
    # whatever else failed; the ones below `ready` need supported data and
    # resolved, non-empty field lists, and are named as not checked when
    # those failed (issue #324).
    ready = not problems
    problems += column_problems(config, info, stages)
    problems += refant_problems(config, info["antennas"], stages)
    if "calibrate" in stages:
        model = config["calibrate"]["model"]
        if model["source"] == "column" and model["column"] not in info["columns"]:
            problems.append(
                f"calibrate.model.column: {info['ms']} has no {model['column']} "
                "(write a calibrator model with model.source setjy, manual or lsm, "
                "or MODEL_DATA from an image with image.write_model: true)"
            )
    if ready:
        problems += _dependent_problems(config, info, stages)
    else:
        skipped = ["the memory estimate"]
        if "apply" in stages:
            skipped.insert(0, "complex-term transfer (apply)")
        if "calibrate" in stages:
            cal = config["calibrate"]
            skipped[:0] = [
                text
                for text, used in (
                    ("setjy model", cal["model"]["source"] == "setjy"),
                    ("polcal model", bool(cal["polcal"]["terms"])),
                    (
                        "refant: auto",
                        uses_chain(config) and cal_refant.uses_auto(config),
                    ),
                )
                if used
            ]
        problems.append(
            f"not checked: {', '.join(skipped)}; they need the problems above "
            "fixed first"
        )
    if problems:
        raise Refused("\n".join(problems))


def _dependent_problems(config, info, stages):
    """`preflight`'s checks that need supported data and resolved fields."""
    problems = []
    if "apply" in stages:
        solved = complex_fields(config, info)
        for i, target in enumerate(config["apply"]["targets"]):
            fields = resolve_fields(
                target["field"], config, info, f"apply.targets[{i}].field"
            )
            for name in target["tables"]:
                if name not in solved:
                    continue
                other = [info["fields"][f] for f in fields if f not in solved[name]]
                if other:
                    problems.append(
                        f"apply.targets[{i}]: the complex term {name!r} is not solved "
                        f"on {other}; a complex term is applied only where it was "
                        "solved (research/c4b-apply-ms.md, owner decision 2): solve "
                        "G and F terms to transfer gains"
                    )
    if "calibrate" in stages:
        problems += _setjy_problems(config, info)
        problems += _polcal_problems(config, info)
        if uses_chain(config):
            problems += cal_refant.problems(config, info["ms"])  # task E0
    problems += memory_problems(config, info, stages)
    return problems


def column_problems(config, info, stages):
    """[message] for each data column a stage reads that the MS lacks and no
    earlier stage of this run writes (issue #329): `flag.column`, an explicit
    `image.column` (apply writes `apply.column`; calibrate writes MODEL_DATA
    when it writes a model). `calibrate.model.column` is checked by
    `preflight`, `calibrate.polcal.model.column` by `_polcal_problems`; the
    selfcal columns depend on the run directory's state and are checked by
    the stage."""
    have = set(info["columns"])
    out = []
    if "flag" in stages and config["flag"]["column"] not in have:
        out.append(f"flag.column: {info['ms']} has no {config['flag']['column']}")
    column = config["image"]["column"]
    if "image" in stages and column != "auto":
        written = set()
        if "apply" in stages:
            written.add(config["apply"]["column"])
        if "calibrate" in stages and _writes_model(config):
            written.add("MODEL_DATA")
        if column not in have | written:
            out.append(
                f"image.column: {info['ms']} has no {column}, and no earlier stage "
                "of this run writes it"
            )
    return out


def _writes_model(config):
    """Whether calibrate writes MODEL_DATA: a setjy, manual or lsm model, or
    an nrao or pb2013 polcal model."""
    cal = config["calibrate"]
    polcal = cal["polcal"]["model"]["source"]
    return cal["model"]["source"] in ("setjy", "manual", "lsm") or polcal in (
        "nrao",
        "pb2013",
    )


def refant_problems(config, antennas, stages):
    """[message] for every explicit reference antenna the stages would use
    that is not in the ANTENNA table `antennas` (names): a name not among
    them, an index out of range (issue #322). The solvers take a string as
    a name and an integer as an index, so does this; `auto` is checked by
    `cal_refant.problems`."""
    slots = []
    if "calibrate" in stages:
        cal = config["calibrate"]
        slots.append(("calibrate.refant", cal["refant"]))
        for section in core_config.CALIBRATE_SECTIONS:
            for i, term in enumerate(cal[section]["terms"]):
                if term.get("refant") is not None:
                    where = f"calibrate.{section}.terms[{i}].refant"
                    slots.append((where, term["refant"]))
    if "selfcal" in stages:  # selfcal_refant: selfcal.refant, else calibrate.refant
        if config["selfcal"]["refant"] is not None:
            slots.append(("selfcal.refant", config["selfcal"]["refant"]))
        elif "calibrate" not in stages:
            slots.append(("calibrate.refant", config["calibrate"]["refant"]))
    out = []
    for where, refant in slots:
        if refant is None or cal_refant.is_chosen(refant):
            continue
        for r in refant:
            if isinstance(r, str):
                if r not in antennas:
                    shown = ", ".join(antennas[:3]) + (
                        ", ..." if len(antennas) > 3 else ""
                    )
                    out.append(
                        f"{where}: no antenna named {r!r} in the ANTENNA table "
                        f"({len(antennas)} antennas: {shown})"
                    )
            elif not 0 <= int(r) < len(antennas):
                out.append(
                    f"{where}: no antenna {r} (the ANTENNA table has {len(antennas)} "
                    f"rows, 0-{len(antennas) - 1})"
                )
    return out


def _setjy_problems(config, info):
    """What `snel.fluxstd` would refuse when calibrate writes a setjy model
    (issue #76): a primary field not in the standard, a model not verified
    against CASA, or channels outside the model's range without
    `calibrate.model.extrapolate`. Checked on the MS's first spectral
    window (`inspect_ms`); the run writes every window."""
    from . import fluxstd

    model = config["calibrate"]["model"]
    if model["source"] != "setjy":
        return []
    standard = model["standard"] or "Stevens-Reynolds 2016"
    block = config["calibrate"]["primary"]
    fields = set()
    for term in block["terms"]:
        fields.update(
            resolve_fields(
                term["field"] or block["field"], config, info, "calibrate.primary"
            )
        )
    out = []
    for f in sorted(fields):
        name = info["fields"][f]
        try:
            fluxstd.flux(
                name,
                info["chan_freq"],
                standard,
                extrapolate=bool(model["extrapolate"]),
            )
        except ValueError as err:
            text = str(err).replace(
                "pass extrapolate=True",
                "set calibrate.model.extrapolate: true (issue #77)",
            )
            out.append(f"calibrate.model: primary field {name!r}: {text}")
    return out


def _polcal_problems(config, info):
    """The polcal model's names and column, before anything is written
    (task C6w)."""
    from . import calmodels

    pm = config["calibrate"]["polcal"]["model"]
    out = []
    fields = polcal_fields(config, info)
    if not fields:
        return out
    if pm["source"] == "column" and pm["column"] not in info["columns"]:
        out.append(f"calibrate.polcal.model.column: {info['ms']} has no {pm['column']}")
    if pm["source"] == "pb2013":
        for field, name in polcal_models(config, info):
            try:
                calmodels.pb2013_xcal(name, info.get("chan_freq"))
            except ValueError as err:
                out.append(
                    f"calibrate.polcal.model: field {info['fields'][field]!r}: {err}"
                )
        return out
    for field, name in polcal_models(config, info):
        key = calmodels.NRAO_XCAL_ALIASES.get(name, name)
        if key not in calmodels.NRAO_XCAL:
            out.append(
                f"calibrate.polcal.model: field {info['fields'][field]!r} has no NRAO "
                f"model under the name {name!r}; set calibrate.polcal.model.name to "
                f"one of {sorted(calmodels.NRAO_XCAL)} (or an alias "
                f"{sorted(calmodels.NRAO_XCAL_ALIASES)}), or use source: column"
            )
            continue
        try:
            calmodels.nrao_xcal(name, info.get("chan_freq"))
        except ValueError as err:
            out.append(
                f"calibrate.polcal.model: field {info['fields'][field]!r}: {err}"
            )
    return out


def memory_problems(config, info, stages):
    """[message] for each stage whose smallest chunk does not fit
    `data.memory_limit_gb` (task W3, research/w3-chunking.md): the process
    and its row metadata, one baseline of a flag group, one row of apply and
    of the models, one solution interval of a solve."""
    plan = core_chunks.budget(config, info)
    where = "data.memory_limit_gb"
    try:
        _ = plan.chunk_bytes
    except core_chunks.MemoryLimitError as exc:
        return [f"{', '.join(stages)}: {exc}"]
    out = []
    checks = {
        "flag": "flag",
        "apply": "apply",
        "calibrate": "model",
        "selfcal": "apply",
    }
    for stage, kind in checks.items():
        if stage in stages:
            try:
                plan.rows(kind)
            except core_chunks.MemoryLimitError as exc:
                out.append(f"{stage}: {exc}")
    if out:
        return out
    rows = info["rows"]
    if "flag" in stages:
        fields = resolve_fields(config["flag"]["fields"], config, info, "flag.fields")
        selected = _selected_rows(rows, fields, config["data"]["scans"])
        max_rows = plan.rows("flag", capped=False)
        for (field, _, scan), idx in _groups(rows, selected).items():
            # The smallest flag block is one baseline on the group's times.
            ntime = len(np.unique(rows["TIME"][idx]))
            if ntime > max_rows:
                out.append(
                    f"flag: field {info['fields'][field]!r} scan {scan} has {ntime} "
                    f"times, and one baseline of it needs "
                    f"{plan.need_gb('flag', ntime * np.prod(info['cell'])):.2f} GiB; "
                    f"raise {where}"
                )
    if "calibrate" in stages:
        max_cells = plan.cells("calibrate", capped=False)
        ncorr = info["cell"][1]
        for section in core_config.CALIBRATE_SECTIONS:
            for i, term in enumerate(config["calibrate"][section]["terms"]):
                if term["type"] != "complex":
                    continue
                _, selected = solve_rows(config, info, section, term)
                for (field, _, scan), idx in _groups(rows, selected).items():
                    _, tb, fb, _, _ = partition_grid(info, idx, term)
                    chunks, largest = core_chunks.solve_chunks(tb, fb, max_cells, ncorr)
                    if chunks is None:
                        out.append(
                            f"calibrate.{section}.terms[{i}] ({term['name']}): one "
                            f"solution interval of field {info['fields'][field]!r} "
                            f"scan {scan} holds {largest} visibility cells and needs "
                            f"{plan.need_gb('calibrate', largest):.3f} GiB, above "
                            f"{where} {plan.limit_text}; raise the limit, or use a "
                            "shorter solint or a smaller freqint (a solution interval "
                            "is solved whole)"
                        )
        out += chain_memory_problems(config, info, plan)
    return out


# The chain terms solved per interval and channel (task W3b): their smallest
# chunk is one channel of one interval.
PER_CHANNEL_TERMS = ("B", "Xf", "Df")


def chain_chunk_plans(config, info, plan):
    """[(where, term, field, chunks or MemoryLimitError)] for every K, G,
    B, F, Gpol, KCROSS, Xf and Df solve (one per field) of the chain (task
    W3b, research/w3b-chainchunks.md): the chunks `snel.cal_chunks.plan`
    gives that solve under `plan` (a `core_chunks.Budget`), as the library
    computes them. With `calibrate.average_time` (task E2) the chunks are
    of the rows averaged in time within each interval
    (`snel.cal_chunks.Average`)."""
    from . import cal_chunks, cal_gain

    out, rows = [], info["rows"]
    chain = plan.chain()
    average = bool(config["calibrate"].get("average_time"))
    for section in core_config.CALIBRATE_SECTIONS:
        block = config["calibrate"][section]
        for i, term in enumerate(block["terms"]):
            if term["type"] not in core_config.CHAIN_TERMS or term["type"] == "A":
                continue
            fields = resolve_fields(
                term["field"] or block["field"], config, info, f"calibrate.{section}"
            )
            where = f"calibrate.{section}.terms[{i}] ({term['name']}, {term['type']})"
            for f in fields:
                idx = _selected_rows(rows, [f], config["data"]["scans"])
                if not len(idx):
                    continue
                tb, _ = cal_gain.solint_bins(
                    rows["TIME"][idx], rows["SCAN_NUMBER"][idx], rows["FIELD_ID"][idx],
                    term["solint"] or "inf", term["combine"] or "",
                )  # fmt: skip
                avg = None
                if average:
                    avg = cal_chunks.Average(
                        tb, rows["ANTENNA1"][idx], rows["ANTENNA2"][idx],
                        np.zeros(len(idx), bool),
                    )  # fmt: skip
                    tb = avg.time_bin
                try:
                    chunks, _ = cal_chunks.plan(
                        tb, info["cell"][0], info["cell"][1], chain,
                        per_channel=term["type"] in PER_CHANNEL_TERMS,
                        what=f"field {info['fields'][f]!r}", average=avg,
                    )  # fmt: skip
                except core_chunks.MemoryLimitError as exc:
                    chunks = exc
                out.append((where, term, f, chunks))
    return out


def chain_memory_problems(config, info, plan):
    """[message] for each chain term (tasks C2e, C6w) whose smallest unit
    does not fit `data.memory_limit_gb` (task W3b): one solution interval
    of a field with all its channels (K, G, F, Gpol, KCROSS), one channel
    of one interval and one whole row (B, Xf, Df), or one baseline of an A
    step's flag group on its time grid. Everything else runs in chunks."""
    out = []
    try:
        plan.chain()
    except core_chunks.MemoryLimitError as exc:
        return [f"calibrate: {exc}"]
    for where, _, _, chunks in chain_chunk_plans(config, info, plan):
        if isinstance(chunks, core_chunks.MemoryLimitError):
            out.append(f"{where}: {chunks}")
    rows = info["rows"]
    max_rows = plan.rows("flag", capped=False)
    for section in core_config.CALIBRATE_SECTIONS:
        block = config["calibrate"][section]
        for i, term in enumerate(block["terms"]):
            if term["type"] != "A":
                continue
            fields = resolve_fields(
                term["field"] or block["field"], config, info, f"calibrate.{section}"
            )
            selected = _selected_rows(rows, fields, config["data"]["scans"])
            for (field, _, scan), idx in _groups(rows, selected).items():
                ntime = len(np.unique(rows["TIME"][idx]))
                if ntime > max_rows:
                    out.append(
                        f"calibrate.{section}.terms[{i}] ({term['name']}, A): field "
                        f"{info['fields'][field]!r} scan {scan} has {ntime} times, and "
                        "one baseline of it needs "
                        f"{plan.need_gb('flag', ntime * np.prod(info['cell'])):.2f} GiB; "
                        "raise data.memory_limit_gb"
                    )
    return out


def complex_fields(config, info):
    """{term name: FIELD ids it is solved on} for the complex terms."""
    out = {}
    for section in core_config.CALIBRATE_SECTIONS:
        block = config["calibrate"][section]
        for term in block["terms"]:
            if term["type"] == "complex":
                out[term["name"]] = set(
                    resolve_fields(
                        term["field"] or block["field"],
                        config,
                        info,
                        f"calibrate.{section}",
                    )
                )
    return out


def _groups(columns, rows):
    """{(field, ddid, scan): row indices} of the selected rows, in row order."""
    rows = np.asarray(rows)
    n = len(rows)
    if n == 0:
        return {}
    f = columns["FIELD_ID"][rows]
    d = columns["DATA_DESC_ID"][rows]
    s = columns["SCAN_NUMBER"][rows]
    cuts = np.flatnonzero((f[1:] != f[:-1]) | (d[1:] != d[:-1]) | (s[1:] != s[:-1])) + 1
    n_runs = len(cuts) + 1
    if n_runs <= 4096 or n_runs <= (n >> 2):
        starts = np.empty(n_runs + 1, np.intp)
        starts[0] = 0
        starts[1:-1] = cuts
        starts[-1] = n
        fa = f[starts[:-1]].tolist()
        da = d[starts[:-1]].tolist()
        sa = s[starts[:-1]].tolist()
        bounds = starts.tolist()
        buckets = {}
        for r in range(n_runs):
            key = (int(fa[r]), int(da[r]), int(sa[r]))
            buckets.setdefault(key, []).append(rows[bounds[r] : bounds[r + 1]])
        return {
            key: parts[0].copy() if len(parts) == 1 else np.concatenate(parts)
            for key, parts in sorted(buckets.items())
        }
    order = np.lexsort((s, d, f))
    fo, do, so = f[order], d[order], s[order]
    ro = rows[order]
    scuts = (
        np.flatnonzero((fo[1:] != fo[:-1]) | (do[1:] != do[:-1]) | (so[1:] != so[:-1]))
        + 1
    )
    starts = np.empty(len(scuts) + 2, np.intp)
    starts[0] = 0
    starts[1:-1] = scuts
    starts[-1] = n
    fk = fo[starts[:-1]].tolist()
    dk = do[starts[:-1]].tolist()
    sk = so[starts[:-1]].tolist()
    bounds = starts.tolist()
    return {
        (int(fk[i]), int(dk[i]), int(sk[i])): ro[bounds[i] : bounds[i + 1]].copy()
        for i in range(len(fk))
    }


def _selected_rows(columns, field_ids, scans):
    keep = np.isin(columns["FIELD_ID"], field_ids)
    if scans:
        keep &= np.isin(columns["SCAN_NUMBER"], scans)
    return np.flatnonzero(keep)


# -- the run directory -----------------------------------------------------------


def _lock_file(handle):
    """Take an exclusive, non-blocking lock on an open file and return the
    function that releases it: fcntl on POSIX, msvcrt's lock on the first byte
    on Windows, which had no lock before E5 (research/e5-prereview.md).
    Raises OSError when another open handle holds the lock."""
    try:
        import fcntl
    except ImportError:
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)

        def unlock():
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

        return unlock
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    return lambda: fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def hold_run_dir(path):
    """Hold the lock of the run directory `path`, which exists. Refused while
    another snelkat command holds it."""
    with open(Path(path) / "lock", "a+", encoding="utf-8", newline="\n") as handle:
        try:
            unlock = _lock_file(handle)
        except OSError as exc:
            raise Refused(f"{path} is in use by another snelkat command") from exc
        try:
            yield
        finally:
            unlock()


class RunDir:
    """The run directory of one MS: `state.json`, a lock, stage outputs."""

    def __init__(self, path, ms):
        self.path = Path(path)
        self.ms = Path(ms).resolve()
        self.state_path = self.path / "state.json"
        self.state = None
        self._lock = None

    @contextmanager
    def locked(self):
        self.path.mkdir(parents=True, exist_ok=True)
        with hold_run_dir(self.path):
            self.state = self.load()
            yield self

    def load(self):
        if not self.state_path.is_file():
            return {
                "schema": STATE_SCHEMA,
                "version": STATE_VERSION,
                "ms": str(self.ms),
                "created": _iso(),
                "stages": {},
            }
        state = legacy.modern(json.loads(self.state_path.read_text(encoding="utf-8")))
        if state.get("schema") != STATE_SCHEMA or state.get("version") != STATE_VERSION:
            raise Refused(f"{self.state_path} is not a {STATE_SCHEMA} version 1 file")
        if state["ms"] != str(self.ms):
            raise Refused(
                f"{self.path} belongs to {state['ms']}, not {self.ms}; give --run-dir"
            )
        return state

    def save(self):
        self.state["updated"] = _iso()
        _write_json(self.state_path, self.state)

    def stage_dir(self, stage, fresh=False):
        path = self.path / stage
        if fresh and path.exists():
            shutil.rmtree(path)
        path.mkdir(parents=True, exist_ok=True)
        return path


# -- flags -----------------------------------------------------------------------


def _version_name(ms, stage):
    base = f"snel_{stage}_{_now().strftime('%Y%m%dT%H%M%SZ')}"
    name, i = base, 1
    while (
        flagversions.exists(ms, name)
        or (flagversions.root(ms) / f"flags.{name}").exists()
    ):
        i += 1
        name = f"{base}_{i}"
    return name


def _version_lost(ms, version, status):
    """True when flag version `version`, recorded by a stage's last attempt,
    was saved once and is gone now (E5-42, WB-12). The name is recorded
    before the version is saved, so an attempt killed during that save left
    no version and wrote no flags: not lost. It was saved when the attempt
    finished, when a write-back session began with it (the journal, which
    lives in `<ms>.flagversions`), or when that whole directory is gone."""
    if flagversions.exists(ms, version):
        return False
    if status == "done" or not flagversions.root(ms).exists():
        return True
    journal = core_writeback.read_journal(ms)
    return bool(journal) and journal.get("flag_backup") == version


def restore_before(ms, entry):
    """Give the MS back the flags saved before this stage's last attempt
    (when it saved any), so a rerun starts from the same input. Returns the
    version restored, or None. The flags it replaces are saved first as
    `snel_rerun_<UTC time>` (recorded in the entry as `saved_before_restore`),
    so flags set outside snelkat since the last attempt are never lost (E5,
    research/e5-prereview.md)."""
    journal = core_writeback.read_journal(ms)
    prior = entry.get("flag_version")
    unfinished = core_writeback.flags_unfinished(journal)
    if unfinished and (not prior or journal.get("flag_backup") != prior):
        raise Refused(
            f"an earlier write-back on {ms} (stage {journal.get('stage')!r}) did "
            "not finish and was not made by this run directory; call "
            f"snel.core_writeback.restore_flags({str(ms)!r}, "
            f"{journal.get('flag_backup')!r}) first"
        )
    if prior and flagversions.exists(ms, prior):
        saved = _version_name(ms, "rerun")
        core_writeback.backup_flags(
            ms, saved, comment=f"snelkat: flags replaced by restoring {prior}"
        )
        entry["saved_before_restore"] = saved
        core_writeback.restore_flags(ms, prior)
        return prior
    return None


def stage_version(ctx, stage):
    """The flag version every write of this attempt of `stage` saves before
    its first write (`snel_<stage>_<time>`, recorded in the state entry so a
    rerun restores it), with `snel_original` saved first if absent. One per
    attempt, so a stage with several write sessions (calibrate's model, A
    steps) is restored to its input, not to a state between them."""
    if ctx.get("flag_version") is None:
        ms, run = ctx["ms"], ctx["run"]
        journal = core_writeback.read_journal(ms)
        if core_writeback.flags_unfinished(journal):
            raise Refused(f"{ms}: an unfinished write-back must be restored first")
        rows = core_chunks.budget(ctx["config"], ctx["info"]).rows("rows")
        ctx["original_saved_now"] = core_writeback.backup_flags(
            ms,
            ORIGINAL,
            comment="snelkat: flags before the first write",
            chunk_rows=rows,
        )
        version = _version_name(ms, stage)
        run.state["stages"][stage]["flag_version"] = version
        run.save()
        ctx["flag_version"] = version
    return ctx["flag_version"]


def _weights_equal(ms, name, chunk_rows):
    """True when the MS's weight columns hold what restoring weight version
    `name` would write (`weightversions.restore`: the saved columns, and a
    spectrum column added since as its row column over channels), compared
    chunk by chunk."""
    saved = weightversions.columns(ms, name)
    with core_ms.open_table(ms) as t:
        have = set(t.colnames())
        if any(c not in have for c in saved):
            return False
        spread = {
            c: r
            for c, r in weightversions.ROW_OF.items()
            if c in have and c not in saved and r in saved
        }
        for start, n in flagversions.spans(t.nrows, chunk_rows):
            kept = {c: weightversions.load(ms, name, c, start, n) for c in saved}
            for c, r in spread.items():
                nchan = t.getcol(c, start, 1).shape[1]
                kept[c] = np.repeat(kept[r][:, None, :], nchan, axis=1)
            for c, values in kept.items():
                now = t.getcol(c, start, n)
                if not np.array_equal(now, values.astype(now.dtype), equal_nan=True):
                    return False
    return True


def restore_weights_before(ms, entry, chunk_rows):
    """Issue #557: give the MS back the weights the last attempt of this
    stage started from (its `weight_version`, when it wrote weights), as
    `restore_before` does for the flags, so a forced rerun starts from the
    same input. The weights it replaces are saved first as weight version
    `snel_rerun_<UTC time>` (recorded as `weights_saved_before_restore`),
    so weights written outside snelkat since then are never lost. Returns the
    version restored, or None."""
    prior = entry.get("weight_version")
    if not prior or not entry.get("weights_written", True):
        return None
    if not weightversions.exists(ms, prior):
        return None
    if _weights_equal(ms, prior, chunk_rows):
        return prior
    saved = _version_name(ms, "rerun")
    names = [
        c for c in weightversions.COLUMNS if c in core_writeback.layout(ms)["columns"]
    ]
    with core_ms.open_table(ms) as t:
        weightversions.save(
            ms,
            saved,
            t.getcol,
            names,
            t.nrows,
            chunk_rows=chunk_rows,
        )
    entry["weights_saved_before_restore"] = saved
    core_writeback.restore_weights(ms, prior, chunk_rows=chunk_rows)
    return prior


def attempt_weight_version(ms, ctx, restored):
    """The weight version that holds the weights this attempt starts from
    (issue #557): the one `restore_weights_before` put back; else
    `snel_original` when it is not saved yet (the session saves it before
    its first weight write, #536); else the attempt's own
    `snel_<stage>_<time>`, which the session saves before its first weight
    write (the MS's weights may differ from `snel_original`)."""
    if restored is not None:
        return restored
    if not weightversions.exists(ms, ORIGINAL):
        return ORIGINAL
    return ctx["flag_version"]


@contextmanager
def writeback_session(ctx, stage, weight_backup=None):
    """A `WriteBack` session for a writing stage: `snel_original` saved if
    absent, then the attempt's `snel_<stage>_<time>` (`stage_version`) saved
    by the session before its first write. `weight_backup`: the weight
    version saved before the first weight write (default `snel_original`)."""
    ms = ctx["ms"]
    journal = core_writeback.read_journal(ms)
    if core_writeback.flags_unfinished(journal):
        raise Refused(f"{ms}: an unfinished write-back must be restored first")
    rows = core_chunks.budget(ctx["config"], ctx["info"]).rows("rows")
    version = stage_version(ctx, stage)
    saved = ctx["original_saved_now"]
    with core_writeback.WriteBack(
        ms,
        flag_backup=version,
        stage=stage,
        comment=f"snelkat: flags before {stage}",
        chunk_rows=rows,
        **({} if weight_backup is None else {"weight_backup": weight_backup}),
    ) as w:
        yield w, {"flag_version": version, "snel_original_saved_now": saved}


def write_flags(run, ms, stage, flag, chunk_rows=None):
    """Save `snel_original` if absent and `snel_<stage>_<time>`, then write
    FLAG (rows, nchan, ncorr) in chunks. FLAG_ROW is not written."""
    journal = core_writeback.read_journal(ms)
    if core_writeback.flags_unfinished(journal):
        raise Refused(f"{ms}: an unfinished write-back must be restored first")
    rows = chunk_rows or core_writeback.chunk_rows_for(flag.shape[1:])
    saved = core_writeback.backup_flags(
        ms, ORIGINAL, comment="snelkat: flags before the first write", chunk_rows=rows
    )
    version = _version_name(ms, stage)
    entry = run.state["stages"][stage]
    entry["flag_version"] = version
    run.save()
    with core_writeback.WriteBack(
        ms,
        flag_backup=version,
        stage=stage,
        comment=f"snelkat: flags before {stage}",
        chunk_rows=rows,
    ) as w:
        for start, n in w.chunks():
            w.write_flags(start, flag[start : start + n])
    return {"flag_version": version, "snel_original_saved_now": saved}


# -- the stages ------------------------------------------------------------------


def per_scan_warnings(config, info, stages):
    """[message] per B or K term solved per scan on a field with several
    scans (issue #109): `solint: inf` with no `combine` scan and no
    `scan` or `timerange` of its own gives one table per scan, interpolated
    in time into the target, where CASA's bandpass oracle (and most
    scripts) combine the scans into one solution (research/uhf-3b-diag.md:
    the source of a composite miss on UHF D). A warning: per-scan tables
    may be what was meant."""
    if "calibrate" not in stages or "rows" not in info:
        return []
    cal = config["calibrate"]
    rows = info["rows"]
    scans_wanted = config["data"]["scans"]
    out = []
    for section in core_config.CALIBRATE_SECTIONS:
        block = cal[section]
        for i, term in enumerate(block["terms"]):
            if term["type"] not in ("B", "K") or term["solint"] != "inf":
                continue
            combine = {c.strip() for c in str(term.get("combine") or "").split(",")}
            if "scan" in combine or term.get("scan") or term.get("timerange"):
                continue
            try:
                fields = resolve_fields(
                    term["field"] or block["field"], config, info, ""
                )
            except Refused:
                continue  # preflight reports it
            for field in fields:
                keep = rows["FIELD_ID"] == field
                if scans_wanted:
                    keep &= np.isin(rows["SCAN_NUMBER"], scans_wanted)
                scans = sorted({int(s) for s in rows["SCAN_NUMBER"][keep]})
                if len(scans) < 2:
                    continue
                shown = ", ".join(map(str, scans[:6])) + (
                    ", ..." if len(scans) > 6 else ""
                )
                out.append(
                    f"calibrate.{section}.terms[{i}] ({term['name'] or term['type']}, "
                    f"solint inf, no combine): field {info['fields'][field]} has "
                    f"{len(scans)} scans ({shown}), so it is solved per scan, one "
                    "solution each, interpolated in time into the target; "
                    "combine: scan gives one solution over them, as CASA's "
                    "bandpass oracle does (docs/howto/calibrate.md)"
                )
    return out


def reweight_warnings(config, info, stages):
    """[message] per apply target field whose `apply.reweight` blocks cannot
    reach `minsamp` even unflagged (issue #475): the stage would give its
    rows weight 0. `config check CONFIG MS` and `run` say so before it runs."""
    rw = config["apply"]["reweight"]
    if "apply" not in stages or rw["mode"] == "off" or "rows" not in info:
        return []
    from . import reweight

    try:
        settings = reweight.Settings.of(rw)
        targets = apply_targets(config, info, complex_fields(config, info))
    except (ValueError, KeyError, Refused, StageFailed):
        return []  # refused elsewhere
    fields = {int(f) for fs, _, _ in targets for f in fs}  # as stage_apply
    short = reweight.unreachable(
        info["rows"], sorted(fields), settings, len(info["chan_freq"])
    )
    return [
        f"apply.reweight: field {info['fields'][f]!r} reaches at most {n} samples per "
        f"block, below minsamp {rw['minsamp']} (timebin {rw['timebin']}, chanbin "
        f"{rw['chanbin']}): its weights would all be 0; use a longer timebin, a wider "
        "chanbin or a lower minsamp"
        for f, n in short.items()
    ]


def booking_warnings(config, environ=None):
    """Explicit thread settings above the heavy-lock hold this process runs
    in (`RANG_HEAVY_LOCK_HELD`, issue #67). They run as asked; the lock's
    `status` shows such a hold CPU OVER. Left null, the thread settings follow
    `RAYON_NUM_THREADS`, which the lock sets to the hold's slots. Also names
    what `data.memory_limit_gb: auto` came to, and from where (issue #251)."""
    environ = os.environ if environ is None else environ
    if config.get("data", {}).get("memory_limit_gb") == "auto":
        gb = core_chunks.limit_gb(config["data"])
        why = core_chunks._auto_limit_once()[1]
        auto = [f"data.memory_limit_gb auto: {gb:g} GiB, from {why}"]
    else:
        auto = []
    if config.get("data", {}).get("processes") == "auto":  # issue #289
        n, why = core_chunks.auto_processes(config)
        auto.append(f"data.processes auto: {n} ({why})")
    return auto + _thread_warnings(config, environ)


def _thread_warnings(config, environ):
    try:
        slots = int(environ.get("RANG_HEAVY_LOCK_HELD", "").split(":")[0])
    except ValueError:
        return []
    out = []
    for section in ("image", "data"):
        value = (config.get(section) or {}).get("threads")
        if isinstance(value, int) and value > slots:
            out.append(
                f"{section}.threads: {value} exceeds the heavy-lock hold's "
                f"{slots} slots (RANG_HEAVY_LOCK_HELD); runs as asked"
            )
    return out


def check_config(config_path, ms=None, stages=None, all_stages=False):
    """`snel config check`: (resolved config, stages, [scope warning]).

    Validates `config_path` for `stages` (default `run.stages`; every stage
    with `all_stages`) and, given `ms`, resolves its fields against that MS
    and runs the preflight. Reads only. Raises ConfigError, Refused or
    OSError, as the command reports them (also used by `snel.mcp_tools`).

    Every problem is reported at once (issue #324): schema errors stop the
    check, as the values the rest reads are then not known, and say what was
    not checked; past them the refusals, the input files and the MS are all
    checked and raised together (ConfigError when there is a refusal, else
    Refused)."""
    raw = core_config.load(config_path)
    config, errors = core_config.resolve(raw)
    source = Path(config_path)
    if errors:
        rest = "the refusals and the input files" + (" and the MS" if ms else "")
        raise core_config.ConfigError(
            errors,
            source=source,
            skipped=f"{rest}; they need the configuration errors fixed first",
        )
    stages = (
        list(core_config.STAGES)
        if all_stages
        else (list(stages or ()) or list(config["run"]["stages"]))
    )
    refused = core_config.refusals(config, stages)
    required = [(r.path, r.text) for r in refused if not r.task]
    refused = [r for r in refused if r.task]
    problems = _missing_model_files(config, config_path, stages)
    warnings, skipped = [], None
    if ms:
        try:
            if is_store(ms):
                inspect_store(config, config_path, ms, stages)
            else:
                info = inspect_ms(ms)
                warnings = list(scope_warnings(info))
                warnings += image_warnings(config, info, stages)
                warnings += strategy_width_warnings(  # issue #203
                    config, config_path, info, stages
                )
                preflight(config, info, stages)
                problems += [  # issue #554: each field's {field} mask
                    f"{key}: no file {_resolve_path(value, config_path)}"
                    for key, value in _field_mask_keys(config, info, stages)
                    if not _resolve_mask(value, config_path).exists()
                ]
                warnings += reweight_warnings(config, info, stages)
                warnings += per_scan_warnings(config, info, stages)  # issue #109
        except Refused as exc:
            problems.append(str(exc))
        except (KeyError, TypeError, ValueError, IndexError):
            # A refused value the MS checks cannot read: report the refusals.
            if not (required or refused):
                raise
            skipped = "the MS; it needs the refusals above fixed first"
    if average_on(config) and not any(s != "flag" for s in stages):
        # research/flag-then-average-399.md
        warnings.append(
            "average is set, but no stage after flag is checked, so `snel run` "
            "would not average (average applies between flag and the stages after it)"
        )
    if required or refused:
        raise core_config.ConfigError(
            required, refused, source=source, problems=problems, skipped=skipped
        )
    if problems:
        raise Refused("\n".join(problems))
    return config, stages, warnings + booking_warnings(config)


def _resolve_path(value, config_path):
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(config_path).resolve().parent / path
    return path


def strategy_file(value, config_path):
    """A Tricolour strategy's file: a name (`tricolour:default`,
    `caracal:<name>`, issue #197; `snel.strategies`, fetched once) or a path
    relative to the configuration file."""
    from . import strategies

    if strategies.is_name(value):
        try:
            return strategies.path(value)
        except ValueError as exc:
            raise StageFailed(str(exc)) from exc
    return _resolve_path(value, config_path)


def _resolve_mask(value, config_path, log=None):
    """A FITS mask path (`image.fits_mask`, a selfcal `cleanmask_method`)
    relative to the configuration file, as `flag.strategy` and
    `calibrate.model.lsm` (E5-41, research/e5-prereview.md). Before v0.2.0 it
    was passed to gemclean as given, so relative to the working directory:
    a mask found only there is still used, with a deprecation warning."""
    path = _resolve_path(value, config_path)
    old = Path(value).expanduser()
    if not path.exists() and not old.is_absolute() and old.exists():
        if log is not None:
            log(
                f"snel: deprecated: mask {value} was found relative to the "
                f"working directory, not to {Path(config_path).name}; mask paths "
                "are relative to the configuration file since v0.2.0"
            )
        return old.resolve()
    return path


def _with_mask(img, config_path, log=None):
    """`img` with its `fits_mask` resolved (`_resolve_mask`)."""
    if img.get("fits_mask") is None or config_path is None:
        return img
    return {**img, "fits_mask": str(_resolve_mask(img["fits_mask"], config_path, log))}


def _mask_keys(config, stages):
    """[(key, value)] of the FITS masks a run of `stages` passes to gemclean.
    Masks with `{field}` are left out: they need the MS's field names
    (`_field_mask_keys`, issue #554)."""
    masks = []
    img = config["image"]
    if img["fits_mask"] is not None and (
        "image" in stages
        or (
            "selfcal" in stages
            and not config["selfcal"]["cleanmask_method"]
            and "{field}" not in img["fits_mask"]
        )
    ):
        masks.append(("image.fits_mask", img["fits_mask"]))
    if "selfcal" in stages:
        for i, method in enumerate(config["selfcal"]["cleanmask_method"] or []):
            if method not in core_config.CLEANMASK_METHODS and "{field}" not in method:
                masks.append((f"selfcal.cleanmask_method[{i}]", method))
    return masks


def _transfer_model_keys(config, stages):
    """[(key, value)] of the continuum model FITS images `line.transfer_model`
    reads when `"line"` is in `stages` (#576)."""
    if "line" not in stages:
        return []
    tm = config["line"]["transfer_model"]
    if not tm["name"] or int(tm["channels_out"]) < 1:
        return []
    from . import core_model

    paths = core_model.model_paths(tm["name"], tm["channels_out"])
    if len(paths) == 1:
        return [("line.transfer_model.name", str(paths[0]))]
    return [
        (f"line.transfer_model.name[{k}]", str(path)) for k, path in enumerate(paths)
    ]


def _field_mask_keys(config, info, stages):
    """[(key, value)] of the selfcal FITS masks given by a `{field}`
    template, one per field selfcal images (`image.fields`) with `{field}`
    filled in by its name, as `core_config.selfcal_image_settings` does at
    stage time (issue #554). Needs the MS's fields (`info`); [] without
    them or when `image.fields` does not resolve (the stage refuses that)."""
    if "selfcal" not in stages or info is None:
        return []
    templates = [
        (i, method)
        for i, method in enumerate(config["selfcal"]["cleanmask_method"] or [])
        if method not in core_config.CLEANMASK_METHODS and "{field}" in method
    ]
    if not templates:
        return []
    try:
        ids = resolve_fields(config["image"]["fields"], config, info, "image.fields")
    except Refused:
        return []
    names = sorted({info["fields"][f] for f in ids})
    return [
        (f"selfcal.cleanmask_method[{i}][{name}]", method.replace("{field}", name))
        for i, method in templates
        for name in names
    ]


def _missing_masks(config, config_path, stages, info=None):
    """Masks a run of `stages` would pass to gemclean that exist neither
    beside the configuration file nor in the working directory; with the
    MS's fields (`info`), also each field's `{field}` mask (issue #554)."""
    keys = _mask_keys(config, stages) + _field_mask_keys(config, info, stages)
    return [
        f"{key}: no file {_resolve_path(value, config_path)}"
        for key, value in keys
        if not _resolve_mask(value, config_path).exists()
    ]


# Input files above this size are identified by size and modification time
# in the state, not by their SHA-256 (issue #274).
LARGE_INPUT_BYTES = 1 << 30


def _input_digest(path):
    """The SHA-256 of the file at `path`, `size=...,mtime_ns=...` above
    LARGE_INPUT_BYTES, None when it cannot be read."""
    try:
        st = path.stat()
        if st.st_size > LARGE_INPUT_BYTES:
            return f"size={st.st_size},mtime_ns={st.st_mtime_ns}"
        return _sha256_file(path)
    except OSError:
        return None


def stage_inputs(config, config_path, stage, info=None):
    """{key: {"path", "sha256"}} of the input files `stage` reads, whose
    contents the configuration names only by path (issue #274): the
    strategies (`flag.strategy`, A terms), `calibrate.model.lsm` and the FITS
    masks, with the MS's fields (`info`) also selfcal's per-field `{field}`
    masks (issue #554). The state records it per stage; `execute` refuses a
    finished stage whose files changed, as it refuses a changed configuration.
    Learned weights are in the stage hash already (`learned.hash_part`)."""
    keys = [(k, v, strategy_file) for k, v in _strategy_keys(config, [stage])]
    model = config["calibrate"]["model"]
    if stage == "calibrate" and model["source"] == "lsm" and model["lsm"]:
        keys.append(("calibrate.model.lsm", model["lsm"], _resolve_path))
    keys += [(k, v, _resolve_mask) for k, v in _mask_keys(config, [stage])]
    keys += [(k, v, _resolve_mask) for k, v in _field_mask_keys(config, info, [stage])]
    keys += [(k, v, _resolve_path) for k, v in _transfer_model_keys(config, [stage])]
    out = {}
    for key, value, resolve in keys:
        path = resolve(value, config_path)
        out[key] = {"path": str(path), "sha256": _input_digest(path)}
    return out


def _inputs_changed(entry, inputs, config_path):
    """Keys of `inputs` whose contents differ from what the finished stage
    `entry` recorded. An entry from before issue #274 has no `inputs`: its
    flag summary's `strategy_sha256` (of the strategy text) is compared when
    it has one; otherwise nothing can be compared and the stage is kept."""
    recorded = entry.get("inputs")
    if recorded is None:
        old = (entry.get("summary") or {}).get("strategy_sha256")
        if old and "flag.strategy" in inputs:
            try:
                text = Path(inputs["flag.strategy"]["path"]).read_text(
                    encoding="utf-8-sig"
                )
            except OSError:
                return []
            if hashlib.sha256(text.encode("utf-8")).hexdigest() != old:
                return ["flag.strategy"]
        return []
    return [
        key
        for key, item in inputs.items()
        if key in recorded and recorded[key].get("sha256") != item["sha256"]
    ]


def code_identity():
    """What code makes a stage (issue #272): the snelkat distribution
    version, `git describe` of the checkout (None for an installed wheel)
    and the extension's SHA-256, as the receipt's `source` records them."""
    from . import core_cli

    extension = core_cli._extension()
    describe = core_cli._git("describe", "--always", "--dirty", "--tags")
    return {
        "snelkat": core_cli._distribution_version(),
        "git": describe.strip() if describe else None,
        "extension_sha256": extension["sha256"] if extension else None,
    }


def _code_text(code):
    parts = [f"snelkat {code.get('snelkat') or 'unknown'}"]
    if code.get("git"):
        parts.append(f"git {code['git']}")
    if code.get("extension_sha256"):
        parts.append(f"extension {code['extension_sha256'][:12]}")
    return ", ".join(parts)


def _strategy_keys(config, stages):
    """[(key, value)] of every Tricolour strategy a run of `stages` reads:
    `flag.strategy` for flag, for calibrate each A term's `strategy`
    (else `flag.strategy`, as `_calibrate_plan` falls back), and for apply
    `apply.target_flag.strategy` (issue #553; read by `target_flag_plan`)."""
    out = []
    value = config["flag"]["strategy"]
    if "flag" in stages and isinstance(value, dict):  # issue #199
        out += [(f"flag.strategy.{k}", v) for k, v in value.items()]
    elif "flag" in stages and value:
        out.append(("flag.strategy", value))
    if "calibrate" in stages:
        for section in ("primary", "secondary"):
            for i, term in enumerate(config["calibrate"][section]["terms"]):
                if term["type"] != "A":
                    continue
                value = term["strategy"] or config["flag"]["strategy"]
                if value and not isinstance(value, dict):
                    out.append((f"calibrate.{section}.terms[{i}].strategy", value))
    if "apply" in stages:
        value = config["apply"]["target_flag"]["strategy"]
        if value:
            out.append(("apply.target_flag.strategy", value))
    return out


def strategy_problems(text):
    """[message] for a Tricolour strategy the flag stage could not run: a
    line the parser refuses, a step without a task or with an unknown one,
    unused or bad kwargs (what `core_flag.parse_strategy` and `encode_steps`
    raise at stage time), naming the step (issue #323)."""
    try:
        steps = core_flag.parse_strategy(text)
    except ValueError as exc:
        return [str(exc)]
    if not steps:
        return ["no strategy steps"]
    out = []
    for i, step in enumerate(steps):
        name = step.get("name") or "unnamed"
        task = step.get("task")
        if task not in core_flag.TASK_CODES:
            known = ", ".join(sorted(core_flag.TASK_CODES))
            what = "no task" if task is None else f"unknown task {task!r}"
            out.append(f"step {i + 1} ({name}): {what} (known: {known})")
            continue
        try:
            core_flag.encode_steps([step])
        except (ValueError, TypeError, KeyError) as exc:
            out.append(f"step {i + 1} ({name}, {task}): {exc}")
    return out


def _missing_model_files(config, config_path, stages, info=None):
    """Input files a run of `stages` reads that are missing or unusable, as
    refusal messages: the `calibrate.model.lsm` sky model, `flag.strategy`
    and the A terms' strategies (which must also parse and encode,
    `strategy_problems`), the FITS masks (`_missing_masks`) and a gemclean
    binary that is not there (issue #388). Relative paths are relative to
    the configuration file, as the run resolves them (`image.gemclean`, as
    `find_gemclean`, to the working directory).
    Needs no MS, so `config check` refuses them with or without `--ms`
    (issue #323)."""
    why = "paths are relative to the configuration file"
    out = []
    model = config["calibrate"]["model"]
    if "calibrate" in stages and model["source"] == "lsm" and model["lsm"]:
        path = _resolve_path(model["lsm"], config_path)
        if not path.is_file():
            out.append(f"calibrate.model.lsm: no file {path} ({why})")
    for key, value in _transfer_model_keys(config, stages):
        path = _resolve_path(value, config_path)
        if not path.is_file():
            out.append(f"{key}: no file {path} ({why})")
    parsed = set()
    for key, value in _strategy_keys(config, stages):
        try:
            path = strategy_file(value, config_path)
        except StageFailed as exc:
            out.append(f"{key}: {exc}")
            continue
        if not path.is_file():
            out.append(f"{key}: no file {path} ({why})")
            continue
        if path in parsed:
            continue
        parsed.add(path)
        for text in strategy_problems(path.read_text(encoding="utf-8-sig")):
            out.append(f"{key}: {path}: {text}")
    out += _missing_masks(config, config_path, stages, info)
    gemclean = config["image"]["gemclean"]
    if ({"image", "selfcal"} & set(stages)) and gemclean != "auto":
        # find_gemclean's check, before anything is written (issue #388)
        path = Path(gemclean).expanduser()
        if not path.is_file():
            out.append(f"image.gemclean: no file {path} (or auto, the extension's)")
    return out


# -- MSv4 stores (research/msv4-cli.md) -------------------------------------------


def is_store(path):
    """True when `path` is an MSv4 store (a zarr directory, no table.dat)."""
    from . import msv4

    return msv4.is_store(path)


STORE_STAGES = ("flag", "calibrate", "apply", "image")


def refuse_store_stages(store, stages):
    """Refused unless `stages` are within flag, calibrate, apply and image."""
    other = [s for s in stages if s not in STORE_STAGES]
    if other:
        raise Refused(
            f"{store} is an MSv4 store: only flag, calibrate, apply and image run on "
            f"one, not {', '.join(other)} (not built yet on a store; "
            "research/msv4-image.md)"
        )


def store_image_problems(config):
    """[message] for what image cannot take on a store
    (research/msv4-image.md section 3)."""
    img, out = config["image"], []
    if img["write_model"]:
        out.append("image.write_model: a MODEL_DATA write into a store is not built")
    if img["gemclean"] != "auto":
        out.append(
            f"image.gemclean {img['gemclean']}: a gemclean binary reads MSv2 only; "
            "a store is imaged by the extension's (image.gemclean: auto)"
        )
    return out


def store_apply_problems(config):
    """[message] for what apply cannot take on a store
    (research/msv4-apply.md section 3)."""
    cfg, out = config["apply"], []
    if cfg["column"] != "CORRECTED_DATA":
        out.append(
            f"apply.column {cfg['column']}: a store's apply writes CORRECTED_DATA "
            "(its corrected data group) only"
        )
    if cfg["parang"]:
        out.append("apply.parang: not built for a store")
    if cfg["reweight"]["mode"] != "off":
        out.append(
            f"apply.reweight.mode {cfg['reweight']['mode']}: not built for a store"
        )
    if config["data"]["write_weights"]:
        out.append("data.write_weights: not built for a store")
    return out


def store_calibrate_problems(config):
    """[message] for what calibrate cannot take on a store
    (research/msv4-calibrate.md section 3), before anything reads it."""
    cal, out = config["calibrate"], []
    for section in core_config.CALIBRATE_SECTIONS:
        for i, term in enumerate(cal[section]["terms"]):
            if term["type"] != "complex":
                out.append(
                    f"calibrate.{section}.terms[{i}]: type {term['type']} runs through "
                    "the CASA-style chain, which a store does not take (complex terms "
                    "only)"
                )
    source = cal["model"]["source"]
    if source not in ("unity", "column"):
        out.append(
            f"calibrate.model.source {source}: it writes MODEL_DATA, which is not "
            "built for a store (unity or column only)"
        )
    return out


def inspect_store(config, config_path, store, stages):
    """What the stages need to know of an MSv4 store, refusing (before
    anything is written) a stage other than flag and calibrate and whatever
    `snel.msv4.prepare_flag` or `snel.msv4.calibrate_info` refuses."""
    from . import msv4

    store = Path(store)
    refuse_store_stages(store, stages)
    if not msv4.has_msv4():
        raise Refused(
            f"{store} is an MSv4 store: snel.msv4 needs the extra, "
            "pip install 'snelkat[msv4]' (Python 3.11+)"
        )
    if not set(stages) & set(STORE_STAGES):
        return {"kind": "msv4", "telescope": "", "nrows": 0, "cell": (1, 1)}
    if "image" in stages:
        problems = store_image_problems(config)
        if problems:
            raise Refused(f"{store} is an MSv4 store: " + "; ".join(problems))
    out = {}
    if "flag" in stages:
        try:
            plan = msv4.prepare_flag(store, config, config_path)
        except (ValueError, KeyError, OSError) as exc:
            raise Refused(f"{store}: {exc}") from exc
        nrows = sum(len(p.cells()[0]) for p in plan["parts"])
        cell = max(
            ((len(p.frequency), len(p.polarization)) for p in plan["parts"]),
            key=lambda c: c[0] * c[1],
        )
        out = {
            "kind": "msv4",
            "telescope": plan["telescope"],
            "nrows": int(nrows),
            "cell": cell,
            "partitions": [p.name for p in plan["parts"]],
        }
    if "calibrate" in stages or "apply" in stages:
        problems = store_calibrate_problems(config)
        if "apply" in stages:
            problems += store_apply_problems(config)
        if problems:
            raise Refused(f"{store} is an MSv4 store: " + "; ".join(problems))
        try:
            info = msv4.calibrate_info(store, config)
        except (ValueError, KeyError, OSError) as exc:
            raise Refused(f"{store}: {exc}") from exc
        complex_fields(config, info)  # field tokens refused here (Refused)
        if "calibrate" in stages and info.get("antennas"):
            problems = refant_problems(config, info["antennas"], stages)
            if problems:
                raise Refused(f"{store}: " + "; ".join(problems))
        for section in core_config.CALIBRATE_SECTIONS:
            for term in config["calibrate"][section]["terms"]:
                fields, rows = solve_rows(config, info, section, term)
                if not len(rows):
                    raise Refused(
                        f"{store}: calibrate.{section}: no cross-correlation rows in "
                        f"fields {[info['fields'][f] for f in fields]}"
                    )
        out = dict(info, **{k: v for k, v in out.items() if k == "telescope" and v})
    if "image" in stages:
        try:
            info = msv4.image_info(store, config)
        except (ValueError, KeyError, OSError) as exc:
            raise Refused(f"{store}: {exc}") from exc
        problems = _store_image_column(config, info, stages)
        problems += _selection_problems(
            config, info, [("image.fields", config["image"]["fields"], "image")]
        )
        if problems:
            raise Refused("\n".join(problems))
        out = dict(info, **{k: v for k, v in out.items() if k != "columns"})
    return out


def _store_image_column(config, info, stages):
    """image.column on a store: its data group present (CORRECTED_DATA also
    when this run's apply adds it)."""
    column = config["image"]["column"]
    if column == "auto":
        return []
    have = set(info["columns"]) | ({"CORRECTED_DATA"} if "apply" in stages else set())
    if column not in have:
        kept = ", ".join(info["columns"])
        return [f"image.column: {info['ms']} has no {column} (a store keeps {kept})"]
    return []


def restore_before_store(store, entry):
    """`restore_before` for a store: the flags saved before this stage's
    last attempt back (the flags they replace saved first as
    `snel_rerun_<UTC time>`), or None."""
    from . import msv4_flags

    journal = msv4_flags.read_journal(store)
    prior = entry.get("flag_version")
    unfinished = core_writeback.flags_unfinished(journal)
    if unfinished and (not prior or journal.get("flag_backup") != prior):
        raise Refused(
            f"an earlier write-back on {store} (stage {journal.get('stage')!r}) did "
            "not finish and was not made by this run directory; call "
            f"snel.msv4_flags.restore_flags({str(store)!r}, "
            f"{journal.get('flag_backup')!r}) first"
        )
    if prior and msv4_flags.exists(store, prior):
        saved = _version_name(store, "rerun")
        msv4_flags.backup_flags(
            store, saved, comment=f"snelkat: flags replaced by restoring {prior}"
        )
        entry["saved_before_restore"] = saved
        msv4_flags.restore_flags(store, prior)
        return prior
    return None


def _store_flags(store, data_group, rows_per_read):
    """(sha256 of FLAG in the reader's row order, partition by partition,
    flagged cells, cells) of the store as it is now."""
    from . import msv4

    digest = hashlib.sha256()
    flagged = cells = 0
    for part in msv4.open_processing_set(store).partitions(data_group):
        source = msv4.RowSource(part)
        nrows = len(source.ti)
        step = max(1, int(rows_per_read))
        for start in range(0, nrows, step):
            flag = np.ascontiguousarray(
                source.getcol_rows("FLAG", np.arange(start, min(start + step, nrows)))
            )
            digest.update(memoryview(flag))
            flagged += int(np.count_nonzero(flag))
            cells += int(flag.size)
            del flag
    return digest.hexdigest(), flagged, cells


def stage_flag_store(ctx):
    """The flag stage on an MSv4 store, in `stage_flag`'s order: restore
    what the last attempt saved, `snel_original` if absent, the attempt's
    `snel_flag_<time>` recorded, the session (version saved, journal open),
    `snel.msv4.run_flag` with FLAG journalled before its first write."""
    from . import msv4, msv4_flags

    config, store, run = ctx["config"], ctx["ms"], ctx["run"]
    cfg = config["flag"]
    if (cfg.get("calibrator_model") or {}).get("mode", "none") != "none":
        raise StageFailed(
            "flag.calibrator_model: Measurement Sets only, not an MSv4 store"
        )
    safe = cfg.get("line_safe") or {}
    if safe.get("protect") or safe.get("galactic_hi", "none") != "none":
        raise StageFailed("flag.line_safe: Measurement Sets only, not an MSv4 store")
    restored = restore_before_store(store, ctx["entry"])
    try:
        plan = msv4.prepare_flag(store, config, ctx["config_path"])
    except ValueError as exc:
        raise StageFailed(str(exc)) from exc
    budget = core_chunks.budget(config, ctx["info"])
    if core_writeback.flags_unfinished(msv4_flags.read_journal(store)):
        raise Refused(f"{store}: an unfinished write-back must be restored first")
    saved = msv4_flags.backup_flags(
        store, ORIGINAL, comment="snelkat: flags before the first write"
    )
    version = _version_name(store, "flag")
    ctx["entry"]["flag_version"] = version
    run.save()
    with msv4_flags.WriteSession(
        store, flag_backup=version, stage="flag", comment="snelkat: flags before flag"
    ) as w:
        result = msv4.run_flag(
            store,
            config,
            plan,
            max_rows=budget.rows("flag"),
            on_write=w.mark_flag_write,
        )
    digest, total_after, total_cells = _store_flags(
        store, plan["data_group"], budget.rows("rows")
    )
    groups, blocks, before_selected, after_selected = [], [], 0, 0
    for part in result["partitions"]:
        blocks.extend(part["blocks"])
        before_selected += part["selected_flagged_before"]
        after_selected += part["selected_flagged_after"]
        groups.extend({"partition": part["name"], **g} for g in part["groups"])
    total_before = total_after - after_selected + before_selected
    strategy_path = strategy_file(cfg["strategy"], ctx["config_path"])
    summary = {
        "strategy": str(strategy_path),
        "strategy_sha256": hashlib.sha256(plan["text"].encode("utf-8")).hexdigest(),
        "steps": len(core_flag.parse_strategy(plan["text"])),
        "static_masks": {p.name: _sha256_file(p) for p in plan["mask_files"]},
        "write": cfg["write"],
        "column": cfg["column"],
        "restored_before": restored,
        "groups": groups,
        "rows_flagged": sum(p["rows_flagged"] for p in result["partitions"]),
        "flagged_before": total_before / total_cells,
        "flagged_after": total_after / total_cells,
        "flag_sha256": digest,
        "flag_version": version,
        "snel_original_saved_now": saved,
        "chunking": {**budget.describe(), "blocks": blocks, **result["executor"]},
        "store": str(store),
        "data_group": plan["data_group"],
        "partitions": result["partitions"],
    }
    _write_json(run.stage_dir("flag") / "summary.json", summary)
    return summary


def flag_pre_plans(config, ms):
    """([snel.flagdata.Prepared], [problem]) of `flag.pre` on `ms` (issue
    #201): each call checked as `snel flagdata` checks it, its selection
    made, before anything is written."""
    from . import flagdata, tasks

    steps = config["flag"]["pre"]
    if not steps:
        return [], []
    meta = flagdata.read_meta(ms)
    meta.nchan, meta.ncorr = core_writeback.layout(ms)["cell"]
    plans, problems = [], []
    for i, step in enumerate(steps):
        try:
            mode, sel_kw, params = tasks.flagdata_step(ms, **step)
            plans.append(flagdata.prepare(ms, mode, sel_kw, params, meta=meta))
        except (TypeError, ValueError, tasks.Unsupported) as exc:
            problems.append(f"flag.pre[{i}] (mode {step.get('mode')}): {exc}")
    return plans, problems


# The roles `flag.calibrator_model` acts on (research/cal-avg-flag.md).
CALIBRATOR_ROLES = ("fcal", "bpcal", "gcal", "xcal")


def strategy_by_field(value, config, info, fields, where="flag.strategy"):
    """{FIELD id: strategy path as written} for each of `fields` from a
    `flag.strategy` map (issue #199). A FIELD name or id key wins over a role
    key, a role over `calibrators` (the calibrator roles), and that over
    `all`; two keys of the same rank that give one field different
    strategies, and a field no key covers, are refused."""
    ranks = []  # (rank, key, field ids)
    for key, path in value.items():
        if key == "all":
            rank, ids = 3, list(range(len(info["fields"])))
        elif key == "calibrators":
            roles = [r for r in CALIBRATOR_ROLES if config["fields"].get(r)]
            if not roles:
                raise Refused(f"{where}.calibrators: no calibrator role has fields")
            rank, ids = 2, resolve_fields(roles, config, info, f"{where}.{key}")
        elif key in core_config.ROLES:
            rank, ids = 1, resolve_fields([key], config, info, f"{where}.{key}")
        else:
            # A key `0` reads as an integer, as a field list's would; a
            # stored configuration (JSON) has it as "0".
            token = key
            if isinstance(key, str) and key.isdigit() and key not in info["fields"]:
                token = int(key)
            rank, ids = 0, resolve_fields([token], config, info, f"{where}.{key}")
        ranks.append((rank, key, path, ids))
    out, problems = {}, []
    for field in fields:
        hits = [(r, k, p) for r, k, p, ids in ranks if field in ids]
        if not hits:
            problems.append(f"no strategy for field {info['fields'][field]!r}")
            continue
        best = min(r for r, _, _ in hits)
        paths = {p for r, _, p in hits if r == best}
        if len(paths) > 1:
            keys = ", ".join(str(k) for r, k, _ in hits if r == best)
            problems.append(
                f"field {info['fields'][field]!r} has different strategies under {keys}"
            )
            continue
        out[field] = paths.pop()
    if problems:
        raise Refused(f"{where}: " + "; ".join(problems))
    return out


def stage_flag(ctx):
    config, info, ms = ctx["config"], ctx["info"], ctx["ms"]
    cfg = config["flag"]
    by_map = isinstance(cfg["strategy"], dict)  # issue #199
    if not by_map:
        strategy_path = strategy_file(cfg["strategy"], ctx["config_path"])
        if not strategy_path.is_file():
            raise StageFailed(f"flag.strategy: {strategy_path} not found")
        text = strategy_path.read_text(encoding="utf-8-sig")
        strategies = core_flag.parse_strategy(text)
    if cfg["static_masks"] == "tricolour":
        mask_files = core_flag.static_mask_files()
        masks = [core_flag.load_static_mask(p) for p in mask_files]
    else:
        mask_files, masks = [], []
    pre, problems = flag_pre_plans(config, ms)
    if problems:
        raise Refused("; ".join(problems))
    restored = restore_before(ms, ctx["entry"])
    fields = resolve_fields(cfg["fields"], config, info, "flag.fields")
    columns = info["rows"]
    if by_map:
        # Each field's own strategy, read once per file (issue #199).
        chosen = strategy_by_field(cfg["strategy"], config, info, fields)
        texts, used = {}, {}
        for value in sorted(set(chosen.values())):
            # a name or a path (issue #197); a BOM is read past (issue #387)
            path = strategy_file(value, ctx["config_path"])
            if not path.is_file():
                raise StageFailed(f"flag.strategy: {path} not found")
            texts[value] = path.read_text(encoding="utf-8-sig")
            used[value] = {
                "path": str(path),
                "sha256": hashlib.sha256(texts[value].encode("utf-8")).hexdigest(),
                "steps": len(core_flag.parse_strategy(texts[value])),
            }
        text = {field: texts[value] for field, value in chosen.items()}
    rows = _selected_rows(columns, fields, config["data"]["scans"])
    plan = core_chunks.budget(config, info)
    max_rows = plan.rows("flag")
    cells = int(np.prod(info["cell"]))
    groups, flagged_before = [], 0
    # One group is one Tricolour window; when it does not fit, blocks of its
    # baselines on the group's time grid (research/w3-chunking.md), each a
    # chunk task (research/chunk-task-api.md); the partials are written here,
    # in plan order, through the stage's one session.
    by_group = _groups(columns, rows)
    model = cfg.get("calibrator_model") or {"mode": "none"}
    model_fields = ()
    if model["mode"] == "smooth":
        # research/cal-avg-flag.md: the calibrator roles only, never a target
        model_fields = set(
            resolve_fields(
                [r for r in CALIBRATOR_ROLES if config["fields"].get(r)],
                config,
                info,
                "flag.calibrator_model",
            )
        )
    specs, blocks = core_tasks.plan_flag(
        ms,
        info,
        by_group,
        max_rows,
        cfg["column"],
        cfg["write"],
        text,
        masks,
        model_fields=model_fields,
        model_mhz=model.get("width_mhz"),
    )
    totals = [[0, 0, 0.0] for _ in by_group]
    known = known_rfi_masks(ms, cfg["known_rfi"])  # issue #59
    known_record = None
    safe = line_safe_plan(ms, cfg, config, info, rows)  # issue #196
    with (
        core_tasks.executor(config) as ex,
        writeback_session(ctx, "flag") as (w, written),
    ):
        # flag.pre first, in order, as the same flagdata calls would write
        # (issue #201); then the known-RFI preset and the strategy.
        from . import flagdata

        pre_records = [flagdata.apply(w, p).as_dict() for p in pre]
        if known is not None:
            # Before the strategy (its SumThreshold then sees the bands as
            # flagged), and again after it (write: replace).
            known_record = known_rfi_pass(
                w, rows, known, plan.rows("rows"), cfg["known_rfi"]
            )
        if safe is not None and safe["hi_rows"] is not None:
            from . import line_flag

            safe["record"]["galactic_hi"]["added"] = line_flag.flag_channels_pass(
                w, safe["hi_rows"], safe["hi_channels"], plan.rows("rows")
            )
        for spec, part in zip(specs, ex.map(specs, w)):
            if safe is not None and safe["protect"].any():
                from . import line_flag

                before = core_chunks.read_rows(w, "FLAG", part["rows"])
                part["flag"], counts = line_flag.protect_and_extend(
                    part["flag"], before, safe["protect"], safe["growfreq"]
                )
                part["after"] = int(part["flag"].sum())
                for k, v in counts.items():
                    safe["record"][k] += v
                del before
            core_chunks.write_rows(w, "FLAG", part["rows"], part["flag"])
            total = totals[spec.key["group"]]
            total[0] += part["before"]
            total[1] += part["after"]
            total[2] += part["seconds"]
            del part
        if known is not None:
            known_record["after_strategy"] = known_rfi_pass(
                w, rows, known, plan.rows("rows"), cfg["known_rfi"]
            )["added"]
        executor_record = ex.describe()
    for ((field, ddid, scan), idx), (before, after, seconds) in zip(
        by_group.items(), totals
    ):
        flagged_before += before
        groups.append(
            {
                "field_id": field,
                "field": info["fields"][field],
                "ddid": ddid,
                "scan": scan,
                "rows": len(idx),
                "flagged_before": before / (len(idx) * cells),
                "flagged_after": after / (len(idx) * cells),
                "core_seconds": seconds,
            }
        )
        if by_map:
            groups[-1]["strategy"] = used[chosen[field]]["path"]
    # The whole FLAG in row order, read back: its hash and the fractions.
    all_selected = len(rows) == info["nrows"]
    selected = None
    if not all_selected:
        selected = np.zeros(info["nrows"], bool)
        selected[rows] = True
    digest = hashlib.sha256()
    total_after = unselected = 0
    with core_ms.open_table(ms) as t:
        for start, n in flagversions.spans(info["nrows"], plan.rows("rows")):
            part = np.ascontiguousarray(t.getcol("FLAG", start, n))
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
            del part
    total_before = unselected + flagged_before
    total_cells = info["nrows"] * cells
    if by_map:
        record = {
            "strategy": {
                str(k): used[v]["path"] for k, v in cfg["strategy"].items() if v in used
            },
            "strategy_sha256": {u["path"]: u["sha256"] for u in used.values()},
            "steps": {u["path"]: u["steps"] for u in used.values()},
        }
    else:
        record = {
            "strategy": str(strategy_path),
            "strategy_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "steps": len(strategies),
        }
    summary = {
        **record,
        "static_masks": {p.name: _sha256_file(p) for p in mask_files},
        "write": cfg["write"],
        "column": cfg["column"],
        "restored_before": restored,
        "groups": groups,
        "rows_flagged": len(rows),
        "flagged_before": total_before / total_cells,
        "flagged_after": total_after / total_cells,
        "flag_sha256": digest.hexdigest(),
        **written,
        "chunking": {**plan.describe(), "blocks": blocks, **executor_record},
    }
    if pre_records:
        summary["pre"] = pre_records
    if known_record is not None:
        summary["known_rfi"] = known_record
    if safe is not None:
        summary["line_safe"] = safe["record"]
    if model_fields:
        summary["calibrator_model"] = {
            **model,
            "field_ids": sorted(int(f) for f in model_fields),
        }
    _write_json(ctx["run"].stage_dir("flag") / "summary.json", summary)
    return summary


def line_safe_plan(ms, cfg, config, info, rows):
    """Issue #196 (snel.line_flag): the protected channel mask and the
    Galactic HI rows and channels of `flag.line_safe`, with the summary
    record to fill, or None at the default (nothing changes)."""
    safe = cfg.get("line_safe") or {}
    protect_ranges = list(safe.get("protect") or [])
    hi = safe.get("galactic_hi", "none")
    if not protect_ranges and hi == "none":
        return None
    from . import line_flag

    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        freqs = np.asarray(t.getcol("CHAN_FREQ"), np.float64)
        widths = np.asarray(t.getcol("CHAN_WIDTH"), np.float64)
    if len(freqs) != 1:
        raise StageFailed("flag.line_safe: one spectral window only")
    freq, width = freqs[0], widths[0]
    try:
        protect = line_flag.protected_channels(protect_ranges, freq)
    except ValueError as exc:
        raise StageFailed(f"flag.line_safe.protect: {exc}") from exc
    if protect_ranges and not protect.any():
        raise StageFailed(
            "flag.line_safe.protect: the ranges select no channel of this MS"
        )
    growfreq = float(safe.get("growfreq", 50.0))
    if not 0.0 <= growfreq <= 100.0:
        raise StageFailed("flag.line_safe.growfreq: a per cent from 0 to 100")
    record = {
        "protect": protect_ranges,
        "protected_channels": int(protect.sum()),
        "growfreq": growfreq,
        "restored": 0,
        "extended": 0,
    }
    hi_rows = hi_channels = None
    if hi == "calibrators":
        roles = [r for r in CALIBRATOR_ROLES if config["fields"].get(r)]
        if not roles:
            raise StageFailed(
                "flag.line_safe.galactic_hi: calibrators, but no calibrator "
                "field (fcal, bpcal, gcal, xcal) is set"
            )
        ids = resolve_fields(roles, config, info, "flag.line_safe.galactic_hi")
        hi_rows = np.asarray(rows)[
            np.isin(np.asarray(info["rows"]["FIELD_ID"])[rows], ids)
        ]
        hi_channels = line_flag.overlap_channels(freq, width, *line_flag.GALACTIC_HI_HZ)
        record["galactic_hi"] = {
            "band_mhz": [f / 1e6 for f in line_flag.GALACTIC_HI_HZ],
            "channels": int(hi_channels.sum()),
            "rows": len(hi_rows),
            "field_ids": sorted(int(f) for f in ids),
            "added": 0,
        }
    return {
        "protect": protect,
        "growfreq": growfreq,
        "hi_rows": hi_rows,
        "hi_channels": hi_channels,
        "record": record,
    }


def known_rfi_masks(ms, preset):
    """Issue #59 (research/solver-flags.md 3.3): `(all, short, metres)` channel
    masks of `flag.known_rfi`, or None for `none`. Refuses data the preset
    is not for."""
    if preset == "none":
        return None
    from . import meerkat

    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        freqs = np.asarray(t.getcol("CHAN_FREQ"), np.float64)
        widths = np.asarray(t.getcol("CHAN_WIDTH"), np.float64)
    if len(freqs) != 1:
        raise StageFailed("flag.known_rfi: one spectral window only")
    freq, width = freqs[0], widths[0]
    with core_ms.open_table(ms / "OBSERVATION") as t:
        names = {str(n) for n in t.getcol("TELESCOPE_NAME")}
    if len(names) != 1:
        raise StageFailed(f"flag.known_rfi: several telescopes {sorted(names)}")
    presets = {
        "meerkat_l": meerkat.known_rfi_l,
        "meerkat_uhf": meerkat.known_rfi_uhf,  # issue #182
        "meerkat_s": meerkat.known_rfi_s,  # issue #183
    }
    try:
        everywhere, short = presets[preset](names.pop(), freq, width)
    except ValueError as exc:
        raise StageFailed(str(exc)) from exc
    metres = (
        0.0 if preset in ("meerkat_uhf", "meerkat_s") else meerkat.KNOWN_RFI_L_SHORT_M
    )
    return everywhere, short, metres


def known_rfi_pass(w, rows, masks, chunk_rows, preset="meerkat_l"):
    """OR the preset's flags into FLAG on `rows` (ascending MS rows) through
    session `w`: the `all` channels on every row, the `short` channels on
    cross-correlation rows with uv distance below `metres`. Returns counts."""
    everywhere, short, metres = masks
    added = cells = 0
    for start, n in core_chunks.runs(np.asarray(rows, np.int64)):
        for s0 in range(start, start + n, max(1, chunk_rows)):
            k = min(chunk_rows, start + n - s0)
            flag = w.read("FLAG", s0, k)
            uvw = np.asarray(w.read("UVW", s0, k), np.float64)
            a1 = np.asarray(w.read("ANTENNA1", s0, k))
            a2 = np.asarray(w.read("ANTENNA2", s0, k))
            near = (np.hypot(uvw[:, 0], uvw[:, 1]) < metres) & (a1 != a2)
            new = np.zeros(flag.shape[:2], bool)
            new[:, everywhere] = True
            new[np.ix_(near, short)] = True
            before = int(flag.sum())
            flag |= new[..., None]
            added += int(flag.sum()) - before
            cells += flag.size
            w.write_flags(s0, flag)
    return {
        "preset": preset,
        "channels_all": int(everywhere.sum()),
        "channels_short": int(short.sum()),
        "short_m": float(metres),
        "cells": cells,
        "added": added,
    }


def solution_grid(times, nchan, chan_freq, solint, freqint):
    """QuartiCal-style bins for one partition: `solint` is inf (one bin),
    int (one per integration) or N integrations; `freqint` inf or N
    channels. Returns time_bin per row, freq_bin per channel and the bin
    centres (the mean of the times and frequencies in each bin, as
    `core_workflow.gain_grid`)."""
    unique, inverse = np.unique(times, return_inverse=True)
    inverse = inverse.reshape(-1)
    step_t = len(unique) if solint == "inf" else (1 if solint == "int" else int(solint))
    step_f = nchan if freqint == "inf" else (1 if freqint == "int" else int(freqint))
    time_bin = (inverse // step_t).astype(np.uint32)
    freq_bin = (np.arange(nchan) // step_f).astype(np.uint32)
    gain_time = np.array(
        [np.mean(unique[i : i + step_t]) for i in range(0, len(unique), step_t)]
    )
    gain_freq = np.array(
        [np.mean(chan_freq[i : i + step_f]) for i in range(0, nchan, step_f)]
    )
    return time_bin, freq_bin, gain_time, gain_freq


def partition_grid(info, idx, term):
    """Rows `idx` of one partition sorted stably by TIME, and their
    `solution_grid`: (order, time_bin, freq_bin, gain_time, gain_freq)."""
    times = info["rows"]["TIME"]
    order = idx[np.argsort(times[idx], kind="stable")]
    grid = solution_grid(
        times[order],
        info["cell"][0],
        info["chan_freq"],
        term["solint"],
        term["freqint"],
    )
    return (order, *grid)


def weight_column(info, weights_mode):
    """The weight column `calibrate` reads, or None for `uniform`:
    WEIGHT_SPECTRUM when its cells are of the DATA shape, else WEIGHT
    (`inspect_ms` refuses a column written on some rows only, issue #382)."""
    if weights_mode == "uniform":
        return None
    return "WEIGHT_SPECTRUM" if info["weight_spectrum"] else "WEIGHT"


def _solve_inputs(source, rows, chans, info, weights_mode, model_source, model_column):
    """DATA, weights, FLAG, FLAG_ROW and the model of `rows` (in that order)
    and channels `chans` (a slice), read from `source` (a reader)."""
    nchan_all = info["cell"][0]
    whole = chans.start == 0 and chans.stop == nchan_all
    cut = None if whole else chans
    # Read in blocks so only the kept channels are held (core_chunks).
    block = (
        None if whole else max(1, len(rows) * (chans.stop - chans.start) // nchan_all)
    )
    data = core_chunks.read_rows(source, "DATA", rows, cut, block)
    column = weight_column(info, weights_mode)
    if column is None:
        weights = np.ones(data.shape, np.float32)
    elif column == "WEIGHT_SPECTRUM":
        weights = core_chunks.read_rows(source, column, rows, cut, block)
    else:
        per_row = core_chunks.read_rows(source, "WEIGHT", rows)
        weights = np.repeat(per_row[:, None, :], data.shape[1], axis=1)
        del per_row
    out = {
        "data": data,
        "weights": weights,
        "flag": core_chunks.read_rows(source, "FLAG", rows, cut, block),
        "flag_row": core_chunks.read_rows(source, "FLAG_ROW", rows),
    }
    if model_source == "column":
        out["model"] = core_chunks.read_rows(source, model_column, rows, cut, block)
    else:
        out["scalar_model"] = np.ones(data.shape[1], np.float64)
    return out


def _complex(inputs, info, rows, time_bin, freq_bin, ntime, nfreq, term, **settings):
    a = info["rows"]
    return _complex_rows(
        inputs,
        a["ANTENNA1"][rows],
        a["ANTENNA2"][rows],
        len(info["antennas"]),
        time_bin,
        freq_bin,
        ntime,
        nfreq,
        term,
        **settings,
    )


def _complex_rows(
    inputs, antenna1, antenna2, nant, time_bin, freq_bin, ntime, nfreq, term, **settings
):
    """`core.solve_complex` on `inputs` (`_solve_inputs`) with the rows'
    antennas given (a chunk task carries them, research/chunk-task-api.md)."""
    model = (
        {"model": inputs["model"]}
        if "model" in inputs
        else {"scalar_model": inputs["scalar_model"]}
    )
    return core.solve_complex(
        inputs["data"],
        inputs["weights"],
        inputs["flag"],
        inputs["flag_row"],
        antenna1,
        antenna2,
        time_bin,
        freq_bin,
        ntime_bins=ntime,
        nfreq_bins=nfreq,
        nant=nant,
        stop_criterion=term["stop_criterion"],
        **{
            "max_iterations": term["max_iterations"],
            "stop_fraction": term["stop_fraction"],
            **settings,
        },
        **model,
    )


# A stop fraction no converged fraction reaches: the loop runs to its
# maximum (pass 1 and 2 of a chunked solve, research/w3-chunking.md 1.3).
NO_STOP = 2.0


def solve_partition(
    source,
    idx,
    info,
    term,
    weights_mode,
    model_source,
    model_column,
    max_cells=None,
    hard_cells=None,
):
    """One `complex` solve on rows `idx` of one field and scan, read from
    `source` (a reader). Rows are sorted stably by TIME first. Within
    `max_cells` cells (None: no limit; `hard_cells` the memory limit when
    `max_cells` is a `chunk_rows` cap) the partition is one solve; otherwise
    chunks of whole solution intervals (`core_chunks.solve_chunks`) are solved
    twice to replay the global stop test (pass 1 with the trace, pass 2 to the
    stop iteration), which gives the one-call result bit for bit. Returns
    (solution, time_bin, freq_bin, gain_time, gain_freq, chunking record)."""
    return solve_partitions(
        core_tasks.INLINE,
        source,
        None,
        [idx],
        info,
        term,
        weights_mode,
        model_source,
        model_column,
        max_cells,
        hard_cells,
    )[0]


def _solve_specs(ms, specs, key, info, order, chunk, time_bin, freq_bin, term, read,
                 which, max_iterations=None):  # fmt: skip
    rows = order[chunk.rows]
    specs.append(
        core_tasks.solve_spec(
            ms,
            len(specs),
            key,
            info,
            rows,
            chunk.chans,
            time_bin[chunk.rows] - chunk.t0,
            freq_bin[chunk.chans] - chunk.f0,
            chunk.t1 - chunk.t0,
            chunk.f1 - chunk.f0,
            term,
            read,
            which,
            max_iterations,
        )
    )


def solve_partitions(
    executor,
    source,
    ms,
    partitions,
    info,
    term,
    weights_mode,
    model_source,
    model_column,
    max_cells=None,
    hard_cells=None,
    spec_params=None,
):
    """`solve_partition` on each of `partitions` (row indices), as chunk
    tasks run by `executor` (research/chunk-task-api.md 1.2): the whole
    partitions and pass 1 of every chunked partition, then the replayed stop
    per partition, then pass 2. `source` is read when the executor runs
    inline; workers read `ms` (with `spec_params`, added to every task's
    params, such as an MSv4 store's `msv4`). Returns one result per
    partition, in order."""
    nchan, ncorr = info["cell"]
    nant = len(info["antennas"])
    read = (weights_mode, model_source, model_column)
    name = term.get("name")
    grids, chunked, first = [], {}, []
    options = None
    for p, idx in enumerate(partitions):
        grid = partition_grid(info, idx, term)
        grids.append(grid)
        order, time_bin, freq_bin, gain_time, gain_freq = grid
        if max_cells is None or len(order) * nchan * ncorr <= max_cells:
            whole = core_chunks.SolveChunk(
                0, len(gain_time), 0, len(gain_freq), slice(0, len(order)),
                slice(0, nchan),
            )  # fmt: skip
            _solve_specs(ms, first, {"term": name, "partition": p, "chunk": 0}, info,
                         order, whole, time_bin, freq_bin, term, read, 0)  # fmt: skip
            continue
        chunks, largest = core_chunks.solve_chunks(
            time_bin, freq_bin, max_cells, ncorr, hard_cells
        )
        if chunks is None:
            raise core_chunks.MemoryLimitError(
                f"one solution interval holds {largest} cells, more than a chunk of "
                f"{max_cells}"
            )
        if options is None:
            options = core.solve_options(None)
            if options.stop != "gain":
                raise StageFailed(
                    f"a chunked solve replays the stop test 'gain' only; "
                    f"SNEL_SOLVE_OPTIONS sets stop={options.stop} "
                    "(research/w3-chunking.md 1.3)"
                )
        chunked[p] = (chunks, largest)
        for c, chunk in enumerate(chunks):
            _solve_specs(ms, first, {"term": name, "partition": p, "chunk": c}, info,
                         order, chunk, time_bin, freq_bin, term, read, 1)  # fmt: skip
    for spec in first:
        spec.params.update(spec_params or {})
    whole, totals = {}, {}
    for spec, partial in zip(first, executor.map(first, source)):
        p = spec.key["partition"]
        if spec.params["pass"] == 0:
            whole[p] = partial
            continue
        if partial.shape != (term["max_iterations"], 2):
            raise StageFailed(
                f"chunked solve: the trace has {len(partial)} iterations, not "
                f"{term['max_iterations']}"
            )
        totals[p] = partial if p not in totals else totals[p] + partial
    stops, second, assembled = {}, [], {}
    for p, (chunks, _) in chunked.items():
        order, time_bin, freq_bin, gain_time, gain_freq = grids[p]
        ntime, nfreq = len(gain_time), len(gain_freq)
        stops[p] = core_chunks.replay_stop(
            [tuple(int(v) for v in t) for t in totals[p]],
            ntime * nfreq * nant,
            term["stop_fraction"],
        )
        assembled[p] = (
            np.empty((ntime, nfreq, nant, 2, 2), np.complex128),
            np.empty((ntime, nfreq, nant), np.int8),
        )
        for c, chunk in enumerate(chunks):
            _solve_specs(ms, second, {"term": name, "partition": p, "chunk": c},
                         info, order, chunk, time_bin, freq_bin, term, read, 2,
                         stops[p][0] + 1)  # fmt: skip
    for spec in second:
        spec.params.update(spec_params or {})
    for spec, partial in zip(second, executor.map(second, source)):
        p = spec.key["partition"]
        chunk = chunked[p][0][spec.key["chunk"]]
        gains, flags = assembled[p]
        gains[chunk.t0 : chunk.t1, chunk.f0 : chunk.f1] = partial["gains"]
        flags[chunk.t0 : chunk.t1, chunk.f0 : chunk.f1] = partial["flags"]
    out = []
    for p, (order, time_bin, freq_bin, gain_time, gain_freq) in enumerate(grids):
        if p in whole:
            record = {"chunks": 1, "passes": 1}
            out.append((whole[p], time_bin, freq_bin, gain_time, gain_freq, record))
            continue
        stop, fraction = stops[p]
        gains, flags = assembled[p]
        solution = core.ComplexSolution(gains, flags, stop + 1, fraction, options, None)
        record = {
            "chunks": len(chunked[p][0]),
            "passes": 2,
            "largest_interval_cells": chunked[p][1],
        }
        out.append((solution, time_bin, freq_bin, gain_time, gain_freq, record))
    return out


def model_spec(model, config_path):
    """The `snel.calmodels` spec of `calibrate.model` (setjy, manual, lsm)."""
    from . import calmodels

    if model["source"] == "setjy":
        return calmodels.Standard(
            standard=model["standard"] or "Stevens-Reynolds 2016",
            extrapolate=bool(model.get("extrapolate", False)),
        )
    if model["source"] == "manual":
        # I, Q, U, V and the polarisation keys as CASA's setjy (task C7a).
        return calmodels.Manual(
            list(model["flux_jy"]),
            float(model["reffreq_hz"]),
            tuple(model["spix"] or ()),
            polindex=model["polindex"] or (),
            polangle=model["polangle"] or (),
            rotmeas=model["rotmeas"] or 0.0,
        )
    return calmodels.SkyModel(str(_resolve_path(model["lsm"], config_path)))


def write_models(ctx):
    """MODEL_DATA of the primary section's fields from `calibrate.model`
    (C3a's `calmodels.set_model`, one session and flag backup). Returns the
    receipts, or None for unity and column models."""
    from . import calmodels

    config, info, ms = ctx["config"], ctx["info"], ctx["ms"]
    model = config["calibrate"]["model"]
    polcal = polcal_models(config, info)
    if model["source"] not in core_config.MODEL_SOURCES and not polcal:
        return None
    plan = core_chunks.budget(config, info)
    out = None
    with writeback_session(ctx, "calibrate") as (w, written):
        if model["source"] in core_config.MODEL_SOURCES:
            block = config["calibrate"]["primary"]
            fields = set()
            for term in block["terms"]:
                fields.update(
                    resolve_fields(
                        term["field"] or block["field"],
                        config,
                        info,
                        "calibrate.primary",
                    )
                )
            spec = model_spec(model, ctx["config_path"])
            receipt = calmodels.set_model(
                ms, sorted(fields), spec, session=w, chunk_rows=plan.rows("model")
            )
            out = {"spec": repr(spec), "fields": sorted(fields), "receipt": receipt}
            for where, span in receipt.get("extrapolated", {}).items():
                # Issue #77: calibrate.model.extrapolate; the span is in the
                # receipt's models_written too.
                parts = [
                    f"{s[0] / 1e6:.3f}-{s[1] / 1e6:.3f} MHz"
                    for s in (span["below_hz"], span["above_hz"])
                    if s is not None
                ]
                lo, hi = span["valid_hz"]
                ctx["log"](
                    f"snel: calibrate: warning: {spec.standard} extrapolated "
                    f"for {where} over {', '.join(parts)} "
                    f"({span['channels_outside']} of {span['channels']} channels "
                    f"outside its valid {lo / 1e6:.3f}-{hi / 1e6:.3f} MHz)"
                )
        if polcal:
            # Task C6w: the nrao or pb2013 model on the polcal fields
            # (Gpol, KCROSS, Xf), one field at a time.
            records = []
            for field, name in polcal:
                if config["calibrate"]["polcal"]["model"]["source"] == "pb2013":
                    spec = calmodels.pb2013_xcal(name, info.get("chan_freq"))
                else:
                    spec = calmodels.nrao_xcal(name, info.get("chan_freq"))
                receipt = calmodels.set_model(
                    ms, [field], spec, session=w, chunk_rows=plan.rows("model")
                )
                records.append(
                    {
                        "field": field,
                        "name": name,
                        "spec": repr(spec),
                        "receipt": receipt,
                    }
                )
            out = dict(out or {}, polcal=records)
        out.update(written)
    return out


def polcal_fields(config, info):
    """FIELD ids of the polcal section's Gpol, KCROSS and Xf terms (the
    polarised calibrator; Df solves on the leakage calibrator)."""
    block = config["calibrate"]["polcal"]
    fields = set()
    for term in block["terms"]:
        if term["type"] in ("Gpol", "KCROSS", "Xf"):
            fields.update(
                resolve_fields(
                    term["field"] or block["field"], config, info, "calibrate.polcal"
                )
            )
    return sorted(fields)


def polcal_models(config, info):
    """[(field id, model name)] written by calibrate for
    `calibrate.polcal.model.source: nrao` (task C6w) or `pb2013`
    (research/sband-gate.md), else []."""
    pm = config["calibrate"]["polcal"]["model"]
    if pm["source"] not in ("nrao", "pb2013"):
        return []
    return [(f, pm["name"] or info["fields"][f]) for f in polcal_fields(config, info)]


def solve_rows(config, info, section, term):
    """The rows a term solves on: its fields, `data.scans`, cross-correlations
    only (autocorrelations are left out of the solve, task W4, as C2a's)."""
    block = config["calibrate"][section]
    fields = resolve_fields(
        term["field"] or block["field"], config, info, f"calibrate.{section}"
    )
    columns = info["rows"]
    rows = _selected_rows(columns, fields, config["data"]["scans"])
    return fields, rows[columns["ANTENNA1"][rows] != columns["ANTENNA2"][rows]]


def uses_chain(config):
    """Whether calibrate runs CASA-style terms (K, G, B, A, F; task C2e)."""
    return any(
        term["type"] in core_config.CHAIN_TERMS
        for section in core_config.CALIBRATE_SECTIONS
        for term in config["calibrate"][section]["terms"]
    )


def _table_gainfield(fields):
    """The field map an A step gives a table solved on `fields`: that field,
    or the nearest on the sky when it has several (an F table holds the
    primary's and the secondary's rows)."""
    return str(fields[0]) if len(fields) == 1 else "nearest"


def chain_weight_column(config, info):
    """The weights the K, G, B and F solves read where no table is pre-applied
    (with one they use SIGMA, as CASA was measured to; research/c2a-gain.md
    section 6): None (unit weights) for `data.weights: uniform`, else
    WEIGHT_SPECTRUM, or WEIGHT per channel when it is absent."""
    if config["data"]["weights"] == "uniform":
        return None
    return "WEIGHT_SPECTRUM" if info["weight_spectrum"] else "WEIGHT"


# Task calwt-terms (research/calwt-terms.md): the `calibrate` keys that
# scale a solve type's weights by CASA's calwt factor (`cal_chain.run`'s
# `solve_calwt`).
CALWT_KEYS = {
    "k_calwt": "K",
    "g_calwt": "G",
    "gpol_calwt": "Gpol",
    "kcross_calwt": "KCROSS",
    "df_calwt": "Df",
}


def chain_terms(config, info, config_path):
    """`snel.cal_chain.run`'s terms for the K, G, B, A, F sequence of
    `calibrate.primary` and `calibrate.secondary` (task C2e). Defaults are
    CASA 6.7.6.14's where the configuration is silent (`minsnr` 3,
    `minblperant` 4, `calmode` ap, `fillgaps` 0); `uvrange` reaches G, B and
    F but not K, as CARACal passes it; primary terms solve against the model
    column (or a unit point for model source unity), secondary terms
    against CASA's unit point model (`smodel=[1,0,0,0]`), as CARACal."""
    cal = config["calibrate"]
    model = cal["model"]
    primary_model = "unit" if model["source"] == "unity" else "column"
    types, fields_of, terms = {}, {}, []
    primary_g = [t["name"] for t in cal["primary"]["terms"] if t["type"] == "G"]
    for section in ("primary", "secondary"):
        block = cal[section]
        history = []
        first = len(terms)  # this section's terms are terms[first:]
        for term in block["terms"]:
            fields = resolve_fields(
                term["field"] or block["field"], config, info, f"calibrate.{section}"
            )
            kind, name = term["type"], term["name"]
            if kind == "A":
                names = cal_chain.a_tables(history)
                strategy = strategy_file(
                    term["strategy"] or config["flag"]["strategy"], config_path
                )
                if not strategy.is_file():
                    raise StageFailed(
                        f"calibrate {name}: strategy {strategy} not found"
                    )
                text = strategy.read_text(encoding="utf-8-sig")
                a_term = {
                    "type": "A",
                    "name": name,
                    "fields": fields,
                    "tables": names,
                    "gainfield": [_table_gainfield(fields_of[n]) for n in names],
                    "strategies": core_flag.parse_strategy(text),
                    "strategy": str(strategy),
                    "strategy_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                }
                if term.get("interp"):  # issue #446: one mode for every table
                    a_term["interp"] = term["interp"][0]
                else:  # issue #493: the section's own mode, when it has one
                    mode = section_interp(terms[first:])
                    if mode != "linear":
                        a_term["interp"] = mode
                        a_term["interp_from"] = "section"
                terms.append(a_term)
                continue
            for pre in term["preapply"]:
                if (pre, types[pre]) not in history:
                    history.append((pre, types[pre]))

            def pick(key, default, term=term):
                value = term.get(key)
                if value is None:
                    value = cal.get(key)
                return default if value is None else value

            spec = {
                "type": kind,
                "name": name,
                "fields": fields,
                "solint": term["solint"],
                "combine": term["combine"],
                "refant": pick("refant", None),
                "refantmode": pick("refantmode", "flex"),
                "minsnr": float(pick("minsnr", 3.0)),
                "minblperant": int(pick("minblperant", 4)),
                "uvrange": (term["uvrange"] or "")
                if kind == "K"
                else pick("uvrange", ""),
                "preapply": list(term["preapply"]),
                "interp": list(term["interp"]),
                "max_iterations": 50,
                "stop_criterion": 1e-7,
                "stop_fraction": 0.99,
                "model": primary_model if section == "primary" else "unit",
            }
            _add_selection(spec, term)
            if kind in ("G", "F"):
                spec["calmode"] = term["calmode"] or "ap"
            if kind == "B":
                spec["fillgaps"] = int(term["fillgaps"] or 0)
            if kind == "K" and term.get("estimator") == "casa":
                spec["kind"] = "casa"  # issue #100: CASA's FFT estimator
            if kind == "F":
                spec["base"] = primary_g[-1]
                spec["smodel"] = list(term["smodel"] or [1.0, 0.0, 0.0, 0.0])
            terms.append(spec)
            types[name] = kind
            fields_of[name] = fields
            history.append((name, kind))
            if kind == "F":
                fields_of[name] = sorted(set(fields) | set(fields_of[spec["base"]]))
    terms += polcal_terms(config, info, types, primary_model)
    return terms


def section_interp(before):
    """The interp an A term without its own applies with (issue #493,
    research/results/f-preapply-flags/README.md): the one interp every
    pre-applied table of the section's solve terms `before` it was
    interpolated with (an empty `interp` is `linear` per table, as the
    solves read it; entries compared as parsed, so `linearvalid` and
    `linearvalid,linear` agree), or `linear` when they differ or nothing is
    pre-applied. The A step's flags (applymode calflag) are what the
    section's later solves see, so it interpolates as those solves do: a
    section whose solves all pre-apply with `linearvalid` does not get CASA
    `linear`'s flags from its A step. An all-linear section is unchanged."""
    from . import cal_apply

    seen = {}
    for term in before:
        if term["type"] == "A":
            continue
        pre = term.get("preapply") or []
        for mode in term.get("interp") or ["linear"] * len(pre):
            seen.setdefault(cal_apply.parse_interp(mode), mode)
    if len(seen) != 1 or cal_apply.parse_interp("linear") in seen:
        return "linear"
    return next(iter(seen.values()))


def _add_selection(spec, term):
    """A term's `scan` and `timerange` (issue #74) into its solve spec, only
    when given: a term without them makes the spec it made before."""
    for key in ("scan", "timerange"):
        if term.get(key) is not None:
            spec[key] = term[key]


# The table kind each term writes (`caltable.CalTable.kind`), for the
# interpolation defaults of a polarisation term's pre-applied tables.
TABLE_KIND = {
    "K": "K",
    "G": "G",
    "B": "B",
    "F": "G",
    "Gpol": "G",
    "KCROSS": "Kcross",
    "Xf": "Xf",
    "Df": "Df",
}


def polcal_terms(config, info, types, primary_model):
    """`snel.cal_chain.run`'s terms for `calibrate.polcal` (task C6w,
    research/c6w-polwire.md): Gpol, KCROSS, Xf and Df in the order given,
    with CASA's defaults where the configuration is silent (`minsnr` 3,
    `minblperant` 4, `refantmode` flex), `uvrange` to all four (CARACal),
    `parang` true, Df's clip CARACal's 0.6 and KCROSS CASA's estimator. A
    pre-applied table without an `interp` gets CARACal's
    (`cal_apply.CARACAL_INTERP`: K, G, B, F, Gpol linear; KCROSS, Xf, Df
    nearest). Gpol, KCROSS and Xf solve against the polcal model
    (`calibrate.polcal.model`), Df against the primary's (the leakage
    calibrator is a primary field)."""
    from . import cal_apply

    cal = config["calibrate"]
    block = cal["polcal"]
    pm = block["model"]
    pol_column = "MODEL_DATA" if pm["source"] in ("nrao", "pb2013") else pm["column"]
    angle = block["feed_angle_rotation"]
    receptor = None if angle is None else float(np.deg2rad(angle))
    primary_fields = set()
    for term in cal["primary"]["terms"]:
        primary_fields.update(
            resolve_fields(
                term["field"] or cal["primary"]["field"],
                config,
                info,
                "calibrate.primary",
            )
        )
    out = []
    for i, term in enumerate(block["terms"]):
        kind, name = term["type"], term["name"]
        fields = resolve_fields(
            term["field"] or block["field"], config, info, "calibrate.polcal"
        )

        def pick(key, default, term=term):
            value = term.get(key)
            if value is None:
                value = cal.get(key)
            return default if value is None else value

        interp = list(term["interp"]) or [
            cal_apply.CARACAL_INTERP[TABLE_KIND[types[n]]] for n in term["preapply"]
        ]
        spec = {
            "type": kind,
            "name": name,
            "fields": fields,
            "solint": term["solint"],
            "combine": term["combine"],
            "refant": pick("refant", None),
            "refantmode": pick("refantmode", "flex"),
            "minsnr": float(pick("minsnr", 3.0)),
            "minblperant": int(pick("minblperant", 4)),
            "uvrange": pick("uvrange", ""),
            "preapply": list(term["preapply"]),
            "interp": interp,
            "parang": True if term.get("parang") is None else bool(term["parang"]),
            "frame": block["frame"],
            "receptor_angle": receptor,
        }
        _add_selection(spec, term)
        for key in ("poltype", "reference", "branch", "exact"):
            if term.get(key) is not None:
                spec[key] = term[key]  # issues #97, #527: only when given
        dflls = kind == "Df" and term.get("poltype") == "Dflls"
        if kind == "Df" and not dflls:
            written = cal["model"]["source"] in core_config.MODEL_SOURCES
            if written and not set(fields) <= primary_fields:
                raise Refused(
                    f"calibrate.polcal.terms[{i}] ({name}): Df solves on the leakage "
                    "calibrator against the primary's model, which is on the "
                    f"primary fields {sorted(primary_fields)}; give field: fcal"
                )
            spec["model"] = primary_model
            clip = term["clip"]
            spec["clip"] = 0.6 if clip is None else (float(clip[1]) if clip else None)
            spec["min_data_fraction"] = term["min_data_fraction"]
        else:
            spec["model"] = "column"
            spec["model_column"] = pol_column
        if dflls:
            # Issue #97: Dflls solves on the polarised calibrator, against
            # the polcal model (or `qu_from`'s), and is clipped as Df.
            clip = term["clip"]
            spec["clip"] = 0.6 if clip is None else (float(clip[1]) if clip else None)
            spec["min_data_fraction"] = term["min_data_fraction"]
        if term.get("qu_from") is not None:
            src = term["qu_from"]
            earlier = {t["name"]: t for t in block["terms"][:i]}
            if src not in earlier or earlier[src].get("poltype") != "Xfparang+QU":
                raise Refused(
                    f"calibrate.polcal.terms[{i}] ({name}): qu_from {src!r} must "
                    "name an earlier Xf term with poltype Xfparang+QU"
                )
            spec["model"] = "qu"
            spec["qu_from"] = src
        if kind == "KCROSS":
            spec["estimator"] = term["estimator"] or "casa"
        if term.get("skip_filled_b"):
            spec["skip_filled_b"] = True  # issue #92: only when on
        out.append(spec)
        types[name] = kind
    if block["extendflags"]:
        # Task E0: CARACal's flagdata mode=extend before the polcal solves, on
        # pol_calib (the Gpol, KCROSS, Xf fields), then leakage_calib (Df's).
        pol = [f for s in out if s["type"] != "Df" for f in s["fields"]]
        leak = [f for s in out if s["type"] == "Df" for f in s["fields"]]
        fields = list(dict.fromkeys(pol + [f for f in leak if f not in pol]))
        out.insert(0, {"type": "extend", "name": "extendflags", "fields": fields})
    return out


def stage_calibrate_chain(ctx):
    """calibrate with K, G, B, A and F terms (task C2e): models into
    MODEL_DATA on the primary fields, then `snel.cal_chain.run`, every write
    through the attempt's flag version."""
    config, info, ms, run = ctx["config"], ctx["info"], ctx["ms"], ctx["run"]
    # Task E0: refant auto becomes CARACal's names before anything is written.
    config, refant_auto = cal_refant.resolve_config(config, ms)
    cal = config["calibrate"]
    terms = chain_terms(config, info, ctx["config_path"])
    restored = restore_before(ms, ctx["entry"])
    out_dir = run.stage_dir("calibrate", fresh=True)
    models = write_models(ctx)
    written = cal["model"]["source"] in core_config.MODEL_SOURCES
    model_column = "MODEL_DATA" if written else cal["model"]["column"]
    if config["flag"]["static_masks"] == "tricolour":
        masks = [core_flag.load_static_mask(p) for p in core_flag.static_mask_files()]
    else:
        masks = []
    scans = config["data"]["scans"] or None
    version = stage_version(ctx, "calibrate")
    plan = core_chunks.budget(config, info)
    rcfg = config["flag"]["residual"]
    residual = None
    with core_tasks.executor(config) as ex:  # research/chunk-task-api-1b.md
        if rcfg["mode"] != "off":
            # Issue #51: solve, flag the calibrators' residuals, solve again.
            first = out_dir / "residual-pass1"
            first.mkdir()
            result = _chain_solve(
                ctx, terms, first, model_column, masks, scans, version, plan, ex
            )
            residual = residual_flag_pass(ctx, result, plan, scans)
        result = _chain_solve(
            ctx, terms, out_dir, model_column, masks, scans, version, plan, ex
        )
        executor_record = ex.describe()
    if residual is not None:
        from . import flag_residual

        fired, frac = flag_residual.tripwire(
            result["steps"], rcfg["tripwire"], residual["solutions_flagged_before"]
        )
        residual["solutions_flagged_after"] = frac
        residual["tripwire_fired"] = fired
        _write_json(out_dir / "residual.json", residual)
        if fired:
            raise StageFailed(
                f"flag.residual: the flagged fraction of the solutions rose by more than "
                f"{rcfg['tripwire']:.0%} in the re-solve ({residual['solutions_flagged_before']}"
                f" -> {frac}); see {out_dir / 'residual.json'}"
            )
    return _calibrate_chain_summary(
        ctx, config, info, cal, terms, result, models, restored, scans, version, plan,
        refant_auto, residual, executor_record,
    )  # fmt: skip


def _chain_solve(
    ctx, terms, out_dir, model_column, masks, scans, version, plan, executor=None
):  # fmt: skip
    """One `snel.cal_chain.run` of the calibrate stage's chain into `out_dir`,
    its solves through `executor` (research/chunk-task-api-1b.md)."""
    config, info, ms = ctx["config"], ctx["info"], ctx["ms"]
    cal = config["calibrate"]
    return cal_chain.run(
        ms,
        terms,
        out_dir=out_dir,
        model_column=model_column,
        weight_column=chain_weight_column(config, info),
        scan=scans,
        masks=masks,
        chunk_rows=plan.rows("apply"),
        flag_backup=version,
        stage="calibrate",
        budget=plan,  # task W3b: chunks of whole solution intervals
        average_time=bool(cal.get("average_time")),  # task E2
        average_freq=bool(cal.get("average_freq")),  # task E2, amended arm
        casa_phase_weights=bool(cal.get("casa_phase_weights")),  # task A3
        phase_least_squares=bool(cal.get("phase_least_squares")),  # issue #428
        bandpass_model_divided=bool(cal.get("bandpass_model_divided")),  # e2a-3b-diag
        k_zero_start=bool(cal.get("k_zero_start")),  # calchain-floor
        k_error=cal.get("k_error", "diagonal"),  # issue #101
        xf_calwt=bool(cal.get("xf_calwt", True)),  # xf-gap; default on (#458)
        solve_calwt=[
            kind for key, kind in CALWT_KEYS.items() if cal.get(key)
        ],  # calwt-terms
        executor=executor,
        solver_flags=cal.get("solver_flags"),  # issue #58
        log=_chain_log(ctx),  # issue #312: each term and its seconds
    )


def _chain_log(ctx):
    """The calibrate chain's log lines (issue #312) in the stage log, so
    that `snel watch` shows the term running; None without a log."""
    log = ctx.get("log")
    if log is None:
        return None
    return lambda text: log(f"snel: calibrate: {text}")


def residual_flag_pass(ctx, result, plan, scans):
    """Issue #51 (research/flag-residual.md section 3, amendment 3): apply
    the first pass's tables to the calibrator fields (into CORRECTED_DATA,
    calflag), find the residual flags on the cells still valid after that
    apply, put the flags back to the calibrate stage's starting version (the
    flags before this stage wrote), and OR the residual flags into them, so
    that the re-solve differs from the first pass by the residual flags only.
    Returns the record for `residual.json`."""
    from . import applycal, flag_residual

    config, info, ms = ctx["config"], ctx["info"], ctx["ms"]
    rcfg = config["flag"]["residual"]
    roles = [r for r in ("fcal", "bpcal", "gcal", "xcal") if config["fields"].get(r)]
    cal_ids = sorted(resolve_fields(roles, config, info, "flag.residual"))
    made = {name: entry for name, entry in result["tables"].items()}
    targets = apply_targets(config, info, complex_fields(config, info))
    pre = stage_version(ctx, "calibrate")
    parang = apply_parang_args(config)
    applied = []
    with writeback_session(ctx, "calibrate") as (w, _):
        for fields, names, target in targets:
            sel = [f for f in fields if f in cal_ids]
            if not sel or not all(n in made for n in names):
                continue
            applycal.applycal(
                ms,
                [made[n]["path"] for n in names],
                interp=list(target["interp"]) or ["linear"],
                gainfield=list(target["gainfield"]) or [""],
                calwt=[False],
                field=sel,
                applymode="calflag",
                column="CORRECTED_DATA",
                session=w,
                chunk_rows=plan.rows("apply"),
                scan=scans,
                **parang,
            )
            applied.append(
                {"fields": [info["fields"][f] for f in sel], "tables": names}
            )
        blocks, new = flag_residual.flag_fields(
            w, cal_ids, rcfg, len(info["antennas"]), info["fields"], scans, write=False
        )
    core_writeback.restore_flags(ms, pre)
    with writeback_session(ctx, "calibrate") as (w, _):
        for rows, added in new.values():
            flag_residual.or_flags(w, rows, added)
    return {
        "settings": dict(rcfg),
        "fields": [info["fields"][f] for f in cal_ids],
        "applied": applied,
        "pre_version": pre,
        "solutions_flagged_before": flag_residual.solution_flag_fractions(
            result["steps"], flag_residual.TRIPWIRE_TYPES
        ),
        "blocks": blocks,
    }


def apply_parang_args(config):
    """The parallactic-angle keywords of `applycal` as the apply stage passes them."""
    cfg = config["apply"]
    if not cfg["parang"]:
        return {}
    angle = config["calibrate"]["polcal"]["feed_angle_rotation"]
    return {
        "parang": True,
        "frame": config["calibrate"]["polcal"]["frame"],
        "receptor_angle": None if angle is None else float(np.deg2rad(angle)),
        "parang_flags": cfg["parang_flags"],
    }


def _calibrate_chain_summary(
    ctx, config, info, cal, terms, result, models, restored, scans, version, plan,
    refant_auto, residual, executor_record=None,
):  # fmt: skip
    """The calibrate stage's summary of a chain run (`summary.json`)."""
    run = ctx["run"]
    out_dir = run.path / "calibrate"
    steps = result["steps"]
    for step, term in zip(steps, terms):
        if term["type"] == "A":
            step["strategy"] = term["strategy"]
            step["strategy_sha256"] = term["strategy_sha256"]
    tables = [
        {
            "section": "chain",
            "name": name,
            "type": entry["type"],
            "format": "casa",
            "path": entry["path"],
            "fields": entry["fields"],
        }
        for name, entry in result["tables"].items()
    ]
    summary = {
        "weights": config["data"]["weights"],
        "weight_column": chain_weight_column(config, info) or "unit",
        "scans": scans,
        "model": cal["model"]["source"],
        "models_written": models,
        "restored_before": restored,
        "tables": tables,
        "steps": steps,
        "flag_version": version,
        "k_offsets": cal_chain.K_ALONE.split(":")[1].strip(),
        "chunking": {
            **plan.describe(),
            "solves": [
                {
                    "term": term["name"],
                    "field": info["fields"][f],
                    "chunks": len(chunks),
                    "channel_chunks": sum(not c.whole for c in chunks),
                }
                for _, term, f, chunks in chain_chunk_plans(config, info, plan)
            ],
            **(executor_record or {}),
        },
    }
    fluxscale = {
        step["name"]: step["fluxscale"]
        for step in steps
        if "fluxscale" in step and "name" in step
    }
    if fluxscale:  # issue #473: the F terms' fluxscale, one key per term
        summary["fluxscale"] = fluxscale
    nonfinite = sum(step.get(cal_gain.NONFINITE, 0) for step in steps)
    if nonfinite:  # issue #507: the cells the solves flagged as not finite
        summary[cal_gain.NONFINITE] = nonfinite
        summary["warnings"] = [w for step in steps for w in step.get("warnings", ())]
    if refant_auto is not None:
        summary["refant_auto"] = refant_auto
    if residual is not None:
        summary["residual"] = {
            k: residual[k]
            for k in (
                "settings",
                "fields",
                "solutions_flagged_before",
                "solutions_flagged_after",
                "tripwire_fired",
            )
        }
    if cal["polcal"]["terms"]:
        summary["polcal"] = {
            "frame": cal["polcal"]["frame"],
            "feed_angle_rotation": cal["polcal"]["feed_angle_rotation"],
            "model": cal["polcal"]["model"],
            "defaults": "provisional (research/c6w-polwire.md): KCROSS per scan and "
            "CASA's estimator; Df's clip 0.6, no data-fraction rule",
        }
    _write_json(out_dir / "summary.json", summary)
    return summary


def stage_calibrate(ctx):
    config, info, ms, run = ctx["config"], ctx["info"], ctx["ms"], ctx["run"]
    if uses_chain(config):
        return stage_calibrate_chain(ctx)
    cal = config["calibrate"]
    plan = core_chunks.budget(config, info)
    max_cells = (plan.cells("calibrate"), plan.cells("calibrate", capped=False))
    store = ctx.get("store", False)
    if store:  # research/msv4-calibrate.md: nothing is written into the store
        restored = restore_before_store(ms, ctx["entry"])
    else:
        restored = restore_before(ms, ctx["entry"])
    out_dir = run.stage_dir("calibrate", fresh=True)
    models = None if store else write_models(ctx)
    source, model_column = cal["model"]["source"], cal["model"]["column"]
    if models is not None:
        source, model_column = "column", "MODEL_DATA"
    tables, chunking = [], []
    if store:
        from . import msv4

        reader = msv4.StoreSource(ms)
    else:
        reader = core_ms.open_table(ms)
    try:
        with core_tasks.executor(config) as ex:
            for section in core_config.CALIBRATE_SECTIONS:
                for term in cal[section]["terms"]:
                    tables.append(
                        _solve_term(
                            ctx,
                            reader,
                            section,
                            term,
                            source,
                            model_column,
                            max_cells,
                            out_dir,
                            chunking,
                            ex,
                        )
                    )
            executor_record = ex.describe()
    finally:
        reader.close()
    summary = {
        "weights": config["data"]["weights"],
        "model": cal["model"]["source"],
        "models_written": models,
        "restored_before": restored,
        "tables": tables,
    }
    if models is not None:
        summary["flag_version"] = models["flag_version"]
    if store:
        summary["store"] = str(ms)
        summary["row_order"] = "store (research/msv4-calibrate.md)"
    summary["chunking"] = {
        **plan.describe(),
        "partitions": chunking,
        **executor_record,
    }
    _write_json(out_dir / "summary.json", summary)
    return summary


def stage_calibrate_store(ctx):
    """`stage_calibrate` on an MSv4 store (research/msv4-calibrate.md): the
    complex path fed the store's rows in its own order; nothing written to
    the store."""
    return stage_calibrate(dict(ctx, store=True))


def stage_apply_store(ctx):
    """The apply stage on an MSv4 store (research/msv4-apply.md), in
    `stage_apply`'s order: the complex tables of this run's calibrate stage,
    the flags the last attempt saved restored, `snel_original` if absent,
    `snel_apply_<time>` saved and the journal opened, the `corrected` group
    added where absent, then each table applied row chunk by row chunk into
    the corrected variable and FLAG."""
    from . import msv4, msv4_flags

    config, info, store, run = ctx["config"], ctx["info"], ctx["ms"], ctx["run"]
    if config["apply"]["target_flag"]["strategy"] is not None:
        raise StageFailed(
            "apply.target_flag: Measurement Sets only, not an MSv4 store"
        )  # issue #184
    cal = run.state["stages"].get("calibrate", {})
    summary_path = run.path / "calibrate" / "summary.json"
    if cal.get("status") != "done" or not summary_path.is_file():
        raise StageFailed("apply needs the tables of a finished calibrate stage")
    made = {
        t["name"]: t
        for t in json.loads(summary_path.read_text(encoding="utf-8"))["tables"]
    }
    targets = apply_targets(config, info, complex_fields(config, info))
    for _, names, _ in targets:
        for name in names:
            if name not in made:
                raise StageFailed(f"apply: calibrate wrote no table {name!r}")
            if made[name].get("format") == "casa" or made[name]["type"] != "complex":
                raise StageFailed(f"apply: table {name!r} is not complex")
    restored = restore_before_store(store, ctx["entry"])
    plan = core_chunks.budget(config, info)
    if core_writeback.flags_unfinished(msv4_flags.read_journal(store)):
        raise Refused(f"{store}: an unfinished write-back must be restored first")
    saved = msv4_flags.backup_flags(
        store, ORIGINAL, comment="snelkat: flags before the first write"
    )
    version = _version_name(store, "apply")
    ctx["entry"]["flag_version"] = version
    run.save()
    applied = []
    with (
        core_tasks.executor(config) as ex,
        msv4_flags.WriteSession(
            store,
            flag_backup=version,
            stage="apply",
            comment="snelkat: flags before apply",
        ) as w,
    ):
        w.mark_flag_write()  # before the corrected group or FLAG is written
        added = msv4.ensure_corrected(store)
        source = msv4.StoreSource(store)
        writer = msv4.StoreWriter(store, source)
        for fields, names, _ in targets:
            for k, name in enumerate(names):
                table = made[name]
                applied.append(
                    msv4.apply_complex(
                        source,
                        writer,
                        table["store"],
                        name,
                        (table["solint"], table["freqint"]),
                        info,
                        fields,
                        input_column="DATA" if k == 0 else "CORRECTED_DATA",
                        executor=ex,
                        chunk_rows=plan.rows("apply"),
                    )
                )
        executor_record = ex.describe()
    summary = {
        "chunking": {**plan.describe(), **executor_record},
        "column": "CORRECTED_DATA",
        "calwt_note": "a complex (general Jones) term does not scale weights, as CASA",
        "parang": False,
        "restored_before": restored,
        "applied": applied,
        "warnings": [],
        "flag_version": version,
        "snel_original_saved_now": saved,
        "store": str(store),
        "corrected_group_added": added,
        "region_writes": writer.writes,
    }
    _write_json(run.stage_dir("apply", fresh=True) / "summary.json", summary)
    return summary


def _solve_term(
    ctx,
    reader,
    section,
    term,
    source,
    model_column,
    max_cells,
    out_dir,
    chunking,
    executor=core_tasks.INLINE,
):
    """Solve one term on each of its partitions (chunk tasks run by
    `executor`, research/chunk-task-api.md) and write its gain store."""
    config, info = ctx["config"], ctx["info"]
    fields, rows = solve_rows(config, info, section, term)
    if not len(rows):
        raise StageFailed(f"calibrate.{section}: no rows in fields {fields}")
    parts, records = [], []
    groups = list(_groups(info["rows"], rows).items())
    solved = solve_partitions(
        executor,
        reader,
        ctx["ms"],
        [idx for _, idx in groups],
        info,
        term,
        config["data"]["weights"],
        source,
        model_column,
        *max_cells,
        spec_params=(
            {"msv4": {"partition": None, "data_group": "base"}}
            if ctx.get("store")
            else None
        ),
    )
    for ((field, ddid, scan), idx), result in zip(groups, solved):
        solution, _, _, gain_time, gain_freq, chunked = result
        chunking.append(
            {"term": term["name"], "field_id": field, "scan": scan, **chunked}
        )
        valid = (solution.flags == 0) & np.isfinite(solution.gains).all(axis=(-1, -2))
        where = f"{term['name']} on field {info['fields'][field]} scan {scan}"
        if not valid.any():
            raise StageFailed(f"calibrate: {where} gave no valid solution")
        parts.append(
            quartical_store.complex_partition(
                solution.gains[:, :, :, None],
                solution.flags[:, :, :, None],
                gain_time,
                gain_freq,
                info["antennas"],
                name=term["name"],
                field_id=field,
                field_name=info["fields"][field],
                scan=scan,
                ddid=ddid,
            )
        )
        records.append(
            {
                "field_id": field,
                "field": info["fields"][field],
                "scan": scan,
                "ddid": ddid,
                "rows": len(idx),
                "time_bins": len(gain_time),
                "freq_bins": len(gain_freq),
                "iterations": solution.iterations,
                "converged_fraction": solution.converged_fraction,
                "valid_fraction": float(valid.mean()),
                "gains_sha256": hashlib.sha256(
                    memoryview(np.ascontiguousarray(solution.gains))
                ).hexdigest(),
            }
        )
    store = out_dir / f"{term['name']}.qc"
    quartical_store.write({term["name"]: parts}, store)
    return {
        "section": section,
        "name": term["name"],
        "type": term["type"],
        "store": str(store),
        "solint": term["solint"],
        "freqint": term["freqint"],
        "partitions": records,
    }


def apply_targets(config, info, solved):
    """[(field ids, [table names], target)]: `apply.targets`, or every
    complex term applied to the fields it is solved on."""
    targets = config["apply"]["targets"]
    if targets:
        return [
            (
                resolve_fields(t["field"], config, info, f"apply.targets[{i}].field"),
                list(t["tables"]),
                t,
            )
            for i, t in enumerate(targets)
        ]
    return [(sorted(fields), [name], None) for name, fields in solved.items()]


def stage_apply(ctx):
    """The complex terms of this run's calibrate stage applied on their own
    solution bins (task W2b, research/c4b-apply-ms.md), into `apply.column`
    with FLAG OR'd, in one write-back session."""
    from . import applycal

    config, info, ms, run = ctx["config"], ctx["info"], ctx["ms"], ctx["run"]
    cfg = config["apply"]
    cal = run.state["stages"].get("calibrate", {})
    summary_path = run.path / "calibrate" / "summary.json"
    if cal.get("status") != "done" or not summary_path.is_file():
        raise StageFailed("apply needs the tables of a finished calibrate stage")
    made = {
        t["name"]: t
        for t in json.loads(summary_path.read_text(encoding="utf-8"))["tables"]
    }
    solved = complex_fields(config, info)
    targets = apply_targets(config, info, solved)
    for fields, names, _ in targets:
        for name in names:
            if name not in made:
                raise StageFailed(f"apply: calibrate wrote no table {name!r}")
    flag_plan = target_flag_plan(ctx, cfg["target_flag"])  # issue #184
    restored = restore_before(ms, ctx["entry"])
    applied, warnings = [], []
    scans = config["data"]["scans"] or None
    plan = core_chunks.budget(config, info)
    # Issue #557: the weights too, which data.write_weights, calwt and
    # apply.reweight write, start from what the last attempt started from.
    weights_restored = restore_weights_before(ms, ctx["entry"], plan.rows("rows"))
    stage_version(ctx, "apply")
    weight_version = attempt_weight_version(ms, ctx, weights_restored)
    ctx["entry"]["weight_version"] = weight_version
    ctx["entry"].pop("weights_written", None)  # unknown until the session ends
    run.save()
    # Task C6w: P after the tables (CASA's applycal parang=True), in the frame
    # and with the receptor angle the polarisation terms were solved with.
    parang = {}
    if cfg["parang"]:
        angle = config["calibrate"]["polcal"]["feed_angle_rotation"]
        parang = {
            "parang": True,
            "frame": config["calibrate"]["polcal"]["frame"],
            "receptor_angle": None if angle is None else float(np.deg2rad(angle)),
            "parang_flags": cfg["parang_flags"],
        }
    with (
        core_tasks.executor(config) as ex,
        writeback_session(ctx, "apply", weight_version) as (w, written),
    ):
        initialised = None
        if config["data"]["write_weights"]:
            # Issue #48 (research/calwt-48.md): CARACal's prep.specweights: uniform,
            # CASA initweights(wtmode='ones', dowtsp=True) on every row, before the
            # tables, so a calwt reset starts from SIGMA = 1 as CASA's would.
            from . import initweights

            initialised = initweights.ones(w, plan.rows("apply"))
        # The CASA-table groups' applycal arguments (None: a complex term).
        groups = [
            {
                "gaintable": [made[n]["path"] for n in names],
                "interp": list(target["interp"]) or ["linear"],
                "gainfield": list(target["gainfield"]) or [""],
                "calwt": [cfg["calwt"]],
                "field": fields,
            }
            if all(made[n].get("format") == "casa" for n in names)
            else None
            for fields, names, target in targets
        ]
        shared = {
            "applymode": cfg["applymode"],
            "column": cfg["column"],
            "session": w,
            "chunk_rows": plan.rows("apply"),
            "scan": scans,
            "executor": ex,
            **parang,
        }
        one_pass = None
        if (
            len(groups) > 1
            and None not in groups
            and applycal.disjoint(ms, [g["field"] for g in groups])
        ):
            # Issue #441: every target group in one pass over the MS, the
            # bytes and summaries of one call per group.
            one_pass = iter(applycal.applycal_groups(ms, groups, **shared))
        for i, (fields, names, target) in enumerate(targets):
            if groups[i] is not None:
                kinds = [made[n]["type"] for n in names]
                if one_pass is not None:
                    result = next(one_pass)
                else:
                    result = applycal.applycal(ms, **groups[i], **shared)
                result["tables_applied"] = names
                if cal_chain.k_alone(kinds):
                    result["warning"] = cal_chain.K_ALONE
                    warnings.append(f"apply.targets[{i}]: {cal_chain.K_ALONE}")
                applied.append(result)
                continue
            for k, name in enumerate(names):
                table = made[name]
                result = applycal.apply_complex(
                    ms,
                    table["store"],
                    name,
                    (table["solint"], table["freqint"]),
                    fields=fields,
                    column=cfg["column"],
                    session=w,
                    chunk_rows=plan.rows("apply"),
                    input_column="DATA" if k == 0 else cfg["column"],
                    executor=ex,
                )
                applied.append(result)
        target_flagged = None
        if flag_plan is not None:
            # Issue #184: the corrected target flagged before any re-weighting,
            # so that the weights are estimated without the RFI it finds.
            target_flagged = target_flag_pass(
                ms, info, config, flag_plan, cfg["column"], w, ex, plan
            )
        reweighted = None
        rw = cfg["reweight"]
        if rw["mode"] != "off":
            # Issue #55 (research/apply-reweight.md): empirical weights on the
            # rows of the fields applied to, after the tables.
            from . import reweight

            fields = sorted({int(f) for fs, _, _ in targets for f in fs})
            reweighted = reweight.stage(
                w,
                reweight.session_rows(w, fields, scans),
                reweight.Settings.of(rw),
                plan.rows("apply"),
                # Half the limit for the estimate's slices (the rest: the session).
                budget_bytes=core_chunks.limit_gb(config["data"]) * 2**30 / 2,
            )
            reweighted["fields"] = fields
            for f in reweighted["fields_all_weight_0"]:  # issue #475
                warnings.append(
                    f"apply.reweight: every unflagged cell of field {info['fields'][f]!r} "
                    f"got weight 0: its blocks stay below minsamp {rw['minsamp']} at "
                    f"timebin {rw['timebin']} and chanbin {rw['chanbin']}; use a longer "
                    "timebin, a wider chanbin or a lower minsamp"
                )
            if reweighted["unflagged_cells_at_weight_0"]:
                # Issue #48 (research/weights-48.md A2): a field whose every block is short of
                # minsamp (one short scan) has nothing to fill from.
                warnings.append(
                    f"apply.reweight: {reweighted['unflagged_cells_at_weight_0']} unflagged "
                    "cells got weight 0 (every block of their baseline and scan below minsamp "
                    "and nothing to fill from); lower minsamp or use a longer timebin"
                )
        executor_record = ex.describe()
    journal = core_writeback.read_journal(ms) or {}
    ctx["entry"]["weights_written"] = any(
        c in (journal.get("written") or ()) for c in weightversions.COLUMNS
    )
    run.save()
    summary = {
        "chunking": {**plan.describe(), **executor_record},
        "column": cfg["column"],
        "applymode": cfg["applymode"],
        "calwt": cfg["calwt"],
        "calwt_note": "a complex (general Jones) term does not scale weights, as CASA; "
        "of the CASA tables only G, B and T do (snel.applycal)",
        "weights_restored_before": weights_restored,
        "weight_version": weight_version,
        "parang": bool(cfg["parang"]),
        "parang_flags": cfg["parang_flags"] if cfg["parang"] else None,
        "restored_before": restored,
        "applied": applied,
        "warnings": warnings,
        **({"target_flag": target_flagged} if target_flagged is not None else {}),
        **({"reweight": reweighted} if reweighted is not None else {}),
        **({"weights_initialised": initialised} if initialised is not None else {}),
        **written,
    }
    _write_json(run.stage_dir("apply", fresh=True) / "summary.json", summary)
    return summary


def target_flag_plan(ctx, cfg):
    """Issue #184: what `apply.target_flag` flags, checked before anything
    is written: {strategy path, text, field ids, rows, subtract}, or None
    when no strategy is set."""
    if cfg["strategy"] is None:
        return None
    config, info = ctx["config"], ctx["info"]
    path = strategy_file(cfg["strategy"], ctx["config_path"])
    if not path.is_file():
        raise StageFailed(f"apply.target_flag.strategy: {path} not found")
    text = path.read_text(encoding="utf-8-sig")  # a BOM is read past (#387)
    try:
        steps = len(core_flag.parse_strategy(text))
    except ValueError as exc:
        raise StageFailed(f"apply.target_flag.strategy: {exc}") from exc
    fields = resolve_fields(cfg["fields"], config, info, "apply.target_flag.fields")
    rows = _selected_rows(info["rows"], fields, config["data"]["scans"])
    if not len(rows):
        raise StageFailed("apply.target_flag: no rows of its fields")
    subtract = None
    if cfg["subtract_model"]:
        if "MODEL_DATA" not in info["columns"]:
            raise StageFailed(
                "apply.target_flag.subtract_model: the MS has no MODEL_DATA"
            )
        subtract = "MODEL_DATA"
    return {
        "path": path,
        "text": text,
        "steps": steps,
        "fields": sorted(int(f) for f in fields),
        "rows": rows,
        "subtract": subtract,
    }


def target_flag_pass(ms, info, config, flag_plan, column, w, ex, plan):
    """Issue #184: the Tricolour port on `column` (minus MODEL_DATA with
    `subtract_model`) of the target rows, after apply's tables, its flags
    OR'd into FLAG through apply's session `w`, in the flag stage's blocks
    and executor (`core_tasks.plan_flag`). Returns the summary record."""
    by_group = _groups(info["rows"], flag_plan["rows"])
    specs, blocks = core_tasks.plan_flag(
        ms, info, by_group, plan.rows("flag"), column, "or", flag_plan["text"],
        [], subtract=flag_plan["subtract"],
    )  # fmt: skip
    cells = int(np.prod(info["cell"]))
    before = after = 0
    for part in ex.map(specs, w):
        core_chunks.write_rows(w, "FLAG", part["rows"], part["flag"])
        before += part["before"]
        after += part["after"]
        del part
    total = len(flag_plan["rows"]) * cells
    return {
        "strategy": str(flag_plan["path"]),
        "strategy_sha256": hashlib.sha256(
            flag_plan["text"].encode("utf-8")
        ).hexdigest(),
        "steps": flag_plan["steps"],
        "column": column,
        "subtract": flag_plan["subtract"],
        "field_ids": flag_plan["fields"],
        "rows": len(flag_plan["rows"]),
        "blocks": blocks,
        "flagged_before": before / total,
        "flagged_after": after / total,
        "added": after - before,
    }


class Gemclean:
    """The gemclean to run: `argv` (the command before gemclean's options),
    `path` (the file whose sha256 the receipt records) and `label`."""

    def __init__(self, argv, path, label):
        self.argv, self.path, self.label = list(argv), Path(path), label

    def __str__(self):
        return self.label


def find_gemclean(setting):
    """The gemclean to run (task G8, research/g8-wheel.md): `auto` is the
    extension's entry, `python -m snel.gemclean` of this interpreter, run as
    a subprocess and recorded by the sha256 of `snel._core`; any other value
    is the path of a gemclean binary (a source build). There is no search of
    PATH or of the checkout's core/target: a stale binary found silently
    would break the provenance."""
    if setting != "auto":
        path = Path(setting).expanduser()
        if not path.is_file():
            raise StageFailed(f"image.gemclean: {path} not found")
        return Gemclean([str(path)], path, str(path))
    if not hasattr(core.extension(), "gemclean_main"):
        raise StageFailed(
            f"image: the extension {core.library_path()} has no gemclean (built before "
            "task G8); rebuild it, or set image.gemclean to a gemclean binary"
        )
    argv = [sys.executable, "-m", "snel.gemclean"]
    return Gemclean(argv, core.library_path(), " ".join(argv))


def _safe(name):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in name)


def gemclean_arguments(
    img,
    column,
    field_id,
    prefix,
    ms,
    scans=(),
    unit_weights=False,
    memory_limit_gb=None,
):
    """gemclean's argv for `img` (an image section). `memory_limit_gb`
    (`data.memory_limit_gb`, passed by `image` and `selfcal`) becomes
    `-memory-limit`: gemclean checks its own estimated peak against it
    before the PSF pass (issue #34, research/gemclean-memlimit.md)."""
    args = ["-name", str(prefix), "-size", *[str(v) for v in img["size"]]]
    args += ["-scale", img["scale"], "-weight", img["weight"]]
    if img["weight"] == "briggs":
        args.append(repr(float(img["robust"])))
    args += ["-niter", str(img["niter"])]
    for key, flag in (
        ("gain", "-gain"),
        ("mgain", "-mgain"),
        ("nmiter", "-nmiter"),
        ("threshold", "-threshold"),
        ("auto_threshold", "-auto-threshold"),
        ("threads", "-j"),
    ):
        if img[key] is not None:
            args += [flag, str(img[key])]
    args += ["-wgridder-accuracy", repr(float(img["wgridder_accuracy"]))]
    if img["average_channels"] > 1:
        args += ["-average-channels", str(img["average_channels"])]
        if img["average_channels_max_loss"] is not None:
            args += [
                "-average-channels-max-loss",
                repr(float(img["average_channels_max_loss"])),
            ]
    if img["channels_out"] > 1:
        args += ["-channels-out", str(img["channels_out"])]
    if img["join_channels"]:
        args.append("-join-channels")
    if img["fit_spectral_pol"] is not None:
        args += ["-fit-spectral-pol", str(img["fit_spectral_pol"])]
    # Task G9: only when not the default, so earlier argv stay as they were.
    if img["pol"] != "I":
        args += ["-pol", img["pol"]]
    if img["join_polarizations"]:
        args.append("-join-polarizations")
    # Task G4 (research/g4-masks.md): only when set, so earlier argv stay as they were.
    for key, flag in (
        ("taper_gaussian", "-taper-gaussian"),
        ("taper_tukey", "-taper-tukey"),
        ("taper_inner_tukey", "-taper-inner-tukey"),
        ("minuv_l", "-minuv-l"),
        ("maxuv_l", "-maxuv-l"),
        ("minuvw_m", "-minuvw-m"),
        ("maxuvw_m", "-maxuvw-m"),
        ("fits_mask", "-fits-mask"),
        ("auto_mask", "-auto-mask"),
        ("abs_auto_mask", "-abs-auto-mask"),
        ("auto_mask_nmiter", "-auto-mask-nmiter"),
    ):
        if img.get(key) is not None:
            args += [flag, str(img[key])]
    # Issue #551: selfcal.cleanmask_shallow, never set on the image section.
    if img.get("fits_mask_after_auto"):
        args.append("-fits-mask-after-auto")
    if img["multiscale"]:
        args.append("-multiscale")
        if img["multiscale_scales"] is not None:
            scales = ",".join(repr(float(v)) for v in img["multiscale_scales"])
            args += ["-multiscale-scales", scales]
        for key, flag in (
            ("multiscale_max_scales", "-multiscale-max-scales"),
            ("multiscale_scale_bias", "-multiscale-scale-bias"),
            ("multiscale_gain", "-multiscale-gain"),
        ):
            if img[key] is not None:
                args += [flag, str(img[key])]
        if img["multiscale_shape"] != "tapered-quadratic":
            args += ["-multiscale-shape", img["multiscale_shape"]]
        # Off and on explicitly; null leaves GeMClean's default
        # (research/p10-fourier-minor.md section 9).
        if img["multiscale_fourier_resync"] is not None:
            no = "" if img["multiscale_fourier_resync"] else "no-"
            args.append(f"-{no}multiscale-fourier-resync")
    args += ["-data-column", column, "-field", str(field_id)]
    # data.scans and data.weights: uniform (task W6, research/w6-imaging-inputs.md).
    if scans:
        args += ["-scans", ",".join(str(int(s)) for s in scans)]
    if unit_weights:
        args.append("-unit-weights")
    # gemclean never writes the MS itself here: MODEL_DATA, when asked for,
    # goes through WriteBack after it (task G6, research/g6-predict.md).
    args.append("-no-update-model-required")
    if memory_limit_gb is not None:
        args += ["-memory-limit", f"{float(memory_limit_gb):g}"]
    args += list(img["extra_args"])
    return [*args, str(ms)]


def _memory_limit(config):
    """The GiB gemclean may use: `data.memory_limit_gb` whole (gemclean runs
    alone; the chunk tasks of `data.processes` do not run beside it)."""
    return core_chunks.limit_gb(config["data"])


def _extra_flag(extra, flag, count=0):
    """The values of `flag` in gemclean's extra arguments (the last use),
    True for a flag without values, or None."""
    found = None
    for i, a in enumerate(extra):
        if a == flag:
            found = True if count == 0 else tuple(extra[i + 1 : i + 1 + count])
    return found


def _gridder_single(img, extra):
    """gemclean's gridder precision (task G7, research/g7-defaults.md): the
    last of -single and -double in the extra arguments, else single for an
    accuracy of 1e-5 or coarser."""
    last = None
    for a in extra:
        if a in ("-single", "-double"):
            last = a
    if last is not None:
        return last == "-single"
    return float(img["wgridder_accuracy"]) >= 1e-5


def _average_channels_used(img, prefix):
    """The averaging factor gemclean used for `prefix`: its report's
    `averaging.used` when `average_channels_max_loss` may have lowered it
    (research/gate3c-averaging.md), else `image.average_channels`. Refused
    when the report does not give it: a model predicted with another factor
    is not the one that was imaged (#646)."""
    most = img["average_channels"]
    if most <= 1 or img.get("average_channels_max_loss") is None:
        return most
    path = Path(f"{prefix}-report.json")
    try:
        used = json.loads(path.read_text(encoding="utf-8"))["averaging"]["used"]
        if type(used) is not int or not 1 <= used <= most:
            raise ValueError(f"averaging.used is {used!r}, not 1 to {most}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Refused(
            f"{path}: cannot read the number of channels gemclean averaged "
            f"({type(exc).__name__}: {exc}). With image.average_channels_max_loss "
            "it may be below image.average_channels, and the model must be "
            "predicted with the same number; make the images again"
        ) from exc
    return used


def write_model(img, ms, field_id, prefix, scans=()):
    """MODEL_DATA from the model images gemclean wrote for `field_id`
    (task G6): the binary's predictor, written through WriteBack."""
    extra = [str(a) for a in img["extra_args"]]
    rng = _extra_flag(extra, "-channel-range", 2)
    return core_model.write_model_data(
        ms,
        prefix,
        field_id,
        channels_out=img["channels_out"],
        channel_range=None if rng is None else (int(rng[0]), int(rng[1])),
        average_channels=_average_channels_used(img, prefix),
        epsilon=float(img["wgridder_accuracy"]),
        wgridding=_extra_flag(extra, "-no-wgridding") is None,
        single=_gridder_single(img, extra),
        scans=list(scans) or None,
        stage="image",
    )


def _reweighted_to_zero(run, column):
    """FIELD ids the finished apply stage's re-weighting left with weight 0
    on every unflagged cell, when `column` is what it wrote (issue #475)."""
    entry = run.state["stages"].get("apply", {})
    path = run.path / "apply" / "summary.json"
    if entry.get("status") != "done" or not path.is_file():
        return set()
    summary = json.loads(path.read_text(encoding="utf-8"))
    if summary.get("column") != column:
        return set()
    return set((summary.get("reweight") or {}).get("fields_all_weight_0") or ())


def _primary_beam_images(img, prefix, info):
    """Issue #166: `snel.mosaic.pb_images` for the images at `prefix`, the
    katbeam model from the MS's band, and with `alpha_pb` (issue #167)
    `snel.mosaic.alpha_pb`: {beam, limit, files: {name: sha256},
    wall_seconds}."""
    from . import mosaic

    started = time.perf_counter()
    band = None
    if img["primary_beam"] == "katbeam":
        from .meerkat import katbeam_model

        try:
            katbeam_model(None, chan_freq=info.get("chan_freq"))
        except ValueError as exc:
            raise StageFailed(f"image.primary_beam: {exc}; use mauch") from None
    try:
        written = mosaic.pb_images(
            prefix, img["primary_beam"], img["primary_beam_limit"], band=band
        )
    except (mosaic.MosaicError, ImportError) as exc:
        raise StageFailed(f"image.primary_beam: {exc}") from None
    if img.get("alpha_pb"):
        # Issue #167 (research/pb-alpha-167.md): the spectral index over the
        # beam-corrected channel images just written.
        try:
            written.update(
                mosaic.alpha_pb(
                    prefix, img["primary_beam_limit"], float(img["alpha_snr"])
                )
            )
        except mosaic.MosaicError as exc:
            raise StageFailed(f"image.alpha_pb: {exc}") from None
    return {
        "beam": img["primary_beam"],
        "limit": img["primary_beam_limit"],
        "files": {
            name: _sha256_file(prefix.with_name(name)) for name in sorted(written)
        },
        "sources": written,
        "wall_seconds": time.perf_counter() - started,
    }


def stage_image(ctx):
    config, info, ms, run = ctx["config"], ctx["info"], ctx["ms"], ctx["run"]
    img = _with_mask(config["image"], ctx.get("config_path"), ctx.get("log"))
    binary = find_gemclean(img["gemclean"])
    column = img["column"]
    if column == "auto":
        applied = run.state["stages"].get("apply", {}).get("status") == "done"
        column = "CORRECTED_DATA" if applied else "DATA"
    store = info.get("kind") == "msv4"
    if store:  # research/msv4-image.md: the store's data groups
        from . import msv4

        columns = msv4.store_columns(msv4.StoreSource(ms))
    else:
        columns = core_writeback.layout(ms)["columns"]
    if column not in columns:  # apply may add it
        raise StageFailed(f"image.column: {ms} has no {column}")
    zero = _reweighted_to_zero(run, column)
    for field in resolve_fields(img["fields"], config, info, "image.fields"):
        if field in zero:
            raise StageFailed(
                f"image: field {info['fields'][field]!r} has weight 0 on every "
                f"unflagged cell of {column} after apply.reweight (issue #475); fix "
                "apply.reweight (timebin, chanbin, minsamp) and run apply again"
            )
    out_dir = run.stage_dir("image", fresh=True)
    say = ctx.get("log") or print
    images, warnings = [], []
    for field in resolve_fields(img["fields"], config, info, "image.fields"):
        name = info["fields"][field]
        field_dir = out_dir / _safe(name)
        field_dir.mkdir()
        prefix = field_dir / img["name"]
        scans = config["data"]["scans"] or ()
        unit = config["data"]["weights"] == "uniform"
        argv = [
            *binary.argv,
            *gemclean_arguments(
                img, column, field, prefix, ms, scans, unit, _memory_limit(config)
            ),
        ]
        log = field_dir / "gemclean.log"
        started = time.perf_counter()
        with log.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(" ".join(argv) + "\n")
            fh.flush()
            done = subprocess.run(
                argv, stdout=fh, stderr=subprocess.STDOUT, check=False
            )
        seconds = time.perf_counter() - started
        if done.returncode:
            tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-5:]
            raise StageFailed(
                f"image: gemclean exited {done.returncode} on field {name}; "
                f"{log}: " + " | ".join(tail)
            )
        files = sorted(p for p in field_dir.iterdir() if p.is_file() and p != log)
        model = None
        if img["write_model"]:
            started = time.perf_counter()
            model = write_model(img, ms, field, prefix, scans)
            model["wall_seconds"] = time.perf_counter() - started
        record = {
            "field_id": field,
            "field": name,
            "argv": argv,
            "wall_seconds": seconds,
            "clean": gemclean_stop(log),
            "files": {p.name: _sha256_file(p) for p in files},
            "model": model,
        }
        if img["primary_beam"] != "none":
            # Issue #166: kept apart from gemclean's files, which selfcal
            # round 1 may reuse.
            record["primary_beam"] = _primary_beam_images(img, prefix, info)
        images.append(record)
        warnings += _gemclean_warnings(log, f"image: field {name}", say)
    summary = {
        "gemclean": str(binary),
        "gemclean_sha256": _sha256_file(binary.path),
        "column": column,
        "images": images,
        # research/run-speed.md H1: selfcal round 1 takes these images only
        # when no selfcal attempt had written the MS before they were made.
        "selfcal_attempts_before": int(
            run.state["stages"].get("selfcal", {}).get("attempts", 0)
        ),
        **({"warnings": warnings} if warnings else {}),
    }
    if store:
        summary["row_order"] = "store (research/msv4-image.md)"
    _write_json(out_dir / "summary.json", summary)
    return summary


def selfcal_refant(config, info):
    """The reference antenna of selfcal (task C5): `selfcal.refant`, else
    `calibrate.refant`, else what an unset calibrate.refant means
    (`cal_refant.default_choice`), as an antenna index. `auto` is the first
    antenna of CARACal's choice (`cal_refant.caracal_refant`, which reads
    only the ANTENNA and OBSERVATION tables), so it is calibrate's first."""
    refant = config["selfcal"]["refant"] or config["calibrate"]["refant"]
    if refant is None:  # calibrate.refant unset: auto, else antenna 0 (task E2)
        refant = cal_refant.default_choice(config, info["ms"])[0][:1]
    if cal_refant.is_quality(refant):  # issue #96: the calibrators' data
        try:
            refant = cal_refant.quality_choice(config, info["ms"])[0][:1]
        except ValueError as exc:
            raise StageFailed(f"selfcal.refant: {exc}") from exc
    elif cal_refant.is_auto(refant):
        cal = config["calibrate"]
        try:
            choice = cal_refant.caracal_refant(
                info["ms"], cal["refant_maxdist"], cal["refant_minbase"]
            )
        except ValueError as exc:
            raise StageFailed(f"selfcal.refant: {exc}") from exc
        refant = [choice.names[0]]
    first = refant[0]
    if isinstance(first, str):
        if first not in info["antennas"]:
            raise StageFailed(f"selfcal.refant: no antenna named {first!r}")
        return info["antennas"].index(first)
    if not 0 <= int(first) < len(info["antennas"]):
        raise StageFailed(f"selfcal.refant: no antenna {first}")
    return int(first)


def _selfcal_input(ctx):
    """What makes `selfcal.input_column` hold the 1GC-corrected data (task
    C5), decided before anything is written: after this run's apply
    (finished since the last copy, or never copied) `apply.column` is to be
    copied into it; otherwise an existing column is used as it is (raises
    when there is none). Returns `(copy, record)`.

    Issue #49 (research/selfcal-io.md): the copy is made inside round 1's
    apply, which records the rows copied so far in the marker
    (`copied_rows`); a marker of this apply with `copied_rows` is a copy
    to finish from that row (`record["resume_from"]`), the source's rows
    past it being untouched."""
    config, ms, run = ctx["config"], ctx["ms"], ctx["run"]
    source = config["apply"]["column"]
    target = config["selfcal"]["input_column"]
    columns = core_writeback.layout(ms)["columns"]
    apply_entry = run.state["stages"].get("apply", {})
    marker = run.path / "selfcal-input.json"
    copied = None
    if marker.is_file():
        copied = json.loads(marker.read_text(encoding="utf-8"))
    stamp = apply_entry.get("finished")
    if (
        copied is not None
        and "copied_rows" in copied
        and apply_entry.get("status") == "done"
        and copied.get("apply_finished") == stamp
        and copied.get("column") == target
        and copied.get("copied_from") == source
    ):
        if target not in columns or source not in columns:
            raise StageFailed(
                f"selfcal: the copy of {source} into {target} was interrupted and "
                f"{ms} lacks one of them; run apply again (`--force apply`)"
            )
        record = {"column": target, "copied_from": source, "apply_finished": stamp}
        return True, {**record, "resume_from": int(copied["copied_rows"])}
    fresh = apply_entry.get("status") == "done" and (
        target not in columns
        or copied is None
        or copied.get("apply_finished") != stamp
        or copied.get("column") != target
    )
    if fresh and source != target:
        if target == "DATA":
            raise StageFailed(
                f"selfcal.input_column: DATA is never written, and this run's apply "
                f"would copy {source} into it; name another column, such as "
                "CORRECTED_1GC"
            )
        if source not in columns:
            raise StageFailed(f"selfcal: {ms} has no {source} to copy into {target}")
        return True, {"column": target, "copied_from": source, "apply_finished": stamp}
    if target not in columns:
        raise StageFailed(
            f"selfcal.input_column: {ms} has no {target}; run apply in this run "
            f"directory (it is copied from {source}) or name an existing column"
        )
    return False, {"column": target, "previous_copy": copied}


def _copy_column(w, source, target, first=0):
    """`target` := `source` in every row from row `first` on, in chunks
    (task C5; `first`, issue #49: an interrupted copy finished)."""

    def init(start, n):
        return np.asarray(w.read(source, start, n), np.complex64)

    if first:
        w.ensure_column(target, init=None)
        for start, n in w.chunks():
            lo = max(start, first)
            if lo < start + n:
                w.write(target, lo, init(lo, start + n - lo))
        return
    if not w.ensure_column(target, init=init):
        for start, n in w.chunks():
            w.write(target, start, init(start, n))


def run_gemclean(binary, argv, log):
    """Run gemclean with `argv` (its first element the binary), its output
    in `log`; returns the wall time. Raises StageFailed on failure."""
    started = time.perf_counter()
    with log.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(" ".join(argv) + "\n")
        fh.flush()
        done = subprocess.run(argv, stdout=fh, stderr=subprocess.STDOUT, check=False)
    if done.returncode:
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-5:]
        raise StageFailed(
            f"gemclean exited {done.returncode}; {log}: " + " | ".join(tail)
        )
    return time.perf_counter() - started


def selfcal_round_term(config, k):
    """The term of round `k` (1-based): `selfcal.terms[k - 1]`, the last
    repeating (CARACal's `gain_matrix_type[num - 1 if len >= num else -1]`)."""
    terms = config["selfcal"]["terms"]
    return terms[min(k, len(terms)) - 1]


_GEMCLEAN_STOP = re.compile(
    r"(\d+) components, (\d+) major cycles,(?: \d+ resyncs,)? stop (\w+)"
)
_GEMCLEAN_BUDGET = re.compile(
    r"; residual_peak_abs ([\d.eE+-]+) Jy, target_threshold ([\d.eE+-]+) Jy"
)


def gemclean_stop(log):
    """Read the first diverged channel group or otherwise the last summary.
    Older logs omit the peak and target in Jy."""
    found = None
    for line in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
        m = _GEMCLEAN_STOP.search(line)
        if m:
            found = {
                "components": int(m.group(1)),
                "major_cycles": int(m.group(2)),
                "stop": m.group(3),
            }
            if budget := _GEMCLEAN_BUDGET.search(line, m.end()):
                found["residual_peak_abs"] = float(budget[1])
                found["target_threshold"] = float(budget[2])
            if found["stop"] == "Diverged":
                return found
    return found


def _gemclean_warnings(log, where, say):
    """The warnings about its CLEAN loop in a gemclean `log` (issue #678: a
    diverged run or cycles that lost much of their predicted gain), each
    said and returned with `where` in front. Gemclean exits 0 with them."""
    found = []
    for line in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("warning: gemclean "):
            found.append(f"{where}: {line.removeprefix('warning: ')}")
            say(f"snel: warning: {found[-1]}")
    return found


def _without(argv, flag, values=1):
    """`argv` without `flag` and the `values` arguments after it."""
    out, skip = [], 0
    for a in argv:
        if skip:
            skip -= 1
        elif a == flag:
            skip = values
        else:
            out.append(a)
    return out


def _image_stage_reuse(ctx, field, argv, column, same_column, binary):
    """The `image` stage's images of `field` when they are what selfcal's
    image with `argv` would make (research/run-speed.md H1), else None:
    `(field directory, image record, column it imaged)`. They are when the
    image stage of this run directory finished after every other stage
    that writes the MS except selfcal, before any selfcal attempt, with the
    same GeMClean binary and argv up to `-name` and `-data-column`, on
    `column` or a column that `same_column` says holds the same values,
    no FITS mask and no model written, and its files still have the
    digests it recorded."""
    run = ctx["run"]
    stages = run.state["stages"]
    entry = stages.get("image", {})
    if entry.get("status") != "done":
        return None
    path = run.path / "image" / "summary.json"
    if not path.is_file():
        return None
    summary = json.loads(path.read_text(encoding="utf-8"))
    if summary.get("selfcal_attempts_before") != 0:
        return None
    # The argv is the same for two releases of the installed extension (#674).
    if summary.get("gemclean_sha256") != _sha256_file(binary.path):
        return None
    started = entry.get("started") or ""
    for stage, other in stages.items():
        if stage in ("image", "selfcal"):
            continue
        if not other.get("finished") or other["finished"] > started:
            return None
    imaged = summary.get("column")
    if not (imaged == column or same_column(imaged)):
        return None
    record = next((r for r in summary["images"] if r["field_id"] == field), None)
    if record is None or record.get("model") is not None:
        return None
    if "-fits-mask" in argv or "-fits-mask" in record["argv"]:
        return None

    def key(a):
        return _without(_without(a, "-name"), "-data-column")

    if key(record["argv"]) != key(argv):
        return None
    where = Path(record["argv"][record["argv"].index("-name") + 1]).parent
    for name, digest in record["files"].items():
        p = where / name
        if not p.is_file() or _sha256_file(p) != digest:
            return None
    if not (where / "gemclean.log").is_file():
        return None
    return where, record, imaged


def _image_stage_prefix(ctx, field):
    """Issue #127: the prefix of the `image` stage's image of `field` in this
    run directory, for selfcal image 1's breizorro mask, else None. The
    image stage is done, finished after every other stage that writes the
    MS except selfcal (so it images the data selfcal starts from), and
    its record for the field has the name it imaged to."""
    run = ctx["run"]
    stages = run.state["stages"]
    entry = stages.get("image", {})
    if entry.get("status") != "done":
        return None
    started = entry.get("started") or ""
    for stage, other in stages.items():
        if stage in ("image", "selfcal"):
            continue
        if not other.get("finished") or other["finished"] > started:
            return None
    path = run.path / "image" / "summary.json"
    if not path.is_file():
        return None
    summary = json.loads(path.read_text(encoding="utf-8"))
    record = next((r for r in summary["images"] if r["field_id"] == field), None)
    if record is None or "-name" not in record["argv"]:
        return None
    return Path(record["argv"][record["argv"].index("-name") + 1])


def _selfcal_breizorro(config, k, previous, where):
    """The breizorro mask of selfcal image `k` (`cleanmask_method: breizorro`,
    research/breizorro-mask.md): `snel.mask` on the restored image at prefix
    `previous` (its MFS image when there is one), written in `where`:
    (path, record)."""
    from . import mask as _mask

    sc = config["selfcal"]
    if previous is None:
        raise StageFailed(
            f"selfcal: image {k}: no image before it for a breizorro mask"
            + (
                " (image 1 takes the image stage's image, which this run "
                "directory lacks or made before another stage wrote the MS)"
                if k == 1
                else ""
            )
        )
    names = [previous.name + "-MFS-image.fits", previous.name + "-image.fits"]
    restored = next(
        (previous.with_name(n) for n in names if previous.with_name(n).is_file()), None
    )
    if restored is None:
        raise StageFailed(f"selfcal: image {k}: no restored image at {previous}")
    thr = core_config.selfcal_image_index(sc["cleanmask_thr"], k)
    started = time.perf_counter()
    record = _mask.mask_file(
        restored,
        where / "breizorro-mask.fits",
        threshold=_mask.DEFAULT_THRESHOLD if thr is None else float(thr),
        boxsize=sc["cleanmask_boxsize"],
        dilate=sc["cleanmask_dilate"],
        fill_holes=sc["cleanmask_fill_holes"],
    )
    record["seconds"] = time.perf_counter() - started
    return Path(record["mask"]), record


def selfcal_hash_threads(config):
    """Respect both selfcal thread limits, or leave hashing to the process budget."""
    limits = config["data"]["threads"], config["image"]["threads"]
    return min((n for n in limits if n is not None), default=None)


def _selfcal_hashes(files, threads):
    hashes = core_tasks.map_file_hashes(_sha256_file, files, threads)
    return {p.name: digest for p, digest in zip(files, hashes, strict=True)}


def _selfcal_image(
    ctx, binary, column, field, where, k, same_column=None, gains=None, previous=None
):
    """Image `k` (1-based; rounds + 1 is the final image) of `field` from
    `column` in directory `where` (task C5), with that image's settings
    (`core_config.selfcal_image_settings`, task C5b): `(prefix, record)`.
    `gains`: a `cal_selfcal.write_row_gains` file GeMClean applies to
    `column` as it reads it (`-apply-diagonal-gains`, P9's apply half,
    research/p9-selfcal-io.md section 6).
    `same_column(name)` (image 1 only, research/run-speed.md H1): whether
    column `name` holds what `column` holds; the `image` stage's images are
    then copied instead of made again when `_image_stage_reuse` allows.
    `previous`: the prefix of the image before, for a breizorro mask."""
    config, ms = ctx["config"], ctx["ms"]
    img = core_config.selfcal_image_settings(config, k, ctx["info"]["fields"][field])
    hash_threads = selfcal_hash_threads(config)
    img = _with_mask(img, ctx.get("config_path"), ctx.get("log"))
    scans = config["data"]["scans"] or ()
    unit = config["data"]["weights"] == "uniform"
    where.mkdir()
    masked = {}
    method = core_config.selfcal_image_index(config["selfcal"]["cleanmask_method"], k)
    if method == "breizorro":
        path, record = _selfcal_breizorro(config, k, previous, where)
        img = {**img, "fits_mask": str(path)}
        masked = {"breizorro": record}
    prefix = where / img["name"]
    argv = [
        *binary.argv,
        *gemclean_arguments(
            img, column, field, prefix, ms, scans, unit, _memory_limit(config)
        ),
    ]
    if gains is not None:
        at = argv.index("-data-column") + 2
        argv[at:at] = ["-apply-diagonal-gains", str(gains)]
    log = where / "gemclean.log"
    found = None
    if same_column is not None:
        found = _image_stage_reuse(ctx, field, argv, column, same_column, binary)
    if found is not None:
        started = time.perf_counter()
        source, record, imaged = found
        old = Path(record["argv"][record["argv"].index("-name") + 1]).name
        for name in record["files"]:
            if not name.startswith(old):
                raise StageFailed(f"selfcal: image file {name} lacks prefix {old}")
            shutil.copyfile(source / name, where / (prefix.name + name[len(old) :]))
        shutil.copyfile(source / "gemclean.log", log)
        files = sorted(p for p in where.iterdir() if p.is_file() and p != log)
        return prefix, {
            "image": k,
            "column": column,
            "argv": argv,
            "auto_threshold": img["auto_threshold"],
            "auto_mask": img["auto_mask"],
            "fits_mask": img["fits_mask"],
            "clean": gemclean_stop(log),
            "wall_seconds": time.perf_counter() - started,
            "reused_from": str(source),
            "reused_column": imaged,
            "files": _selfcal_hashes(files, hash_threads),
        }
    try:
        seconds = run_gemclean(binary, argv, log)
    except StageFailed as exc:
        name = ctx["info"]["fields"][field]
        raise StageFailed(f"selfcal: field {name}: {exc}") from exc
    files = sorted(p for p in where.iterdir() if p.is_file() and p != log)
    applied = {} if gains is None else {"gains_applied": str(gains)}
    return prefix, {
        "image": k,
        "column": column,
        **applied,
        **masked,
        "argv": argv,
        "auto_threshold": img["auto_threshold"],
        "auto_mask": img["auto_mask"],
        "fits_mask": img["fits_mask"],
        "clean": gemclean_stop(log),
        "wall_seconds": seconds,
        "files": _selfcal_hashes(files, hash_threads),
    }


def _selfcal_model(ctx, field, prefix, chunk_rows):
    """`selfcal.model_column` from the model images at `prefix` (task C5),
    with the predictor settings `write_model` takes from the image section."""
    config = ctx["config"]
    img = config["image"]
    extra = [str(a) for a in img["extra_args"]]
    rng = _extra_flag(extra, "-channel-range", 2)
    started = time.perf_counter()
    model = core_model.write_model_data(
        ctx["ms"],
        prefix,
        field,
        column=config["selfcal"]["model_column"],
        channels_out=img["channels_out"],
        channel_range=None if rng is None else (int(rng[0]), int(rng[1])),
        average_channels=_average_channels_used(img, prefix),
        epsilon=float(img["wgridder_accuracy"]),
        wgridding=_extra_flag(extra, "-no-wgridding") is None,
        single=_gridder_single(img, extra),
        scans=list(config["data"]["scans"]) or None,
        stage="selfcal",
        chunk_rows=chunk_rows,
    )
    model["wall_seconds"] = time.perf_counter() - started
    return model


def _selfcal_model_rows(ctx, field, prefix, rows):
    """The model of the images at `prefix` for the solve of `rows`, predicted
    in memory inside the solve (P9, research/p9-selfcal-io.md): a
    `core_model.ModelRows` with `_selfcal_model`'s predictor settings, or
    None when a channel has no model image (the column path is taken)."""
    config = ctx["config"]
    img = config["image"]
    extra = [str(a) for a in img["extra_args"]]
    rng = _extra_flag(extra, "-channel-range", 2)
    # A partial band needs the column's old cells. Let the column path
    # build and validate its predictor once instead of loading the FITS twice.
    if rng is not None and tuple(map(int, rng)) != (0, ctx["info"]["cell"][0]):
        return None
    model = core_model.ModelRows(
        ctx["ms"],
        prefix,
        field,
        rows,
        channels_out=img["channels_out"],
        channel_range=None if rng is None else (int(rng[0]), int(rng[1])),
        average_channels=_average_channels_used(img, prefix),
        epsilon=float(img["wgridder_accuracy"]),
        wgridding=_extra_flag(extra, "-no-wgridding") is None,
        single=_gridder_single(img, extra),
        scans=list(config["data"]["scans"]) or None,
    )
    return model if model.complete else None


def stage_selfcal(ctx):
    """CARACal's self-calibration rounds (task C5, research/c5-selfcal.md)
    on every field of `image.fields`: round k images (the input column in
    round 1, the output column after), predicts the model images inside
    the solve (`core_model.ModelRows`, P9, research/p9-selfcal-io.md; with
    `selfcal.write_model` into `selfcal.model_column` through
    `core_model.write_model_data`), solves round k's term on the input
    column against it (`snel.cal_selfcal.solve`,
    chunked within `data.memory_limit_gb`) and writes the output column
    from the input column corrected by it; a final image of the output
    column follows. Solutions are written as QuartiCal gain stores."""
    from . import cal_selfcal

    config, info, ms, run = ctx["config"], ctx["info"], ctx["ms"], ctx["run"]
    sc, img = config["selfcal"], config["image"]
    # selfcal.solver_flags as it runs (issue #436: `auto` is quartical when
    # every term is Sd, off otherwise).
    flag_pass = core_config.selfcal_solver_flags(sc)
    binary = find_gemclean(img["gemclean"])
    refant = selfcal_refant(config, info)
    scans = config["data"]["scans"] or ()
    weights = weight_column(info, config["data"]["weights"])
    plan = core_chunks.budget(config, info)
    copy, source = _selfcal_input(ctx)
    resume = source.pop("resume_from", None)
    restored = restore_before(ms, ctx["entry"])
    out_dir = run.stage_dir("selfcal", fresh=True)
    marker = run.path / "selfcal-input.json"
    written = {}
    # Rounds skipped on an empty model (#502), gemclean's own warnings (#678).
    warnings = []
    say = ctx.get("log") or print
    targets = resolve_fields(img["fields"], config, info, "image.fields")
    # Issue #49 (research/selfcal-io.md): the copy is made by round 1's
    # apply, which reads the source anyway; until then the source is read.
    fused = (
        copy
        and resume is None
        and sc["rounds"] >= 1
        and len(targets) > 0
        and source["copied_from"] != sc["model_column"]
    )
    mode = None
    if copy and not fused:
        started = time.perf_counter()
        with writeback_session(ctx, "selfcal") as (w, written):
            _copy_column(w, source["copied_from"], source["column"], resume or 0)
        _write_json(marker, source)
        mode = "resumed" if resume is not None else "separate"
        source["copy_seconds"] = time.perf_counter() - started
    pending = fused
    apply_stamp = run.state["stages"].get("apply", {}).get("finished")
    previous = source.get("previous_copy") or {}

    def same_input(name):
        # research/run-speed.md H1: the input column is a copy of `name`
        # made from this run's last apply (now, or complete before).
        if copy:
            return name == source["copied_from"]
        return (
            name == previous.get("copied_from")
            and previous.get("column") == sc["input_column"]
            and apply_stamp is not None
            and previous.get("apply_finished") == apply_stamp
            and "copied_rows" not in previous
        )

    cache = None
    if sc["average_time"]:
        # Issue #50: one averaged read of the input per stage (and solve).
        cache = cal_chunks.AverageCache(out_dir / "average-cache")
    fields = []
    for field in targets:
        name = info["fields"][field]
        rows = _selected_rows(info["rows"], [field], scans)
        field_dir = out_dir / _safe(name)
        field_dir.mkdir()
        rounds = []
        # P9's apply half (research/p9-selfcal-io.md section 6): the gains of
        # the round before, applied by GeMClean as it reads the input column.
        row_gains = None
        before = None
        if core_config.selfcal_image_index(sc["cleanmask_method"], 1) == "breizorro":
            # Issue #127: image 1's mask from the image stage's image.
            before = _image_stage_prefix(ctx, field)
        # Issue #502: the last solved round's solution and number, applied
        # again by a round whose model is empty.
        last, last_round = None, None

        for k in range(1, sc["rounds"] + 1):
            where = field_dir / f"round-{k}"
            read_in = source["copied_from"] if pending else sc["input_column"]
            column = read_in if k == 1 or row_gains else sc["output_column"]
            prefix, imaged = _selfcal_image(
                ctx, binary, column, field, where, k,
                same_column=same_input if k == 1 else None, gains=row_gains,
                previous=before,
            )  # fmt: skip
            before = prefix
            warnings += _gemclean_warnings(
                where / "gemclean.log", f"selfcal: field {name}: image {k}", say
            )
            term = selfcal_round_term(config, k)
            if core_model.empty_model(prefix, img["channels_out"]):
                # Issue #502: no clean component, so a solve would fit the
                # data to a zero model (unit gains, or with CASA's zero-Hessian
                # rule every gain and the whole field flagged). As with
                # gemclean's stop (reported, not acted on) the rounds go on:
                # the round's term is not solved and the gains of the last
                # solved round (unit gains when none) are applied again, so
                # the output column and the next image are as that left them.
                if last is None:
                    sol = cal_selfcal.identity(
                        rows, field, len(info["antennas"]), cal_selfcal._window(ms)
                    )
                else:
                    sol = last
                text = (
                    f"selfcal: field {name}: round {k}: image {k} has an empty model "
                    f"(no clean component); its {term['type']} solve is skipped and "
                    + (
                        f"round {last_round}'s gains are applied again"
                        if last is not None
                        else "unit gains are applied"
                    )
                )
                warnings.append(text)
                say(f"snel: warning: {text}")
                skipped = {
                    "skipped": "empty model",
                    "gains_from": "unit" if last is None else last_round,
                }
                model, solved, store = {"empty": True}, None, None
            else:
                skipped = {}
                memory = None
                if not sc["write_model"]:
                    started = time.perf_counter()
                    memory = _selfcal_model_rows(ctx, field, prefix, rows)
                    setup = time.perf_counter() - started
                if memory is None:
                    model = _selfcal_model(ctx, field, prefix, plan.rows("model"))
                    if not sc["write_model"]:
                        model["in_memory"] = False
                        model["why_column"] = "a channel without a model image"
                started = time.perf_counter()
                sol = cal_selfcal.solve(
                    ms,
                    term,
                    rows=rows,
                    field_id=field,
                    input_column=read_in,
                    model_column=sc["model_column"],
                    weight_column=weights,
                    refant=refant,
                    # issue #126: a term's own keys, else the stage's
                    minuvw_m=term.get("minuvw_m", sc["minuvw_m"]),
                    gain_clip=term.get("gain_clip", sc["gain_clip"]),
                    budget=plan.selfcal(),
                    **(
                        {"average_time": True, "average_cache": cache}
                        if sc["average_time"] and term["type"] in ("Sp", "Sa")
                        else {}
                    ),
                    model=memory,
                    **(
                        {"solver_flags": flag_pass}
                        if flag_pass["mode"] != "off"
                        else {}
                    ),
                )
                solved = sol.summary()
                solved["wall_seconds"] = time.perf_counter() - started
                if memory is not None:
                    model = memory.summary()
                    # the model step's own time; its predict is in the solve's
                    model["wall_seconds"] = setup
                    memory = None  # release the model images and last block
                store = where / "gains.qc"
                cal_selfcal.to_store(sol, store, info["antennas"], field_name=name)
                last, last_round = sol, k
            started = time.perf_counter()
            fuse = {}
            if pending:

                def copied(rows):
                    _write_json(marker, {**source, "copied_rows": int(rows)})

                fuse = {"copy_to": source["column"], "on_copied": copied}
            write_output = not sc["apply_in_imager"] or k == sc["rounds"]
            with writeback_session(ctx, "selfcal") as (w, written):
                if sol.new_flags is not None:
                    # selfcal.solver_flags (research/selfcal-madflags.md): the
                    # pass's cells into FLAG (every correlation) before the
                    # apply, so the apply, the next image and solve see them.
                    solved["solver_flags_written"] = _or_flags(w, sol.new_flags)
                    sol.new_flags = None
                applied = cal_selfcal.apply(
                    w,
                    sol,
                    input_column=read_in,
                    output_column=sc["output_column"],
                    chunk_rows=plan.rows("apply"),
                    **fuse,
                    **({} if write_output else {"write_output": False}),
                )
                row_gains = None
                if not write_output:
                    row_gains = cal_selfcal.write_row_gains(
                        sol, where / "gains.diag", w.layout["nrows"]
                    )
            if pending:
                _write_json(marker, source)
                pending, mode = False, "fused"
                applied["copied_to"] = source["column"]
            applied["wall_seconds"] = time.perf_counter() - started
            rounds.append(
                {
                    "round": k,
                    "image": imaged,
                    "model": model,
                    "term": dict(term),
                    **skipped,
                    "solve": solved,
                    "store": None if store is None else str(store),
                    "apply": applied,
                }
            )
        _, final = _selfcal_image(
            ctx,
            binary,
            sc["output_column"],
            field,
            field_dir / "final",
            sc["rounds"] + 1,
            previous=before,
        )
        warnings += _gemclean_warnings(
            field_dir / "final" / "gemclean.log",
            f"selfcal: field {name}: final image",
            say,
        )
        fields.append(
            {"field_id": field, "field": name, "rounds": rounds, "final_image": final}
        )
    if cache is not None:
        cache.close()
    source["copied_now"] = copy
    source["copy"] = mode
    summary = {
        "gemclean": str(binary),
        "gemclean_sha256": _sha256_file(binary.path),
        "chunking": plan.describe(),
        "rounds": sc["rounds"],
        "refant": refant,
        "input": source,
        "input_column": sc["input_column"],
        "model_column": sc["model_column"],
        "output_column": sc["output_column"],
        "restored_before": restored,
        "fields": fields,
        # issue #436: the flag pass as it ran (left out when off, so a run
        # without it keeps its summary)
        **(
            {"solver_flags": {**flag_pass, "configured": sc["solver_flags"]["mode"]}}
            if flag_pass["mode"] != "off"
            else {}
        ),
        # left out when there are none
        **({"warnings": warnings} if warnings else {}),
        **written,
    }
    _write_json(out_dir / "summary.json", summary)
    return summary


# `_or_flags` (issue #466): FLAG cells one block of the merged write may span,
# and the gap (in cells) between two pending rows that a block reads across.
OR_FLAGS_BLOCK_CELLS = 2**26
OR_FLAGS_GAP_CELLS = 2**22


def _or_flags(w, pending, block_cells=None, gap_cells=None):
    """OR `pending` (`[(MS rows, (row, chan) bool)]`) into FLAG (every
    correlation) through the open session `w`; returns the flagged (row,
    chan) cells of the rows it touched, before and after.

    Issue #466: the pass keeps only rows with a new flag, so they fall into
    many short runs (1,625 on A1 small), and one read and one flushed write
    per run took 15 s. Here the rows are merged and written in blocks of at
    most `block_cells` FLAG cells, read across gaps of up to `gap_cells`;
    the gap rows are written back as read. The counts cover the pending
    rows only, as before. Repeated rows take `_or_flags_runs`."""
    parts = [(np.asarray(r, np.int64), n) for r, n in pending if len(r)]
    if not parts:
        return {"cells_flagged_before": 0, "cells_flagged_after": 0}
    rows = np.concatenate([r for r, _ in parts])
    if len(np.unique(rows)) != len(rows):
        return _or_flags_runs(w, pending)
    new = np.concatenate([np.asarray(n, bool) for _, n in parts])
    order = np.argsort(rows, kind="stable")
    rows, new = rows[order], new[order]
    per_row = max(1, int(np.prod(w.layout["cell"])))
    span_rows = max(1, (block_cells or OR_FLAGS_BLOCK_CELLS) // per_row)
    gap_rows = (OR_FLAGS_GAP_CELLS if gap_cells is None else gap_cells) // per_row
    before = after = 0
    i, n = 0, len(rows)
    while i < n:
        start = int(rows[i])
        j = i + 1
        while (
            j < n
            and rows[j] - start < span_rows
            and rows[j] - rows[j - 1] - 1 <= gap_rows
        ):
            j += 1
        at = rows[i:j] - start
        flag = np.asarray(w.read("FLAG", start, int(at[-1]) + 1), bool)
        sub = flag[at]
        before += int(sub.any(-1).sum())
        sub |= new[i:j, :, None]
        after += int(sub.any(-1).sum())
        flag[at] = sub
        w.write_flags(start, flag)
        i = j
    return {"cells_flagged_before": before, "cells_flagged_after": after}


def _or_flags_runs(w, pending):
    """`_or_flags` one contiguous row run at a time, the form before issue
    #466: its reference in the tests, and the path for repeated rows."""
    before = after = 0
    for rows, new in pending:
        if not len(rows):
            continue
        rows = np.asarray(rows, np.int64)
        order = np.argsort(rows, kind="stable")
        rows, new = rows[order], new[order]
        cuts = np.flatnonzero(np.diff(rows) != 1) + 1
        for r, n in zip(np.split(rows, cuts), np.split(new, cuts)):
            start = int(r[0])
            flag = np.asarray(w.read("FLAG", start, len(r)), bool)
            before += int(flag.any(-1).sum())
            flag |= n[..., None]
            after += int(flag.any(-1).sum())
            w.write_flags(start, flag)
    return {"cells_flagged_before": before, "cells_flagged_after": after}


def _refused_stage(task):
    def stage(ctx):  # validation refuses these first; this is a second guard
        raise Refused(f"this stage is not implemented yet (task {task})")

    return stage


STAGE_FUNCTIONS = {
    "flag": stage_flag,
    "calibrate": stage_calibrate,
    "apply": stage_apply,
    "image": stage_image,
    "selfcal": stage_selfcal,
    "line": lambda ctx: _stage_line(ctx),
}
WRITES_FLAGS = frozenset({"flag", "calibrate", "apply", "selfcal", "line"})


def _stage_line(ctx):
    """Issue #218: the line stage (snel.line_stage)."""
    from . import line_stage

    return line_stage.stage_line(ctx)


# -- running ---------------------------------------------------------------------


def _alive(entry):
    """Whether the process that marked a stage `running` still runs. POSIX
    only: on Windows `os.kill(pid, 0)` would terminate the process, so a
    stage left `running` there is taken as interrupted."""
    if os.name != "posix" or entry.get("host") != socket.gethostname():
        return False
    try:
        pid = int(entry.get("pid") or 0)
    except (TypeError, ValueError):
        return False
    if pid <= 0 or pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _mark_stale(entry, stage, releases, log):
    """Mark a finished stage stale: `releases` changed its outputs."""
    text = ", ".join(releases)
    entry["status"] = "stale"
    entry["stale_since"] = f"snelkat {text}"
    log(
        f"snel: {stage}: stale: snelkat {text} changed its outputs (CHANGELOG, "
        "Behaviour changes); it runs again (--keep-stale-code keeps it)"
    )


def _malloc_limit(config, info):
    """The bytes `core_malloc.stage` keeps the process tree under (issue
    #523): `data.memory_limit_gb` as `core_chunks.budget` reads it (`auto`
    resolved), the default limit where it cannot be read."""
    try:
        gb = float(core_chunks.budget(config, info).limit_gb)
    except (KeyError, TypeError, ValueError, core_chunks.MemoryLimitError):
        gb = core_chunks.DEFAULT_LIMIT_GB
    return int(gb * core_chunks.GIB)


# Issue #276: files of the MS root left out of its fingerprint (casacore
# rewrites the lock on every open, read-only included).
FINGERPRINT_SKIP = frozenset({"table.lock"})


def ms_fingerprint(ms):
    """Issue #276: size and mtime (ns) of every file in the MS's root
    directory (table.dat and the storage managers' data files, where the
    main table's columns live), without reading them. A later stage compares
    it with the one the last finished stage recorded."""
    out = {}
    for path in sorted(Path(ms).iterdir()):
        if path.is_file() and path.name not in FINGERPRINT_SKIP:
            st = path.stat()
            out[path.name] = [st.st_size, st.st_mtime_ns]
    return out


def fingerprint_changes(before, now):
    """The file names whose size or mtime differ, or that appeared or went."""
    names = sorted(set(before) | set(now))
    return [n for n in names if before.get(n) != now.get(n)]


def _last_fingerprint(state):
    """`(stage, finished, files)` of the stage that recorded the latest
    fingerprint (by its `at_ns`, finer than `finished`), or None."""
    best, at = None, -1
    for stage, entry in state["stages"].items():
        fp = entry.get("ms_fingerprint")
        if entry.get("status") not in ("done", "stale") or not fp:
            continue
        if fp["at_ns"] > at:
            best, at = (stage, entry.get("finished", ""), fp["files"]), fp["at_ns"]
    return best


AVERAGE_RECORD = "snel-average.json"


def average_on(config):
    """Whether `average` asks for an averaged copy after flag (#399)."""
    avg = config.get("average") or {}
    return int(avg.get("chanbin", 1)) > 1 or float(avg.get("timebin", 0.0)) > 0


def average_out(config, ms):
    """The averaged MS of `average` (research/flag-then-average-399.md)."""
    avg = config["average"]
    if avg.get("out"):
        return Path(avg["out"]).resolve()
    ms = Path(ms).resolve()
    stem = ms.name.removesuffix(".ms")
    tag = f"avg{int(avg['chanbin'])}"
    if float(avg["timebin"]) > 0:
        tag += f"t{float(avg['timebin']):g}"
    return ms.with_name(f"{stem}-{tag}.ms")


def average(config, ms, force=False, log=print, run_state=None):
    """Write (or reuse) `average_out`: `split.split` of `ms`'s DATA with its
    flags, `average.chanbin` and `average.timebin`, recorded in
    `<out>/snel-average.json` with the source's fingerprint. A matching
    record is reused; an `out` without one, or with another, is refused
    (snelkat never deletes an MS) unless `force`. When only the source's
    fingerprint differs and `run_state` (the source's run directory state)
    shows that a snelkat stage made the source as it is now, `out` is
    written again: the flags it was averaged from were replaced by snelkat
    itself. Returns (out, summary)."""
    from . import split as split_module

    ms = Path(ms).resolve()
    out = average_out(config, ms)
    if out == ms:
        raise Refused(f"average.out is the MS itself ({ms})")
    want = {
        "source": str(ms),
        "source_fingerprint": ms_fingerprint(ms),
        "chanbin": int(config["average"]["chanbin"]),
        "timebin_s": float(config["average"]["timebin"]),
        "datacolumn": "data",
    }
    record_path = legacy.existing(out / AVERAGE_RECORD, out / legacy.OLD_AVERAGE_RECORD)
    if out.exists() and not force:
        try:
            have = json.loads(record_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Refused(
                f"{out} exists but was not written by snel run's average step "
                f"(no readable {AVERAGE_RECORD}); move it aside, set average.out, "
                "or run with --force average"
            ) from None
        changed = [k for k in want if have.get(k) != want[k]]
        if not changed:
            log(f"snel: average: {out.name} is up to date, reused")
            return out, have.get("summary")
        last = _last_fingerprint(run_state) if run_state else None
        ours = last is not None and last[2] == want["source_fingerprint"]
        if changed == ["source_fingerprint"] and ours:
            log(
                f"snel: average: {ms.name} changed since {out.name} was "
                f"written ({last[0]} finished {last[1]}); writing it again"
            )
            force = True
        else:
            raise Refused(
                f"{out} was averaged from other input ({', '.join(changed)} differ, "
                "for example the MS changed outside snelkat after it was "
                "written); run with --force average to write it again"
            )
    if out.exists():
        # The run directory and flag versions of the old `out` describe an
        # MS that is about to be replaced: kept, renamed aside, so that the
        # stages start afresh on the new one.
        stamp = time.strftime("%Y%m%dT%H%M%S")
        for side in (default_run_dir(out), out.with_name(out.name + ".flagversions")):
            if side.exists():
                aside = side.with_name(f"{side.name}.replaced-{stamp}")
                side.rename(aside)
                log(f"snel: average: {side.name} kept as {aside.name}")
    log(f"snel: average: {ms.name} -> {out.name}")
    try:
        summary = split_module.split(
            ms,
            out,
            datacolumn="data",
            chanbin=want["chanbin"],
            timebin=want["timebin_s"],
            overwrite=bool(force and out.exists()),
        )
    except split_module.SplitError as exc:
        raise Refused(f"average: {exc}") from None
    _write_json(record_path, {**want, "written": _iso(), "summary": summary})
    return out, summary


def execute(
    config,
    config_path,
    ms,
    stages,
    run_dir=None,
    force=(),
    log=print,
    keep_stale_code=False,
    strict_inputs=False,
):
    """Run `stages` (in the order of `core_config.STAGES`) on `ms`, resuming
    from the run directory. Returns the state. Raises Refused before
    anything runs, or StageFailed with the state saved.

    A finished stage is skipped unless forced; it is refused when its
    configuration (`core_config.stage_hash`) or the contents of its input
    files (`stage_inputs`, issue #274) changed. A stage made
    by other code (`code_identity`) is a warning, and is marked stale (it
    runs again) when a release in `core_config.BEHAVIOUR_CHANGES` changed
    it, unless `keep_stale_code` (issue #272).

    Issue #276: each stage records the MS's fingerprint (`ms_fingerprint`)
    when it finishes; before the first stage that runs, a fingerprint that
    differs from the last finished stage's is a warning (an edit outside
    snelkat, such as CASA flagging), or a refusal with `strict_inputs`."""
    ms = Path(ms).resolve()
    stages = [s for s in core_config.STAGES if s in stages]
    try:
        profiling = core_stage_profile.mode()  # issue #443
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    force = set(core_config.STAGES if "all" in force else force)
    store = is_store(ms)
    if store:
        info = inspect_store(config, config_path, ms, stages)
    else:
        try:
            info = inspect_ms(ms)
        except OSError as exc:
            # Issue #340: a missing subtable or column, or a damaged table, is
            # a refusal before anything is written, not a traceback.
            raise Refused(f"{ms} cannot be read as a Measurement Set: {exc}") from exc
        preflight(config, info, stages)
    missing = _missing_model_files(config, config_path, stages, None if store else info)
    if missing:
        raise Refused("; ".join(missing))
    functions = (
        dict(
            STAGE_FUNCTIONS,
            flag=stage_flag_store,
            calibrate=stage_calibrate_store,
            apply=stage_apply_store,
        )
        if store
        else STAGE_FUNCTIONS
    )
    run = RunDir(run_dir or default_run_dir(ms), ms)
    with run.locked():
        state = run.state
        state["config_path"] = str(Path(config_path).resolve())
        state["telescope"] = info["telescope"]
        for text in [
            *([] if store else scope_warnings(info)),
            *([] if store else image_warnings(config, info, stages)),
            *(
                []
                if store
                else strategy_width_warnings(config, config_path, info, stages)
            ),
            *([] if store else reweight_warnings(config, info, stages)),
            *booking_warnings(config),
        ]:
            log(f"snel: warning: {text}")
        code = code_identity()
        inputs = {
            stage: stage_inputs(config, config_path, stage, None if store else info)
            for stage in stages
        }
        conflicts = []
        for stage in stages:  # before anything runs
            entry = state["stages"].get(stage, {})
            status = entry.get("status")
            if status == "running" and _alive(entry):
                raise Refused(f"{stage} is running in process {entry['pid']}")
            if status != "done" or stage in force:
                continue
            made_by = entry.get("code") or {
                "snelkat": core_config.UNRECORDED_VERSION,
                "unrecorded": True,
            }
            if made_by != code:
                # Issue #272: always say so; rerun only where a release
                # changed the stage's outputs (below).
                made_text = (
                    f"rang-core {core_config.UNRECORDED_VERSION} or earlier (no "
                    "recorded code)"
                    if made_by.get("unrecorded")
                    else _code_text(made_by)
                )
                log(
                    f"snel: warning: {stage} was made by {made_text}; "
                    f"this is {_code_text(code)}"
                )
            how = (
                f"run it again with `snel {stage} ... --force` or `snel "
                f"run ... --force {stage}`"
                + (
                    ", which first restores the flags saved before it"
                    if stage in WRITES_FLAGS
                    else ""
                )
            )
            if not core_config.stage_hash_matches(
                config, stage, entry.get("config_sha256"), made_by.get("snelkat")
            ):
                conflicts.append(
                    f"{stage} finished with a different configuration "
                    f"({STAGE_SECTIONS_TEXT[stage]}); {how}"
                )
                continue
            edited = list(_inputs_changed(entry, inputs[stage], config_path))
            for key in edited:
                conflicts.append(
                    f"{stage} finished with other contents of {key} "
                    f"({inputs[stage][key]['path']}); {how}"
                )
            if not edited and not keep_stale_code:
                # The configuration is the one that made the stage.
                versions = made_by.get("snelkat"), code["snelkat"]
                changed = core_config.behaviour_changes(*versions, stage)
                changed += core_config.behaviour_changes_if(*versions, stage, config)
                if changed:
                    _mark_stale(entry, stage, changed, log)
        if not store and any(
            state["stages"].get(s, {}).get("status") != "done" or s in force
            for s in stages
        ):
            last = _last_fingerprint(state)
            changed = fingerprint_changes(last[2], ms_fingerprint(ms)) if last else []
            if changed:
                text = (
                    f"{ms.name} changed after {last[0]} finished ({last[1]}): "
                    f"{', '.join(changed)} differ in size or time, so something "
                    "outside snelkat wrote to it (flags, a model, a data column); "
                    "the stages that run now start from what it holds"
                )
                if strict_inputs:
                    conflicts.append(text + " (refused: --strict-inputs)")
                else:
                    log(f"snel: warning: {text}")
        if conflicts:
            raise Refused("\n".join(conflicts))
        _write_json(run.path / "config.resolved.json", config)
        run.save()
        for stage in stages:
            entry = state["stages"].get(stage, {})
            digest = core_config.stage_hash(config, stage)
            status = entry.get("status")
            if status == "done" and stage not in force:
                if "inputs" not in entry and inputs[stage]:
                    # A stage finished before issue #274 adopts the files now
                    # there, so that a later edit is seen.
                    entry["inputs"] = inputs[stage]
                    entry["inputs_adopted"] = _iso()
                    run.save()
                elif "inputs" in entry and set(inputs[stage]) - set(entry["inputs"]):
                    # Likewise a file a later release tracks that the stage
                    # did not record (issue #553: apply.target_flag.strategy).
                    for key in set(inputs[stage]) - set(entry["inputs"]):
                        entry["inputs"][key] = inputs[stage][key]
                    entry["inputs_adopted"] = _iso()
                    run.save()
                log(f"snel: {stage}: done {entry.get('finished')}, skipped")
                continue
            attempt = {
                "status": "running",
                "config_sha256": digest,
                "sections": list(core_config.STAGE_SECTIONS[stage]),
                "inputs": inputs[stage],
                "code": code,
                "started": _iso(),
                "pid": os.getpid(),
                "host": socket.gethostname(),
                "previous": status,
                "attempts": int(entry.get("attempts", 0)) + 1,
            }
            for key in ("weight_version", "weights_written"):  # issue #557
                if key in entry:
                    attempt[key] = entry[key]
            if entry.get("flag_version"):
                attempt["flag_version"] = entry["flag_version"]
                if _version_lost(ms, entry["flag_version"], status):
                    # E5-42 (WB-12): the rerun cannot start from the flags of
                    # the last attempt; say so instead of skipping silently.
                    attempt["restore_missing"] = entry["flag_version"]
                    log(
                        f"snel: {stage}: warning: flag version "
                        f"{entry['flag_version']} recorded by the last attempt is "
                        f"not in {flagversions.root(ms)}; the rerun starts from the "
                        "flags the MS has now"
                    )
            state["stages"][stage] = attempt
            run.save()
            log(f"snel: {stage}: running" + (f" (was {status})" if status else ""))
            started = time.perf_counter()
            ctx = {
                "config": config,
                "config_path": config_path,
                "info": info,
                "ms": ms,
                "run": run,
                "entry": attempt,
                "log": log,
            }
            flag_writes = core_writeback.flag_writes()
            profiler = (
                core_stage_profile.StageProfile(run.path, stage, profiling)
                if profiling
                else contextlib.nullcontext()
            )
            try:
                with profiler:
                    _learned_hook(ctx, stage)
                    # Issue #523: glibc keeps large blocks on the heap
                    # (calibrate), within the stage's memory limit.
                    with core_malloc.stage(
                        stage, limit_bytes=_malloc_limit(config, info)
                    ):
                        summary = functions[stage](ctx)
            except Exception as exc:
                if profiling:
                    attempt["profile"] = f"profile/{stage}.json"
                attempt.update(
                    status="failed",
                    finished=_iso(),
                    seconds=time.perf_counter() - started,
                    error=f"{type(exc).__name__}: {exc}",
                )
                # Issue #556: the failed attempt may already have restored
                # the flags saved before it, wiped its stage directory or
                # written FLAG or a data column, so what later stages were
                # made from is gone: they are stale, as after a success, and
                # a later stage's flag version is dropped when the flags
                # changed.
                _later_stale(
                    state,
                    stage,
                    bool(attempt.get("saved_before_restore"))
                    or core_writeback.flag_writes() != flag_writes,
                    f"{stage} failed {attempt['finished']}",
                )
                run.save()
                if isinstance(exc, (StageFailed, Refused)):
                    raise StageFailed(f"{stage}: {exc}") from exc
                if isinstance(exc, OSError):
                    # Issue #340: a read or write that fails during the stage
                    # (a missing or damaged file, a full disk) names the path,
                    # exit 1, no traceback; the state records it as failed.
                    where = exc.filename or ms
                    raise StageFailed(
                        f"{stage}: reading or writing {where} failed: {exc}"
                    ) from exc
                if isinstance(exc, cal_gain.NoSolutions):
                    # R-02 (research/v030-review.md): a solve whose every
                    # solution is flagged is the stage's failure, with a hint.
                    raise StageFailed(
                        f"{stage}: {exc}. A solution is flagged when its data "
                        "are all flagged, too few baselines remain (minblperant) "
                        "or its SNR is under minsnr: check calibrate.refant and "
                        "the flags of that field"
                    ) from exc
                from . import solver_flags as _sf

                if isinstance(exc, _sf.TripwireFired):
                    # Issue #58: the re-solve lost solutions.
                    raise StageFailed(f"{stage}: {exc}") from exc
                raise
            if profiling:
                attempt["profile"] = f"profile/{stage}.json"
            attempt.update(
                status="done",
                finished=_iso(),
                seconds=time.perf_counter() - started,
                summary=_brief(summary),
            )
            if not store:
                # issue #276
                attempt["ms_fingerprint"] = {
                    "at_ns": time.time_ns(),
                    "files": ms_fingerprint(ms),
                }
            # The flags later stages start from changed when this stage put
            # earlier flags back or wrote FLAG (E5, research/e5-prereview.md).
            flags_changed = bool(summary.get("restored_before")) or (
                core_writeback.flag_writes() != flag_writes
            )
            _later_stale(state, stage, flags_changed, f"{stage} {attempt['finished']}")
            run.save()
            log(f"snel: {stage}: done in {attempt['seconds']:.1f} s")
        return state


def _later_stale(state, stage, flags_changed, since):
    """Mark the stages after `stage` that are done as stale (`stale_since`
    `since`), and drop their `flag_version` when `flags_changed`: a rerun
    must then start from the flags `stage` left, not restore those saved
    before its own last attempt."""
    later = core_config.STAGES[core_config.STAGES.index(stage) + 1 :]
    for other in later:
        later_entry = state["stages"].get(other)
        if not later_entry:
            continue
        if flags_changed:
            later_entry.pop("flag_version", None)
        if later_entry.get("status") == "done":
            later_entry["status"] = "stale"
            later_entry["stale_since"] = since


def learned_observation(info):
    """The envelope quantities of an MS (snel.learned.ENVELOPE_KEYS) that
    `inspect_ms` gives: antenna count, baseline lengths, channel widths and
    band edges."""
    out = {}
    pos = np.asarray(info.get("antenna_position", ()), float)
    if pos.ndim == 2 and len(pos) >= 2:
        out["antennas"] = len(pos)
        d = np.linalg.norm(pos[:, None, :] - pos[None, :, :], axis=-1)
        bl = d[np.triu_indices(len(pos), 1)]
        out["baseline_m"] = (float(bl.min()), float(bl.max()))
    width = np.abs(np.asarray(info.get("chan_width", ()), float)).ravel()
    freq = np.asarray(info.get("chan_freq", ()), float).ravel()
    if width.size:
        out["channel_width_hz"] = (float(width.min()), float(width.max()))
    if freq.size:
        out["band_hz"] = (float(freq.min()), float(freq.max()))
    return out


def _learned_hook(ctx, stage):
    """The swap contract's hook (research/dl1-contract.md): nothing for mode
    off; else the Decision in ctx["learned"] and its receipt in the stage's
    entry. Configuration refusals have already stopped every mode that has
    no pipeline tenant."""
    settings = ctx["config"][stage].get("learned")
    if learned.is_off(settings):
        return
    try:
        # A relative weights path is relative to the working directory, as in
        # the configuration check and the stage hash.
        decision = learned.select(stage, settings, learned_observation(ctx["info"]))
    except learned.Refused as exc:
        raise Refused(str(exc)) from exc
    ctx["learned"] = decision
    ctx["entry"]["learned"] = decision.receipt()
    if decision.fallback:
        ctx["log"](
            f"snel: {stage}: learned mode {decision.mode} outside the envelope "
            f"({'; '.join(decision.envelope_violations)}): the classical path runs"
        )


STAGE_SECTIONS_TEXT = {
    s: "sections " + ", ".join(v) for s, v in core_config.STAGE_SECTIONS.items()
}


def _brief(summary):
    """The state file keeps the scalar parts of a stage's summary; the full
    summary is `<run>/<stage>/summary.json`."""
    return {k: v for k, v in summary.items() if not isinstance(v, (list, dict))}


__all__ = [
    "Refused",
    "RunDir",
    "StageFailed",
    "check_data",
    "count_rows",
    "default_run_dir",
    "execute",
    "find_gemclean",
    "gemclean_arguments",
    "inspect_ms",
    "inspect_store",
    "is_store",
    "resolve_fields",
    "restore_before",
    "solution_grid",
    "solve_partition",
    "write_flags",
]
