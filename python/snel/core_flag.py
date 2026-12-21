# SPDX-License-Identifier: MIT AND BSD-3-Clause
# Follows Tricolour 0.2.1 (its defaults and `load_mask`): Copyright (c) 2019,
# National Research Foundation (SARAO), BSD-3-Clause; the licence text in
# THIRD-PARTY-NOTICES.txt.
"""Tricolour-strategy flagging on the snelkat core (research/core-d-tricolour.md).

Runs Tricolour 0.2.1's `polarisation` flagging strategy, ported to Rust in
`core/src/sumthreshold.rs`, on in-memory arrays: a strategy YAML of the kind
CARACAL ships, the two static masks copied into `python/snel/data/` (package data since task P7), and the rows,
flags and metadata of one field/scan group. The Measurement Set edge stays
outside this module. The kernel is called through the extension
`snel._core` (research/core-j-packaging.md, research/p7-architecture.md).
"""

import functools
import math
import re
import time
from pathlib import Path

import numpy as np

from . import core, core_profile

STEP_WIDTH = 33
TASK_CODES = {
    "flag_nans_zeros": 0,
    "apply_static_mask": 1,
    "sum_threshold": 2,
    "uvcontsub_flagger": 3,
    "flag_autos": 4,
    "combine_with_input_flags": 5,
    "unflag": 6,
    "antenna_outliers": 7,
}
SUM_THRESHOLD_DEFAULTS = {
    "outlier_nsigma": 4.5,
    "windows_time": [1, 2, 4, 8],
    "windows_freq": [1, 2, 4, 8],
    "background_reject": 2.0,
    "background_iterations": 1,
    "spike_width_time": 12.5,
    "spike_width_freq": 10.0,
    "time_extend": 3,
    "freq_extend": 3,
    "freq_chunks": 10,
    "average_freq": 1,
    "flag_all_time_frac": 0.6,
    "flag_all_freq_frac": 0.8,
    "rho": 1.3,
    "num_major_iterations": 5,
    # Issue #181 (research/input-flags-missing-181.md): `missing` leaves the
    # samples flagged at each SumThreshold pass out of its windows (AOFlagger's
    # masked kernel); `values` is Tricolour's rule.
    "input_flags": "values",
}
# Issue #186 (research/antenna-outliers-186.md): runs only where a strategy
# lists it.
ANTENNA_OUTLIERS_DEFAULTS = {
    "nsigma": 5.0,
    "min_baselines": 3,
    "freq_extend": 0,
}
UVCONTSUB_DEFAULTS = {
    "major_cycles": 5,
    "or_original_from_cycle": 1,
    "taylor_degrees": 20,
    "sigma": 5,
    # issue #185: "complex64" reproduces Tricolour's NumPy fft/ifft round trip
    # bit for bit (research/tricolour-exact-185.md); "float64" is the exact DFT.
    "transform_precision": "float64",
}
TRANSFORM_PRECISIONS = ("float64", "complex64")
STATIC_MASK_FILES = ("4k_lband_meerkat.staticmask", "4k_uhfband_meerkat.staticmask")


def static_mask_files():
    """The two Tricolour 0.2.1 static masks, package data since task P7
    (`python/snel/data/`; `core/data/` before)."""
    return [
        Path(__file__).resolve().parent / "data" / name for name in STATIC_MASK_FILES
    ]


@functools.lru_cache(maxsize=16)
def _cached_static_mask(resolved_path, mtime_ns, size):
    mask = np.load(resolved_path, allow_pickle=False)
    if mask.dtype[0] != bool or mask.dtype[1] != np.float64:
        raise ValueError(
            f"{resolved_path} is not a static mask with dtype (bool, float64)"
        )
    channels = mask["chans"][1]
    flags = mask["mask"][0]
    out = np.ascontiguousarray(channels[flags], dtype=np.float64)
    out.setflags(write=False)
    return out


def _mask_key(path):
    p = Path(path).resolve()
    st = p.stat()
    return str(p), st.st_mtime_ns, st.st_size


@functools.lru_cache(maxsize=4)
def _default_packed_masks(keys):
    loaded = [_cached_static_mask(*k) for k in keys]
    freqs = (np.concatenate(loaded) if loaded else np.zeros(0, np.float64)).astype(
        np.float64
    )
    offsets = np.zeros(len(loaded) + 1, dtype=np.uintp)
    offsets[1:] = np.cumsum([m.size for m in loaded], dtype=np.uintp)
    freqs.setflags(write=False)
    offsets.setflags(write=False)
    return len(loaded), freqs, offsets


def load_static_mask(path):
    """Masked channel centre frequencies in Hz, as `tricolour.mask.load_mask`."""
    return _cached_static_mask(*_mask_key(path)).copy()


def _scalar(text):
    text = text.strip()
    if text.startswith('"') and text.endswith('"'):
        return text[1:-1]
    if text.startswith("'") and text.endswith("'"):
        return text[1:-1]
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [_scalar(item) for item in inner.split(",")] if inner else []
    if re.fullmatch(r"[-+]?\d+", text):
        return int(text)
    if re.fullmatch(r"[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?", text):
        return float(text)
    return text


def parse_strategy(text):
    """Read a Tricolour strategy YAML (the subset CARACAL's files use).

    Returns the `strategies` list of dicts with `name`, `task` and `kwargs`.
    Handles comments, blank lines, `-` item markers, scalar values, quoted
    strings and flow lists; nothing else is needed by the shipped files.
    """
    strategies = []
    current = None
    kwargs = None
    kwargs_indent = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        body = line.strip()
        if body == "strategies:":
            continue
        if body == "-" or body.startswith("- "):
            current = {"kwargs": {}}
            strategies.append(current)
            kwargs = None
            body = body[1:].strip()
            if not body:
                continue
        if current is None:
            raise ValueError(f"unexpected line outside a strategy: {raw!r}")
        key, _, value = body.partition(":")
        key = key.strip()
        if key == "kwargs" and not value.strip():
            kwargs = current["kwargs"]
            kwargs_indent = indent
            continue
        if kwargs is not None and indent > kwargs_indent:
            kwargs[key] = _scalar(value)
        else:
            kwargs = None
            current[key] = _scalar(value)
    return strategies


def casa_style_range(value):
    """`tricolour.util.casa_style_range` for metres: `""` or `"a~b[m]"`."""
    if not isinstance(value, str):
        raise TypeError("uvrange must be a string")
    text = value.strip()
    if text in ("", "*"):
        return (0.0, math.inf)
    match = re.fullmatch(
        r"(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?~(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?\s*m?",
        text,
    )
    if not match:
        raise ValueError(f"uvrange {value!r} must be a range or blank")
    low, high = text.replace(" ", "").replace("m", "").split("~")
    return (float(low), float(high))


def _factors_2_3_5(n):
    """Whether `n` has no prime factor above 5 (the lengths the pocketfft
    port of issue #185 handles)."""
    if n < 1:
        return False
    for p in (2, 3, 5):
        while n % p == 0:
            n //= p
    return n == 1


def encode_steps(strategies):
    """Flatten strategy steps into the `(nsteps, STEP_WIDTH)` table."""
    table = np.zeros((len(strategies), STEP_WIDTH), dtype=np.float64)
    for row, strategy in zip(table, strategies):
        task = strategy["task"]
        kwargs = dict(strategy.get("kwargs") or {})
        row[0] = TASK_CODES[task]
        if task == "apply_static_mask":
            mode = str(kwargs.pop("accumulation_mode", "or")).strip()
            if mode not in ("or", "override"):
                raise ValueError(f"accumulation_mode {mode!r}")
            low, high = casa_style_range(kwargs.pop("uvrange", ""))
            row[1:4] = (mode == "or", low, high)
        elif task == "sum_threshold":
            params = dict(SUM_THRESHOLD_DEFAULTS)
            params.update(kwargs)
            kwargs = {
                k: v for k, v in kwargs.items() if k not in SUM_THRESHOLD_DEFAULTS
            }
            windows_time = list(params["windows_time"])
            windows_freq = list(params["windows_freq"])
            if len(windows_time) > 8 or len(windows_freq) > 8:
                raise ValueError("at most eight windows per axis")
            raw_avg = params["average_freq"]
            if (
                isinstance(raw_avg, bool)
                or not isinstance(raw_avg, (int, np.integer))
                or int(raw_avg) < 1
            ):
                raise ValueError(
                    "sum_threshold: average_freq must be an integer >= 1, "
                    f"got {raw_avg!r}"
                )
            average_freq = int(raw_avg)
            for w in windows_time:
                if (
                    isinstance(w, bool)
                    or not isinstance(w, (int, float, np.number))
                    or not math.isfinite(float(w))
                    or w < 1
                ):
                    raise ValueError(
                        f"sum_threshold: windows_time entries must be >= 1, got {w!r}"
                    )
            for w in windows_freq:
                if (
                    isinstance(w, bool)
                    or not isinstance(w, (int, float, np.number))
                    or not math.isfinite(float(w))
                    or w < 1
                ):
                    raise ValueError(
                        f"sum_threshold: windows_freq entries must be >= 1, got {w!r}"
                    )
                if int(np.float32(math.ceil(float(w))) / np.float32(average_freq)) < 1:
                    raise ValueError(
                        f"sum_threshold: windows_freq entry {w!r} < average_freq "
                        f"({average_freq}) averages to 0 frequency bins "
                        "(windows_freq counts pre-averaged channels; every entry "
                        f"must be >= {average_freq})"
                    )
            row[1] = params["outlier_nsigma"]
            row[2] = len(windows_time)
            row[3 : 3 + len(windows_time)] = windows_time
            row[11] = len(windows_freq)
            row[12 : 12 + len(windows_freq)] = windows_freq
            row[20:32] = [
                params["background_reject"],
                params["background_iterations"],
                params["spike_width_time"],
                params["spike_width_freq"],
                params["time_extend"],
                params["freq_extend"],
                params["freq_chunks"],
                params["average_freq"],
                params["flag_all_time_frac"],
                params["flag_all_freq_frac"],
                params["rho"],
                params["num_major_iterations"],
            ]
            mode = str(params["input_flags"]).strip()
            if mode not in ("values", "missing"):
                raise ValueError(f"input_flags {mode!r}: values or missing")
            row[32] = mode == "missing"
        elif task == "uvcontsub_flagger":
            params = dict(UVCONTSUB_DEFAULTS)
            params.update(kwargs)
            kwargs = {k: v for k, v in kwargs.items() if k not in UVCONTSUB_DEFAULTS}
            row[1:5] = [
                params["major_cycles"],
                params["or_original_from_cycle"],
                params["taylor_degrees"],
                params["sigma"],
            ]
            precision = str(params["transform_precision"]).strip()
            if precision not in TRANSFORM_PRECISIONS:
                raise ValueError(
                    f"uvcontsub_flagger: transform_precision {precision!r}: "
                    "float64 or complex64"
                )
            row[5] = precision == "complex64"
        elif task == "antenna_outliers":
            params = dict(ANTENNA_OUTLIERS_DEFAULTS)
            params.update(kwargs)
            kwargs = {
                k: v for k, v in kwargs.items() if k not in ANTENNA_OUTLIERS_DEFAULTS
            }
            if not params["nsigma"] > 0:
                raise ValueError("antenna_outliers: nsigma must be positive")
            if int(params["min_baselines"]) < 1 or int(params["freq_extend"]) < 0:
                raise ValueError(
                    "antenna_outliers: min_baselines >= 1 and freq_extend >= 0"
                )
            row[1:4] = [
                params["nsigma"],
                int(params["min_baselines"]),
                int(params["freq_extend"]),
            ]
        if kwargs:
            raise ValueError(f"unused kwargs for {task}: {sorted(kwargs)}")
    return table


def _bool_view(flags):
    """A uint8 0/1 buffer as a bool array without a copy."""
    if flags.size and flags.max() > 1:
        raise RuntimeError("the core returned a flag byte other than 0 or 1")
    return flags.view(bool)


def model_channels(chan_width, width_mhz):
    """The running-median window of `subtract_calibrator_model` in channels:
    `width_mhz` over the median channel width, rounded, made odd."""
    step = float(np.median(np.abs(np.asarray(chan_width, np.float64))))
    return max(1, round(width_mhz * 1e6 / step)) | 1


def subtract_calibrator_model(data, flags, antenna1, antenna2, chan_width, width_mhz):
    """`flag.calibrator_model: smooth` (research/cal-avg-flag.md): `data`
    `(row, chan, corr)` complex64 minus, per baseline and correlation, the
    rank-one model `a(t) S(f)` (`S` the time-median spectrum under a running
    median of `width_mhz`, `a` the per-row median of `V / S`), computed in
    the Rust core (`core/src/flag_model.rs`). Exact zeros (cells averaging
    left empty) stay zero. Returns a new array; `data` is not changed."""
    out = np.array(data, dtype=np.complex64, order="C", copy=True)
    nrow, nchan, ncorr = out.shape
    flags = np.require(flags, dtype=bool, requirements=["C", "A"])
    if flags.shape != out.shape:
        raise ValueError("flags must match data")
    a1 = np.asarray(antenna1, np.int64)
    a2 = np.asarray(antenna2, np.int64)
    if a1.shape != (nrow,) or a2.shape != (nrow,):
        raise ValueError("antenna1 and antenna2 must have one entry per row")
    key = a1 * (int(max(a1.max(initial=0), a2.max(initial=0))) + 1) + a2
    ubl, baseline_index = np.unique(key, return_inverse=True)
    baseline_index = baseline_index.astype(np.uint32).ravel()
    core.extension().subtract_smooth_model(
        out.view(np.float32),
        flags.view(np.uint8),
        nrow,
        nchan,
        ncorr,
        baseline_index,
        len(ubl),
        model_channels(chan_width, width_mhz),
    )
    return out


def _unique_baselines_and_index(antenna1, antenna2):
    """Unique `(a1, a2)` pairs sorted as 64-bit words (`unique_baselines`) and
    each row's `uint32` baseline index, in one vectorised `np.unique` pass
    (issue #564)."""
    stacked = np.ascontiguousarray(
        np.stack([antenna1, antenna2], axis=1), dtype=np.int32
    )
    words, inv = np.unique(stacked.view(np.int64).reshape(-1), return_inverse=True)
    ubl = words.view(np.int32).reshape(-1, 2)
    return ubl, np.ascontiguousarray(inv.reshape(-1), dtype=np.uint32)


def unique_baselines(antenna1, antenna2):
    """Tricolour's baseline order: unique pairs sorted as 64-bit (a1, a2) words."""
    stacked = np.stack([antenna1, antenna2], axis=1).astype(np.int32)
    ubl = np.unique(np.ascontiguousarray(stacked).view(np.int64)).view(np.int32)
    return ubl.reshape(-1, 2)


@core_profile.timed("solve")
def flag_rows(
    data,
    flags,
    antenna1,
    antenna2,
    times,
    antenna_position,
    chan_freq,
    chan_width,
    corr_type,
    strategies,
    masks=None,
    want_intensity=True,
    want_stages=True,
    time_grid=None,
):
    """Flag one field/scan group as `tricolour --flagging-strategy polarisation`.

    `data` is `(row, chan, corr)` complex64, `flags` the same shape bool;
    `strategies` is the list from `parse_strategy`; `masks` defaults to the
    two shipped static masks. `time_grid` (sorted unique times) is the
    window's time axis; it defaults to the unique `times`. A block of the
    group's baselines (task W3, research/w3-chunking.md) passes the whole
    group's times, so its window is the group's for those baselines. Returns a dict with `flags` (every correlation
    carries the window flag), `intensity` (complex64 window
    `(bl, 1, time, chan)`, only with `want_intensity`), `stages` (window
    flags after each step, keyed `NN-task`), `ubl`, `time_inv` and `seconds`
    (the core call only). `flags` and `stages` are bool views of the core's
    output buffers, not copies.
    """
    data = np.require(data, dtype=np.complex64, requirements=["C", "A"])
    nrow, nchan, ncorr = data.shape
    flags = np.require(flags, dtype=bool, requirements=["C", "A"])
    if flags.shape != data.shape:
        raise ValueError("flags must match data")
    antenna1 = np.asarray(antenna1, dtype=np.int32)
    antenna2 = np.asarray(antenna2, dtype=np.int32)
    # Every per-row array has `nrow` entries (task W4-2, W4R-05): `zip` and
    # `np.unique` would otherwise silently use a shorter one.
    for name, values in (("antenna1", antenna1), ("antenna2", antenna2)):
        if values.shape != (nrow,):
            raise ValueError(f"{name} must have {nrow} entries, not {values.shape}")
    if np.shape(times) != (nrow,):
        raise ValueError(f"times must have {nrow} entries, not {np.shape(times)}")
    ubl, baseline_index = _unique_baselines_and_index(antenna1, antenna2)
    times = np.asarray(times, dtype=np.float64)
    if time_grid is None:
        _, time_inv = np.unique(times, return_inverse=True)
        ntime = int(time_inv.max()) + 1
    else:
        time_grid = np.asarray(time_grid, dtype=np.float64)
        time_inv = np.searchsorted(time_grid, times)
        if np.any(time_inv >= len(time_grid)) or np.any(time_grid[time_inv] != times):
            raise ValueError("times must be values of time_grid")
        ntime = len(time_grid)
    time_inv = np.ascontiguousarray(time_inv.reshape(-1), dtype=np.uint32)
    nbl = ubl.shape[0]
    antenna_position = np.require(antenna_position, np.float64, ["C", "A"])
    nant = antenna_position.shape[0]
    if antenna_position.shape != (nant, 3):
        raise ValueError("antenna_position must be (nant, 3)")
    chan_freq = np.require(chan_freq, np.float64, ["C", "A"])
    chan_width = np.require(chan_width, np.float64, ["C", "A"])
    if chan_freq.shape != (nchan,) or chan_width.shape != (nchan,):
        raise ValueError("chan_freq and chan_width must have nchan entries")
    corr_type = np.require(corr_type, np.int32, ["C", "A"])
    if corr_type.shape != (ncorr,):
        raise ValueError(f"corr_type must have {ncorr} entries, not {corr_type.shape}")
    if masks is None:
        n_masks, mask_freqs, mask_offsets = _default_packed_masks(
            tuple(_mask_key(path) for path in static_mask_files())
        )
    else:
        masks = [np.require(m, np.float64, ["C", "A"]).reshape(-1) for m in masks]
        n_masks = len(masks)
        mask_freqs = (
            np.concatenate(masks) if masks else np.zeros(0, np.float64)
        ).astype(np.float64)
        mask_offsets = np.zeros(n_masks + 1, dtype=np.uintp)
        mask_offsets[1:] = np.cumsum([m.size for m in masks], dtype=np.uintp)
    steps = encode_steps(strategies)
    exact = steps[:, 0] == TASK_CODES["uvcontsub_flagger"]
    if np.any(steps[exact, 5] != 0) and not _factors_2_3_5(nchan):
        raise ValueError(
            f"uvcontsub_flagger transform_precision complex64 needs a channel "
            f"count whose prime factors are 2, 3 and 5; this window has {nchan} "
            "(research/tricolour-exact-185.md)"
        )
    baselines = np.ascontiguousarray(ubl, dtype=np.uint32)
    out_flags = np.zeros((nrow, nchan, ncorr), dtype=np.uint8)
    intensity = (
        np.zeros((nbl, 1, ntime, nchan), dtype=np.complex64) if want_intensity else None
    )
    stages = (
        np.zeros((len(strategies), nbl, 1, ntime, nchan), dtype=np.uint8)
        if want_stages
        else None
    )
    ext = core.extension()
    started = time.perf_counter()
    code = ext.flag_rows(
        nrow,
        nchan,
        ncorr,
        nant,
        nbl,
        ntime,
        n_masks,
        len(strategies),
        data.view(np.float32),
        flags.view(np.uint8),
        baseline_index,
        time_inv,
        baselines,
        antenna_position,
        chan_freq,
        chan_width,
        corr_type,
        mask_freqs,
        mask_offsets,
        steps,
        out_flags,
        intensity.view(np.float32) if want_intensity else None,
        stages,
    )
    seconds = time.perf_counter() - started
    if code:
        raise RuntimeError(f"snelkat_core_flag_rows failed with code {code}")
    names = [f"{i:02d}-{s['task']}" for i, s in enumerate(strategies)]
    # The core writes only 0 and 1, so the uint8 buffers are returned as
    # bool views instead of copies (research/p5-memory.md); a byte above 1
    # would make a non-canonical bool, so it is refused.
    return {
        "flags": _bool_view(out_flags),
        "intensity": intensity,
        "stages": {name: _bool_view(stages[i]) for i, name in enumerate(names)}
        if want_stages
        else None,
        "ubl": ubl,
        "time_inv": time_inv,
        "seconds": seconds,
    }


# Issue #521: the same call without `core_profile`'s timer, for a caller that
# runs it on a worker thread (the timers are for one thread) and counts the
# time it waits for the result itself (`snel.cal_chain.FlagAhead`).
flag_rows_untimed = flag_rows.__wrapped__
