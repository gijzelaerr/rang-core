# SPDX-License-Identifier: MIT
"""model-write-481 (#481): where the model step's time goes. Calls
`core_model.write_model_data` on a prepared dev-smoke MS with the round's
model images, read-first and not, counting and timing the MODEL_DATA reads,
the puts and the flushes. Usage: probe.py <ms> <image prefix> <chunk rows>"""

import json
import sys
import time

from rang import core_model, core_writeback

ms, prefix, chunk = sys.argv[1], sys.argv[2], int(sys.argv[3]) or None
acc = {}


def timed(cls, name, key, only=None):
    inner = getattr(cls, name)

    def wrapper(self, *a, **k):
        if only is not None and a[0] != only:
            return inner(self, *a, **k)
        t = time.perf_counter()
        try:
            return inner(self, *a, **k)
        finally:
            n, s = acc.get(key, (0, 0.0))
            acc[key] = (n + 1, s + time.perf_counter() - t)

    setattr(cls, name, wrapper)


timed(core_writeback.WriteBack, "read", "model_reads", only="MODEL_DATA")
timed(core_writeback.WriteBack, "_put", "put_and_flush")
for read_first in (True, False, True, False):
    acc.clear()
    t = time.perf_counter()
    s = core_model.write_model_data(
        ms, prefix, 3, channels_out=2, stage="probe", chunk_rows=chunk,
        _read_first=read_first,
    )  # fmt: skip
    print(
        json.dumps(
            {
                "read_first": read_first,
                "seconds": round(time.perf_counter() - t, 3),
                "rows_written": s["rows_written"],
                **{k: [v[0], round(v[1], 3)] for k, v in acc.items()},
            }
        ),
        flush=True,
    )
