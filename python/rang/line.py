# SPDX-License-Identifier: MIT
"""Spectral-line steps on a Measurement Set (research/spectral-line-scope.md,
gate note research/l1-line-gate.md).

`rang-core line subtract` is step L5 (#202): CORRECTED_DATA -= MODEL_DATA,
as CARACal 1.2.2's line worker runs it by default (`subtractmodelcol`,
msutils `sumcols`), and `--add` puts the model back. The data column carries
a keyword, `RANG_MODEL_SUBTRACTED`, that records the model column, the
direction in progress and how many rows are done, so that

- a second subtraction is refused (the guard CARACal keeps in its own
  state, here kept in the MS itself, where every tool reading it sees it);
- an interrupted run resumes from the last row written: each chunk's
  original values are saved beside the MS (`<ms>.flagversions/`) before it
  is written and dropped once the row count has moved on, and a resume puts
  them back first, so no chunk is done twice;
- `--add` is refused when no subtraction is recorded.

The arithmetic is NumPy's complex64 subtraction (and addition) on the
columns as stored, so the result is bit-identical to NumPy on the same
columns (gate L-0, L5). Adding back restores the original bits only where
the float32 subtraction was exact; it is not a bitwise undo.
"""

import argparse
import os
import sys
from pathlib import Path

import numpy as np

from . import core_writeback as wb
from .formats import flagversions

KEYWORD = "RANG_MODEL_SUBTRACTED"


class LineError(Exception):
    """A line step refused to run: the message says why and what to do."""


def _state(w, column, keyword):
    keywords = w.layout["descriptions"].get(column, {}).get("keywords", {})
    value = keywords.get(keyword)
    return dict(value) if isinstance(value, dict) else None


def _put_state(w, column, keyword, state):
    w.table.putcolkeyword(column, keyword, state)
    w.table.flush()
    w.layout["descriptions"].setdefault(column, {}).setdefault("keywords", {})[
        keyword
    ] = dict(state)


def _clear_state(w, column, keyword):
    w.table.removecolkeyword(column, keyword)
    w.table.flush()
    w.layout["descriptions"].get(column, {}).get("keywords", {}).pop(keyword, None)


def _pending_path(ms, column):
    return flagversions.root(ms) / f"rang-line-{column.lower()}-pending.npz"


def _save_pending(path, start, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as fh:
        np.savez(fh, start=np.int64(start), **values)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _write_columns(w, start, values):
    for name, value in values.items():
        w.write(name, start, value)


def _rewrite(w, ms, column, keyword, state, start_row, resuming, step, say, on_chunk):
    """Rewrite every row from `start_row` on, chunk by chunk: `step(lo, m)`
    returns ({column: values} to write, the originals of those columns).
    The originals are saved beside the MS before each write and dropped
    once `keyword`'s `rows_done` has moved on: a run killed in between puts
    them back when it resumes, so no chunk is ever done twice."""
    pending = _pending_path(ms, column)
    if resuming and pending.is_file():
        # Read whole and closed: Windows cannot unlink an open file.
        with np.load(pending) as saved:
            lo = int(saved["start"])
            back = {k: saved[k] for k in saved.files if k != "start"}
        rows = len(next(iter(back.values())))
        if lo == start_row:
            _write_columns(w, lo, back)
            say(f"rows {lo}+{rows} put back as they were before the stop")
        elif lo + rows != start_row:
            raise LineError(
                f"{pending} holds rows {lo}+{rows}, the keyword says {start_row} "
                f"rows are done; regenerate {column} (rang-core apply) and start "
                "again"
            )
        pending.unlink()
    elif pending.is_file():
        pending.unlink()
    _put_state(w, column, keyword, {**state, "rows_done": int(start_row)})
    for start, n in w.chunks():
        if start + n <= start_row:
            continue
        lo = max(start, start_row)
        m = n - (lo - start)
        values, originals = step(lo, m)
        _save_pending(pending, lo, originals)
        _write_columns(w, lo, values)
        _put_state(w, column, keyword, {**state, "rows_done": int(lo + m)})
        pending.unlink()
        if on_chunk is not None:
            on_chunk(lo, m)


def subtract_model(
    ms,
    column="CORRECTED_DATA",
    model="MODEL_DATA",
    add=False,
    chunk_rows=None,
    log=None,
    on_chunk=None,
):
    """`column` -= `model` over every row (`add`: `column` += `model`, which
    undoes a recorded subtraction). Returns {"direction", "rows",
    "resumed_from"}. CORRECTED_DATA is added as a copy of DATA when missing,
    as CASA's clearcal would. Raises `LineError` for a second subtraction,
    an add with nothing recorded, a model column that is missing, or a
    recorded model column that differs from `model`."""
    direction = "add" if add else "subtract"

    def say(text):
        if log is not None:
            log(f"line {direction}: {text}")

    if column == "DATA":
        raise LineError(
            "line subtract never writes DATA (write-back keeps the observed "
            "visibilities); subtract from CORRECTED_DATA"
        )
    with wb.WriteBack(ms, stage=f"line-{direction}", chunk_rows=chunk_rows) as w:
        if model not in w.colnames():
            raise LineError(
                f"{ms} has no {model} column: predict the continuum model first "
                "(rang-core selfcal, or gemclean -predict)"
            )
        if column == "CORRECTED_DATA":
            w.ensure_column(column)
        elif column not in w.colnames():
            raise LineError(f"{ms} has no {column} column")
        state = _state(w, column, KEYWORD)
        start_row = 0
        if state is not None and state.get("model") != model:
            raise LineError(
                f"{column} records a {state.get('state')} of {state.get('model')}, "
                f"not {model}; add that model back first"
            )
        if state is None:
            if add:
                raise LineError(
                    f"{column} records no model subtraction; nothing to add back"
                )
        elif state.get("state") == "subtracted":
            if not add:
                raise LineError(
                    f"{column} already has {model} subtracted (keyword {KEYWORD}); "
                    "a second subtraction is refused. Add it back first with "
                    "rang-core line subtract --add"
                )
        elif state.get("state") == direction + "ing":
            start_row = int(state.get("rows_done", 0))
            say(f"resuming at row {start_row}")
        else:
            other = "subtract" if add else "add"
            raise LineError(
                f"an interrupted {other} of {model} on {column} stopped at row "
                f"{state.get('rows_done')}; finish it first (rang-core line "
                f"subtract{' --add' if other == 'add' else ''})"
            )
        nrows = w.nrows
        arith = np.add if add else np.subtract

        def step(lo, m):
            data = w.read(column, lo, m)
            values = arith(data, w.read(model, lo, m).astype(data.dtype, copy=False))
            return {column: values}, {column: data}

        resuming = state is not None and state.get("state") == direction + "ing"
        _rewrite(
            w,
            ms,
            column,
            KEYWORD,
            {"model": model, "state": direction + "ing"},
            start_row,
            resuming,
            step,
            say,
            on_chunk,
        )
        if add:
            _clear_state(w, column, KEYWORD)
        else:
            _put_state(
                w,
                column,
                KEYWORD,
                {"model": model, "state": "subtracted", "rows_done": int(nrows)},
            )
    say(f"{model} {'added to' if add else 'subtracted from'} {column} on {nrows} rows")
    return {"direction": direction, "rows": int(nrows), "resumed_from": start_row}


def subtraction_state(ms, column="CORRECTED_DATA", keyword=KEYWORD):
    """The recorded state (`keyword`, default `RANG_MODEL_SUBTRACTED`) of
    `column`, or None."""
    from .formats import _aipsio

    value = (
        _aipsio.column_descriptions(Path(ms))
        .get(column, {})
        .get("keywords", {})
        .get(keyword)
    )
    return dict(value) if isinstance(value, dict) else None


# -- the command line -------------------------------------------------------------


def _configure_subtract(p):
    p.add_argument("ms", help="the Measurement Set, written in place")
    p.add_argument(
        "--add",
        action="store_true",
        help="add the model back (undo a recorded subtraction)",
    )
    p.add_argument(
        "--column", default="CORRECTED_DATA", help="the data column (CORRECTED_DATA)"
    )
    p.add_argument(
        "--model", default="MODEL_DATA", help="the model column (MODEL_DATA)"
    )


VERBS = {
    "subtract": (
        (
            "MS [--add]: CORRECTED_DATA -= MODEL_DATA, guarded against a second "
            "subtraction (L5, CARACal subtractmodelcol)"
        ),
        _configure_subtract,
    ),
}


def usage():
    lines = ["usage: rang-core line VERB ...", "", "spectral-line steps:"]
    lines += [f"  {name:10s} {text}" for name, (text, _) in VERBS.items()]
    return "\n".join(lines)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(usage())
        return None
    verb = argv[0]
    if verb not in VERBS:
        print(f"rang-core line: unknown verb {verb!r}\n\n{usage()}", file=sys.stderr)
        raise SystemExit(2)
    text, configure = VERBS[verb]
    parser = argparse.ArgumentParser(
        prog=f"rang-core line {verb}", description=text.split(": ", 1)[1]
    )
    configure(parser)
    args = parser.parse_args(argv[1:])

    def log(line):
        print(line, file=sys.stderr, flush=True)

    try:
        if verb == "subtract":
            return subtract_model(
                args.ms, column=args.column, model=args.model, add=args.add, log=log
            )
    except LineError as exc:
        print(f"rang-core line {verb}: refused\n{exc}", file=sys.stderr)
        raise SystemExit(2) from None
    return None
