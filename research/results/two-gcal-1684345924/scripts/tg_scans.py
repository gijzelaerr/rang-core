# SPDX-License-Identifier: MIT
"""two-gcal-1684345924: list the block's scans and apply README.md section 2's
selection rule (every track on the five calibrators, and the target tracks
T-before and T-after around the gain-calibrator switch at 01:03 UTC).

    python tg_scans.py LINKFILE CBID OUT.json

The URL and token are read from LINKFILE only here and never printed, logged
or written; exceptions are scrubbed. OUT.json lists every scan (katdal index,
state, target, UTC start and end, dumps) and `selected`.
"""

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

CALS = {"J0408-6545", "J1331+3030", "J1939-6342", "J1517-2422", "J1605-1734"}
TARGET = "HD142990"
# T-before starts 2023-05-18 00:30:43 UTC, T-after 01:05:33 UTC (script log).
T_STARTS = ("2023-05-18T00:30", "2023-05-18T01:05")


def iso(t):
    return datetime.fromtimestamp(float(t), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def scrub(text, token):
    text = str(text)
    if token:
        text = text.replace(token, "<TOKEN>")
    text = re.sub(r"token=[A-Za-z0-9._\-]+", "token=<TOKEN>", text)
    return re.sub(r"eyJ[A-Za-z0-9._\-]{20,}", "<TOKEN>", text)


def main(linkfile, cbid, out):
    url = None
    for line in Path(linkfile).read_text().splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == cbid:
            url = parts[2]
    if url is None:
        raise SystemExit(f"no URL for {cbid}")
    token = re.search(r"token=([^&]+)", url)
    token = token.group(1) if token else None
    try:
        import katdal

        d = katdal.open(url)
        scans = []
        for i, state, target in d.scans():
            ts = d.timestamps
            t0 = iso(ts[0])
            t1 = iso(ts[-1])
            scans.append({"scan": int(i), "state": state, "target": target.name,
                          "start": t0, "end": t1, "dumps": len(ts)})  # fmt: skip
        d.select()
        meta = {"dump_period": float(d.dump_period), "channels": int(d.shape[1]),
                "products": int(d.shape[2]), "ants": [a.name for a in d.ants],
                "katdal": katdal.__version__}  # fmt: skip
    except Exception as exc:  # noqa: BLE001  (the message may carry the URL)
        raise SystemExit(scrub(f"{type(exc).__name__}: {exc}", token)) from None
    sel = [s["scan"] for s in scans if s["state"] == "track"
           and (s["target"] in CALS or (s["target"] == TARGET and s["start"].startswith(T_STARTS)))]  # fmt: skip
    n_t = sum(1 for s in scans if s["scan"] in sel and s["target"] == TARGET)
    if n_t != 2:
        raise SystemExit(f"expected 2 target scans, found {n_t}")
    rec = {"cbid": cbid, "meta": meta, "scans": scans, "selected": sel,
           "selected_dumps": sum(s["dumps"] for s in scans if s["scan"] in sel)}  # fmt: skip
    Path(out).write_text(scrub(json.dumps(rec, indent=1), token) + "\n")
    print(f"{len(sel)} scans selected, {rec['selected_dumps']} dumps")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
