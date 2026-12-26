# SPDX-License-Identifier: MIT
"""Unit weights written into a Measurement Set, as CASA's
`initweights(vis, wtmode='ones', dowtsp=True)` and CARACal's
`prep.specweights: uniform` (issue #48, research/calwt-48.md). For example::

    from snel import core_writeback, initweights
    with core_writeback.WriteBack("my.ms", stage="apply") as w:
        initweights.ones(w)

On every row: WEIGHT = SIGMA = 1 and WEIGHT_SPECTRUM = 1 (the column added
when absent). CASA removes SIGMA_SPECTRUM; snelkat's table writer cannot remove
a column, so where it exists it is set to 1, which every later reader takes
the same way (a calwt reset gives 1/1² = 1; imagers do not read it;
research/calwt-48.md amendment A1). FLAG, FLAG_ROW, DATA and the other
columns are not touched. The original weights are kept: `WriteBack` saves
them as weight version `snel_original` before the first write (issue #536,
`snel weightversions`)."""

import numpy as np

COLUMNS = ("WEIGHT", "SIGMA", "WEIGHT_SPECTRUM", "SIGMA_SPECTRUM")


def ones(session, chunk_rows=None):
    """Write unit weights through an open `core_writeback.WriteBack`
    `session`, in chunks of `chunk_rows` rows. Returns a summary: rows,
    columns written, columns added."""
    added = session.ensure_column("WEIGHT_SPECTRUM", init=None)
    names = set(session.colnames())
    cell = tuple(session.layout["cell"])  # (nchan, ncorr)
    ncorr = cell[1]
    written = [c for c in COLUMNS if c in names]
    session.keep_weights()
    for name in written:
        session.start_column(name)
    rows = 0
    for start, n in session.chunks(chunk_rows):
        row = np.ones((n, ncorr), np.float32)
        spec = np.ones((n, *cell), np.float32)
        for name in written:
            session.write(name, start, spec if name.endswith("_SPECTRUM") else row)
        rows += n
    for name in written:
        session.finish_column(name)
    return {
        "rule": "CASA initweights(wtmode='ones', dowtsp=True); SIGMA_SPECTRUM set to 1, "
        "not removed (research/calwt-48.md A1)",
        "rows": int(rows),
        "columns": written,
        "columns_added": ["WEIGHT_SPECTRUM"] if added else [],
    }
