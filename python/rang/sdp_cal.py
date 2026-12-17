# SPDX-License-Identifier: MIT
"""SARAO SDP calibration solutions (`sdp.cal`, katsdpcal's K, B, G) as CASA
calibration tables that rang applies (issue #395).

    rang-core sdp-cal SOURCE MS OUT [--stream l1] [--products K,B,G]

SOURCE is the MVF archive (RDB URL with its token, or a local `.rdb`) and MS
the Measurement Set made from it (`rang-core ingest`, or mvftoms.py) with
no channel averaging. katdal 0.24 removed mvftoms' caltable export, so
SDP's solutions reach an MS only applied on the fly; this writes them out.

The solutions are read through katdal's own applycal sensors
(`katdal.applycal.add_applycal_sensors`, registered by `katdal.open`), so
split products (`product_B_parts`), katdal's frequency interpolation of B
onto the data channels, the replacement of invalid delays by zero and the
flux scaling of G by the pipeline's `measured_flux` are katdal's own. The
tables reproduce katdal's `applycal` correction on every dump:

- `OUT.KB` (`B Jones`, on the MS's channels): the product of the delay
  (`exp(2 pi i tau f)`, absolute frequency, which a CASA `K Jones` cannot
  hold: CASA's K turns phase about a reference frequency) and the
  bandpass. katdal holds each K and B solution until the next one, so the
  table has one row at the first and one at the last dump of every span
  between solutions; any time interpolation then gives katdal's value on
  every dump. A channel where katdal's bandpass is invalid (no valid cal
  channel near it, e.g. beyond the cal channels' span) is flagged in the
  table, but CASA's and rang's `linear` frequency interpolation bridges a
  flagged table channel, where katdal flags the data (POSTPROC); `OUT.json`
  lists those channels (`KB_flagged_channels`).
- `OUT.G` (`G Jones`, one channel, or the MS's channels for a per-channel
  G): one row per solution, at the dump katdal places it on. katdal and
  CASA's `linear` both interpolate amplitude and unwrapped phase linearly
  between solutions and hold the nearest one outside them. katdal
  interpolates over dump index and rang over time, the same for evenly
  spaced dumps.
- `OUT.json`: the delays in ns per solution, antenna and receptor, for
  comparison with rang's own K, and what was written.

Apply both with `interp=linear` (`rang-core apply` or CASA). Weights are not
scaled: katdal divides them by the squared gain correction, which is
`applycal(calwt=True)`. Antennas or receptors without SDP solutions are
flagged. Measured against katdal's own `applycal` on a synthetic archive
(tests/test_sdp_cal_395.py); real archives are a host comparison.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from . import core_ms
from .formats import caltable

PRODUCTS = ("K", "B", "G")
RECEPTORS = ("h", "v")  # katdal's h, v are the MS's X, Y (rang.meerkat)


class SdpCalError(ValueError):
    """An archive or MS that the tables cannot be made for."""


def _ms_meta(ms):
    ms = Path(ms)
    with core_ms.open_table(ms / "ANTENNA") as t:
        names = [str(n) for n in t.getcol("NAME")]
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        freqs = [np.asarray(f, float) for f in t.getcol("CHAN_FREQ")]
    if len(freqs) != 1:
        raise SdpCalError(f"{ms}: {len(freqs)} spectral windows; MVF has one")
    return names, freqs[0]


def channel_index(dataset_freqs, ms_freqs):
    """The archive channel of each MS channel; refused unless every MS
    channel is one of the archive's (no channel averaging)."""
    dataset_freqs = np.asarray(dataset_freqs, float)
    ms_freqs = np.asarray(ms_freqs, float)
    if not dataset_freqs.size or not ms_freqs.size:
        raise SdpCalError("empty channel frequency axis")
    order = np.argsort(dataset_freqs, kind="stable")
    sorted_freqs = dataset_freqs[order]
    pos = np.searchsorted(sorted_freqs, ms_freqs)
    pos = np.clip(pos, 0, len(sorted_freqs) - 1)
    near = np.abs(sorted_freqs[pos] - ms_freqs)
    lower = np.clip(pos - 1, 0, len(sorted_freqs) - 1)
    better = np.abs(sorted_freqs[lower] - ms_freqs) < near
    pos = np.where(better, lower, pos)
    idx = order[pos]
    if np.max(np.abs(dataset_freqs[idx] - ms_freqs)) > 1e-3:
        raise SdpCalError(
            "the MS's channels are not the archive's (averaged or another "
            "band); make it with rang-core ingest without --chanbin"
        )
    return idx


def _categorical_at_rows(sensor, rows, nchan_out, channels):
    """`(len(rows), chan)` values of a katdal `CategoricalData` correction
    evaluated only at sorted dump indices `rows`."""
    out = np.empty((len(rows), nchan_out), np.complex128)
    for seg, value in sensor.segments():
        lo = int(np.searchsorted(rows, int(seg.start), side="left"))
        hi = int(np.searchsorted(rows, int(seg.stop), side="left"))
        if lo < hi:
            v = np.atleast_1d(np.asarray(value, np.complex128))
            out[lo:hi] = v[channels] if len(v) > 1 else v[0]
    return out


def _g_map(n, data_freqs, cal_freqs, channels):
    """katdal's `calc_correction` channel map for a G correction with `n`
    channels, onto the MS's `channels`."""
    if n == 1:
        return None
    if n == len(data_freqs) and (
        len(cal_freqs) != len(data_freqs)
        or np.allclose(cal_freqs, data_freqs, rtol=0, atol=1e-3)
    ):
        return channels
    expand = np.abs(data_freqs[:, None] - cal_freqs[None, :]).argmin(axis=-1)
    return expand[channels]


def _reciprocal(c):
    bad = ~np.isfinite(c) | (c == 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        g = np.where(bad, 1.0, 1.0 / np.where(bad, 1.0, c))
    return g, bad


def solutions(dataset, ms, *, stream="l1", products=PRODUCTS):
    """The tables of an opened katdal dataset (`katdal.open(SOURCE)`, any
    applycal setting) for `ms`: `(tables, summary)`, `tables` a dict of
    `CalTable` (`KB`, `G`)."""
    import katdal.applycal as kapply

    names, ms_freqs = _ms_meta(ms)
    data_freqs = np.asarray(dataset.spectral_windows[0].channel_freqs, float)
    channels = channel_index(data_freqs, ms_freqs)
    nchan = len(channels)
    dataset.select(reset="TFB")
    n_dumps = len(dataset.timestamps)
    from .meerkat import mjd_seconds

    times = mjd_seconds(dataset.timestamps)
    sensors = dataset.sensor
    unknown = sorted(set(products) - set(PRODUCTS))
    if unknown:
        raise SdpCalError(f"products {unknown}: one of {', '.join(PRODUCTS)}")
    present = {}
    for p in products:
        try:
            present[p] = sensors.get(f"Calibration/Products/{stream}/{p}")
        except KeyError:
            continue
    if not present:
        raise SdpCalError(f"the archive has no {stream} calibration products")
    nant = len(names)
    inputs = [
        (a, r, names[a] + pol) for a in range(nant) for r, pol in enumerate(RECEPTORS)
    ]
    subtables_kb = caltable.subtables_from_ms(ms, single_channel=False)
    summary = {
        "stream": stream,
        "products": sorted(present),
        "dumps": n_dumps,
        "channels": nchan,
        "missing_inputs": [],
    }
    tables = {}

    def correction(p, inp):
        try:
            return sensors.get(f"Calibration/Corrections/{stream}/{p}/{inp}")
        except KeyError:
            return None

    # K and B: held from one solution to the next; one table, rows at each
    # span's first and last dump.
    kb = [p for p in ("K", "B") if p in present]
    if kb:
        missing = np.zeros((nant, 2), bool)
        starts = {0}
        found_sensors = []
        for a, r, inp in inputs:
            for p in kb:
                sensor = correction(p, inp)
                if sensor is None:
                    missing[a, r] = True
                    continue
                found_sensors.append((a, r, sensor))
                starts.update(int(seg.start) for seg, _ in sensor.segments())
        starts = sorted(s for s in starts if s < n_dumps)
        ends = starts[1:] + [n_dumps]
        rows = np.asarray(
            sorted({d for s, e in zip(starts, ends) for d in (s, e - 1)}),
            dtype=np.int64,
        )
        corr_rows = np.ones((len(rows), nant, nchan, 2), np.complex128)
        for a, r, sensor in found_sensors:
            corr_rows[:, a, :, r] *= _categorical_at_rows(sensor, rows, nchan, channels)
        gains, bad = _reciprocal(corr_rows)
        bad |= missing[None, :, None, :]
        tables["KB"] = caltable.from_gains(
            "B", times[rows], np.arange(nant), gains, bad, subtables=subtables_kb,
            refant=-1, ms_name=str(ms),
        )  # fmt: skip
        summary["KB_rows_per_antenna"] = len(rows)
        # katdal flags (POSTPROC) the data where a bandpass is invalid, e.g.
        # MS channels outside the cal channels' span; a table channel that
        # is flagged is bridged by CASA's and rang's frequency interpolation
        # ('linear'), so those cells are corrected by the nearest valid
        # channel instead. Listed here per input.
        bridged = {}
        for a, r, inp in inputs:
            ch = np.flatnonzero(bad[:, a, :, r].any(0))
            if len(ch) and not missing[a, r]:
                bridged[inp] = ch.tolist()
        summary["KB_flagged_channels"] = bridged
        summary["missing_inputs"] += [
            names[a] + RECEPTORS[r] for a, r in zip(*np.nonzero(missing))
        ]
    if "K" in present:
        summary["K_ns"] = _delays_ns(present["K"], dataset, names, times)
    if "G" in present:
        events = [
            int(seg.start)
            for seg, value in present["G"].segments()
            if value is not kapply.INVALID_GAIN and seg.start < n_dumps
        ]
        if not events:
            raise SdpCalError(f"{stream}.G has no valid solution")
        cal_freqs = _cal_freqs(dataset, stream, data_freqs)
        gains = None
        missing = np.zeros((nant, 2), bool)
        for a, r, inp in inputs:
            sensor = correction("G", inp)
            if sensor is None:
                missing[a, r] = True
                continue
            c = np.asarray(sensor)[events]
            if c.ndim == 1:
                c = c[:, None]
            cmap = _g_map(c.shape[1], data_freqs, cal_freqs, channels)
            c = c if cmap is None else c[:, cmap]
            if gains is None:
                gains = np.ones((len(events), nant, c.shape[1], 2), np.complex128)
            gains[:, a, :, r] = c
        if gains is None:
            raise SdpCalError(f"{stream}.G has no correction sensors")
        g, bad = _reciprocal(gains)
        bad |= missing[None, :, None, :]
        single = g.shape[2] == 1
        tables["G"] = caltable.from_gains(
            "G", times[events], np.arange(nant), g, bad,
            subtables=caltable.subtables_from_ms(ms, single_channel=single),
            refant=-1, ms_name=str(ms),
        )  # fmt: skip
        summary["G_solutions"] = len(events)
        summary["G_channels"] = int(g.shape[2])
        summary["missing_inputs"] = sorted(
            set(summary["missing_inputs"])
            | {names[a] + RECEPTORS[r] for a, r in zip(*np.nonzero(missing))}
        )
    return tables, summary


def _cal_freqs(dataset, stream, data_freqs):
    """The cal stream's channel frequencies as katdal registered them."""
    try:
        from katdal.spectral_window import SpectralWindow
        from katdal.visdatav4 import _relative_view

        attrs = dataset.source.metadata.attrs
        name = "cal"
        for s in attrs.get("sdp_archived_streams", []):
            if _relative_view(attrs, s).get("stream_type") == "sdp.cal":
                name = s
                break
        a = _relative_view(attrs, name)
        spw = SpectralWindow(
            a["center_freq"], None, a["n_chans"], sideband=1, bandwidth=a["bandwidth"]
        )
        return np.asarray(spw.channel_freqs, float)
    except (ImportError, KeyError, AttributeError):
        return np.asarray(data_freqs, float)


def _delays_ns(sensor, dataset, names, times):
    """K's delays in ns per solution: {time (MS seconds), antenna, h, v}."""
    attrs_ants = None
    try:
        from katdal.visdatav4 import _relative_view

        attrs = dataset.source.metadata.attrs
        for s in attrs.get("sdp_archived_streams", []):
            view = _relative_view(attrs, s)
            if view.get("stream_type") == "sdp.cal":
                attrs_ants = list(view.get("antlist", []))
                break
    except (ImportError, AttributeError):
        pass
    out = []
    for seg, value in sensor.segments():
        v = np.asarray(value, float)
        if v.ndim != 2 or seg.start >= len(times):
            continue
        for k, name in enumerate(attrs_ants or names[: v.shape[1]]):
            out.append({
                "time": float(times[seg.start]), "antenna": name,
                "h_ns": float(v[0, k] * 1e9), "v_ns": float(v[1, k] * 1e9),
            })  # fmt: skip
    return out


def write(tables, summary, out):
    """`OUT.KB`, `OUT.G` and `OUT.json`; refuses to replace a table."""
    out = Path(out)
    paths = {k: out.with_name(out.name + "." + k) for k in tables}
    for p in paths.values():
        if p.exists():
            raise SdpCalError(f"{p} exists; remove it or choose another OUT")
    out.parent.mkdir(parents=True, exist_ok=True)
    for k, t in tables.items():
        caltable.write(t, paths[k])
    summary = {**summary, "tables": {k: str(p) for k, p in paths.items()}}
    note = out.with_name(out.name + ".json")
    note.write_text(
        json.dumps(summary, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    return summary


def open_source(source):
    """`katdal.open(SOURCE)` with a local path made safe for katdal: on
    Windows katdal reads `C:\\x\\y.rdb` as a URL with the scheme `c`
    (`meerkat.katdal_source`). Raises ImportError without the extra."""
    import katdal

    from .meerkat import katdal_source

    return katdal.open(katdal_source(source))


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="rang-core sdp-cal",
        description=(
            "SARAO SDP's calibration solutions (sdp.cal K, B, G) of an MVF "
            "archive as CASA tables for the MS made from it (issue #395): "
            "OUT.KB (delay times bandpass), OUT.G and OUT.json. Apply with "
            "interp linear. Needs the [meerkat] extra."
        ),
    )
    p.add_argument(
        "source", help="the MVF archive: an RDB URL (with its token) or a local .rdb"
    )
    p.add_argument("ms", help="the MS made from it, without channel averaging")
    p.add_argument("out", help="the table prefix")
    p.add_argument("--stream", default="l1", help="katdal's cal stream (default l1)")
    p.add_argument("--products", default="K,B,G", help="default K,B,G")
    args = p.parse_args(argv)
    try:
        dataset = open_source(args.source)
        tables, summary = solutions(
            dataset, args.ms, stream=args.stream,
            products=[x.strip() for x in args.products.split(",") if x.strip()],
        )  # fmt: skip
        summary = write(tables, summary, args.out)
    except ImportError as exc:
        raise SystemExit(
            "rang-core sdp-cal needs the [meerkat] extra: pip install 'rang-core[meerkat]'"
        ) from exc
    except (OSError, ValueError) as exc:
        raise SystemExit(f"rang-core sdp-cal: {exc}") from exc
    for path in summary["tables"].values():
        print(f"wrote {path}")
    if summary["missing_inputs"]:
        print(f"no solutions (flagged): {', '.join(summary['missing_inputs'])}")
    return 0


__all__ = ["PRODUCTS", "SdpCalError", "channel_index", "main", "solutions", "write"]
