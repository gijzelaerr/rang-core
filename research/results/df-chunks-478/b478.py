# SPDX-License-Identifier: MIT
"""Issue #478: time the averaged, channel-chunked Df and B solves of one
field of an MS, with K, G and B pre-applied (research/results/df-chunks-478).

    python b478.py setup MS TABLES LIMIT_GB   # K, G, B of field 0, written once
    python b478.py plan  MS TABLES LIMIT_GB   # the chunks Df and B get
    python b478.py run   MS TABLES LIMIT_GB   # Df and B, timed; one JSON line

The `rang` imported is the one on PYTHONPATH (main's tree or the branch's).
"""

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
from rang import (
    cal_bandpass,
    cal_chunks,
    cal_delay,
    cal_fluxscale,
    cal_gain,
    cal_pol,
    core_chunks,
    core_ms,
)
from rang.formats import caltable

FIELD = 0


def main():
    mode, ms, tables, limit = (
        sys.argv[1],
        Path(sys.argv[2]),
        Path(sys.argv[3]),
        sys.argv[4],
    )
    with core_ms.open_table(ms) as t:
        nrows = t.nrows
        cell = np.shape(t.getcol("DATA", 0, 1))[1:]
    budget = core_chunks.Budget(float(limit), int(nrows), tuple(cell)).chain()
    nrow, nchan = cal_fluxscale._field_rows(ms, FIELD, 0)
    model = cal_fluxscale.smodel_view(nrow, nchan, (1.0, 0.0, 0.0, 0.0))
    common = {"field_id": FIELD, "model": model, "average_time": True,
              "budget": budget}  # fmt: skip
    if mode == "setup":
        tables.mkdir(parents=True, exist_ok=True)
        k = cal_delay.gaincal(ms, refant=0, solint="inf", combine="scan", **common)[0]
        caltable.write(k, tables / "K")
        g = cal_gain.gaincal(ms, refant=0, solint="int", gaintable=[k], **common)[0]
        caltable.write(g, tables / "G")
        b = cal_bandpass.bandpass(ms, refant=0, combine="scan", gaintable=[k, g],
                                  **common)[0]  # fmt: skip
        caltable.write(b, tables / "B")
        return
    pre = [caltable.read(tables / n) for n in ("K", "G", "B")]
    cells = {"n": 0, "calls": 0}
    for cls in (cal_pol._PolField, cal_gain._Field):

        def counted(self, pos, c, chans=None, _prepare=cls.prepare):
            cells["n"] += len(pos) * np.shape(c["FLAG"])[1]
            cells["calls"] += 1
            return _prepare(self, pos, c, chans=chans)

        cls.prepare = counted
    nchunks = []
    plan = cal_chunks.plan

    def planned(*args, **kw):
        out = plan(*args, **kw)
        nchunks.append((len(out[0]), out[1]))
        return out

    cal_chunks.plan = planned
    if mode == "plan":
        avg = cal_pol._chunked(
            ms, budget, per_channel=True, what="Df", average_time=True,
            gauge_model=True, field_id=FIELD, gaintable=pre, model=model,
            combine="scan", solved="Df",
        )[1][0]  # fmt: skip
        print(json.dumps({"limit_gb": float(limit), "Df chunks": len(avg),
                          "block_rows": nchunks[-1][1], "field_rows": nrow,
                          "nchan": nchan}))  # fmt: skip
        return
    out = {"limit_gb": float(limit), "rang": str(Path(cal_pol.__file__).parent)}
    for name in sys.argv[5:] or ("Df", "B"):
        cells["n"] = cells["calls"] = 0
        nchunks.clear()
        t0 = time.perf_counter()
        if name == "Df":
            table = cal_pol.df(ms, combine="scan", gaintable=pre, refant=0, **common)[0]
        else:
            table = cal_bandpass.bandpass(ms, refant=0, combine="scan",
                                          gaintable=pre[:2], **common)[0]  # fmt: skip
        seconds = time.perf_counter() - t0
        h = hashlib.sha256()
        for key in ("CPARAM", "FLAG", "PARAMERR", "SNR", "TIME"):
            h.update(np.asarray(table.main[key]).tobytes())
        out[name] = {
            "seconds": round(seconds, 2), "chunks": nchunks[-1][0],
            "block_rows": nchunks[-1][1], "prepare_calls": cells["calls"],
            "prepared_field_passes": round(cells["n"] / (nrow * nchan), 3),
            "table_sha256": h.hexdigest()[:16],
        }  # fmt: skip
    print(json.dumps(out))


if __name__ == "__main__":
    main()
