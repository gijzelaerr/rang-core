# SPDX-License-Identifier: MIT
"""MSv4 processing sets into the core's row layout (research/msv4-interop.md).

Opens an xradio processing set (an xarray DataTree, a Zarr store by default,
`schema_version` 4.x) and yields, per partition, row chunks in the layout
`snel.meerkat.MvfLoader` yields (the keys and dtypes of
`core_fetch.decode_slice`):

- `TIME`: MJD seconds, the MSv4 `time` (Unix seconds) plus 3506716800 s;
- `ANTENNA1`, `ANTENNA2`: int32 indices into the partition's
  `antenna_xds.antenna_name` (`Partition.antenna_names`);
- `FLAG_ROW`: the partition's `MSV2_FLAG_ROW` `(time, baseline_id)`, which
  snelkat's own converter (`snel.msv4_convert`) keeps, so a row flagged only
  by FLAG_ROW stays flagged as on the MSv2 path (issue #193); false on a
  store without it (MSv4 has no row flag). Neither xradio 1.3.1 nor
  xarray-ms 0.5.14 carries an MSv2 `FLAG_ROW` into the store (the note's
  M3, case c10), so OR `FLAG_ROW` into `FLAG` before converting with them;
- `DATA` complex64, `FLAG` bool, `WEIGHT_SPECTRUM` float32, each
  `(row, channel, corr)`, from the data group's correlated data and flag,
  and the partition's W (below); `UVW` float64 `(row, 3)`. A uint8 `FLAG` (xarray-ms writes one) is
  read as bool when every value read is 0 or 1, and refused otherwise (the
  note's section 9);
- `FIELD_NAME`, `SCAN_NAME`: the per-time names, per row.

Weights (research/msv4-weights.md, M5): every data group takes W, the MSv2
`WEIGHT_SPECTRUM` (else `WEIGHT` repeated), as snelkat's MSv2 path weights
every column with it. W is the one weight variable all groups name; where
they differ, only on an xradio partition with a `corrected` group, that
group's weight (xradio puts `1/SIGMA^2` in the base group's when the MS has
`CORRECTED_DATA`); otherwise refused when read. Sigma is the
`SIGMA_SPECTRUM` variable (xarray-ms keeps one; xradio none, refused).

Rows are time-major in `baseline_id` order. A `(time, baseline)` cell whose
`UVW` and `VISIBILITY` are all NaN is a pad (xradio and xarray-ms fill
missing MSv2 rows so; their `FLAG` pads differ) and is dropped. Channels and
correlations are in the store's order (xradio sorts channels by frequency).

`flag(store, config)` runs the flag stage on a store and writes `FLAG` back
into it (research/msv4-flag-write.md): the stage's chunk tasks
(`core_tasks.plan_flag`, `core_tasks.run`, any executor) over each
partition's rows, then one writer that changes only the flag variable's
values. It keeps no flag versions: flag a copy of a store you want to keep,
or use `snel flag CONFIG STORE` (research/msv4-cli.md), which keeps a
run directory, flag versions and a journal (`snel.msv4_flags`).

The schema is read as is; no telescope is assumed. xarray, zarr 3 and
numcodecs come from the optional `[msv4]` extra and are imported only when a
store is opened.
"""

import hashlib
import re
import time as _time
from pathlib import Path

import numpy as np

UNIX_TO_MJD_SECONDS = 3506716800.0
GRID = ("time", "baseline_id", "frequency", "polarization")
DTYPES = {
    "correlated_data": (np.dtype("complex64"),),
    "flag": (np.dtype("bool"), np.dtype("uint8")),
    "weight": (np.dtype("float32"),),
    "uvw": (np.dtype("float64"),),
}
CORR_CODES = {"RR": 5, "RL": 6, "LR": 7, "LL": 8, "XX": 9, "XY": 10, "YX": 11, "YY": 12}
# `flag.column` to the data group it reads (research/msv4-flag-write.md 3).
COLUMN_GROUPS = {"DATA": "base", "CORRECTED_DATA": "corrected", "MODEL_DATA": "model"}
# snelkat's converter keeps the MSv2 FLAG_ROW under this name (issue #193).
FLAG_ROW_VARIABLE = "MSV2_FLAG_ROW"


def is_store(path):
    """True when `path` is a zarr directory (`zarr.json` or `.zgroup`) and
    not a casacore table (`table.dat`): the stores `snel` takes."""
    path = Path(path)
    if not path.is_dir() or (path / "table.dat").exists():
        return False
    return (path / "zarr.json").is_file() or (path / ".zgroup").is_file()


def has_msv4():
    """True when the `[msv4]` extra is installed."""
    try:
        import xarray  # noqa: F401
        import zarr  # noqa: F401
    except ImportError:
        return False
    return True


def open_processing_set(source):
    """A `ProcessingSet` from a store path or an opened `xarray.DataTree`."""
    if isinstance(source, (str, Path)):
        if not has_msv4():
            raise ImportError(
                "snel.msv4 needs the extra: pip install 'snelkat[msv4]' (Python 3.11+)"
            )
        import xarray

        tree = xarray.open_datatree(str(source), engine="zarr", chunks=None)
        return ProcessingSet(tree, str(source))
    return ProcessingSet(source, getattr(source, "name", None))


def _schema_major(attrs):
    version = str(attrs.get("schema_version", ""))
    return version.split(".")[0] if version else ""


class ProcessingSet:
    """The partitions of a processing set; `refused` names those not read."""

    def __init__(self, tree, source=None):
        self.tree = tree
        self.source = source
        self.names = []
        self.refused = {}
        for name, node in tree.children.items():
            attrs = node.attrs
            if "data_groups" not in attrs:
                continue
            major = _schema_major(attrs)
            if major != "4":
                self.refused[name] = f"schema_version {attrs.get('schema_version')!r}"
            elif attrs.get("type") != "visibility":
                self.refused[name] = f"type {attrs.get('type')!r}, not visibility"
            else:
                self.names.append(name)

    def partition(self, name, data_group="base"):
        if name in self.refused:
            raise ValueError(f"{name}: {self.refused[name]}")
        return Partition(self.tree[name], name, data_group)

    def partitions(self, data_group="base"):
        return [self.partition(name, data_group) for name in self.names]


class Partition:
    """One MSv4 of a processing set: its grid and its rows."""

    def __init__(self, node, name, data_group="base"):
        self.name = name
        self.node = node
        ds = node.ds
        groups = node.attrs["data_groups"]
        if data_group not in groups:
            raise ValueError(f"{name}: no data group {data_group!r} in {list(groups)}")
        group = groups[data_group]
        self.data_group = data_group
        self.variables = {}
        for role, dtypes in DTYPES.items():
            var = group.get(role)
            if var is None or var not in ds:
                raise ValueError(f"{name}: data group {data_group!r} has no {role}")
            array = ds[var]
            want = GRID if role != "uvw" else ("time", "baseline_id", "uvw_label")
            if tuple(array.dims) != want:
                raise ValueError(
                    f"{name}: {var} has dimensions {array.dims}, not {want}"
                )
            if array.dtype not in dtypes:
                want_dtype = " or ".join(str(d) for d in dtypes)
                raise ValueError(f"{name}: {var} is {array.dtype}, not {want_dtype}")
            self.variables[role] = var
        self.ds = ds
        self.time_unix = np.asarray(ds["time"].values, np.float64)
        self.time = self.time_unix + UNIX_TO_MJD_SECONDS
        self.frequency = np.asarray(ds["frequency"].values, np.float64)
        self.polarization = tuple(str(p) for p in ds["polarization"].values)
        names = [str(a) for a in node["antenna_xds"].ds["antenna_name"].values]
        self.antenna_names = names
        index = {a: i for i, a in enumerate(names)}
        n1 = [str(a) for a in ds["baseline_antenna1_name"].values]
        n2 = [str(a) for a in ds["baseline_antenna2_name"].values]
        try:
            self.antenna1 = np.asarray([index[a] for a in n1], np.int32)
            self.antenna2 = np.asarray([index[a] for a in n2], np.int32)
        except KeyError as exc:
            raise ValueError(
                f"{name}: baseline antenna {exc} not in antenna_xds"
            ) from exc
        self.field_name = self._per_time("field_name")
        self.scan_name = self._per_time("scan_name")
        self._weights_rule(node, groups)

    def _weights_rule(self, node, groups):
        """W and sigma of the partition (research/msv4-weights.md section 3):
        `weight_variable`, `sigma_variable` (None when refused, the reason in
        `weight_refusal`, `sigma_refusal`)."""
        names = {g: groups[g].get("weight") for g in groups}
        used = sorted({v for v in names.values() if v is not None})
        writer = (node.attrs.get("creator") or {}).get("software_name")
        self.weight_variable, self.weight_refusal = None, None
        if len(used) == 1:
            self.weight_variable = used[0]
        elif writer == "xradio" and names.get("corrected") in self.ds:
            self.weight_variable = names["corrected"]
        else:
            self.weight_refusal = (
                f"{self.name}: data groups name weights {names} (writer "
                f"{writer!r}); W is known only when they name one, or for an "
                "xradio partition with a 'corrected' group "
                "(research/msv4-weights.md)"
            )
        if self.weight_variable is not None:
            var = self.ds[self.weight_variable]
            if tuple(var.dims) != GRID or var.dtype != np.float32:
                self.weight_refusal = (
                    f"{self.name}: {self.weight_variable} is {var.dtype} over "
                    f"{var.dims}, not float32 over {GRID}"
                )
                self.weight_variable = None
        self.sigma_variable, self.sigma_refusal = None, None
        sigma = self.ds.get("SIGMA_SPECTRUM")
        if sigma is None:
            self.sigma_refusal = (
                f"{self.name}: the store keeps no sigma (no SIGMA_SPECTRUM; "
                f"writer {writer!r}); a weight from sigma cannot be read "
                "(research/msv4-weights.md)"
            )
        elif tuple(sigma.dims) != GRID or sigma.dtype != np.float32:
            self.sigma_refusal = (
                f"{self.name}: SIGMA_SPECTRUM is {sigma.dtype} over {sigma.dims}, "
                f"not float32 over {GRID}"
            )
        else:
            self.sigma_variable = "SIGMA_SPECTRUM"

    def _weight(self):
        if self.weight_variable is None:
            raise ValueError(self.weight_refusal)
        return self.weight_variable

    def _sigma(self):
        if self.sigma_variable is None:
            raise ValueError(self.sigma_refusal)
        return self.sigma_variable

    def _per_time(self, coord):
        if coord not in self.ds.coords:
            return np.full(len(self.time), "", dtype=object)
        return np.asarray([str(v) for v in self.ds[coord].values], dtype=object)

    @property
    def flag_row_variable(self):
        """`MSV2_FLAG_ROW` when the store has it as a bool `(time,
        baseline_id)` variable (snelkat's converter writes one), else None
        (issue #193)."""
        array = self.ds.get(FLAG_ROW_VARIABLE)
        if (
            array is None
            or tuple(array.dims) != ("time", "baseline_id")
            or array.dtype != np.bool_
        ):
            return None
        return FLAG_ROW_VARIABLE

    def flag_row(self, start=0, stop=None):
        """The row flags of times `start` to `stop` as `(time, baseline)`:
        `MSV2_FLAG_ROW`, or all false without it."""
        stop = len(self.time) if stop is None else stop
        var = self.flag_row_variable
        if var is None:
            return np.zeros((stop - start, len(self.antenna1)), bool)
        return np.asarray(self.ds[var].isel(time=slice(start, stop)).values, bool)

    def _flag_as_bool(self, flag):
        """A uint8 `FLAG` as bool, refused unless every value is 0 or 1."""
        if flag.dtype == np.bool_:
            return flag
        bad = flag > 1
        if bad.any():
            values = np.unique(flag[bad])[:8].tolist()
            raise ValueError(
                f"{self.name}: {self.variables['flag']} is uint8 with values "
                f"{values} other than 0 and 1"
            )
        return flag != 0

    @property
    def nbaseline(self):
        return len(self.antenna1)

    def cells(self):
        """(time index, baseline index) of every row `rows()` yields, in its
        order (pads dropped by the same rule): UVW first, VISIBILITY only at
        the times where some cell's UVW is all NaN."""
        if getattr(self, "_cells", None) is None:
            uvw = np.asarray(self.ds[self.variables["uvw"]].values)
            pad = np.isnan(uvw).all(axis=2)
            vis = self.ds[self.variables["correlated_data"]]
            for t in np.flatnonzero(pad.any(axis=1)):
                v = np.asarray(vis.isel(time=int(t)).values)
                pad[t] &= np.isnan(v).reshape(v.shape[0], -1).all(axis=1)
            ti, bi = np.nonzero(~pad)
            self._cells = (ti.astype(np.int64), bi.astype(np.int64))
        return self._cells

    def metadata(self):
        """The flag kernel's metadata from the store: antenna positions in
        `antenna_names` order, channel frequencies and widths, correlation
        codes. Refused (ValueError) when the store lacks one."""
        ant = self.node["antenna_xds"].ds
        if "ANTENNA_POSITION" not in ant:
            raise ValueError(f"{self.name}: antenna_xds has no ANTENNA_POSITION")
        pos = np.asarray(
            ant["ANTENNA_POSITION"].transpose("antenna_name", ...).values, np.float64
        )
        width = self.ds["frequency"].attrs.get("channel_width")
        if isinstance(width, dict):
            width = width.get("data")
        if width is None:
            raise ValueError(f"{self.name}: frequency has no channel_width")
        width = np.broadcast_to(
            np.asarray(width, np.float64), self.frequency.shape
        ).astype(np.float64)
        unknown = [p for p in self.polarization if p not in CORR_CODES]
        if unknown:
            raise ValueError(f"{self.name}: polarization {unknown} has no MSv2 code")
        corr = np.asarray([CORR_CODES[p] for p in self.polarization], np.int32)
        return {
            "antenna_position": pos,
            "chan_freq": np.asarray(self.frequency, np.float64),
            "chan_width": width,
            "corr_type": corr,
        }

    def chunks(self, time_rows=None):
        """Row chunks of `time_rows` times each (all times by default)."""
        ntime = len(self.time)
        step = ntime if not time_rows else int(time_rows)
        for start in range(0, ntime, max(step, 1)):
            yield self.rows(start, min(start + step, ntime))

    def rows(self, start=0, stop=None):
        """The rows of times `start` to `stop` (exclusive), pads dropped; the
        dict also holds `PADS`, the number of pad cells dropped."""
        stop = len(self.time) if stop is None else stop
        part = self.ds.isel(time=slice(start, stop))
        values = {
            role: np.asarray(part[var].values)
            for role, var in self.variables.items()
            if role != "weight"
        }
        values["weight"] = np.asarray(part[self._weight()].values)
        values["flag"] = self._flag_as_bool(values["flag"])
        vis = values["correlated_data"]
        ntime, nbl, nchan, ncorr = vis.shape
        uvw = values["uvw"].reshape(ntime * nbl, 3)
        vis = vis.reshape(ntime * nbl, nchan, ncorr)
        # np.isnan of a complex value: either part NaN (the pads are nan+0j).
        pad = np.isnan(uvw).all(axis=1) & np.isnan(vis).reshape(ntime * nbl, -1).all(
            axis=1
        )
        keep = ~pad
        time = np.repeat(self.time[start:stop], nbl)
        out = {
            "ANTENNA1": np.tile(self.antenna1, ntime)[keep],
            "ANTENNA2": np.tile(self.antenna2, ntime)[keep],
            "TIME": time[keep],
            "FLAG_ROW": self.flag_row(start, stop).reshape(ntime * nbl)[keep],
            "DATA": vis[keep],
            "FLAG": values["flag"].reshape(ntime * nbl, nchan, ncorr)[keep],
            "WEIGHT_SPECTRUM": values["weight"].reshape(ntime * nbl, nchan, ncorr)[
                keep
            ],
            "UVW": uvw[keep],
            "FIELD_NAME": np.repeat(self.field_name[start:stop], nbl)[keep],
            "SCAN_NAME": np.repeat(self.scan_name[start:stop], nbl)[keep],
            "PADS": int(pad.sum()),
        }
        return out


# -- the flag stage on a store (research/msv4-flag-write.md) -----------------------


class RowSource:
    """A chunk task's reader of one partition: `getcol_rows(name, rows,
    chans)` for the rows `Partition.rows()` yields (indices in its order).
    `DATA`, `CORRECTED_DATA` and `MODEL_DATA` read the data group's
    correlated data, `FLAG` its flag (bool; uint8 under the M1 rule),
    `WEIGHT_SPECTRUM` the partition's W, `SIGMA_SPECTRUM` its sigma and
    `FLAG_ROW` its `MSV2_FLAG_ROW` or false (issue #193;
    research/msv4-weights.md); `WEIGHT` and `SIGMA` are
    refused (the spectral variables stand for them on a store). `cells`
    gives the rows of another group's partition (`StoreSource`: every group
    takes the base group's rows)."""

    def __init__(self, partition, cells=None):
        self.partition = partition
        self.ti, self.bi = partition.cells() if cells is None else cells

    def getcol_rows(self, name, rows, chans=None):
        part = self.partition
        rows = np.asarray(rows, np.int64)
        if name == "FLAG_ROW" and part.flag_row_variable is None:
            return np.zeros(len(rows), bool)
        if name == "FLAG_ROW":
            var = part.flag_row_variable
        elif name in COLUMN_GROUPS:
            var = part.variables["correlated_data"]
        elif name == "FLAG":
            var = part.variables["flag"]
        elif name == "WEIGHT_SPECTRUM":
            var = part._weight()
        elif name == "SIGMA_SPECTRUM":
            var = part._sigma()
        elif name in ("WEIGHT", "SIGMA"):
            raise ValueError(
                f"{part.name}: a store has no per-row {name}; read "
                f"{name}_SPECTRUM (research/msv4-weights.md)"
            )
        else:
            raise ValueError(f"{part.name}: the MSv4 row source has no column {name}")
        ti, bi = self.ti[rows], self.bi[rows]
        t0, t1 = int(ti.min()), int(ti.max()) + 1
        b0, b1 = int(bi.min()), int(bi.max()) + 1
        present = np.zeros(b1 - b0, bool)
        present[bi - b0] = True
        if present.all():
            bsel = slice(b0, b1)
            bidx = bi - b0
        else:
            ub = np.flatnonzero(present)
            remap = np.empty(b1 - b0, np.intp)
            remap[ub] = np.arange(len(ub))
            bsel = ub + b0
            bidx = remap[bi - b0]
        array = part.ds[var]
        sel = {"time": slice(t0, t1), "baseline_id": bsel}
        if chans is not None and "frequency" in array.dims:
            sel["frequency"] = chans
        block = np.asarray(array.isel(sel).values)
        if name == "FLAG":
            block = part._flag_as_bool(block)
        out = block[ti - t0, bidx]
        return np.ascontiguousarray(out)


def row_source(store, partition, data_group="base"):
    """The `RowSource` of `partition` in the store at `store` (a worker's);
    with `partition` None the `StoreSource` of every partition (calibrate's
    chunk tasks, research/msv4-calibrate.md)."""
    if partition is None:
        return StoreSource(store)
    return RowSource(open_processing_set(store).partition(partition, data_group))


# -- calibrate on a store (research/msv4-calibrate.md) -----------------------------

CALIBRATE_POLARIZATION = ("XX", "XY", "YX", "YY")


class StoreSource:
    """The rows of every partition of a store as one table: partitions in
    `ProcessingSet.names` order, each in `Partition.rows()` order (pads
    dropped). `getcol_rows(name, rows, chans)` reads any rows: `DATA` from
    the base data group, `MODEL_DATA` and `CORRECTED_DATA` from the `model`
    and `corrected` groups (per column, research/msv4-calibrate.md section
    3), `FLAG`, `WEIGHT_SPECTRUM` (W) and `SIGMA_SPECTRUM` from the base
    group, `FLAG_ROW` the base group's `MSV2_FLAG_ROW` or false (issue
    #193)."""

    def __init__(self, store):
        if isinstance(store, ProcessingSet):
            self.ps = store
        else:
            self.ps = open_processing_set(store)
        if self.ps.refused:
            raise ValueError(f"{self.ps.source}: partitions refused: {self.ps.refused}")
        self.names = list(self.ps.names)
        self.base = [self.ps.partition(n) for n in self.names]
        self.cells = [p.cells() for p in self.base]
        sizes = [len(c[0]) for c in self.cells]
        self.offsets = np.concatenate([[0], np.cumsum(sizes)]).astype(np.int64)
        self._sources = {}

    @property
    def nrows(self):
        return int(self.offsets[-1])

    def source(self, k, group="base"):
        """The `RowSource` of partition `k` in data group `group`."""
        key = (k, group)
        if key not in self._sources:
            if group == "base":
                part = self.base[k]
            else:
                part = self.ps.partition(self.names[k], group)
            self._sources[key] = RowSource(part, self.cells[k])
        return self._sources[key]

    def getcol(self, name, start, n):
        """Rows `start` to `start + n` (the apply tasks' reader)."""
        return self.getcol_rows(name, np.arange(int(start), int(start) + int(n)))

    def getcol_rows(self, name, rows, chans=None):
        rows = np.asarray(rows, np.int64)
        if not len(rows):
            raise ValueError("no rows")
        if rows.min() < 0 or rows.max() >= self.nrows:
            raise IndexError(f"rows outside 0..{self.nrows - 1}")
        group = COLUMN_GROUPS.get(name, "base")
        which = np.searchsorted(self.offsets, rows, side="right") - 1
        if name in ("ANTENNA1", "ANTENNA2"):
            out = np.empty(len(rows), np.int32)
            for k in np.unique(which):
                sel = np.flatnonzero(which == k)
                part = self.base[int(k)]
                ants = part.antenna1 if name == "ANTENNA1" else part.antenna2
                out[sel] = ants[self.cells[int(k)][1][rows[sel] - self.offsets[k]]]
            return out
        out = None
        for k in np.unique(which):
            sel = np.flatnonzero(which == k)
            values = self.source(int(k), group).getcol_rows(
                name, rows[sel] - self.offsets[k], chans
            )
            if out is None:
                out = np.empty((len(rows), *values.shape[1:]), values.dtype)
            out[sel] = values
        return out

    def close(self):
        self._sources.clear()


def _scan_number(part, scan):
    try:
        return int(str(scan))
    except ValueError:
        raise ValueError(
            f"{part.name}: scan name {scan!r} is not an integer; calibrate on a "
            "store takes integer scan names (research/msv4-calibrate.md)"
        ) from None


def _store_rows(source):
    """The field list, field map, stored field names, {stored name: id} and
    per row `ANTENNA1`, `ANTENNA2`, `TIME`, `FIELD_ID`, `SCAN_NUMBER`,
    `DATA_DESC_ID` of a `StoreSource` (calibrate_info's rule, shared with
    the image stage, research/msv4-image.md section 3)."""
    parts = source.base
    fmap = field_map(parts)
    stored = []
    for part in parts:
        for f in part.field_name:
            if str(f) not in stored:
                stored.append(str(f))
    fmap = {s: fmap.get(s, (s, None)) for s in stored}
    if all(fid is not None for _, fid in fmap.values()):
        fields = [""] * (max(fid for _, fid in fmap.values()) + 1)
        for name, fid in fmap.values():
            fields[fid] = name
        ids = {s: fid for s, (_, fid) in fmap.items()}
    else:
        fields = []
        for s in stored:
            if fmap[s][0] not in fields:
                fields.append(fmap[s][0])
        ids = {s: fields.index(fmap[s][0]) for s in stored}
    columns = {
        k: [] for k in ("ANTENNA1", "ANTENNA2", "TIME", "FIELD_ID", "SCAN_NUMBER")
    }
    for part, (ti, bi) in zip(parts, source.cells):
        columns["ANTENNA1"].append(part.antenna1[bi])
        columns["ANTENNA2"].append(part.antenna2[bi])
        columns["TIME"].append(part.time[ti])
        fid = np.asarray([ids[str(f)] for f in part.field_name], np.int32)
        columns["FIELD_ID"].append(fid[ti])
        scans = np.asarray([_scan_number(part, s) for s in part.scan_name], np.int32)
        columns["SCAN_NUMBER"].append(scans[ti])
    rows = {k: np.concatenate(v) for k, v in columns.items()}
    rows["ANTENNA1"] = rows["ANTENNA1"].astype(np.int32)
    rows["ANTENNA2"] = rows["ANTENNA2"].astype(np.int32)
    rows["TIME"] = rows["TIME"].astype(np.float64)
    rows["DATA_DESC_ID"] = np.zeros(len(rows["TIME"]), np.int32)
    return fields, fmap, stored, ids, rows


def calibrate_info(store, config):
    """`inspect_ms`'s info for calibrate on a store
    (research/msv4-calibrate.md section 3): one window and correlation
    setup over every partition, W readable (unless `data.weights:
    uniform`), the model column's data group present; per row `ANTENNA1`,
    `ANTENNA2`, `TIME`, `FIELD_ID` (the MSv2 id where `field_map` gives
    one for every field, else the index of first appearance),
    `DATA_DESC_ID` 0 and `SCAN_NUMBER`. `field_aliases` maps a stored
    name that is not the MSv2 name (xradio's `<name>_<id>`) to its id.
    Raises ValueError for what a store cannot take."""
    source = StoreSource(store)
    parts, names = source.base, source.names
    if not names:
        raise ValueError(f"{store}: no visibility partition")
    first = parts[0]
    for part in parts:
        if part.polarization != CALIBRATE_POLARIZATION:
            raise ValueError(
                f"{part.name}: polarizations {list(part.polarization)}; calibrate "
                f"takes {list(CALIBRATE_POLARIZATION)}"
            )
        if part.antenna_names != first.antenna_names:
            raise ValueError(f"{part.name}: antenna names differ from {first.name}'s")
        if not np.array_equal(part.frequency, first.frequency):
            raise ValueError(
                f"{store}: partitions {first.name} and {part.name} have different "
                f"frequencies ({len(first.frequency)} and {len(part.frequency)} "
                "channels); calibrate takes one spectral window, as the MSv2 path "
                "(split one window out first)"
            )
        if config["data"]["weights"] != "uniform" and part.weight_variable is None:
            raise ValueError(part.weight_refusal)
    model = config["calibrate"]["model"]
    if model["source"] == "column":
        column = model["column"]
        if column not in COLUMN_GROUPS or column == "DATA":
            raise ValueError(
                f"calibrate.model.column {column!r}: a store takes MODEL_DATA or "
                "CORRECTED_DATA"
            )
        for n in names:
            source.ps.partition(n, COLUMN_GROUPS[column])  # refused when absent
    fields, fmap, stored, ids, rows = _store_rows(source)
    meta = first.metadata()
    return {
        "kind": "msv4",
        "ms": Path(store),
        "nrows": source.nrows,
        "cell": (len(first.frequency), len(first.polarization)),
        "ddid": 0,
        "ddids": [0],
        "chan_freq": meta["chan_freq"],
        "chan_width": meta["chan_width"],
        "corr_type": meta["corr_type"],
        "antenna_position": meta["antenna_position"],
        "antennas": list(first.antenna_names),
        "fields": fields,
        "field_aliases": {s: ids[s] for s in stored if s != fmap[s][0]},
        "field_ids_in_use": sorted({int(v) for v in np.unique(rows["FIELD_ID"])}),
        "scans": sorted({int(v) for v in np.unique(rows["SCAN_NUMBER"])}),
        "weight_spectrum": True,
        "telescope": telescope(source.ps),
        "partitions": names,
        "rows": rows,
    }


# -- image on a store (research/msv4-image.md) -------------------------------------

_DTYPE_CODES = {
    np.dtype("int32"): "i4",
    np.dtype("float64"): "f8",
    np.dtype("float32"): "f4",
    np.dtype("complex64"): "c8",
    np.dtype("bool"): "b1",
}
IMAGE_COLUMNS = ("DATA", "CORRECTED_DATA", "MODEL_DATA")
_ROW_COLUMNS = (
    "FIELD_ID",
    "SCAN_NUMBER",
    "DATA_DESC_ID",
    "ANTENNA1",
    "ANTENNA2",
    "TIME",
    "UVW",
    "FLAG",
    "FLAG_ROW",
)


def _one_setup(source, weights=True):
    """calibrate_info's checks over every partition: XX, XY, YX, YY, equal
    antenna names, one window; W readable when `weights`."""
    parts = source.base
    first = parts[0]
    for part in parts:
        if part.polarization != CALIBRATE_POLARIZATION:
            raise ValueError(
                f"{part.name}: polarizations {list(part.polarization)}; a store "
                f"takes {list(CALIBRATE_POLARIZATION)}"
            )
        if part.antenna_names != first.antenna_names:
            raise ValueError(f"{part.name}: antenna names differ from {first.name}'s")
        if not np.array_equal(part.frequency, first.frequency):
            raise ValueError(
                f"{source.ps.source}: partitions {first.name} and {part.name} have "
                f"different frequencies ({len(first.frequency)} and "
                f"{len(part.frequency)} channels); a store is imaged in one spectral "
                "window, as the MSv2 path (split one window out first)"
            )
        if weights and part.weight_variable is None:
            raise ValueError(part.weight_refusal)


def store_columns(source):
    """The MSv2 data columns a store holds: DATA, and CORRECTED_DATA and
    MODEL_DATA where every partition has the `corrected` and `model` group."""
    out = ["DATA"]
    for column in ("CORRECTED_DATA", "MODEL_DATA"):
        group = COLUMN_GROUPS[column]
        if all(group in source.ps.tree[n].attrs["data_groups"] for n in source.names):
            out.append(column)
    return out


def image_info(store, config):
    """What the image stage needs of a store (research/msv4-image.md
    section 3): calibrate_info's field list, rows and band, and the columns
    the store holds; refused (ValueError) as calibrate_info refuses."""
    source = StoreSource(store)
    if not source.names:
        raise ValueError(f"{store}: no visibility partition")
    _one_setup(source, weights=config["data"]["weights"] != "uniform")
    fields, fmap, stored, ids, rows = _store_rows(source)
    first = source.base[0]
    meta = first.metadata()
    return {
        "kind": "msv4",
        "ms": Path(store),
        "nrows": source.nrows,
        "cell": (len(first.frequency), len(first.polarization)),
        "ddid": 0,
        "ddids": [0],
        "chan_freq": meta["chan_freq"],
        "chan_width": meta["chan_width"],
        "corr_type": meta["corr_type"],
        "antenna_position": meta["antenna_position"],
        "antennas": list(first.antenna_names),
        "fields": fields,
        "field_aliases": {s: ids[s] for s in stored if s != fmap[s][0]},
        "field_ids_in_use": sorted({int(v) for v in np.unique(rows["FIELD_ID"])}),
        "scans": sorted({int(v) for v in np.unique(rows["SCAN_NUMBER"])}),
        "weight_spectrum": True,
        "telescope": telescope(source.ps),
        "partitions": list(source.names),
        "columns": store_columns(source),
        "rows": rows,
    }


class ImageSource:
    """GeMClean's input from a store (research/msv4-image.md section 3), the
    object `snel._core.gemclean_main_source` reads: the rows of
    `StoreSource` (partitions in order, pads dropped) as an MS main table
    (`nrows`, `has_column`, `read(name, start, count)` -> (dtype code, the
    cells' bytes in row order)) and the band (`band(ddid)`, `nfields`,
    `phase_dir(field)`). FIELD_ID and SCAN_NUMBER are calibrate_info's;
    DATA, CORRECTED_DATA and MODEL_DATA read the base, corrected and model
    groups' correlated data; FLAG, WEIGHT_SPECTRUM (W) and UVW the base
    group's; FLAG_ROW its `MSV2_FLAG_ROW` or false (issue #193). The heavy variables are decoded per zarr
    time chunk, each chunk once while the reads move forward; `seconds`,
    `calls` and `decoded` count the reads.

    `weight_variable` and `data_groups` replace W and a column's group
    (the note's teeth, I6); None keeps the rule."""

    def __init__(self, store, weight_variable=None, data_groups=None):
        self.source = StoreSource(store)
        if not self.source.names:
            raise ValueError(f"{store}: no visibility partition")
        _one_setup(self.source, weights=False)
        self.fields, _, _, self.ids, self.rows = _store_rows(self.source)
        meta = self.source.base[0].metadata()
        self.freq = [float(f) for f in meta["chan_freq"]]
        self.width = [float(w) for w in meta["chan_width"]]
        self.corr = [int(c) for c in meta["corr_type"]]
        self.columns = store_columns(self.source)
        self.groups = dict(COLUMN_GROUPS)
        self.groups.update(data_groups or {})
        self.weight_override = weight_variable
        self.seconds = 0.0
        self.calls = 0
        self.decoded = 0
        self._blocks = {}

    def nrows(self):
        return self.source.nrows

    def nfields(self):
        return len(self.fields)

    def band(self, ddid):
        if int(ddid) != 0:
            raise ValueError(f"data description {ddid}: a store has one (0)")
        return self.freq, self.width, self.corr

    def phase_dir(self, field):
        """FIELD_PHASE_CENTER_DIRECTION of `field` (radians), from the first
        partition holding it."""
        field = int(field)
        for part in self.source.base:
            for stored in dict.fromkeys(str(f) for f in part.field_name):
                if self.ids.get(stored) != field:
                    continue
                group = part.node.attrs["data_groups"]["base"]
                # xarray-ms names the node from the root, xradio from the partition.
                name = group.get("field_and_source", "field_and_source_base_xds")
                var = part.node[name.rsplit("/", 1)[-1]].ds[
                    "FIELD_PHASE_CENTER_DIRECTION"
                ]
                units = var.attrs.get("units")
                if units not in ("rad", ["rad", "rad"]):
                    raise ValueError(f"{part.name}: phase centre in {units!r}, not rad")
                if tuple(var.dims) != ("field_name", "sky_dir_label"):
                    raise ValueError(
                        f"{part.name}: FIELD_PHASE_CENTER_DIRECTION over {var.dims}; "
                        "a moving phase centre is not read"
                    )
                value = np.asarray(var.sel(field_name=stored).values, np.float64)
                return float(value[0]), float(value[1])
        raise ValueError(f"field {field} has no rows in the store")

    def has_column(self, name):
        if name in IMAGE_COLUMNS:
            return name in self.columns
        if name == "WEIGHT_SPECTRUM":
            return self.weight_override is not None or all(
                p.weight_variable is not None for p in self.source.base
            )
        return name in _ROW_COLUMNS

    def read(self, name, start, count):
        started = _time.perf_counter()
        try:
            values = np.ascontiguousarray(self._read(str(name), int(start), int(count)))
        finally:
            self.seconds += _time.perf_counter() - started
            self.calls += 1
        return _DTYPE_CODES[values.dtype], values.tobytes()

    def _read(self, name, start, n):
        if start < 0 or n < 0 or start + n > self.nrows():
            raise IndexError(f"rows {start}..{start + n} outside 0..{self.nrows()}")
        if name in self.rows:
            return self.rows[name][start : start + n]
        if name == "FLAG_ROW" and all(
            p.flag_row_variable is None for p in self.source.base
        ):
            return np.zeros(n, bool)
        rows = np.arange(start, start + n, dtype=np.int64)
        offsets = self.source.offsets
        which = np.searchsorted(offsets, rows, side="right") - 1
        out = None
        for k in np.unique(which):
            sel = np.flatnonzero(which == k)
            values = self._partition(int(k), name, rows[sel] - offsets[k])
            if out is None:
                out = np.empty((n, *values.shape[1:]), values.dtype)
            out[sel] = values
        return out

    def _variable(self, k, name):
        """(partition, variable) of column `name` in partition `k`."""
        base = self.source.base[k]
        if name in IMAGE_COLUMNS:
            if name not in self.columns:
                raise ValueError(f"{self.source.ps.source}: the store has no {name}")
            group = self.groups[name]
            if group == "base":
                return base, base.variables["correlated_data"]
            part = self.source.ps.partition(self.source.names[k], group)
            return part, part.variables["correlated_data"]
        if name == "FLAG":
            return base, base.variables["flag"]
        if name == "FLAG_ROW":
            return base, base.flag_row_variable
        if name == "UVW":
            return base, base.variables["uvw"]
        if name == "WEIGHT_SPECTRUM":
            return base, self.weight_override or base._weight()
        if name == "WEIGHT" and base.weight_variable is None:
            raise ValueError(base.weight_refusal)
        if name in ("WEIGHT", "SIGMA"):
            raise ValueError(
                f"{base.name}: a store has no per-row {name}; read {name}_SPECTRUM "
                "(research/msv4-weights.md)"
            )
        raise ValueError(f"{base.name}: the store source has no column {name}")

    def _partition(self, k, name, local):
        part, var = self._variable(k, name)
        if var is None:  # FLAG_ROW of a partition without MSV2_FLAG_ROW
            return np.zeros(len(local), bool)
        ti, bi = self.source.cells[k]
        ti, bi = ti[local], bi[local]
        array = part.ds[var]
        ntime = int(array.shape[0])
        chunks = array.encoding.get("chunks") or array.shape
        step = int(chunks[0]) or ntime
        out = None
        for c in np.unique(ti // step):
            sel = np.flatnonzero(ti // step == c)
            block = self._block(k, part, var, int(c), step, ntime, name == "FLAG")
            values = block[ti[sel] - int(c) * step, bi[sel]]
            if out is None:
                out = np.empty((len(local), *values.shape[1:]), values.dtype)
            out[sel] = values
        return out

    def _block(self, k, part, var, c, step, ntime, flag):
        key = (k, part.data_group, var)
        held = self._blocks.get(key)
        if held is None or held[0] != c:
            t0, t1 = c * step, min((c + 1) * step, ntime)
            block = np.asarray(part.ds[var].isel(time=slice(t0, t1)).values)
            if flag:
                block = part._flag_as_bool(block)
            self._blocks[key] = held = (c, block)
            self.decoded += 1
        return held[1]


def _strategy(config, config_path):
    from . import core_flag

    value = config["flag"]["strategy"]
    if value is None:
        raise ValueError("flag.strategy is required")
    if isinstance(value, dict):
        raise ValueError(  # noqa: TRY004 (prepare_flag reports ValueError)
            "flag.strategy as a map (issue #199): Measurement Sets only, not an "
            "MSv4 store; flag each field set with its own run"
        )
    from . import strategies

    if strategies.is_name(value):  # issue #197
        path = strategies.path(value)
    else:
        path = Path(value).expanduser()
        if not path.is_absolute() and config_path is not None:
            path = Path(config_path).resolve().parent / path
    if not path.is_file():
        raise ValueError(f"flag.strategy: {path} not found")
    text = path.read_text(encoding="utf-8-sig")
    core_flag.parse_strategy(text)  # refused here, not in a worker
    return path, text


# xradio 1.3.1 names a field `<MSv2 name>_<FIELD_ID>` (research/msv4-cli.md A3).
_FIELD_SUFFIX = re.compile(r"^(.+)_(0|[1-9][0-9]*)$")


def _field_source_nodes(node):
    return [
        child
        for child in node.children.values()
        if str(child.attrs.get("type", "")).startswith("field_and_source")
    ]


def field_map(parts):
    """{stored field name: (MSv2 FIELD name, FIELD id or None)} of a store's
    partitions (research/msv4-cli.md amendment A3). A `FIELD_ID` variable
    over a field-and-source `field_name` gives the id, and the name loses
    `_<id>` only when it ends so. Without one, on a store every partition of
    which xradio wrote, every name must be `<stem>_<id>` with one stem per id
    in the whole store; then the stem and id are the MSv2 ones. Otherwise
    (xarray-ms, a name or id that fails) the names stay and the ids are
    None."""
    names, declared, writers = set(), {}, set()
    for part in parts:
        names.update(str(f) for f in part.field_name)
        creator = part.node.attrs.get("creator") or {}
        writers.add(str(creator.get("software_name", "")))
        for fs in _field_source_nodes(part.node):
            ds = fs.ds
            if "field_name" not in ds.coords:
                continue
            stored = [str(v) for v in np.atleast_1d(ds["field_name"].values)]
            names.update(stored)
            if "FIELD_ID" in ds.data_vars and ds["FIELD_ID"].dims == ("field_name",):
                ids = np.atleast_1d(np.asarray(ds["FIELD_ID"].values)).tolist()
                for name, fid in zip(stored, ids):
                    declared[name] = int(fid)
    same = {n: (n, None) for n in names}
    if declared:
        out = dict(same)
        for name, fid in declared.items():
            suffix = f"_{fid}"
            stem = name.removesuffix(suffix)
            out[name] = (stem or name, fid)
        return out
    if writers != {"xradio"}:
        return same
    out, stems = {}, {}
    for name in names:
        match = _FIELD_SUFFIX.match(name)
        if match is None:
            return same
        stem, fid = match.group(1), int(match.group(2))
        if stems.setdefault(fid, stem) != stem:
            return same
        out[name] = (stem, fid)
    return out


def _selected_fields(tokens, fmap):
    """The stored field names `flag.fields` selects: a token is a field's
    MSv2 name or its stored name (A3); None for all."""
    tokens = [str(t) for t in (tokens or ["all"])]
    if "all" in tokens:
        return None
    out, missing, clash = set(), [], []
    for token in tokens:
        by_name = {s for s, (n, _) in fmap.items() if n == token}
        by_store = {token} if token in fmap else set()
        if by_store and by_name - by_store:
            clash.append(
                f"{token!r} is the stored name of {sorted(by_store)} and the "
                f"MSv2 name of {sorted(by_name - by_store)}"
            )
        elif by_name or by_store:
            out |= by_name | by_store
        else:
            missing.append(token)
    if clash:
        raise ValueError("flag.fields: ambiguous on this store: " + "; ".join(clash))
    if missing:
        known = sorted({n for n, _ in fmap.values()} | set(fmap))
        raise ValueError(
            f"flag.fields {missing}: an MSv4 store takes all or field names "
            f"({known}); roles and ids are not read here"
        )
    return out


def _groups(rows, field, scan, pindex):
    """{(field code, partition, scan code): row indices} and the names."""
    field_names = sorted({str(f) for f in field[rows]})
    scan_names = sorted({str(s) for s in scan[rows]})
    fcode = {f: i for i, f in enumerate(field_names)}
    scode = {s: i for i, s in enumerate(scan_names)}
    key = np.asarray(
        [[fcode[str(field[r])], pindex, scode[str(scan[r])]] for r in rows],
        np.int64,
    ).reshape(-1, 3)
    groups = {}
    if len(rows):
        uniq, inverse = np.unique(key, axis=0, return_inverse=True)
        inverse = np.asarray(inverse).reshape(-1)
        groups = {
            tuple(int(v) for v in k): rows[inverse == i] for i, k in enumerate(uniq)
        }
    return groups, field_names, scan_names


def flag(store, config, config_path=None, max_rows=None, on_write=None):
    """Run the flag stage on the processing set at `store` and write `FLAG`
    into it (research/msv4-flag-write.md). `config` is a resolved snelkat
    configuration (`core_config.validate`) or the path of one. Each
    partition's groups (per field and scan) become `core_tasks.plan_flag`
    specs, mapped by `core_tasks.executor(config)`; the partials are written
    after the map, by this process only, into the flag variable's values.
    `max_rows` cuts a larger group into blocks of baselines.
    `on_write(partition)` is called before each partition's write (the
    command line's journal). Returns a summary."""
    from . import core_config

    if isinstance(config, (str, Path)):
        config_path = Path(config)
        config = core_config.validate_file(config, ["flag"])
    plan = prepare_flag(store, config, config_path)
    return run_flag(store, config, plan, max_rows=max_rows, on_write=on_write)


def prepare_flag(store, config, config_path=None):
    """What `flag` reads before it runs, checked: the column's data group,
    the strategy, the masks, the field and scan selection and the
    partitions. Raises ValueError for what a store cannot take (the
    command line refuses these before anything is written)."""
    from . import core_flag

    cfg = config["flag"]
    if cfg.get("flagger", "tricolour") != "tricolour":
        raise ValueError(f"flag.flagger {cfg['flagger']!r}: only tricolour on MSv4")
    learned = cfg.get("learned") or {}
    if learned.get("mode", "off") != "off":
        raise ValueError("flag.learned: learned modes are not run on MSv4")
    column = cfg["column"]
    if column not in COLUMN_GROUPS:
        raise ValueError(
            f"flag.column {column!r}: an MSv4 store takes {list(COLUMN_GROUPS)}"
        )
    data_group = COLUMN_GROUPS[column]
    strategy_path, text = _strategy(config, config_path)
    if cfg["static_masks"] == "tricolour":
        mask_files = core_flag.static_mask_files()
        masks = [core_flag.load_static_mask(p) for p in mask_files]
    else:
        mask_files, masks = [], []
    scans = {str(s) for s in (config["data"].get("scans") or [])}
    store = Path(store)
    ps = open_processing_set(store)
    if ps.refused:
        raise ValueError(f"{store}: partitions refused: {ps.refused}")
    if not ps.names:
        raise ValueError(f"{store}: no visibility partition")
    parts = ps.partitions(data_group)
    for part in parts:
        part.metadata()  # refused here when the store lacks what the kernel reads
    fmap = field_map(parts)
    fields = _selected_fields(cfg["fields"], fmap)
    return {
        "column": column,
        "data_group": data_group,
        "strategy_path": strategy_path,
        "text": text,
        "mask_files": mask_files,
        "masks": masks,
        "scans": scans,
        "fields": fields,
        "field_map": fmap,
        "parts": parts,
        "telescope": telescope(ps),
    }


def telescope(ps):
    """`overall_telescope_name` of the first partition's `antenna_xds`."""
    for name in ps.names:
        node = ps.tree[name]
        if "antenna_xds" in node.children:
            value = node["antenna_xds"].attrs.get("overall_telescope_name")
            if value:
                return str(value)
    return ""


class _PackedFlags:
    """Bit-packed `(nrow, nchan, ncorr)` boolean flags (`1/8`th of `bool` RAM),
    unpacked one slice at a time when writing Zarr chunks and hashing."""

    __slots__ = ("ncell", "nchan", "ncorr", "packed")

    def __init__(
        self, nrow: int, nchan: int, ncorr: int, packed: np.ndarray | None = None
    ):
        self.nchan = int(nchan)
        self.ncorr = int(ncorr)
        self.ncell = self.nchan * self.ncorr
        if packed is None:
            width = (self.ncell + 7) // 8
            self.packed = np.empty((int(nrow), width), np.uint8)
        else:
            self.packed = np.ascontiguousarray(packed, dtype=np.uint8)

    def __len__(self) -> int:
        return int(self.packed.shape[0])

    def set_rows(self, pos: np.ndarray, flag: np.ndarray) -> None:
        arr = np.asarray(flag, dtype=bool).reshape(len(pos), self.ncell)
        self.packed[pos] = np.packbits(arr, axis=1)

    def subset(self, sel):
        return _PackedFlags(0, self.nchan, self.ncorr, self.packed[sel])

    def __getitem__(self, item) -> np.ndarray:
        sub = self.packed[item]
        if sub.ndim == 1:
            if self.ncell == 0:
                return np.empty((self.nchan, self.ncorr), bool)
            return (
                np.unpackbits(sub, count=self.ncell)
                .view(bool)
                .reshape(self.nchan, self.ncorr)
            )
        m = int(sub.shape[0])
        if self.ncell == 0 or m == 0:
            return np.empty((m, self.nchan, self.ncorr), bool)
        return (
            np.unpackbits(sub, axis=1, count=self.ncell)
            .view(bool)
            .reshape(m, self.nchan, self.ncorr)
        )


def run_flag(store, config, plan, max_rows=None, on_write=None):
    """`flag` with the checked `plan` of `prepare_flag`."""
    import zarr

    from . import core_tasks

    cfg = config["flag"]
    column, data_group = plan["column"], plan["data_group"]
    text, masks = plan["text"], plan["masks"]
    scans, fields, parts = plan["scans"], plan["fields"], plan["parts"]
    fmap = plan.get("field_map") or field_map(parts)
    store = Path(store)
    summary = {
        "store": str(store),
        "strategy": str(plan["strategy_path"]),
        "strategy_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "static_masks": [p.name for p in plan["mask_files"]],
        "write": cfg["write"],
        "column": column,
        "data_group": data_group,
        "partitions": [],
    }
    t_start = _time.perf_counter()
    with core_tasks.executor(config) as ex:
        for pindex, part in enumerate(parts):
            source = RowSource(part)
            ti, bi = source.ti, source.bi
            meta = part.metadata()
            field = part.field_name[ti]
            scan = part.scan_name[ti]
            keep = np.ones(len(ti), bool)
            if fields is not None:
                keep &= np.isin(field.astype(str), sorted(fields))
            if scans:
                keep &= np.isin(scan.astype(str), sorted(scans))
            rows = np.flatnonzero(keep)
            groups, field_names, scan_names = _groups(rows, field, scan, pindex)
            info = {
                "rows": {
                    "ANTENNA1": part.antenna1[bi],
                    "ANTENNA2": part.antenna2[bi],
                    "TIME": part.time[ti],
                },
                **meta,
            }
            limit = len(ti) + 1 if max_rows is None else int(max_rows)
            specs, blocks = core_tasks.plan_flag(
                store, info, groups, limit, column, cfg["write"], text, masks
            )
            for spec in specs:
                spec.params["msv4"] = {"partition": part.name, "data_group": data_group}
            # No store write while tasks are in flight (a worker may be
            # reading the chunk): keep the partials, write after the map.
            flags = _PackedFlags(len(rows), len(part.frequency), len(part.polarization))
            written = np.zeros(len(rows), bool)
            totals = [[0, 0, 0.0] for _ in groups]
            for spec, result in zip(specs, ex.map(specs, source)):
                r = np.asarray(result["rows"], np.int64)
                if len(r):
                    pos = np.searchsorted(rows, r)
                    flags.set_rows(pos, result["flag"])
                    written[pos] = True
                total = totals[spec.key["group"]]
                total[0] += result["before"]
                total[1] += result["after"]
                total[2] += result["seconds"]
            out_rows = rows if written.all() else rows[written]
            out_flags = flags if written.all() else flags.subset(written)
            if on_write is not None and len(out_rows):
                on_write(part.name)  # the journal records FLAG before the put
            record = _write_flags(zarr, store, part, ti, bi, (out_rows, out_flags))
            cells = int(len(part.frequency) * len(part.polarization))
            summary["partitions"].append(
                {
                    "name": part.name,
                    "rows": len(ti),
                    "rows_flagged": len(rows),
                    "selected_flagged_before": int(sum(t[0] for t in totals)),
                    "selected_flagged_after": int(sum(t[1] for t in totals)),
                    "blocks": blocks,
                    "groups": [
                        {
                            **_field_record(fmap, field_names[k[0]]),
                            "scan": scan_names[k[2]],
                            "rows": len(idx),
                            "flagged_before": b / (len(idx) * cells),
                            "flagged_after": a / (len(idx) * cells),
                            "core_seconds": sec,
                        }
                        for (k, idx), (b, a, sec) in zip(groups.items(), totals)
                    ],
                    **record,
                }
            )
        summary["executor"] = ex.describe()
    summary["seconds"] = _time.perf_counter() - t_start
    return summary


def _field_record(fmap, stored):
    """A group's `field` (MSv2 name), `field_id` and `store_field` (A3)."""
    name, fid = fmap.get(stored, (stored, None))
    return {"field": name, "field_id": fid, "store_field": stored}


def _write_flags(zarr, store, part, ti, bi, new):
    """Write the flags `new` (`(sorted_rows, (nrow, chan, corr) bool)` or
    `{row: (chan, corr) bool}`) of `part` into its flag variable, one time
    chunk at a time; pads and rows not in `new` keep their stored values, and
    the stored dtype is kept."""
    var = part.variables["flag"]
    record = {"flag_variable": var, "time_writes": 0}
    if isinstance(new, dict):
        rows = np.asarray(sorted(new), np.int64)
        if not len(rows):
            return record
        flags = np.ascontiguousarray(np.stack([new[int(r)] for r in rows]))
    else:
        rows, flags = new
        rows = np.asarray(rows, np.int64)
        if not len(rows):
            return record
        if isinstance(flags, _PackedFlags):
            if rows.size > 1 and not np.all(rows[:-1] < rows[1:]):
                order = np.argsort(rows, kind="stable")
                rows = rows[order]
                flags = flags.subset(order)
        else:
            flags = np.ascontiguousarray(flags)
            if rows.size > 1 and not np.all(rows[:-1] < rows[1:]):
                order = np.argsort(rows, kind="stable")
                rows = rows[order]
                flags = np.ascontiguousarray(flags[order])
    array = zarr.open_array(store=str(Path(store) / part.name / var), mode="r+")
    if tuple(array.shape[:2]) != (len(part.time), part.nbaseline):
        raise ValueError(f"{part.name}: {var} has shape {array.shape}")
    step = int(array.chunks[0]) or len(part.time)
    t_rows = ti[rows]
    for c0 in range(0, len(part.time), step):
        c1 = min(c0 + step, len(part.time))
        sel = np.flatnonzero((t_rows >= c0) & (t_rows < c1))
        if not len(sel):
            continue
        here = rows[sel]
        block = np.asarray(array[c0:c1])
        block[ti[here] - c0, bi[here]] = flags[sel].astype(block.dtype, copy=False)
        array[c0:c1] = block
        record["time_writes"] += 1
    record["flag_dtype"] = str(array.dtype)
    digest = hashlib.sha256()
    if isinstance(flags, _PackedFlags):
        flagged_cells = 0
        hstep = max(1, min(4096, (1 << 20) // max(flags.ncell, 1)))
        for s0 in range(0, len(flags), hstep):
            sub = flags[s0 : s0 + hstep]
            flagged_cells += int(sub.sum(dtype=np.int64))
            digest.update(memoryview(sub))
        record["flagged_cells"] = flagged_cells
    else:
        record["flagged_cells"] = int(flags.sum(dtype=np.int64))
        digest.update(memoryview(flags))
    record["flag_sha256"] = digest.hexdigest()
    return record


# -- apply on a store (research/msv4-apply.md) -------------------------------------

CORRECTED_VARIABLE = "VISIBILITY_CORRECTED"


def flag_variable(ps, name):
    """The flag variable every data group of partition `name` names; refused
    when they name different ones (research/msv4-apply.md section 3)."""
    groups = ps.tree[name].attrs["data_groups"]
    used = {g.get("flag") for g in groups.values()}
    if len(used) != 1:
        raise ValueError(
            f"{name}: data groups name flag variables {sorted(map(str, used))}; apply "
            "on a store takes one shared flag variable"
        )
    return used.pop()


def ensure_corrected(store):
    """Add the `corrected` data group where a partition has none, with the
    base group's values (as the MSv2 stage adds CORRECTED_DATA from DATA):
    the base correlated data variable's directory copied byte for byte to
    `VISIBILITY_CORRECTED`, the group in the partition's `data_groups`
    (weight W), then the root's consolidated metadata rewritten. Returns
    the names of the partitions it added the group to."""
    import shutil
    from datetime import datetime, timezone

    import zarr

    store = Path(store)
    ps = open_processing_set(store)
    added = []
    for name in ps.names:
        groups = ps.tree[name].attrs["data_groups"]
        if "corrected" in groups:
            continue
        part = ps.partition(name)
        if part.weight_variable is None:
            raise ValueError(part.weight_refusal)
        target = store / name / CORRECTED_VARIABLE
        if target.exists():
            raise ValueError(
                f"{name}: {CORRECTED_VARIABLE} exists but no data group names it"
            )
        source = store / name / part.variables["correlated_data"]
        tmp = store / name / f".{CORRECTED_VARIABLE}.snel-partial"
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(source, tmp)
        tmp.rename(target)
        base = groups["base"]
        group = {
            "correlated_data": CORRECTED_VARIABLE,
            "flag": base["flag"],
            "weight": part.weight_variable,
            "uvw": base["uvw"],
            "description": "Data group written by snelkat's apply stage "
            "(research/msv4-apply.md), initialised with the base group's values",
            "date": datetime.now(timezone.utc).isoformat(),
        }
        if "field_and_source" in base:
            group["field_and_source"] = base["field_and_source"]
        node = zarr.open_group(store=str(store / name), mode="r+")
        node.attrs["data_groups"] = {
            **dict(node.attrs["data_groups"]),
            "corrected": group,
        }
        added.append(name)
    if added:
        zarr.consolidate_metadata(str(store))
    return added


class StoreWriter:
    """Writes rows of a `StoreSource`'s table into the store: the corrected
    variable and the flag variable of each partition, into the regions
    holding the rows (read-modify-write over their time range; pads and
    other rows keep their stored values; the stored dtype is kept)."""

    def __init__(self, store, source):
        import zarr

        self.store = Path(store)
        self.source = source
        self.arrays = []
        for k, name in enumerate(source.names):
            corrected = source.source(k, "corrected").partition.variables
            flag = flag_variable(source.ps, name)
            self.arrays.append(
                {
                    "CORRECTED_DATA": zarr.open_array(
                        store=str(self.store / name / corrected["correlated_data"]),
                        mode="r+",
                    ),
                    "FLAG": zarr.open_array(
                        store=str(self.store / name / flag), mode="r+"
                    ),
                }
            )
        self.writes = 0

    def write(self, start, values):
        """`values`: {"CORRECTED_DATA": (n, chan, corr), "FLAG": ...} for
        rows `start` to `start + n` of the table."""
        n = len(next(iter(values.values())))
        rows = np.arange(start, start + n, dtype=np.int64)
        offsets = self.source.offsets
        which = np.searchsorted(offsets, rows, side="right") - 1
        for k in np.unique(which):
            sel = np.flatnonzero(which == k)
            ti, bi = self.source.cells[int(k)]
            local = rows[sel] - offsets[k]
            t, b = ti[local], bi[local]
            t0, t1 = int(t.min()), int(t.max()) + 1
            for column, array in self.arrays[int(k)].items():
                block = np.asarray(array[t0:t1])
                block[t - t0, b] = values[column][sel].astype(block.dtype)
                array[t0:t1] = block
                self.writes += 1


def _qc_key(part, fields):
    """(store field id, scan, ddid) of a gain-store partition, by its
    FIELD_NAME on the store's field list (research/msv4-apply.md)."""
    name = str(part.attrs["FIELD_NAME"])
    hits = [i for i, f in enumerate(fields) if f == name]
    if len(hits) != 1:
        raise ValueError(
            f"gain partition {part.name}: field {name!r} is {len(hits)} store fields"
        )
    return hits[0], int(part.attrs["SCAN_NUMBER"]), int(part.attrs["DATA_DESC_ID"])


def apply_complex(source, writer, table_store, term, solints, info, fields,
                  input_column="DATA", executor=None, chunk_rows=None,
                  threads=0):  # fmt: skip
    """`applycal.apply_complex` on a store: the `complex` gains of `term`
    applied to the rows of `fields` (store field ids) and the scans they
    were solved on, on their own bins, reading `input_column` and writing
    the corrected variable and FLAG through `writer` row chunk by row
    chunk (research/msv4-apply.md). Inline tasks are written as each
    partial arrives; with worker processes a term's partials are held and
    written after its map. Returns a summary."""
    from . import core_tasks
    from .core_pipeline import solution_grid
    from .formats import quartical_store

    rows_meta = info["rows"]
    nrows, nchan = int(info["nrows"]), int(info["cell"][0])
    by_key = {}
    for p in quartical_store.read_term(table_store, term):
        if p.type != "complex":
            raise ValueError(
                f"{table_store}: partition {p.name} is {p.type}, not complex"
            )
        by_key[_qc_key(p, info["fields"])] = p
    solved = sorted({k[0] for k in by_key})
    missing = [info["fields"][f] for f in fields if f not in solved]
    if missing:
        raise ValueError(
            f"term {term!r} was not solved on {missing}; a complex term is applied "
            "only where it was solved (research/c4b-apply-ms.md)"
        )
    solint, freqint = solints
    row_bin = np.full(nrows, -1, np.int64)
    row_part = np.full(nrows, -1, np.int64)
    grids, partitions = [], []
    for key, p in by_key.items():
        fid, scan, ddid = key
        if fid not in fields:
            continue
        rows = np.flatnonzero(
            (rows_meta["FIELD_ID"] == fid)
            & (rows_meta["SCAN_NUMBER"] == scan)
            & (rows_meta["DATA_DESC_ID"] == ddid)
        )
        if not len(rows):
            continue
        order = rows[np.argsort(rows_meta["TIME"][rows], kind="stable")]
        tb, fb, gt, gf = solution_grid(
            rows_meta["TIME"][order], nchan, info["chan_freq"], solint, freqint
        )
        stored_t = np.asarray(p["gain_time"], float)
        stored_f = np.asarray(p["gain_freq"], float)
        if not (np.array_equal(gt, stored_t) and np.array_equal(gf, stored_f)):
            raise ValueError(
                f"{term} partition {p.name}: its bins ({len(stored_t)} x {len(stored_f)}) "
                f"are not those of solint {solint}, freqint {freqint} on these rows"
            )
        row_bin[order] = tb
        row_part[order] = len(grids)
        gains = p.gains_2x2()[:, :, :, 0]
        valid = (np.asarray(p["gain_flags"])[:, :, :, 0] == 0) & np.isfinite(gains).all(
            axis=(-1, -2)
        )
        grids.append((gains, valid, fb))
        partitions.append(
            {
                "partition": p.name,
                "field": info["fields"][fid],
                "scan": scan,
                "rows": len(rows),
                "valid_fraction": float(valid.mean()),
            }
        )
    step = nrows if not chunk_rows else max(1, int(chunk_rows))
    chunks = [(s, min(step, nrows - s)) for s in range(0, nrows, step)]
    specs = core_tasks.plan_apply(
        str(writer.store), chunks, row_part, row_bin, grids, input_column,
        "CORRECTED_DATA", threads,
    )  # fmt: skip
    for spec in specs:
        spec.params["msv4"] = {"partition": None, "data_group": "base"}
    executor = executor or core_tasks.INLINE
    before = after = 0
    held = []

    def put(part):
        writer.write(
            part["start"], {"CORRECTED_DATA": part["out"], "FLAG": part["flag"]}
        )

    for part in executor.map(specs, source):
        before += part["before"]
        after += part["after"]
        if executor.inline:
            put(part)
        else:  # workers may still read FLAG: write after the map
            held.append(part)
    for part in held:
        put(part)
    return {
        "term": term,
        "store": str(table_store),
        "fields": [info["fields"][f] for f in fields],
        "input_column": input_column,
        "partitions": partitions,
        "chunks": len(specs),
        "held_until_map_end": len(held),
        "cells_flagged_before": before,
        "cells_flagged_after": after,
    }
