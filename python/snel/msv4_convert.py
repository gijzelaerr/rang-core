# SPDX-License-Identifier: MIT
"""snelkat's own MSv2 <-> MSv4 converter (research/msv4-scope.md).

- `ms_to_store(ms, store)`: an MSv2 as an xradio-layout processing set
  (schema 4.0.1, Zarr v3), one partition per (`OBSERVATION_ID`,
  `DATA_DESC_ID`, `FIELD_ID`), with the `MSV2_*` round-trip extras.
- `store_to_ms(store, ms)`: any visibility store `snel.msv4` reads (snelkat's,
  xradio's, xarray-ms's) as an MSv2 written by `core_ms_write` (no casacore).
  With the extras the MSv2 comes back bit for bit in the scope's columns;
  without them the note's conventions apply.

Both run as `core_tasks` chunk tasks (`msv4-export`, `msv4-import`): a task
reads and returns, the parent is the one writer. Needs the `[msv4]` extra
(xarray, zarr 3, numcodecs) and the extension's table reader and writer.
"""

import datetime
import functools
import shutil
from pathlib import Path

import numpy as np

from . import core_chunks, core_ms, core_ms_write, legacy, msv4

C = msv4.UNIX_TO_MJD_SECONDS
SCHEMA = "4.0.1"
CREATOR = "snelkat"
GRID = msv4.GRID
# MSv2 column -> (data group, store variable), as xradio names them.
GROUPS = {
    "DATA": ("base", "VISIBILITY"),
    "CORRECTED_DATA": ("corrected", "VISIBILITY_CORRECTED"),
    "MODEL_DATA": ("model", "VISIBILITY_MODEL"),
}
FREQ_REF = {
    0: "REST",
    1: "LSRK",
    2: "LSRD",
    3: "BARY",
    4: "GEO",
    5: "TOPO",
    6: "GALACTO",
    7: "LGROUP",
    8: "CMB",
}
FREQ_CODE = {v: k for k, v in FREQ_REF.items()}
CODES_CORR = {v: k for k, v in msv4.CORR_CODES.items()}
NAN_C = np.complex64(complex(np.nan, 0.0))
DEFAULT_TIME_ROWS = 64
# A store chunk holds `time_rows` whole times; by default as many as keep one
# VISIBILITY chunk under this many bytes (at least 1, at most 64 times), well
# inside Blosc's 2 GiB buffer limit.
CHUNK_BYTES = 256 * 2**20
DEFAULT_BLOCK_ROWS = 8192


def _version():
    try:
        from importlib.metadata import version

        return version("snelkat")
    except Exception:  # noqa: BLE001 - an uninstalled checkout
        return "unknown"


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _cells(path, column):
    """Every cell of a subtable column (any shapes), None where unwritten."""
    nrows, columns = core_ms_write.describe(path)
    if column not in columns or nrows == 0:
        return [None] * nrows
    return core_ms_write.read_cells(path, column, 0, nrows)


def _str(values):
    out = [("" if v is None else str(v)) for v in values]
    width = max([1] + [len(s) for s in out])
    return np.asarray(out, dtype=f"<U{width}")


# -- MSv2 -> store ---------------------------------------------------------------


def _ms_meta(ms):
    """The subtable values a store keeps, read with snelkat's own reader."""
    ms = Path(ms)
    sub = {
        name: ms / name
        for name in (
            "ANTENNA",
            "FEED",
            "SPECTRAL_WINDOW",
            "POLARIZATION",
            "DATA_DESCRIPTION",
            "FIELD",
            "OBSERVATION",
        )
    }
    ant = {
        c: _cells(sub["ANTENNA"], c)
        for c in ("NAME", "STATION", "POSITION", "DISH_DIAMETER", "MOUNT")
    }
    nant = len(ant["NAME"])
    feed_ant = _cells(sub["FEED"], "ANTENNA_ID")
    feed_pol = _cells(sub["FEED"], "POLARIZATION_TYPE")
    feed_angle = _cells(sub["FEED"], "RECEPTOR_ANGLE")
    pol_type = [["X", "Y"] for _ in range(nant)]
    angle = np.zeros((nant, 2))
    seen = set()
    for a, p, r in zip(feed_ant, feed_pol, feed_angle):
        if a is None or int(a) in seen or not 0 <= int(a) < nant:
            continue
        seen.add(int(a))
        if p is not None and len(p) == 2:
            pol_type[int(a)] = [str(x) for x in np.asarray(p).ravel()]
        if r is not None and np.size(r) == 2:
            angle[int(a)] = np.asarray(r, np.float64).ravel()
    spw = {
        c: _cells(sub["SPECTRAL_WINDOW"], c)
        for c in ("CHAN_FREQ", "CHAN_WIDTH", "REF_FREQUENCY", "NAME", "MEAS_FREQ_REF")
    }
    pol = _cells(sub["POLARIZATION"], "CORR_TYPE")
    dd = {
        c: _cells(sub["DATA_DESCRIPTION"], c)
        for c in ("SPECTRAL_WINDOW_ID", "POLARIZATION_ID")
    }
    field = {c: _cells(sub["FIELD"], c) for c in ("NAME", "PHASE_DIR")}
    telescope = [t for t in _cells(sub["OBSERVATION"], "TELESCOPE_NAME") if t]
    return {
        "antenna": ant,
        "polarization_type": pol_type,
        "receptor_angle": angle,
        "spw": spw,
        "corr_type": pol,
        "dd": dd,
        "field": field,
        "telescope": str(telescope[0]) if telescope else "",
    }


def _exact_unix(t, what):
    unix = np.asarray(t, np.float64) - C
    back = unix + C
    if not np.array_equal(back, t):
        bad = np.flatnonzero(back != t)[:3].tolist()
        raise ValueError(
            f"{what}: MJD seconds at rows {bad} do not survive the Unix offset "
            "exactly (research/msv4-scope.md section 2)"
        )
    return unix


def _has_weight_spectrum(ms, ukeys, inverse, meta):
    """Issue #382's WEIGHT_SPECTRUM check across every partition's expected
    `(nchan, ncorr)` DATA cell shape: True when every sampled row holds that
    shape, False when every sampled row is unwritten, ValueError on a mix or
    wrong shape."""
    from . import core_pipeline

    states = {}
    cells = {}
    with core_ms.open_table(ms) as t:
        for k, (_, ddid, _) in enumerate(ukeys.tolist()):
            rows = np.flatnonzero(inverse == k).astype(np.int64)
            if len(rows) == 0:
                continue
            spw_id = int(meta["dd"]["SPECTRAL_WINDOW_ID"][ddid])
            pol_id = int(meta["dd"]["POLARIZATION_ID"][ddid])
            cell = (
                np.asarray(meta["spw"]["CHAN_FREQ"][spw_id]).size,
                np.asarray(meta["corr_type"][pol_id]).size,
            )
            cells[ddid] = cell
            spread = np.linspace(
                0,
                len(rows) - 1,
                min(len(rows), core_pipeline.WEIGHT_SPECTRUM_SAMPLES),
            ).astype(np.int64)
            sample = np.unique(np.concatenate([[rows[0], rows[-1]], rows[spread]]))
            for r in sample:
                states[int(r)] = core_pipeline._cell_state(
                    t, "WEIGHT_SPECTRUM", r, cell
                )
        if set(states.values()) <= {"absent"}:
            core_ms.check_fallback(t, "WEIGHT_SPECTRUM")
    found = set(states.values())
    if found == {"defined"}:
        return True
    if found == {"absent"} or not found:
        return False
    by = {k: [r for r, v in sorted(states.items()) if v == k] for k in sorted(found)}
    text = "; ".join(f"{k} on rows {v[:5]}" for k, v in by.items())
    raise ValueError(
        f"{ms}: WEIGHT_SPECTRUM cells are not all of the DATA shapes "
        f"{sorted(set(cells.values()))} or all unwritten in the rows read ({text}); "
        "rewrite the column on every row, or remove it so WEIGHT is read (issue #382)"
    )


def plan_export(ms, time_rows=None):
    """The partitions of `ms` and the `msv4-export` chunk specs of each, in
    write order: (partitions, specs). `time_rows` None: by `CHUNK_BYTES`."""
    from . import core_tasks

    with core_ms.open_table(ms) as t:
        cols = set(t.colnames())
        if "WEIGHT_SPECTRUM" not in cols:
            core_ms.check_fallback(t, "WEIGHT_SPECTRUM")
        if "DATA" not in cols:
            raise ValueError(f"{ms}: no DATA column")
        main = {
            c: t.getcol(c)
            for c in (
                "TIME",
                "ANTENNA1",
                "ANTENNA2",
                "DATA_DESC_ID",
                "FIELD_ID",
                "OBSERVATION_ID",
                "SCAN_NUMBER",
                "ARRAY_ID",
                "FEED1",
                "FEED2",
            )
        }
        nrow = t.nrows
    if nrow == 0:
        raise ValueError(f"{ms}: the main table has no rows")
    if len(np.unique(main["ARRAY_ID"])) > 1:
        raise ValueError(f"{ms}: more than one ARRAY_ID (not carried by a store)")
    if np.any(main["FEED1"] != 0) or np.any(main["FEED2"] != 0):
        raise ValueError(f"{ms}: FEED1/FEED2 other than 0 (not carried by a store)")
    meta = _ms_meta(ms)
    _exact_unix(main["TIME"], str(ms))
    data_columns = [c for c in GROUPS if c in cols]
    keys = np.stack(
        [main["OBSERVATION_ID"], main["DATA_DESC_ID"], main["FIELD_ID"]], axis=1
    )
    ukeys, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = inverse.ravel()
    has_ws = (
        _has_weight_spectrum(ms, ukeys, inverse, meta)
        if "WEIGHT_SPECTRUM" in cols
        else False
    )
    stem = Path(ms).name.removesuffix(".ms").removesuffix(".MS") or "ms"
    parts, specs = [], []
    for k, (obs, ddid, fid) in enumerate(ukeys.tolist()):
        rows = np.flatnonzero(inverse == k).astype(np.int64)
        time = main["TIME"][rows]
        a1, a2 = main["ANTENNA1"][rows], main["ANTENNA2"][rows]
        times, ti = np.unique(time, return_inverse=True)
        pairs, bi = np.unique(np.stack([a1, a2], 1), axis=0, return_inverse=True)
        ti, bi = ti.ravel().astype(np.int64), bi.ravel().astype(np.int64)
        cell = ti * len(pairs) + bi
        if len(np.unique(cell)) != len(cell):
            raise ValueError(
                f"{ms}: partition (obs {obs}, ddid {ddid}, field {fid}) has a "
                "(time, baseline) twice; a store holds one row per cell"
            )
        scans = np.zeros(len(times), np.int64)
        scans[ti] = main["SCAN_NUMBER"][rows]
        check = np.zeros(len(times), np.int64)
        check[ti[::-1]] = main["SCAN_NUMBER"][rows][::-1]
        if np.any(scans != check):
            raise ValueError(
                f"{ms}: partition (obs {obs}, ddid {ddid}, field {fid}) has two "
                "scan numbers at one time"
            )
        spw_id = int(meta["dd"]["SPECTRAL_WINDOW_ID"][ddid])
        pol_id = int(meta["dd"]["POLARIZATION_ID"][ddid])
        freq = np.asarray(meta["spw"]["CHAN_FREQ"][spw_id], np.float64).ravel()
        perm = np.argsort(freq, kind="stable")
        if len(np.unique(freq)) != len(freq):
            raise ValueError(f"{ms}: spectral window {spw_id} repeats a frequency")
        corr = np.asarray(meta["corr_type"][pol_id], np.int64).ravel()
        unknown = [int(c) for c in corr if int(c) not in CODES_CORR]
        if unknown:
            raise ValueError(f"{ms}: correlation types {unknown} have no MSv4 name")
        name = f"{stem}_{k}"
        part = {
            "name": name,
            "obs": int(obs),
            "ddid": int(ddid),
            "field_id": int(fid),
            "spw_id": spw_id,
            "pol_id": pol_id,
            "times": times,
            "pairs": pairs,
            "scans": scans,
            "chan_perm": perm,
            "nchan": len(freq),
            "corr": corr,
            "nrows": len(rows),
        }
        parts.append(part)
        if time_rows:
            step = max(1, int(time_rows))
        else:
            per_time = max(1, len(pairs) * len(freq) * len(corr) * 8)
            step = int(min(DEFAULT_TIME_ROWS, max(1, CHUNK_BYTES // per_time)))
        part["time_rows"] = step
        for t0 in range(0, len(times), step):
            t1 = min(t0 + step, len(times))
            sel = (ti >= t0) & (ti < t1)
            specs.append(
                core_tasks.ChunkSpec(
                    stage="msv4-convert",
                    kind="msv4-export",
                    index=len(specs),
                    ms=str(ms),
                    key={"partition": name, "t0": t0, "t1": t1},
                    params={
                        "nbaseline": len(pairs),
                        "data_columns": data_columns,
                        "weight_spectrum": has_ws,
                        "sigma_spectrum": "SIGMA_SPECTRUM" in cols,
                    },
                    arrays={
                        "rows": rows[sel],
                        "ti": ti[sel] - t0,
                        "bi": bi[sel],
                        "chan_perm": perm.astype(np.int64),
                    },
                )
            )
    return {"parts": parts, "meta": meta, "data_columns": data_columns}, specs


def _read(source, name, rows):
    return core_chunks.read_rows(source, name, rows)


def run_export(spec, source):
    """One (partition, time block): the MSv2 rows gridded on (time,
    baseline), channels sorted by frequency, pads as xradio writes them."""
    a, p = spec.arrays, spec.params
    rows, ti, bi, perm = a["rows"], a["ti"], a["bi"], a["chan_perm"]
    nt = int(spec.key["t1"]) - int(spec.key["t0"])
    nbl = int(p["nbaseline"])
    order = np.argsort(rows, kind="stable")
    rows, ti, bi = rows[order], ti[order], bi[order]

    def grid(values, fill, dtype):
        values = np.asarray(values)
        if values.dtype != np.dtype(dtype):
            raise ValueError(
                f"{spec.ms}: a column is {values.dtype}, the store takes {dtype}"
            )
        out = np.full((nt, nbl) + values.shape[1:], fill, dtype)
        out[ti, bi] = values
        return out

    out = {"rows": len(rows)}
    for col in p["data_columns"]:
        out[GROUPS[col][1]] = grid(
            _read(source, col, rows)[:, perm], NAN_C, "complex64"
        )
    out["FLAG"] = grid(_read(source, "FLAG", rows)[:, perm], False, "bool")
    weight_row = _read(source, "WEIGHT", rows)
    nchan = len(perm)
    spectrum = None
    if p["weight_spectrum"]:
        try:
            raw_ws = _read(source, "WEIGHT_SPECTRUM", rows)
        except Exception as exc:
            raise ValueError(
                f"{spec.ms}: WEIGHT_SPECTRUM cannot be read on rows "
                f"{rows[:3].tolist()} ({exc}); partially written "
                "WEIGHT_SPECTRUM is refused (issue #382)"
            ) from exc
        want_shape = (len(rows), nchan, weight_row.shape[1])
        if raw_ws.shape != want_shape:
            raise ValueError(
                f"{spec.ms}: WEIGHT_SPECTRUM has shape {raw_ws.shape}, "
                f"expected {want_shape} (issue #382)"
            )
        spectrum = raw_ws[:, perm]
    out["weight_from"] = "WEIGHT_SPECTRUM" if spectrum is not None else "WEIGHT"
    if spectrum is None:
        spectrum = np.repeat(weight_row[:, None, :], nchan, axis=1)
    out["WEIGHT"] = grid(spectrum, np.nan, "float32")
    if p["sigma_spectrum"]:
        try:
            sigma = _read(source, "SIGMA_SPECTRUM", rows)
        except Exception as exc:
            raise ValueError(
                f"{spec.ms}: SIGMA_SPECTRUM cannot be read ({exc}); unwritten "
                "SIGMA_SPECTRUM cells are refused (research/msv4-scope.md)"
            ) from exc
        out["SIGMA_SPECTRUM"] = grid(sigma[:, perm], np.nan, "float32")
    out["UVW"] = grid(_read(source, "UVW", rows), np.nan, "float64")
    out["EFFECTIVE_INTEGRATION_TIME"] = grid(
        _read(source, "EXPOSURE", rows), np.nan, "float64"
    )
    centroid = _read(source, "TIME_CENTROID", rows)
    out["TIME_CENTROID"] = grid(centroid - C, np.nan, "float64")
    out["MSV2_TIME_CENTROID_EXACT"] = bool(np.array_equal((centroid - C) + C, centroid))
    out["MSV2_ROW_ID"] = grid(rows, -1, "int64")
    out["MSV2_WEIGHT"] = grid(weight_row, np.nan, "float32")
    out["MSV2_SIGMA"] = grid(_read(source, "SIGMA", rows), np.nan, "float32")
    out["MSV2_FLAG_ROW"] = grid(_read(source, "FLAG_ROW", rows), False, "bool")
    out["MSV2_INTERVAL"] = grid(_read(source, "INTERVAL", rows), np.nan, "float64")
    return out


def _compressor():
    import zarr

    return zarr.codecs.BloscCodec(cname="lz4", clevel=5, shuffle="noshuffle")


def _quantity(value, units, kind="quantity"):
    return {"data": value, "dims": [], "attrs": {"units": units, "type": kind}}


def _antenna_xds(meta):
    import xarray as xr

    ant = meta["antenna"]
    nant = len(ant["NAME"])
    pos = np.asarray([np.asarray(p, np.float64).ravel() for p in ant["POSITION"]])
    pos = pos.reshape(nant, 3)
    ds = xr.Dataset(
        {
            "ANTENNA_POSITION": (
                ("antenna_name", "cartesian_pos_label"),
                pos,
                {
                    "type": "location",
                    "units": "m",
                    "frame": "ITRS",
                    "coordinate_system": "geocentric",
                    "origin_object_name": "earth",
                },
            ),
            "ANTENNA_DISH_DIAMETER": (
                ("antenna_name",),
                np.asarray(ant["DISH_DIAMETER"], np.float64),
                {"type": "quantity", "units": "m"},
            ),
            "ANTENNA_RECEPTOR_ANGLE": (
                ("antenna_name", "receptor_label"),
                meta["receptor_angle"],
                {"type": "quantity", "units": "rad"},
            ),
        },
        coords={
            "antenna_name": _str(ant["NAME"]),
            "mount": ("antenna_name", _str(ant["MOUNT"])),
            "station_name": ("antenna_name", _str(ant["STATION"])),
            "telescope_name": ("antenna_name", _str([meta["telescope"]] * nant)),
            "cartesian_pos_label": ["x", "y", "z"],
            "receptor_label": ["pol_0", "pol_1"],
            "polarization_type": (
                ("antenna_name", "receptor_label"),
                _str(np.ravel(meta["polarization_type"])).reshape(nant, 2),
            ),
        },
        attrs={
            "type": "antenna",
            "relocatable_antennas": False,
            "overall_telescope_name": meta["telescope"],
        },
    )
    return ds


def _field_name(meta, fid):
    names = meta["field"]["NAME"]
    base = str(names[fid]) if 0 <= fid < len(names) else ""
    return f"{base}_{fid}"


def _field_xds(meta, fid):
    import xarray as xr

    names = meta["field"]["NAME"]
    dirs = meta["field"]["PHASE_DIR"]
    direction = np.asarray(dirs[fid], np.float64).reshape(-1, 2)[0]
    return xr.Dataset(
        {
            "FIELD_PHASE_CENTER_DIRECTION": (
                ("field_name", "sky_dir_label"),
                direction[None, :],
                {"type": "sky_coord", "units": "rad", "frame": "fk5"},
            ),
            "FIELD_ID": (("field_name",), np.asarray([fid], np.int64)),
        },
        coords={
            "field_name": _str([_field_name(meta, fid)]),
            "source_name": ("field_name", _str([names[fid]])),
            "sky_dir_label": ["ra", "dec"],
        },
        attrs={"type": "field_and_source"},
    )


def _partition_attrs(layout, part, exactness):
    date = _now()
    groups = {}
    for col in layout["data_columns"]:
        group, var = GROUPS[col]
        groups[group] = {
            "correlated_data": var,
            "flag": "FLAG",
            "weight": "WEIGHT",
            "uvw": "UVW",
            "field_and_source": f"field_and_source_{group}_xds",
            "description": f"Data group from the MSv2 column {col!r} (snelkat)",
            "date": date,
        }
    return {
        "schema_version": SCHEMA,
        "creator": {"software_name": CREATOR, "version": _version()},
        "creation_date": date,
        "type": "visibility",
        "data_groups": groups,
        "observation_info": {
            "observer": [""],
            "release_date": "1858-11-17T00:00:00.000000",
            "project_UID": "",
        },
        "processor_info": {"type": "", "sub_type": ""},
        "snel_msv2": {
            "observation_id": part["obs"],
            "data_desc_id": part["ddid"],
            "field_id": part["field_id"],
            "spectral_window_id": part["spw_id"],
            "polarization_id": part["pol_id"],
            "weight_spectrum": exactness["weight_spectrum"],
            "sigma_spectrum": exactness["sigma_spectrum"],
            "time_centroid_exact": exactness["time_centroid_exact"],
        },
    }


def _block_dataset(layout, part, block, t0, t1, first):
    import xarray as xr

    meta = layout["meta"]
    spw = meta["spw"]
    sid = part["spw_id"]
    perm = part["chan_perm"]
    freq = np.asarray(spw["CHAN_FREQ"][sid], np.float64).ravel()[perm]
    width = np.asarray(spw["CHAN_WIDTH"][sid], np.float64).ravel()[perm]
    times = _exact_unix(part["times"], part["name"])
    interval = block["MSV2_INTERVAL"]
    grid_vars = [GROUPS[c][1] for c in layout["data_columns"]] + ["FLAG", "WEIGHT"]
    if "SIGMA_SPECTRUM" in block:
        grid_vars.append("SIGMA_SPECTRUM")
    data = {}
    for name in grid_vars:
        attrs = {"type": "quanta", "units": "unkown"} if name.startswith("VIS") else {}
        data[name] = (GRID, block[name], attrs)
    data["UVW"] = (
        ("time", "baseline_id", "uvw_label"),
        block["UVW"],
        {"type": "uvw", "units": "m", "frame": "fk5"},
    )
    data["EFFECTIVE_INTEGRATION_TIME"] = (
        ("time", "baseline_id"),
        block["EFFECTIVE_INTEGRATION_TIME"],
        {"type": "quantity", "units": "s"},
    )
    data["TIME_CENTROID"] = (
        ("time", "baseline_id"),
        block["TIME_CENTROID"],
        {"type": "time", "units": "s", "scale": "utc", "format": "unix"},
    )
    for name in ("MSV2_ROW_ID", "MSV2_FLAG_ROW", "MSV2_INTERVAL"):
        data[name] = (("time", "baseline_id"), block[name])
    for name in ("MSV2_WEIGHT", "MSV2_SIGMA"):
        data[name] = (("time", "baseline_id", "polarization"), block[name])
    field = _field_name(meta, part["field_id"])
    scans = _str([str(s) for s in part["scans"]])
    coords = {
        "time": (
            "time",
            times[t0:t1],
            {
                "type": "time",
                "units": "s",
                "scale": "utc",
                "format": "unix",
                "integration_time": _quantity(
                    float(np.nanmedian(interval))
                    if np.isfinite(interval).any()
                    else 0.0,
                    "s",
                ),
            },
        ),
        "field_name": ("time", _str([field] * len(part["times"]))[t0:t1]),
        "scan_name": ("time", scans[t0:t1], {"scan_intents": ["UNSPECIFIED"]}),
    }
    if first:
        names = meta["antenna"]["NAME"]
        ref = spw["REF_FREQUENCY"][sid]
        observer = FREQ_REF.get(int(spw["MEAS_FREQ_REF"][sid] or 5), "TOPO")
        width_attr = float(width[0]) if np.all(width == width[0]) else width.tolist()
        coords.update(
            {
                "baseline_id": np.arange(len(part["pairs"]), dtype=np.int64),
                "baseline_antenna1_name": (
                    "baseline_id",
                    _str([names[i] for i in part["pairs"][:, 0]]),
                ),
                "baseline_antenna2_name": (
                    "baseline_id",
                    _str([names[i] for i in part["pairs"][:, 1]]),
                ),
                "frequency": (
                    "frequency",
                    freq,
                    {
                        "type": "spectral_coord",
                        "units": "Hz",
                        "observer": observer,
                        "spectral_window_name": f"{spw['NAME'][sid] or 'spw'}_{sid}",
                        "spectral_window_intents": ["UNSPECIFIED"],
                        "reference_frequency": {
                            "attrs": {
                                "units": "Hz",
                                "observer": observer,
                                "type": "spectral_coord",
                            },
                            "data": float(ref),
                            "dims": [],
                        },
                        "channel_width": _quantity(width_attr, "Hz"),
                    },
                ),
                "MSV2_CHANNEL": ("frequency", perm.astype(np.int32)),
                "MSV2_CHAN_WIDTH": ("frequency", width),
                "polarization": _str([CODES_CORR[int(c)] for c in part["corr"]]),
                "uvw_label": ["u", "v", "w"],
            }
        )
    return xr.Dataset(data, coords=coords)


def ms_to_store(ms, store, time_rows=None, executor=None, overwrite=False):
    """Write MSv2 `ms` as a processing set at `store`; returns a summary.
    `executor` (a `core_tasks.Executor`) runs the export tasks; the parent
    writes each block, in plan order, as whole zarr chunks of `time_rows`
    times (None: by `CHUNK_BYTES`)."""
    import zarr

    from . import core_tasks

    store = Path(store)
    if store.exists():
        if not overwrite:
            raise FileExistsError(f"{store} exists")
        shutil.rmtree(store)
    layout, specs = plan_export(ms, time_rows)
    by_name = {p["name"]: p for p in layout["parts"]}
    zarr.open_group(
        str(store), mode="w-", zarr_format=3, attributes={"type": "processing_set"}
    )
    ex = executor or core_tasks.INLINE
    written = {}
    exactness = {}
    weight_from = {}
    for spec, block in zip(specs, ex.map(specs)):
        name = spec.key["partition"]
        part = by_name[name]
        t0, t1 = int(spec.key["t0"]), int(spec.key["t1"])
        first = name not in written
        ds = _block_dataset(layout, part, block, t0, t1, first)
        e = exactness.setdefault(
            name,
            {
                "weight_spectrum": True,
                "sigma_spectrum": "SIGMA_SPECTRUM" in block,
                "time_centroid_exact": True,
            },
        )
        e["weight_spectrum"] &= block["weight_from"] == "WEIGHT_SPECTRUM"
        e["sigma_spectrum"] &= "SIGMA_SPECTRUM" in block
        e["time_centroid_exact"] &= block["MSV2_TIME_CENTROID_EXACT"]
        weight_from.setdefault(name, set()).add(block["weight_from"])
        if first:
            enc = {}
            for v in ds.data_vars:
                if "time" in ds[v].dims:
                    chunks = tuple(
                        part["time_rows"] if d == "time" else ds.sizes[d]
                        for d in ds[v].dims
                    )
                    enc[v] = {"chunks": chunks, "compressors": (_compressor(),)}
            ds.to_zarr(
                str(store),
                group=name,
                mode="w-",
                zarr_format=3,
                consolidated=False,
                encoding=enc,
            )
            written[name] = t1
        else:
            if t0 != written[name]:
                raise RuntimeError(f"{name}: block {t0} after {written[name]}")
            keep = [v for v in ds.variables if "time" in ds[v].dims]
            ds[keep].to_zarr(
                str(store),
                group=name,
                mode="a",
                append_dim="time",
                zarr_format=3,
                consolidated=False,
            )
            written[name] = t1
    for part in layout["parts"]:
        name = part["name"]
        group = zarr.open_group(str(store), path=name, mode="r+")
        group.attrs.update(_partition_attrs(layout, part, exactness[name]))
        _antenna_xds(layout["meta"]).to_zarr(
            str(store),
            group=f"{name}/antenna_xds",
            mode="w-",
            zarr_format=3,
            consolidated=False,
        )
        for col in layout["data_columns"]:
            group_name = GROUPS[col][0]
            _field_xds(layout["meta"], part["field_id"]).to_zarr(
                str(store),
                group=f"{name}/field_and_source_{group_name}_xds",
                mode="w-",
                zarr_format=3,
                consolidated=False,
            )
    zarr.consolidate_metadata(str(store))
    return {
        "store": str(store),
        "partitions": [p["name"] for p in layout["parts"]],
        "rows": int(sum(p["nrows"] for p in layout["parts"])),
        "tasks": len(specs),
        "weight_from": {k: sorted(v) for k, v in weight_from.items()},
    }


# -- store -> MSv2 ---------------------------------------------------------------


@functools.lru_cache(maxsize=4)
def _open(store):
    import xarray

    return xarray.open_datatree(str(store), engine="zarr", chunks=None)


def _snel_attrs(node):
    attrs = legacy.modern(dict(node.attrs)).get("snel_msv2")
    return attrs if isinstance(attrs, dict) else None


def _contiguous(ids):
    """ids as given when they are 0..n-1 in some order, else renumbered by
    first appearance."""
    uniq = list(dict.fromkeys(ids))
    if sorted(uniq) == list(range(len(uniq))):
        return list(ids), len(uniq)
    index = {v: i for i, v in enumerate(uniq)}
    return [index[v] for v in ids], len(uniq)


def plan_import(store, block_rows=DEFAULT_BLOCK_ROWS):
    """The MSv2 layout of `store` and its `msv4-import` chunk specs."""
    from . import core_tasks

    ps = msv4.open_processing_set(store)
    if ps.refused:
        raise ValueError(f"{store}: partitions refused: {ps.refused}")
    parts = ps.partitions("base")
    if not parts:
        raise ValueError(f"{store}: no visibility partition")
    tree = ps.tree
    # Antennas: the union in order of first appearance (snelkat's own stores
    # hold the whole MSv2 ANTENNA table in its order).
    antennas, ant_rows = [], {}
    for part in parts:
        ant = part.node["antenna_xds"].ds
        for i, name in enumerate(str(a) for a in ant["antenna_name"].values):
            if name not in ant_rows:
                ant_rows[name] = (part.name, i)
                antennas.append(name)
    aindex = {a: i for i, a in enumerate(antennas)}
    fmap = msv4.field_map(parts)
    info = []
    for k, part in enumerate(parts):
        node = part.node
        ds = part.ds
        own = _snel_attrs(node)
        groups = node.attrs["data_groups"]
        columns = {
            col: groups[g]["correlated_data"]
            for col, (g, _) in GROUPS.items()
            if g in groups and groups[g].get("correlated_data") in ds
        }
        if "MSV2_CHANNEL" in ds.coords:
            to_ms = np.argsort(np.asarray(ds["MSV2_CHANNEL"].values), kind="stable")
        else:
            to_ms = np.arange(len(part.frequency))
        ti, bi = part.cells()
        stored_field = str(part.field_name[0]) if len(part.field_name) else ""
        info.append(
            {
                "name": part.name,
                "part": part,
                "own": own,
                "columns": columns,
                "to_ms": to_ms,
                "ti": ti,
                "bi": bi,
                "ant1": np.asarray(
                    [aindex[part.antenna_names[i]] for i in part.antenna1], np.int32
                ),
                "ant2": np.asarray(
                    [aindex[part.antenna_names[i]] for i in part.antenna2], np.int32
                ),
                "freq": part.frequency[to_ms],
                "pol": part.polarization,
                "fields": [str(f) for f in part.field_name],
                "stored_field": stored_field,
                "row_ids": (
                    np.asarray(ds["MSV2_ROW_ID"].values)[ti, bi]
                    if "MSV2_ROW_ID" in ds
                    else None
                ),
            }
        )
    # Columns common to every partition.
    data_columns = [c for c in GROUPS if all(c in p["columns"] for p in info)]
    if "DATA" not in data_columns:
        raise ValueError(f"{store}: a partition has no base correlated data")
    # Rows.
    nrow = int(sum(len(p["ti"]) for p in info))
    pk = np.concatenate(
        [np.full(len(p["ti"]), k, np.int64) for k, p in enumerate(info)]
    )
    tk = np.concatenate([p["ti"] for p in info])
    bk = np.concatenate([p["bi"] for p in info])
    ids = [p["row_ids"] for p in info]
    order = None
    if all(i is not None for i in ids):
        flat = np.concatenate(ids)
        if np.array_equal(np.sort(flat), np.arange(nrow)):
            order = np.empty(nrow, np.int64)
            order[flat] = np.arange(nrow)
    rows_from = "MSV2_ROW_ID" if order is not None else "time, partition, baseline"
    if order is None:
        tval = np.concatenate([p["part"].time[p["ti"]] for p in info])
        order = np.lexsort((bk, pk, tval))
    pk, tk, bk = pk[order], tk[order], bk[order]
    # Setups and ids.
    setups = []
    for p in info:
        own = p["own"] or {}
        setups.append(
            (
                own.get("data_desc_id"),
                own.get("spectral_window_id"),
                own.get("polarization_id"),
                own.get("observation_id", 0),
                own.get("field_id"),
            )
        )
    if all(s[0] is not None for s in setups):
        ddid = [s[0] for s in setups]
        spw = [s[1] for s in setups]
        pol = [s[2] for s in setups]
    else:
        keys = [(tuple(p["freq"].tolist()), p["pol"]) for p in info]
        ddid = spw = pol = [list(dict.fromkeys(keys)).index(k) for k in keys]
        pkeys = [p["pol"] for p in info]
        pol = [list(dict.fromkeys(pkeys)).index(k) for k in pkeys]
    obs = [s[3] for s in setups]
    ddid, _ = _contiguous(ddid)
    spw, _ = _contiguous(spw)
    pol, _ = _contiguous(pol)
    fields = {}
    for p, s in zip(info, setups):
        for stored in dict.fromkeys(p["fields"]):
            name, fid = fmap.get(stored, (stored, None))
            if s[4] is not None:
                fid = s[4]
            fields[stored] = [name, fid]
    known = {f[1] for f in fields.values() if f[1] is not None}
    nxt = max(known) + 1 if known else 0
    for stored, f in fields.items():
        if f[1] is None:
            f[1] = nxt
            nxt += 1
    shapes = [(len(p["freq"]), len(p["pol"])) for p in info]
    fixed = len(set(shapes)) == 1
    layout = {
        "store": str(store),
        "info": info,
        "antennas": antennas,
        "ant_rows": ant_rows,
        "data_columns": data_columns,
        "nrow": nrow,
        "rows_from": rows_from,
        "ddid": ddid,
        "spw": spw,
        "pol": pol,
        "obs": obs,
        "fields": fields,
        "fixed": fixed,
        "shapes": shapes,
        "weight_spectrum": all(
            (p["own"] or {}).get("weight_spectrum", True) for p in info
        ),
        "sigma_spectrum": all("SIGMA_SPECTRUM" in p["part"].ds for p in info),
        "tree": tree,
    }
    specs = []
    step = max(1, int(block_rows))
    start = 0
    shape_of_row = np.asarray([shapes[k] for k in range(len(info))])[pk]
    while start < nrow:
        stop = min(start + step, nrow)
        same = np.flatnonzero(
            np.any(shape_of_row[start:stop] != shape_of_row[start], axis=1)
        )
        if len(same):
            stop = start + int(same[0])
        specs.append(
            core_tasks.ChunkSpec(
                stage="msv4-convert",
                kind="msv4-import",
                index=len(specs),
                ms=str(store),
                key={"r0": start, "r1": stop},
                params={
                    "partitions": [p["name"] for p in info],
                    "data_columns": data_columns,
                    "weight_spectrum": layout["weight_spectrum"],
                    "sigma_spectrum": layout["sigma_spectrum"],
                },
                arrays={"p": pk[start:stop], "t": tk[start:stop], "b": bk[start:stop]},
            )
        )
        start = stop
    return layout, specs


def run_import(spec, source=None):
    """One block of MSv2 rows from the store's cells, in MSv2 order."""
    tree = _open(spec.ms)
    a, p = spec.arrays, spec.params
    pk, tk, bk = a["p"], a["t"], a["b"]
    n = len(pk)
    out = {}
    for k in np.unique(pk):
        name = p["partitions"][int(k)]
        node = tree[name]
        ds = node.ds
        groups = node.attrs["data_groups"]
        sel = np.flatnonzero(pk == k)
        t, b = tk[sel], bk[sel]
        lo, hi = int(t.min()), int(t.max()) + 1
        slab = ds.isel(time=slice(lo, hi))
        if "MSV2_CHANNEL" in ds.coords:
            to_ms = np.argsort(np.asarray(ds["MSV2_CHANNEL"].values), kind="stable")
        else:
            to_ms = None

        def cells(var, chan=False, slab=slab, t=t, b=b, lo=lo, to_ms=to_ms):
            v = np.asarray(slab[var].values)[t - lo, b]
            if chan and to_ms is not None:
                v = v[:, to_ms]
            return v

        def put(col, values, sel=sel):
            if col not in out:
                out[col] = np.empty((n,) + values.shape[1:], values.dtype)
            out[col][sel] = values

        for col in p["data_columns"]:
            g = GROUPS[col][0]
            put(col, cells(groups[g]["correlated_data"], True))
        flag_var = groups["base"]["flag"]
        flag = cells(flag_var, True)
        if flag.dtype != np.bool_:
            if flag.dtype != np.uint8:
                raise ValueError(
                    f"{name}: {flag_var} has dtype {flag.dtype}, not bool or uint8"
                )
            bad = flag > 1
            if bad.any():
                values = np.unique(flag[bad])[:8].tolist()
                raise ValueError(
                    f"{name}: {flag_var} is uint8 with values "
                    f"{values} other than 0 and 1"
                )
            flag = flag != 0
        put("FLAG", flag)
        weight_var = node_weight(node, ds)
        spectrum = cells(weight_var, True).astype(np.float32)
        put("WEIGHT_SPECTRUM", spectrum)
        if "MSV2_WEIGHT" in ds:
            put("WEIGHT", cells("MSV2_WEIGHT"))
        else:
            put("WEIGHT", spectrum.astype(np.float64).mean(axis=1).astype(np.float32))
        if "SIGMA_SPECTRUM" in ds:
            sigma_spec = cells("SIGMA_SPECTRUM", True).astype(np.float32)
            if p["sigma_spectrum"]:
                put("SIGMA_SPECTRUM", sigma_spec)
        else:
            sigma_spec = None
        if "MSV2_SIGMA" in ds:
            put("SIGMA", cells("MSV2_SIGMA"))
        elif sigma_spec is not None:
            put("SIGMA", sigma_spec.astype(np.float64).mean(axis=1).astype(np.float32))
        else:
            w = out["WEIGHT"][sel].astype(np.float64)
            with np.errstate(divide="ignore"):
                s = np.where(w > 0, 1.0 / np.sqrt(np.where(w > 0, w, 1.0)), 0.0)
            put("SIGMA", s.astype(np.float32))
        put("UVW", cells(groups["base"].get("uvw", "UVW")))
        time = np.asarray(slab["time"].values)[t - lo] + C
        put("TIME", time)
        if "TIME_CENTROID" in ds:
            put("TIME_CENTROID", cells("TIME_CENTROID") + C)
        else:
            put("TIME_CENTROID", time)
        if "MSV2_INTERVAL" in ds:
            interval = cells("MSV2_INTERVAL")
        else:
            it = ds["time"].attrs.get("integration_time") or {}
            value = it.get("data", 0.0) if isinstance(it, dict) else it
            interval = np.full(len(sel), float(value))
        put("INTERVAL", interval)
        if "EFFECTIVE_INTEGRATION_TIME" in ds:
            put("EXPOSURE", cells("EFFECTIVE_INTEGRATION_TIME"))
        else:
            put("EXPOSURE", interval)
        if "MSV2_FLAG_ROW" in ds:
            put("FLAG_ROW", cells("MSV2_FLAG_ROW"))
        else:
            put("FLAG_ROW", np.zeros(len(sel), bool))
    return out


def node_weight(node, ds):
    groups = node.attrs["data_groups"]
    names = {groups[g].get("weight") for g in groups} - {None}
    if len(names) == 1:
        return names.pop()
    corrected = groups.get("corrected", {}).get("weight")
    if corrected in ds:
        return corrected
    raise ValueError(
        f"{node.name}: data groups name weights {sorted(names)}; the weight to "
        "write is not known (research/msv4-weights.md)"
    )


def _main_desc(layout):
    t = core_ms_write
    columns = ["DATA"] + [c for c in layout["data_columns"] if c != "DATA"]
    spec_cols = {c: (0j, "complex") for c in columns}
    if layout["weight_spectrum"]:
        spec_cols["WEIGHT_SPECTRUM"] = (0.0, "float")
    if layout["sigma_spectrum"]:
        spec_cols["SIGMA_SPECTRUM"] = (0.0, "float")
    desc, dminfo = [], {}
    if layout["fixed"]:
        nchan, ncorr = layout["shapes"][0]
        tile_rows = max(1, 32768 // max(1, nchan * ncorr))
        names = list(spec_cols) + ["FLAG"]
        for i, name in enumerate(names):
            if name == "FLAG":
                desc.append(t.makearrcoldesc("FLAG", False, shape=[nchan, ncorr]))
            else:
                value, kind = spec_cols[name]
                desc.append(
                    t.makearrcoldesc(name, value, shape=[nchan, ncorr], valuetype=kind)
                )
            dminfo[f"*{i + 1}"] = {
                "TYPE": "TiledColumnStMan",
                "NAME": f"Tiled{name.title().replace('_', '')}",
                "COLUMNS": [name],
                "SPEC": {"DEFAULTTILESHAPE": [ncorr, nchan, tile_rows]},
            }
    else:
        for name, (value, kind) in spec_cols.items():
            desc.append(t.makearrcoldesc(name, value, ndim=2, valuetype=kind))
    return desc, dminfo


def _write_subtables(ms, layout):
    tree = layout["tree"]
    info = layout["info"]

    def sub(name, nrow):
        t = core_ms_write.table(str(Path(ms) / name), readonly=False)
        if nrow:
            t.addrows(nrow)
        return t

    # ANTENNA and FEED from each antenna's first partition.
    names = layout["antennas"]
    nant = len(names)
    pos = np.zeros((nant, 3))
    diameter = np.zeros(nant)
    mount, station = [""] * nant, [""] * nant
    pol_type = [["X", "Y"] for _ in range(nant)]
    angle = np.zeros((nant, 2))
    telescope = ""
    for i, name in enumerate(names):
        pname, j = layout["ant_rows"][name]
        ant = tree[pname]["antenna_xds"].ds
        telescope = telescope or str(ant.attrs.get("overall_telescope_name", ""))
        if "ANTENNA_POSITION" in ant:
            pos[i] = np.asarray(
                ant["ANTENNA_POSITION"].transpose("antenna_name", ...).values
            )[j]
        if "ANTENNA_DISH_DIAMETER" in ant:
            diameter[i] = float(ant["ANTENNA_DISH_DIAMETER"].values[j])
        if "mount" in ant.coords:
            mount[i] = str(ant["mount"].values[j])
        if "station_name" in ant.coords:
            station[i] = str(ant["station_name"].values[j])
        if "polarization_type" in ant.coords:
            pol_type[i] = [
                str(x) for x in np.asarray(ant["polarization_type"].values)[j]
            ]
        if "ANTENNA_RECEPTOR_ANGLE" in ant:
            angle[i] = np.asarray(ant["ANTENNA_RECEPTOR_ANGLE"].values, np.float64)[j]
    with sub("ANTENNA", nant) as t:
        t.putcol("NAME", np.asarray(names))
        t.putcol("STATION", np.asarray(station))
        t.putcol("TYPE", np.asarray(["GROUND-BASED"] * nant))
        t.putcol("MOUNT", np.asarray(mount))
        t.putcol("POSITION", pos)
        t.putcol("OFFSET", np.zeros((nant, 3)))
        t.putcol("DISH_DIAMETER", diameter)
        t.putcol("FLAG_ROW", np.zeros(nant, bool))
    with sub("FEED", nant) as t:
        t.putcol("ANTENNA_ID", np.arange(nant, dtype=np.int32))
        t.putcol("FEED_ID", np.zeros(nant, np.int32))
        t.putcol("SPECTRAL_WINDOW_ID", np.full(nant, -1, np.int32))
        t.putcol("TIME", np.zeros(nant))
        t.putcol("INTERVAL", np.zeros(nant))
        t.putcol("NUM_RECEPTORS", np.full(nant, 2, np.int32))
        t.putcol("BEAM_ID", np.full(nant, -1, np.int32))
        for i in range(nant):
            t.putcell("BEAM_OFFSET", i, np.zeros((2, 2)))
            t.putcell("POLARIZATION_TYPE", i, np.asarray(pol_type[i]))
            t.putcell("POL_RESPONSE", i, np.eye(2, dtype=np.complex64))
            t.putcell("RECEPTOR_ANGLE", i, angle[i])
        t.putcol("POSITION", np.zeros((nant, 3)))
    # SPECTRAL_WINDOW, POLARIZATION, DATA_DESCRIPTION.
    nspw = max(layout["spw"]) + 1
    npol = max(layout["pol"]) + 1
    ndd = max(layout["ddid"]) + 1
    spw_part, pol_part, dd_rows = {}, {}, {}
    for k, p in enumerate(info):
        spw_part.setdefault(layout["spw"][k], p)
        pol_part.setdefault(layout["pol"][k], p)
        dd_rows.setdefault(layout["ddid"][k], (layout["spw"][k], layout["pol"][k]))
    with sub("SPECTRAL_WINDOW", nspw) as t:
        for s in range(nspw):
            p = spw_part[s]
            fattrs = p["part"].ds["frequency"].attrs
            freq = p["freq"]
            if "MSV2_CHAN_WIDTH" in p["part"].ds.coords:
                width = np.asarray(p["part"].ds["MSV2_CHAN_WIDTH"].values)[p["to_ms"]]
            else:
                cw = fattrs.get("channel_width")
                cw = cw.get("data") if isinstance(cw, dict) else cw
                width = np.broadcast_to(
                    np.asarray(cw if cw is not None else 0.0, np.float64), freq.shape
                ).copy()
                width = width[p["to_ms"]] if width.shape == freq.shape else width
            ref = fattrs.get("reference_frequency")
            ref = ref.get("data") if isinstance(ref, dict) else ref
            ref = float(ref) if ref is not None else float(freq[0])
            observer = str(fattrs.get("observer", "TOPO")).upper()
            name = str(fattrs.get("spectral_window_name", f"spw_{s}"))
            name = name.removesuffix(f"_{s}")
            t.putcell("CHAN_FREQ", s, freq)
            t.putcell("CHAN_WIDTH", s, width)
            t.putcell("EFFECTIVE_BW", s, np.abs(width))
            t.putcell("RESOLUTION", s, np.abs(width))
            t.putcell("REF_FREQUENCY", s, ref)
            t.putcell("NUM_CHAN", s, np.int32(len(freq)))
            t.putcell("TOTAL_BANDWIDTH", s, float(np.abs(width).sum()))
            t.putcell("MEAS_FREQ_REF", s, np.int32(FREQ_CODE.get(observer, 5)))
            t.putcell("NAME", s, name)
            t.putcell("NET_SIDEBAND", s, np.int32(1))
            t.putcell("FREQ_GROUP", s, np.int32(0))
            t.putcell("FREQ_GROUP_NAME", s, "")
            t.putcell("IF_CONV_CHAIN", s, np.int32(0))
            t.putcell("FLAG_ROW", s, False)
    with sub("POLARIZATION", npol) as t:
        for s in range(npol):
            names_p = pol_part[s]["pol"]
            corr = np.asarray([msv4.CORR_CODES[c] for c in names_p], np.int32)
            product = np.asarray(
                [[0 if c[0] in "XR" else 1, 0 if c[1] in "XR" else 1] for c in names_p],
                np.int32,
            )
            t.putcell("NUM_CORR", s, np.int32(len(corr)))
            t.putcell("CORR_TYPE", s, corr)
            t.putcell("CORR_PRODUCT", s, product)
            t.putcell("FLAG_ROW", s, False)
    with sub("DATA_DESCRIPTION", ndd) as t:
        for d in range(ndd):
            s, q = dd_rows[d]
            t.putcell("SPECTRAL_WINDOW_ID", d, np.int32(s))
            t.putcell("POLARIZATION_ID", d, np.int32(q))
            t.putcell("FLAG_ROW", d, False)
    # FIELD: rows 0..max id; ids no partition names get empty rows.
    fields = layout["fields"]
    nfield = max(f[1] for f in fields.values()) + 1
    fname = [""] * nfield
    fdir = np.zeros((nfield, 1, 2))
    for k, p in enumerate(info):
        for fs in msv4._field_source_nodes(p["part"].node):
            ds = fs.ds
            if "field_name" not in ds.coords:
                continue
            stored = [str(v) for v in np.atleast_1d(ds["field_name"].values)]
            direction = None
            if "FIELD_PHASE_CENTER_DIRECTION" in ds:
                var = ds["FIELD_PHASE_CENTER_DIRECTION"]
                units = var.attrs.get("units")
                if units in ("rad", ["rad", "rad"]):
                    scale = 1.0
                elif units in ("deg", ["deg", "deg"]):
                    scale = np.pi / 180.0
                else:
                    raise ValueError(
                        f"{p['name']}: FIELD_PHASE_CENTER_DIRECTION units "
                        f"{units!r}, not rad or deg"
                    )
                direction = np.asarray(var.values, np.float64).reshape(len(stored), -1)
                if scale != 1.0:
                    direction = direction * scale
            for j, s in enumerate(stored):
                if s in fields:
                    name, fid = fields[s]
                    fname[fid] = name
                    if direction is not None:
                        fdir[fid, 0] = direction[j, :2]
    for s, (name, fid) in fields.items():
        fname[fid] = fname[fid] or name
    with sub("FIELD", nfield) as t:
        for i in range(nfield):
            for col in ("DELAY_DIR", "PHASE_DIR", "REFERENCE_DIR"):
                t.putcell(col, i, fdir[i])
        t.putcol("NAME", np.asarray(fname))
        t.putcol("CODE", np.asarray([""] * nfield))
        t.putcol("TIME", np.zeros(nfield))
        t.putcol("NUM_POLY", np.zeros(nfield, np.int32))
        t.putcol("SOURCE_ID", np.arange(nfield, dtype=np.int32))
        t.putcol("FLAG_ROW", np.zeros(nfield, bool))
    nobs = max(layout["obs"]) + 1
    with sub("OBSERVATION", nobs) as t:
        t.putcol("TELESCOPE_NAME", np.asarray([telescope] * nobs))
        for i in range(nobs):
            t.putcell("TIME_RANGE", i, np.zeros(2))
            t.putcell("LOG", i, np.asarray([""]))
            t.putcell("SCHEDULE", i, np.asarray([""]))
        t.putcol("OBSERVER", np.asarray([""] * nobs))
        t.putcol("PROJECT", np.asarray([""] * nobs))
        t.putcol("RELEASE_DATE", np.zeros(nobs))
        t.putcol("SCHEDULE_TYPE", np.asarray([""] * nobs))
        t.putcol("FLAG_ROW", np.zeros(nobs, bool))


def store_to_ms(
    store, ms, block_rows=DEFAULT_BLOCK_ROWS, executor=None, overwrite=False
):
    """Write processing set `store` as MSv2 `ms`; returns a summary."""
    from . import core_tasks

    ms = Path(ms)
    if ms.exists():
        if not overwrite:
            raise FileExistsError(f"{ms} exists")
        shutil.rmtree(ms)
    _open.cache_clear()
    layout, specs = plan_import(store, block_rows)
    desc, dminfo = _main_desc(layout)
    info = layout["info"]
    # Per-row ids from each row's partition.
    field_of = []
    for p in info:
        stored = p["fields"]
        field_of.append(
            np.asarray([layout["fields"][s][1] for s in stored], np.int32)
            if stored
            else np.zeros(0, np.int32)
        )
    scan_of = []
    for p in info:
        scans = []
        for s in p["part"].scan_name:
            try:
                scans.append(int(str(s)))
            except ValueError:
                scans.append(0)
        scan_of.append(np.asarray(scans, np.int32))
    t = core_ms_write.default_ms(str(ms), desc, dminfo)
    try:
        t.addrows(layout["nrow"])
        ex = executor or core_tasks.INLINE
        for spec, block in zip(specs, ex.map(specs)):
            r0, r1 = int(spec.key["r0"]), int(spec.key["r1"])
            n = r1 - r0
            pk, tk = spec.arrays["p"], spec.arrays["t"]
            ids = {
                "ANTENNA1": np.empty(n, np.int32),
                "ANTENNA2": np.empty(n, np.int32),
                "DATA_DESC_ID": np.empty(n, np.int32),
                "FIELD_ID": np.empty(n, np.int32),
                "SCAN_NUMBER": np.empty(n, np.int32),
                "OBSERVATION_ID": np.empty(n, np.int32),
            }
            for k in np.unique(pk):
                sel = pk == k
                p = info[int(k)]
                b = spec.arrays["b"][sel]
                ids["ANTENNA1"][sel] = p["ant1"][b]
                ids["ANTENNA2"][sel] = p["ant2"][b]
                ids["DATA_DESC_ID"][sel] = layout["ddid"][int(k)]
                ids["FIELD_ID"][sel] = field_of[int(k)][tk[sel]]
                ids["SCAN_NUMBER"][sel] = scan_of[int(k)][tk[sel]]
                ids["OBSERVATION_ID"][sel] = layout["obs"][int(k)]
            ids["ARRAY_ID"] = np.zeros(n, np.int32)
            ids["PROCESSOR_ID"] = np.full(n, -1, np.int32)
            ids["STATE_ID"] = np.full(n, -1, np.int32)
            ids["FEED1"] = np.zeros(n, np.int32)
            ids["FEED2"] = np.zeros(n, np.int32)
            for name, values in list(ids.items()) + list(block.items()):
                if name == "WEIGHT_SPECTRUM" and not layout["weight_spectrum"]:
                    continue
                t.putcol(name, values, startrow=r0, nrow=n)
    finally:
        t.close()
    _write_subtables(ms, layout)
    _open.cache_clear()
    return {
        "ms": str(ms),
        "rows": layout["nrow"],
        "rows_from": layout["rows_from"],
        "partitions": len(info),
        "tasks": len(specs),
        "fixed_shape": layout["fixed"],
    }
