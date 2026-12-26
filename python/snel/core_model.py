# SPDX-License-Identifier: GPL-3.0-or-later
"""MODEL_DATA from gemclean's model images through W1's write-back (task G6).

`snel image` with `image.write_model: true` runs gemclean with
`-no-update-model-required` (so the binary does not write the MS) and then
calls `write_model_data`, which predicts the model images gemclean wrote
with the same Rust predictor the binary uses (`snel._core.GemcleanPredictor`,
`snelkat_core::gemclean::predict`) and writes the column through
`core_writeback.WriteBack` (its lock, journal and flag backup;
research/w1-writeback.md). The rows, blocks and cells are the binary's, so
both paths write the same bits (research/g6-predict.md):

- rows: the field, data description 0, cross-correlations (and the scans of
  `scans`, task W6); flags play no part, as in WSClean;
- cells: XX = YY = I, XY = YX = 0 in every channel with a model; channels
  outside `channel_range` and rows outside the selection keep their values;
- a column added here starts at zero in every row (WSClean's choice, not
  clearcal's unity).
"""

from contextlib import contextmanager
from pathlib import Path

import numpy as np

from . import _core, core_ms, core_writeback

__all__ = [
    "ModelRows",
    "band",
    "empty_model",
    "model_paths",
    "selected_rows",
    "write_model_data",
]

SELECT_CHUNK = 1 << 20


def band(ms, field, data_desc=0):
    """CHAN_FREQ (the MS's order), CORR_TYPE and the field's PHASE_DIR."""
    ms = Path(ms)
    with core_ms.open_table(ms / "DATA_DESCRIPTION") as dd:
        spw = int(dd.getcol("SPECTRAL_WINDOW_ID")[data_desc])
        pol = int(dd.getcol("POLARIZATION_ID")[data_desc])
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as sw:
        freq = np.ascontiguousarray(sw.getcol("CHAN_FREQ", spw, 1)[0], np.float64)
    with core_ms.open_table(ms / "POLARIZATION") as po:
        corr = [int(c) for c in po.getcol("CORR_TYPE", pol, 1)[0]]
    with core_ms.open_table(ms / "FIELD") as fd:
        if not 0 <= field < fd.nrows:
            raise ValueError(f"field {field} does not exist ({fd.nrows} fields)")
        direction = np.asarray(fd.getcol("PHASE_DIR", field, 1), np.float64).ravel()
    return freq, corr, (float(direction[0]), float(direction[1]))


def selected_rows(ms, field, data_desc=0, scans=None):
    """Rows of `field` on `data_desc` that are cross-correlations (and in
    `scans` when given), in row order: gemclean's selection."""
    out = []
    with core_ms.open_table(ms) as t:
        for start in range(0, t.nrows, SELECT_CHUNK):
            n = min(SELECT_CHUNK, t.nrows - start)
            keep = (
                (t.getcol("FIELD_ID", start, n) == field)
                & (t.getcol("ANTENNA1", start, n) != t.getcol("ANTENNA2", start, n))
                & (t.getcol("DATA_DESC_ID", start, n) == data_desc)
            )
            if scans:
                keep &= np.isin(t.getcol("SCAN_NUMBER", start, n), list(scans))
            out.append(start + np.flatnonzero(keep))
    return np.concatenate(out) if out else np.zeros(0, np.int64)


def _hands(corr):
    def find(codes):
        return next((i for i, c in enumerate(corr) if c in codes), None)

    a, b = find((9, 5)), find((12, 8))
    if a is not None and b is not None:
        return a, b
    i = find((1,))
    if i is not None:
        return i, i
    raise ValueError(f"no XX/YY, RR/LL or I correlations in {corr}")


def _uvw_of(read, block):
    """UVW of the rows `block` (ascending), through `read(name, start, n)`."""
    lo, hi = int(block[0]), int(block[-1]) + 1
    return np.ascontiguousarray(read("UVW", lo, hi - lo)[block - lo], np.float64)


def check_blocks(ms, natives, blocks):
    """Refuse (ValueError) what predicting any of `blocks` (arrays of row
    numbers, as the caller will predict them) would refuse, for each
    predictor of `natives`. A writer calls it before it opens its session, so
    that a refusal leaves the MS as it was (issue #655)."""
    for native in natives:
        native.check(np.zeros((0, 3)))
    with core_ms.open_table(ms) as t:
        for block in blocks:
            uvw = _uvw_of(t.getcol, block)
            for native in natives:
                native.check(uvw)


class _Blocks:
    """Predictions of the selected rows, one block of the binary's size at
    a time, in row order."""

    def __init__(self, w, rows, predict, nchan):
        self.w, self.rows, self.predict = w, rows, predict
        self.size = int(_core.gemclean_block_rows(nchan))
        self.index = -1
        self.block = np.zeros(0, np.int64)
        self.vis = None

    def _load(self, index):
        block = self.rows[index * self.size : (index + 1) * self.size]
        self.vis = self.predict(_uvw_of(self.w.read, block))
        self.block, self.index = block, index

    def rows_in(self, start, n):
        """(rows within [start, start + n), their predictions), loading the
        blocks they are in."""
        lo = np.searchsorted(self.rows, start)
        hi = np.searchsorted(self.rows, start + n)
        rows, values = [], []
        i = lo
        while i < hi:
            index = i // self.size
            if index != self.index:
                self._load(index)
            end = min(hi, (index + 1) * self.size)
            a, b = i - index * self.size, end - index * self.size
            rows.append(self.block[a:b])
            values.append(self.vis[a:b])
            i = end
        if not rows:
            return np.zeros(0, np.int64), None
        return np.concatenate(rows), np.concatenate(values)


def model_paths(name, channels_out=1):
    """The model images the predictor reads (`snelkat_core::gemclean::predict::
    model_paths`): `<name>-model.fits`, or `<name>-000k-model.fits` for
    each of `channels_out` > 1 output channels."""
    name = str(name)
    if int(channels_out) <= 1:
        return [Path(f"{name}-model.fits")]
    return [Path(f"{name}-{k:04d}-model.fits") for k in range(int(channels_out))]


def empty_model(name, channels_out=1):
    """Whether every model image of `name` that exists (`model_paths`) is
    all zero (issue #502: gemclean found no clean component), so a predict
    gives zero visibilities. False when none exists (the predictor then
    refuses) or any pixel is non-zero (NaN counts as non-zero). Read one
    plane at a time through a memory map."""
    from astropy.io import fits

    found = False
    for path in model_paths(name, channels_out):
        if not path.is_file():
            continue
        found = True
        with fits.open(str(path), memmap=True) as hdus:
            data = hdus[0].data
            if data is None:
                continue
            planes = data.reshape(-1, *data.shape[-2:]) if data.ndim >= 2 else [data]
            for plane in planes:
                if np.any(np.asarray(plane) != 0):
                    return False
    return found


def _predictor(
    ms, name, field, *, data_desc, channels_out, channel_range,
    average_channels, epsilon, wgridding, single,
):  # fmt: skip
    """What `write_model_data` and `ModelRows` share: the band, the hands,
    the channel map and `predict(uvw)` (complex64 `(row,
    channel)`, Stokes I)."""
    ms = Path(ms)
    freq, corr, phase_dir = band(ms, field, data_desc)
    a, b = _hands(corr)
    nchan, ncorr = len(freq), len(corr)
    rng = None if channel_range is None else tuple(int(v) for v in channel_range)
    # Read and check the images once, before opening any write-back session.
    native = _core.GemcleanPredictor(
        str(name), int(channels_out), rng, int(average_channels),
        float(epsilon), bool(wgridding), bool(single), phase_dir, freq,
    )  # fmt: skip

    def predict(uvw):
        out = np.empty((uvw.shape[0], nchan), np.complex64)
        native.predict(uvw, out)
        return out

    return {
        "a": a,
        "b": b,
        "nchan": nchan,
        "ncorr": ncorr,
        "mapped": np.asarray(native.mapped, np.int64),
        "native": native,
        "predict": predict,
    }


def write_model_data(
    ms,
    name,
    field,
    *,
    column="MODEL_DATA",
    data_desc=0,
    scans=None,
    channels_out=1,
    channel_range=None,
    average_channels=1,
    epsilon=1e-6,
    wgridding=True,
    single=False,
    stage="image",
    chunk_rows=None,
    after=None,
    _read_first=False,
):
    """Predict `name`'s model images (`<name>-model.fits`, or
    `<name>-000k-model.fits` with `channels_out` > 1) into `column` of `ms`
    for gemclean's selection, through `WriteBack`. Returns a summary.

    In a chunk of an existing column whose selected rows are consecutive,
    when every channel has a model image, only those rows are written and
    nothing is read first (issue #481: each of their cells is overwritten,
    the other rows are not touched); any other chunk is read, changed and
    written whole. `_read_first` does that for every chunk, as before #481
    (the identity test's reference). `after(w)` is called with the write
    session once an existing column's rows are written."""
    ms = Path(ms)
    p = _predictor(
        ms, name, field, data_desc=data_desc, channels_out=channels_out,
        channel_range=channel_range, average_channels=average_channels,
        epsilon=epsilon, wgridding=wgridding, single=single,
    )  # fmt: skip
    a, b, nchan, ncorr = p["a"], p["b"], p["nchan"], p["ncorr"]
    mapped, predict = p["mapped"], p["predict"]
    rows = selected_rows(ms, field, data_desc, scans)

    def fill(values, start, n, blocks):
        sel, vis = blocks.rows_in(start, n)
        if vis is None:
            return values, 0
        r = sel - start
        cells = values[r[:, None], mapped[None, :], :]
        cells[...] = 0
        cells[..., a] = vis[:, mapped]
        cells[..., b] = vis[:, mapped]
        values[r[:, None], mapped[None, :], :] = cells
        return values, len(r)

    size = int(_core.gemclean_block_rows(nchan))
    check_blocks(
        ms, [p["native"]], (rows[i : i + size] for i in range(0, len(rows), size))
    )
    written = 0
    with core_writeback.WriteBack(ms, stage=stage, chunk_rows=chunk_rows) as w:
        blocks = _Blocks(w, rows, predict, nchan)
        added = column not in w.colnames()
        if added:

            def init(start, n):
                nonlocal written
                values = np.zeros((n, nchan, ncorr), np.complex64)
                values, k = fill(values, start, n, blocks)
                written += k
                return values

            w.ensure_column(column, init=init)
        else:
            w.ensure_column(column, init=None)  # checks type and cell shape
            w.start_column(column, [int(field)], scans or None)
            whole = len(mapped) == nchan and not _read_first
            for start, n in w.chunks():
                lo = np.searchsorted(rows, start)
                hi = np.searchsorted(rows, start + n)
                if lo == hi:
                    continue
                if whole and rows[hi - 1] - rows[lo] == hi - lo - 1:
                    # One run of rows, every cell of it written: nothing to
                    # keep, and the chunk's other rows stay as they are.
                    start, n = int(rows[lo]), int(hi - lo)
                    values = np.zeros((n, nchan, ncorr), np.complex64)
                else:
                    values = np.array(w.read(column, start, n), np.complex64)
                values, k = fill(values, start, n, blocks)
                written += k
                w.write(column, start, values)
            if after is not None:
                after(w)
            w.finish_column(column)
    return {
        "column": column,
        "added": bool(added),
        "rows_selected": len(rows),
        "rows_written": int(written),
        "channels_predicted": len(mapped),
        "model_images": int(channels_out),
        "name": str(name),
        "field": int(field),
        "scans": list(scans) if scans else None,
    }


class ModelRows:
    """The model column's cells that `write_model_data` would write, for
    rows of one solve, predicted in memory instead (P9,
    research/p9-selfcal-io.md): `model(pos)` for positions `pos` into
    `rows` (MS row numbers, one field) is complex64 `(len(pos), nchan,
    ncorr)`, the parallel hands the prediction and the other correlations 0
    in every mapped channel, bit for bit the column's values. The selected
    rows are predicted in `write_model_data`'s blocks (a block's values
    depend on the rows gridded with it). Keep the last block and, during a
    budgeted replay, the blocks needed again. Rows outside
    gemclean's selection (autocorrelations) get 0. `uvw` is the UVW of
    `rows` (None: read here). Every channel must have a model image
    (`complete`): a channel without one keeps the column's old value, which
    is not known here. Same arguments as `write_model_data`."""

    def __init__(
        self, ms, name, field, rows, uvw=None, *, data_desc=0, scans=None, channels_out=1,
        channel_range=None, average_channels=1, epsilon=1e-6, wgridding=True,
        single=False,
    ):  # fmt: skip
        self.selected = selected_rows(ms, field, data_desc, scans)
        self.name, self.field, self.scans = str(name), int(field), scans
        self.channels_out = int(channels_out)
        rows = np.asarray(rows, np.int64)
        if uvw is None:
            from . import core_chunks

            with core_ms.open_table(Path(ms)) as t:
                uvw = core_chunks.read_rows(t, "UVW", rows)
        self.uvw = np.asarray(uvw, np.float64)
        if self.uvw.shape != (len(rows), 3):
            raise ValueError("uvw must be rows x 3")
        # Each row's index in the selection, -1 outside it.
        k = np.searchsorted(self.selected, rows)
        k = np.minimum(k, max(len(self.selected) - 1, 0))
        hit = (
            (self.selected[k] == rows)
            if len(self.selected)
            else np.zeros(len(rows), bool)
        )
        self.index = np.where(hit, k, -1)
        # The selected rows that are not among `rows` would sit in a block
        # without their UVW: refuse (the solve's rows are the field's rows).
        if int(hit.sum()) != len(self.selected):
            raise ValueError("ModelRows: the rows do not cover gemclean's selection")
        self.where = np.empty(len(self.selected), np.int64)
        self.where[self.index[hit]] = np.flatnonzero(hit)
        p = _predictor(
            ms, name, field, data_desc=data_desc, channels_out=channels_out,
            channel_range=channel_range, average_channels=average_channels,
            epsilon=epsilon, wgridding=wgridding, single=single,
        )  # fmt: skip
        self.a, self.b = p["a"], p["b"]
        self.nchan, self.ncorr = p["nchan"], p["ncorr"]
        self.mapped, self.predict = p["mapped"], p["predict"]
        self.complete = len(self.mapped) == self.nchan
        self.size = int(_core.gemclean_block_rows(self.nchan))
        self.block, self.vis = -1, None
        self.blocks_predicted = 0
        self.predict_seconds = 0.0
        self.native = p["native"]
        self._replay = {}
        self.cache_bytes = self.cache_hits = 0

    @contextmanager
    def replay_cache(self, positions, available):
        """Keep blocks covering the replayed chunks if the whole set fits.

        Charge the native buffers and one working block as well. A block
        shared by two chunks is stored once, including a short last block.
        Never change the gridder blocks or the solve's chunk plan to fit.
        """
        n = len(self.selected)
        self.cache_bytes = 0
        if n > self.size:
            left = available - self.native.buffer_bytes(self.size)
            row_bytes = self.nchan * np.dtype(np.complex64).itemsize
            if left >= self.size * row_bytes:
                wanted = set()
                for pos in positions:
                    wanted.update(np.unique(self.index[pos] // self.size).tolist())
                wanted.discard(-1)  # outside the selection
                kept = sum(min(self.size, n - b * self.size) for b in wanted)
                working = min(self.size, n - kept)
                if (kept + working) * row_bytes <= left:
                    self._replay = dict.fromkeys(wanted)
                    self.cache_bytes = kept * row_bytes
        try:
            yield
        finally:
            self._replay.clear()
            self.native.release_buffers()

    def _load(self, block):
        import time

        cached = self._replay.get(block)
        if cached is not None:
            self.block, self.vis = block, cached
            self.cache_hits += 1
            return
        sel = np.arange(
            block * self.size, min((block + 1) * self.size, len(self.selected))
        )
        uvw = np.ascontiguousarray(self.uvw[self.where[sel]], np.float64)
        started = time.perf_counter()
        self.vis = None
        self.vis = self.predict(uvw)
        if block in self._replay:
            self._replay[block] = self.vis
        self.predict_seconds += time.perf_counter() - started
        self.block = block
        self.blocks_predicted += 1

    def __call__(self, pos):
        pos = np.asarray(pos, np.int64)
        out = np.zeros((len(pos), self.nchan, self.ncorr), np.complex64)
        k = self.index[pos]
        inside = np.flatnonzero(k >= 0)
        if not len(inside):
            return out
        blocks = k[inside] // self.size
        mapped = self.mapped
        for block in np.unique(blocks):
            if block != self.block:
                self._load(int(block))
            r = inside[blocks == block]
            j = k[r] - block * self.size
            # `r` ascends strictly; where it and `j` are runs of consecutive
            # rows, slices instead of gathers (the same cells;
            # research/selfcal-fastest.md)
            if r[-1] - r[0] + 1 == len(r) and np.array_equal(
                j, np.arange(j[0], j[0] + len(j))
            ):
                r = slice(int(r[0]), int(r[0]) + len(r))
                j = slice(int(j[0]), int(j[0]) + len(j))
            vis = self.vis[j]
            if self.complete:
                out[r, :, self.a] = vis
                out[r, :, self.b] = vis
            else:
                if isinstance(r, slice):
                    r = np.arange(r.start, r.stop)
                vis = vis[:, mapped]
                out[r[:, None], mapped[None, :], self.a] = vis
                out[r[:, None], mapped[None, :], self.b] = vis
            del vis  # a slice can otherwise hold the previous block through _load
        if not self._replay:
            self.native.release_buffers()
        return out

    def summary(self):
        """The record of the in-memory model (a selfcal round's `model`)."""
        return {
            "in_memory": True,
            "rows_selected": len(self.selected),
            "channels_predicted": len(self.mapped),
            "model_images": self.channels_out,
            "name": self.name,
            "field": self.field,
            "scans": list(self.scans) if self.scans else None,
            "block_rows": self.size,
            "blocks": -(-len(self.selected) // self.size),
            "blocks_predicted": self.blocks_predicted,
            "cache_bytes": self.cache_bytes,
            "cache_hits": self.cache_hits,
            "predict_seconds": self.predict_seconds,
        }
