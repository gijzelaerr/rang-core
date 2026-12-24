# SPDX-License-Identifier: MIT
"""Weight versions: the weight columns of a Measurement Set saved before
snelkat first changes them (issue #536, research/weights-keep-536.md).

`apply` with `calwt`, `apply.reweight` and `data.write_weights` write WEIGHT,
SIGMA, WEIGHT_SPECTRUM or SIGMA_SPECTRUM of the input MS, as CASA's applycal,
statwt and initweights do. Before the first such write of a
`core_writeback.WriteBack` session, the weight columns the MS had when the
session opened are saved once as `<ms>.flagversions/weights.<name>` (default
`snel_original`, next to the flag versions), and kept: a later session never
replaces a version. `restore` writes a version back.

A version is a casacore table with the saved columns, of the MS's value type, fixed shape
(WEIGHT and SIGMA `[ncorr]`, the spectra `[nchan, ncorr]`, each a
TiledShapeStMan) and the MS's row count. It is written in row chunks under a
temporary name, read back and compared with what was written, fsynced, and
only then renamed, so a killed save leaves no version. CASA's `flagmanager`
lists only `FLAG_VERSION_LIST` and does not see these tables.
"""

import os
import shutil
from pathlib import Path

import numpy as np

from .. import core, core_ms, core_ms_write, legacy
from . import flagversions

COLUMNS = ("WEIGHT", "SIGMA", "WEIGHT_SPECTRUM", "SIGMA_SPECTRUM")
# The row column a spectrum column repeats over channels when it is absent.
ROW_OF = {"WEIGHT_SPECTRUM": "WEIGHT", "SIGMA_SPECTRUM": "SIGMA"}
PREFIX = "weights."
PARTIAL = flagversions.PARTIAL


def path(ms, name):
    """The directory of weight version `name` of `ms`; for the original
    weights the one saved under `rang_original` before the project's rename,
    when only that exists."""
    top, other = flagversions.root(ms), legacy.version_alias(name)
    own = top / f"{PREFIX}{name}"
    if other is not None and not (own / "table.dat").is_file():
        held = top / f"{PREFIX}{other}"
        if (held / "table.dat").is_file():
            return held
    return own


def exists(ms, name):
    """True when weight version `name` of `ms` is saved (complete)."""
    return (path(ms, name) / "table.dat").is_file()


def versions(ms):
    """Names of the saved weight versions of `ms`, sorted."""
    top = flagversions.root(ms)
    if not top.is_dir():
        return []
    return sorted(
        p.name[len(PREFIX) :]
        for p in top.iterdir()
        if p.name.startswith(PREFIX)
        and not p.name.endswith((PARTIAL, legacy.OLD_PARTIAL))
        and (p / "table.dat").is_file()
    )


def columns(ms, name):
    """The columns weight version `name` holds."""
    with core_ms.open_table(path(ms, name)) as t:
        return [c for c in COLUMNS if c in dict(t.columns)]


def _create(where, name, nrow, cells):
    descs, dminfo = [], {}
    for i, (col, (shape, dtype)) in enumerate(cells.items()):
        group = "Tiled" + "".join(p.capitalize() for p in col.lower().split("_"))
        descs.append(
            core_ms_write.makearrcoldesc(
                col,
                0.0,
                shape=list(shape),
                valuetype="double" if dtype == np.float64 else "float",
                datamanagertype="TiledShapeStMan",
                datamanagergroup=group,
            )
        )
        tile = [*list(shape)[::-1], max(1, min(nrow, 1024))]
        dminfo[f"*{i + 1}"] = {
            "TYPE": "TiledShapeStMan",
            "NAME": group,
            "SPEC": {"DEFAULTTILESHAPE": tile},
            "COLUMNS": [col],
        }
    args = [core_ms_write._column_args(c) for c in core_ms_write.maketabdesc(descs)]
    writer = core.extension().ms_create_table(
        str(where),
        (name, "", f"snelkat weight version : {name}"),
        args,
        core_ms_write._manager_args(dminfo),
        ("", "", ""),
        int(nrow),
        False,
        False,
    )
    if hasattr(writer, "set_sync"):
        writer.set_sync(False)  # fsynced once before the rename, as flag versions
    return core_ms_write.Table(where, _writer=writer)


def _spectrum_populated(ms, read_fn, name, nrow):
    from .. import core_writeback

    try:
        cell = core_ms.read_array(ms, read_fn, "DATA", 0, 1).shape[1:]
    except KeyError:
        # A weight-only callback need not provide DATA.
        rows = core_writeback._spectrum_sample_rows(nrow)
        shapes = {}
        for r in rows:
            v = core_ms.read_array(ms, read_fn, name, r, 1, allow_undefined=True)
            shapes[int(r)] = (
                None if v is None or (v.size <= 1 and v.ndim < 3) else v.shape[1:]
            )
        defined = {s for s in shapes.values() if s is not None}
        if not defined:
            return False
        if None in shapes.values() or len(defined) > 1:
            raise ValueError(
                f"{ms}: {name} is only partially defined or has varying cell shapes "
                "(issues #382, #585)"
            )
        return True
    return core_writeback.spectrum_populated(ms, read_fn, name, cell, nrows=nrow)


def save(ms, name, read, names, nrow, chunk_rows=1024):
    """Save the columns `names` of `ms` as weight version `name`, reading
    rows with `read(column, start, n)` (a `WriteBack` session's `read`, so
    its lock is kept), `chunk_rows` rows at a time. Refuses when the version
    exists. Returns the version's path."""
    ms = Path(ms)
    if exists(ms, name):
        raise ValueError(f"weight version {name!r} of {ms} exists")
    names = [c for c in COLUMNS if c in set(names)]
    if not names:
        raise ValueError(f"{ms} has none of the weight columns {COLUMNS}")
    if nrow < 1:
        raise ValueError(f"{ms} has no rows")
    names = [
        c for c in names if c not in ROW_OF or _spectrum_populated(ms, read, c, nrow)
    ]
    if not names:
        raise ValueError(f"{ms} has no populated weight columns among {COLUMNS}")
    first = {c: core_ms.read_array(ms, read, c, 0, 1) for c in names}
    # The MS's own value type (float32 as written by CASA and katdal; a
    # float64 column is kept as float64), so a restore gives back its bytes.
    cells = {
        c: (v.shape[1:], np.float64 if v.dtype == np.float64 else np.float32)
        for c, v in first.items()
    }
    top = flagversions.root(ms)
    top.mkdir(exist_ok=True)
    final = path(ms, name)
    partial = top / f"{PREFIX}{name}{PARTIAL}"
    shutil.rmtree(partial, ignore_errors=True)
    if final.exists():
        # A directory without a complete table: an interrupted rename or a
        # stray copy. Not ours to remove silently.
        raise ValueError(f"{final} exists but is not a complete weight version")
    t = _create(partial, name, nrow, cells)
    try:
        for start, n in flagversions.spans(nrow, chunk_rows):
            for c in names:
                values = core_ms.read_array(ms, read, c, start, n)
                shape, dtype = cells[c]
                if values.shape[1:] != shape:
                    raise ValueError(
                        f"{ms}: {c} rows {start}-{start + n - 1} have cells "
                        f"{values.shape[1:]}, row 0 has {shape}; a weight "
                        "version needs one shape"
                    )
                values = values.astype(dtype, copy=False)
                t.putcol(c, values, start)
                t.flush()
                back = core_ms.read_array(partial, t.getcol, c, start, n)
                if not np.array_equal(back, values, equal_nan=True):
                    raise RuntimeError(
                        f"weight version {name!r}: {c} rows {start}-{start + n - 1} "
                        "read back differently from what was written"
                    )
    except BaseException:
        t.close()
        shutil.rmtree(partial, ignore_errors=True)
        raise
    t.close()
    flagversions._fsync_tree(partial)
    os.replace(partial, final)
    flagversions._fsync_dir(top)
    return final


def load(ms, name, column, startrow=0, nrow=None):
    """Rows `startrow` onwards (all, or `nrow`) of `column` of weight
    version `name`."""
    with core_ms.open_table(path(ms, name)) as t:
        return t.getcol(column, startrow, nrow)


def restore(ms, name, chunk_rows=1024, table=None):
    """Write weight version `name` back into `ms`, `chunk_rows` rows at a
    time, each chunk flushed and read back. A spectrum column the MS has and
    the version lacks (added by snelkat after the save) gets the restored row
    column repeated over channels, as readers take it when absent. `table`
    is an open `core_ms_write.Table` of the MS (its lock is kept); without
    one the MS is opened for writing and closed. Returns
    `{"rows": n, "columns": [...], "spread": [...]}`."""
    if not exists(ms, name):
        raise ValueError(f"weight version {name!r} of {ms} does not exist")
    saved = columns(ms, name)
    with core_ms.open_table(path(ms, name)) as v:
        nrow = v.nrows
    own = table is None
    t = core_ms_write.open_table(ms, readonly=False) if own else table
    try:
        if t.nrows() != nrow:
            raise ValueError(
                f"weight version {name!r} has {nrow} rows, the MS {t.nrows()}"
            )
        have = set(t.colnames())
        spread = [
            c
            for c, r in ROW_OF.items()
            if c in have
            and c not in saved
            and r in saved
            and _spectrum_populated(ms, t.getcol, c, nrow)
        ]
        for start, n in flagversions.spans(nrow, chunk_rows):
            puts = {c: load(ms, name, c, start, n) for c in saved}
            for c in spread:
                row = puts[ROW_OF[c]]
                nchan = t.getcol(c, start, 1).shape[1]
                puts[c] = np.repeat(row[:, None, :], nchan, axis=1)
            for c, values in puts.items():
                old = t.getcol(c, start, 1)
                t.putcol(c, values.astype(old.dtype, copy=False), start)
            t.flush()
            for c, values in puts.items():
                back = t.getcol(c, start, n)
                if not np.array_equal(back, values.astype(back.dtype), equal_nan=True):
                    raise RuntimeError(
                        f"{c} rows {start}-{start + n - 1} of {ms} read back "
                        f"differently from weight version {name!r}"
                    )
    finally:
        if own:
            t.close()
    return {"rows": int(nrow), "columns": saved, "spread": spread}
