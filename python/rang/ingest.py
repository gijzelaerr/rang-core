# SPDX-License-Identifier: MIT
"""`rang-core ingest`: a MeerKAT MVFv4 archive into a Measurement Set with
rang's own table writer, no python-casacore (issue #262).

    rang-core ingest SOURCE OUT.ms [--scans 1,3] [--targets NAME,...]
        [--antennas m000,...] [--channels A:B] [--no-auto] [--quack N]
        [--native-flags] [--chanbin N] [--timebin S] [--overwrite]

SOURCE is an RDB URL (with its token) or a local `.rdb` beside its chunk
store, as `rang.meerkat.open_mvf` opens it; katdal comes from the `[meerkat]`
extra. Rows come from `MvfLoader.iter_chunks`, which follows katdal's
`mvftoms.py` conventions (research/mk1-katdal.md); the subtables follow the
values `mvftoms.py` writes (katdal 0.24's `ms_extra.populate_*`, read as a
specification, no code used):

- ANTENNA: names, ECEF positions, diameters; ALT-AZ, GROUND-BASED.
- FEED: one per antenna, receptors X and Y at -90 deg, BEAM_ID 1.
- SPECTRAL_WINDOW: the selected channels' centres, CHAN_WIDTH = EFFECTIVE_BW
  = RESOLUTION = the channel width, REF_FREQUENCY the middle channel's, TOPO
  (5), NAME and FREQ_GROUP_NAME `none`.
- POLARIZATION: XX, XY, YX, YY (9-12); DATA_DESCRIPTION one row.
- FIELD and SOURCE: one row per target in order of first scan, the target's
  (ra, dec) at the first dump of its first scan; CODE `T`.
- STATE: `UNKNOWN`, then each target's intents (`bpcal` ->
  CALIBRATE_BANDPASS,CALIBRATE_FLUX; `gaincal` ->
  CALIBRATE_PHASE,CALIBRATE_AMPLI; `target` -> TARGET) in order of first
  use; MAIN's STATE_ID points at them.
- OBSERVATION: MeerKAT, the dataset's observer and experiment id, the time
  range of the selection.
- MAIN: SCAN_NUMBER counts written scans from 1; INTERVAL and EXPOSURE are
  the dump period; TIME_CENTROID = TIME; WEIGHT the channel mean of
  WEIGHT_SPECTRUM, SIGMA_SPECTRUM = WEIGHT_SPECTRUM**-0.5 and SIGMA =
  WEIGHT**-0.5; FLAG_ROW false; PROCESSOR_ID -1.

Known differences from an mvftoms MS (checked by
`tests/test_ingest_262.py` when python-casacore is installed):

- row order: baselines in `(ANTENNA1, ANTENNA2)` order within each dump,
  mvftoms in the archive's corrprod order; rows match by
  `(TIME, ANTENNA1, ANTENNA2)`;
- no FLAG_CATEGORY column (mvftoms writes FLAG again as one category);
- storage managers and tile shapes are rang's (as `rang-core split`'s);
- averaging (`--chanbin`, `--timebin`) uses `rang-core split`'s rule (a
  last shorter channel bin is kept); mvftoms drops the remainder channels.
  `--timebin` is rounded to whole dumps, as mvftoms' `--dumptime`, and the
  result equals an unaveraged ingest followed by `rang-core split` with that
  many dumps' seconds. Unaveraged ingest is the comparison.
"""

import argparse
import math
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np

from . import core_ms_write
from . import split as split_module

TAG_INTENTS = (
    ("gaincal", "CALIBRATE_PHASE,CALIBRATE_AMPLI"),
    ("bpcal", "CALIBRATE_BANDPASS,CALIBRATE_FLUX"),
    ("target", "TARGET"),
)
DAY = 86400.0


class IngestError(ValueError):
    """The archive or the selection cannot be ingested."""


def _intent(tags):
    """The scan's OBS_MODE from its target's tags, in the tags' order."""
    table = dict(TAG_INTENTS)
    return ",".join(table[t] for t in tags if t in table)


def _list(text):
    return [s.strip() for s in text.split(",") if s.strip()] if text else None


def _channels(text):
    if not text:
        return None
    first, _, last = text.partition(":")
    try:
        return slice(int(first) if first else None, int(last) if last else None)
    except ValueError:
        raise IngestError(
            f"--channels {text}: give FIRST:STOP, such as 100:3900"
        ) from None


def _scan_plan(loader):
    """[(target, tags, first timestamp)] of the scans iter_chunks writes, and
    the timestamps' span, in the order mvftoms writes them."""
    ds = loader.dataset
    scans, t0, t1 = [], None, None
    for _, state, target in ds.scans():
        if state not in loader.states or ds.shape[0] < loader.min_scan_dumps:
            continue
        stamps = ds.timestamps[:]
        scans.append((target, list(target.tags), float(stamps[0])))
        t0 = stamps[0] if t0 is None else min(t0, stamps[0])
        t1 = stamps[-1] if t1 is None else max(t1, stamps[-1])
    return scans


def _main_desc(nchan, ncorr, sigma_spectrum=True):
    w = core_ms_write
    tile = max(1, 32768 // max(1, nchan * ncorr))
    names = ["DATA", "WEIGHT_SPECTRUM", "SIGMA_SPECTRUM", "FLAG"]
    if not sigma_spectrum:
        names.remove("SIGMA_SPECTRUM")
    kinds = {"DATA": (0j, "complex"), "WEIGHT_SPECTRUM": (0.0, "float"),
             "SIGMA_SPECTRUM": (0.0, "float")}  # fmt: skip
    desc = [
        w.makearrcoldesc(n, kinds[n][0], shape=[nchan, ncorr], valuetype=kinds[n][1])
        for n in names
        if n != "FLAG"
    ] + [
        w.makearrcoldesc("FLAG", False, shape=[nchan, ncorr]),
        w.makearrcoldesc("WEIGHT", 0.0, shape=[ncorr], valuetype="float"),
        w.makearrcoldesc("SIGMA", 0.0, shape=[ncorr], valuetype="float"),
    ]
    dminfo = {
        f"*{i + 1}": {
            "TYPE": "TiledColumnStMan",
            "NAME": f"Tiled{name.title().replace('_', '')}",
            "COLUMNS": [name],
            "SPEC": {
                "DEFAULTTILESHAPE": [ncorr, nchan, tile * (8 if name == "FLAG" else 1)]
            },
        }
        for i, name in enumerate(names)
    }
    return desc, dminfo


def _average_chunk(chunk, nbl, dumps_per_bin, chan_starts, dump_period):
    """`rang-core split`'s rule on one loader chunk (time-major rows, `nbl`
    baselines per dump); time bins of `dumps_per_bin` dumps from the chunk's
    first dump."""
    nrow = len(chunk["TIME"])
    dump = np.arange(nrow) // nbl
    bl = np.arange(nrow) % nbl
    tbin = dump // dumps_per_bin
    order = np.lexsort((dump, bl, tbin))  # bin, then baseline, then dump
    starts = np.flatnonzero(
        np.r_[
            True,
            (tbin[order][1:] != tbin[order][:-1]) | (bl[order][1:] != bl[order][:-1]),
        ]
    )
    data = chunk["DATA"][order].astype(np.complex128)
    flag = chunk["FLAG"][order]
    weight = chunk["WEIGHT_SPECTRUM"][order].astype(np.float64)
    d, f, ws = split_module.average(data, flag, weight, starts, chan_starts)
    rows = order[starts]
    counts = np.diff(np.r_[starts, nrow])
    tm = chunk["TIME"][order]
    lo = np.minimum.reduceat(tm - dump_period / 2, starts)
    hi = np.maximum.reduceat(tm + dump_period / 2, starts)
    row_w = np.where(flag, 0.0, weight).sum((1, 2))
    srw = np.add.reduceat(row_w, starts)
    uvw = chunk["UVW"][order]
    uvw_w = (
        np.add.reduceat(uvw * row_w[:, None], starts)
        / np.where(srw > 0, srw, 1)[:, None]
    )
    uvw_m = np.add.reduceat(uvw, starts) / counts[:, None]
    out = {
        "ANTENNA1": chunk["ANTENNA1"][rows],
        "ANTENNA2": chunk["ANTENNA2"][rows],
        "SCAN_NUMBER": chunk["SCAN_NUMBER"][rows],
        "FIELD_ID": chunk["FIELD_ID"][rows],
        "DATA": d.astype(np.complex64),
        "FLAG": f,
        "WEIGHT_SPECTRUM": ws,  # float64 until written, as rang-core split
        "TIME": (lo + hi) / 2,
        "TIME_CENTROID": np.add.reduceat(tm, starts) / counts,
        "INTERVAL": hi - lo,
        "EXPOSURE": dump_period * counts,
        "UVW": np.where((srw > 0)[:, None], uvw_w, uvw_m),
    }
    # output rows time-major, as the input
    again = np.lexsort((out["ANTENNA2"], out["ANTENNA1"], out["TIME"]))
    return {k: v[again] for k, v in out.items()}


def ingest(
    source,
    out,
    scans=None,
    targets=None,
    antennas=None,
    channels=None,
    autos=True,
    quack=1,
    native_flags=False,
    flags="all",
    sigma_spectrum=True,
    chanbin=1,
    timebin=0.0,
    overwrite=False,
    log=None,
    **open_kwargs,
):
    """Write MVF archive `source` (selected) as MS `out`; returns a summary."""
    from . import meerkat

    started = time.perf_counter()
    out = Path(out)
    if out.exists():
        if not overwrite:
            raise IngestError(f"{out} exists; pass --overwrite")
        if not out.is_dir():
            raise IngestError(f"{out} exists and is not a directory")
    if (
        isinstance(chanbin, bool)
        or chanbin < 1
        or isinstance(timebin, bool)
        or not math.isfinite(float(timebin))
        or timebin < 0
    ):
        raise IngestError("--chanbin is 1 or more and --timebin 0 or more")
    loader = meerkat.open_mvf(source, upgrade_flags=not native_flags, **open_kwargs)
    loader.select(
        scans=scans,
        targets=targets,
        antennas=antennas,
        channels=channels,
        autos=autos,
        flags=meerkat.NATIVE_FLAGS if native_flags else flags,
        dumps=slice(int(quack), None) if quack else None,
    )
    ds = loader.dataset
    plan = _scan_plan(loader)
    if not plan:
        raise IngestError("the selection holds no track or scan dumps of 2 or more")
    freqs = np.asarray(ds.channel_freqs, np.float64)
    nchan_in = len(freqs)
    chan_starts = split_module.chan_bins(nchan_in, int(chanbin))
    dump_period = float(ds.dump_period)
    dumps_per_bin = max(1, int(np.round(timebin / dump_period))) if timebin else 1
    averaging = int(chanbin) > 1 or dumps_per_bin > 1
    nbl = len(meerkat.baselines(len(ds.ants), autos)[0])

    # STATE ids per scan, as mvftoms numbers them
    obs_modes = ["UNKNOWN"]
    state_of_scan = []
    fields = []  # (name, target, first timestamp)
    for target, tags, first in plan:
        mode = _intent(tags)
        if mode and mode not in obs_modes:
            obs_modes.append(mode)
        state_of_scan.append(obs_modes.index(mode) if mode in obs_modes else 0)
        if target.name not in [f[0] for f in fields]:
            fields.append((target.name, target, first))

    nchan_out, ncorr = len(chan_starts), len(meerkat.CORR_NAMES)
    desc, dminfo = _main_desc(nchan_out, ncorr, sigma_spectrum)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out.parent / f".{out.name}.partial-{os.getpid()}"
    shutil.rmtree(tmp_out, ignore_errors=True)
    row = 0
    try:
        w = core_ms_write.default_ms(str(tmp_out), desc, dminfo)
        try:
            dumps = dumps_per_bin * max(1, 8 // dumps_per_bin) if averaging else None
            for chunk in loader.iter_chunks(dumps=dumps):
                if averaging:
                    chunk = _average_chunk(
                        chunk, nbl, dumps_per_bin, chan_starts, dump_period
                    )
                else:
                    width = np.full(len(chunk["TIME"]), dump_period)
                    chunk["TIME_CENTROID"] = chunk["TIME"]
                    chunk["INTERVAL"] = chunk["EXPOSURE"] = width
                n = len(chunk["TIME"])
                ws = chunk["WEIGHT_SPECTRUM"]
                if averaging:  # rang-core split's rule, in float64
                    rw = split_module._row_weight(ws, chunk["FLAG"])
                    with np.errstate(divide="ignore"):
                        sigma = np.where(rw > 0, 1 / np.sqrt(rw), 0).astype(np.float32)
                    weight, ws = rw.astype(np.float32), ws.astype(np.float32)
                    with np.errstate(divide="ignore"):
                        sigsp = np.where(ws > 0, 1 / np.sqrt(ws), 0).astype(np.float32)
                else:  # mvftoms': the channel mean
                    weight = np.mean(ws, axis=1)
                    with np.errstate(divide="ignore"):
                        sigma = weight**-0.5
                        sigsp = ws**-0.5
                put = {
                    "ANTENNA1": chunk["ANTENNA1"].astype(np.int32),
                    "ANTENNA2": chunk["ANTENNA2"].astype(np.int32),
                    "DATA": chunk["DATA"],
                    "FLAG": chunk["FLAG"],
                    "WEIGHT_SPECTRUM": ws,
                    "SIGMA_SPECTRUM": sigsp,
                    "WEIGHT": weight,
                    "SIGMA": sigma,
                    "UVW": chunk["UVW"],
                    "TIME": chunk["TIME"],
                    "TIME_CENTROID": chunk["TIME_CENTROID"],
                    "INTERVAL": chunk["INTERVAL"],
                    "EXPOSURE": chunk["EXPOSURE"],
                    "SCAN_NUMBER": chunk["SCAN_NUMBER"].astype(np.int32),
                    "FIELD_ID": chunk["FIELD_ID"].astype(np.int32),
                    "STATE_ID": np.asarray(state_of_scan, np.int32)[
                        chunk["SCAN_NUMBER"] - 1
                    ],
                    "PROCESSOR_ID": np.full(n, -1, np.int32),
                }
                if not sigma_spectrum:
                    del put["SIGMA_SPECTRUM"]
                w.addrows(n)
                for name, values in put.items():
                    w.putcol(name, np.ascontiguousarray(values), startrow=row, nrow=n)
                row += n
                if log:
                    log(f"{row} rows")
        finally:
            w.close()
        if row == 0:
            raise IngestError("no rows written")
        widths = np.add.reduceat(
            np.full(nchan_in, float(ds.channel_width)), chan_starts
        )
        centres = np.add.reduceat(freqs, chan_starts) / np.diff(
            np.r_[chan_starts, nchan_in]
        )
        _subtables(tmp_out, ds, fields, obs_modes, centres, widths, final_out=out)
        if out.exists():
            shutil.rmtree(out)
        os.replace(tmp_out, out)
    except BaseException:
        shutil.rmtree(tmp_out, ignore_errors=True)
        raise
    return {
        "source": meerkat.public_source(source),
        "out": str(out),
        "rows": int(row),
        "channels": int(nchan_out),
        "scans": len(plan),
        "fields": [f[0] for f in fields],
        "seconds": round(time.perf_counter() - started, 3),
    }


def _subtables(out, ds, fields, obs_modes, centres, widths, *, final_out=None):
    import katpoint

    def sub(name, nrow):
        t = core_ms_write.table(str(out / name), readonly=False)
        if nrow:
            t.addrows(nrow)
        return t

    ants = list(ds.ants)
    nant = len(ants)
    names = np.array([a.name for a in ants])
    with sub("ANTENNA", nant) as t:
        t.putcol("NAME", names)
        t.putcol("STATION", names)
        t.putcol("TYPE", np.array(["GROUND-BASED"] * nant))
        t.putcol("MOUNT", np.array(["ALT-AZ"] * nant))
        t.putcol("POSITION", np.array([a.position_ecef for a in ants], np.float64))
        t.putcol("OFFSET", np.zeros((nant, 3)))
        t.putcol("DISH_DIAMETER", np.array([a.diameter for a in ants], np.float64))
        t.putcol("FLAG_ROW", np.zeros(nant, bool))
    with sub("FEED", nant) as t:
        t.putcol("ANTENNA_ID", np.arange(nant, dtype=np.int32))
        t.putcol("BEAM_ID", np.ones(nant, np.int32))
        t.putcol("FEED_ID", np.zeros(nant, np.int32))
        t.putcol("INTERVAL", np.zeros(nant))
        t.putcol("NUM_RECEPTORS", np.full(nant, 2, np.int32))
        t.putcol("SPECTRAL_WINDOW_ID", np.full(nant, -1, np.int32))
        t.putcol("TIME", np.zeros(nant))
        t.putcol("POSITION", np.zeros((nant, 3)))
        for i in range(nant):
            t.putcell("BEAM_OFFSET", i, np.zeros((2, 2)))
            t.putcell("POLARIZATION_TYPE", i, np.array(["X", "Y"]))
            t.putcell("POL_RESPONSE", i, np.eye(2, dtype=np.complex64))
            t.putcell("RECEPTOR_ANGLE", i, np.full(2, -np.pi / 2))
    with sub("DATA_DESCRIPTION", 1) as t:
        t.putcol("FLAG_ROW", np.array([False]))
        t.putcol("POLARIZATION_ID", np.array([0], np.int32))
        t.putcol("SPECTRAL_WINDOW_ID", np.array([0], np.int32))
    with sub("POLARIZATION", 1) as t:
        t.putcell(
            "CORR_PRODUCT", 0, np.array([[0, 0], [0, 1], [1, 0], [1, 1]], np.int32)
        )
        t.putcell("CORR_TYPE", 0, np.array([9, 10, 11, 12], np.int32))
        t.putcol("FLAG_ROW", np.array([False]))
        t.putcol("NUM_CORR", np.array([4], np.int32))
    start = ds.start_time.to_mjd() * 24 * 60 * 60
    end = ds.end_time.to_mjd() * 24 * 60 * 60
    with sub("OBSERVATION", 1) as t:
        t.putcol("FLAG_ROW", np.array([False]))
        t.putcell("LOG", 0, np.array(["unavailable"]))
        t.putcol("OBSERVER", np.array([str(ds.observer)]))
        t.putcol("PROJECT", np.array([str(ds.experiment_id)]))
        t.putcol("RELEASE_DATE", np.array([end]))
        t.putcell("SCHEDULE", 0, np.array(["unavailable"]))
        t.putcol("SCHEDULE_TYPE", np.array(["unknown"]))
        t.putcol("TELESCOPE_NAME", np.array(["MeerKAT"]))
        t.putcell("TIME_RANGE", 0, np.array([start, end]))
    n = len(centres)
    with sub("SPECTRAL_WINDOW", 1) as t:
        t.putcell("CHAN_FREQ", 0, centres)
        t.putcell("CHAN_WIDTH", 0, widths)
        t.putcell("EFFECTIVE_BW", 0, widths)
        t.putcell("RESOLUTION", 0, widths)
        t.putcol("FLAG_ROW", np.array([False]))
        t.putcol("FREQ_GROUP", np.array([0], np.int32))
        t.putcol("FREQ_GROUP_NAME", np.array(["none"]))
        t.putcol("IF_CONV_CHAIN", np.array([0], np.int32))
        t.putcol("MEAS_FREQ_REF", np.array([5], np.int32))
        t.putcol("NAME", np.array(["none"]))
        t.putcol("NET_SIDEBAND", np.array([1], np.int32))
        t.putcol("NUM_CHAN", np.array([n], np.int32))
        t.putcol("REF_FREQUENCY", np.array([centres[n // 2]]))
        t.putcol("TOTAL_BANDWIDTH", np.array([widths.sum()]))
    nf = len(fields)
    centres_rd, times = [], []
    for _, target, first in fields:
        stamp = katpoint.Timestamp(first)
        ra, dec = target.radec(stamp)
        centres_rd.append((float(ra), float(dec)))
        times.append(stamp.to_mjd() * 60 * 60 * 24)
    field_names = np.array([f[0].replace(" ", "") for f in fields])
    with sub("FIELD", nf) as t:
        for i, (ra, dec) in enumerate(centres_rd):
            for col in ("DELAY_DIR", "PHASE_DIR", "REFERENCE_DIR"):
                t.putcell(col, i, np.array([[ra, dec]]))
        t.putcol("CODE", np.array(["T"] * nf))
        t.putcol("FLAG_ROW", np.zeros(nf, bool))
        t.putcol("NAME", field_names)
        t.putcol("NUM_POLY", np.zeros(nf, np.int32))
        t.putcol("SOURCE_ID", np.arange(nf, dtype=np.int32))
        t.putcol("TIME", np.array(times))
    with sub("STATE", len(obs_modes)) as t:
        k = len(obs_modes)
        t.putcol("SIG", np.ones(k, bool))
        t.putcol("REF", np.zeros(k, bool))
        t.putcol("CAL", np.zeros(k))
        t.putcol("LOAD", np.zeros(k))
        t.putcol("SUB_SCAN", np.zeros(k, np.int32))
        t.putcol("OBS_MODE", np.array(obs_modes))
        t.putcol("FLAG_ROW", np.zeros(k, bool))
    rest = core_ms_write.makearrcoldesc(
        "REST_FREQUENCY", 0.0, ndim=1, valuetype="double"
    )
    source = core_ms_write.default_ms_subtable(
        "SOURCE", str(out / "SOURCE"), tabdesc=[rest]
    )
    with source as t:
        t.addrows(nf)
        t.putcol("SOURCE_ID", np.arange(nf, dtype=np.int32))
        t.putcol("PROPER_MOTION", np.zeros((nf, 2)))
        t.putcol("DIRECTION", np.array(centres_rd))
        t.putcol("CALIBRATION_GROUP", np.full(nf, -1, np.int32))
        t.putcol("NAME", field_names)
        t.putcol("NUM_LINES", np.zeros(nf, np.int32))
        t.putcol("TIME", np.array(times))
        t.putcol("INTERVAL", np.zeros(nf))
        t.putcol("SPECTRAL_WINDOW_ID", np.zeros(nf, np.int32))
        for i in range(nf):
            t.putcell("REST_FREQUENCY", i, np.zeros(0))
    target_out = out if final_out is None else final_out
    with core_ms_write.open_table(str(out), readonly=False) as t:
        t.putkeyword("SOURCE", f"Table: {target_out / 'SOURCE'}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="rang-core ingest",
        description="Write a MeerKAT MVFv4 archive as a Measurement Set with "
        "rang's table writer, as katdal's mvftoms.py does, without "
        "python-casacore (issue #262). Needs the [meerkat] extra.",
    )
    parser.add_argument("source", help="an RDB URL (with its token) or a local .rdb")
    parser.add_argument("out", help="the Measurement Set to write")
    parser.add_argument("--scans", help="katdal scan indices, comma-separated")
    parser.add_argument("--targets", help="target names, comma-separated")
    parser.add_argument("--antennas", help="antenna names, comma-separated")
    parser.add_argument("--channels", help="FIRST:STOP, a channel range")
    parser.add_argument(
        "--no-auto", action="store_true", help="cross-correlations only"
    )
    parser.add_argument(
        "--quack",
        type=int,
        default=1,
        help="leading dumps of the dataset left out (default 1, as mvftoms)",
    )
    parser.add_argument(
        "--native-flags",
        action="store_true",
        help="the observatory's L0 flags (static, cam, data_lost, ingest_rfi, "
        "predicted_rfi) instead of katdal's default sdp_l1 flags",
    )
    parser.add_argument(
        "--flags",
        default="all",
        help="katdal flag names that make FLAG, comma-separated (default all, "
        "as mvftoms' --flags)",
    )
    parser.add_argument(
        "--no-sigma-spectrum",
        action="store_true",
        help="leave SIGMA_SPECTRUM out (rang does not read it; about a quarter "
        "of the MS)",
    )
    parser.add_argument("--chanbin", type=int, default=1, help="channels averaged")
    parser.add_argument(
        "--timebin", type=float, default=0.0, help="seconds averaged (whole dumps)"
    )
    parser.add_argument("--overwrite", action="store_true", help="replace OUT")
    args = parser.parse_args(argv)
    try:
        summary = ingest(
            args.source,
            args.out,
            scans=[int(s) for s in _list(args.scans)] if args.scans else None,
            targets=_list(args.targets),
            antennas=_list(args.antennas),
            channels=_channels(args.channels),
            autos=not args.no_auto,
            quack=args.quack,
            native_flags=args.native_flags,
            flags=args.flags if args.flags == "all" else _list(args.flags),
            sigma_spectrum=not args.no_sigma_spectrum,
            chanbin=args.chanbin,
            timebin=args.timebin,
            overwrite=args.overwrite,
            log=lambda t: print(t, file=sys.stderr, flush=True),
        )
    except ImportError as exc:
        print(f"rang-core ingest: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    except (IngestError, OSError, ValueError) as exc:
        print(f"rang-core ingest: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    print(
        f"{summary['out']}: {summary['rows']} rows, {summary['channels']} channels, "
        f"{summary['scans']} scans, fields {', '.join(summary['fields'])}, "
        f"{summary['seconds']} s"
    )
    return summary


if __name__ == "__main__":
    main()
