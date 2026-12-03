# SPDX-License-Identifier: MIT
"""The S-band gate's dry run, step 8.3 of research/sband-gate.md, as amendment 2
says: A1 small (development data, L band) relabelled as one block, so that the
frozen configurations, the `pb2013` model, the CARACal 2016 standard, the alias,
the bins and the held-out scripts all run on the names and channels they will meet.

    python sg_dryrun.py A1_MS OUT          SG_BLOCK = S0 or S1

Writes under OUT: src/<cb>-dev.ms (A1 scans 1-7: primary, polarisation calibrator,
gain calibrator, target, gain calibrator, target, gain calibrator) and
src/<cb>-heldout.ms (A1 scan 23: the primary), each a deep copy with only these
metadata edited: FIELD (and SOURCE) names to the block's, the 64 channels' labels
spread evenly over the block's 4,096-channel range. DATA, UVW and the rest are
A1's, so the visibilities do not fit the labels and no score means anything.
cfg/ holds the two frozen configurations with two edits: 1,024^2 instead of 6,144^2
and multiscale off (A1 small has no short spacings; UHF 8.3's edits).
input-dev.json is the dev copy's FLAG hash (gate 2a's reference).
"""

import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FROZEN = HERE.parent
RES = FROZEN.parent
BLOCK = os.environ["SG_BLOCK"]
CB, CFG, LO, HI = {
    "S0": ("1747682474", "s0-dev", 1750.0e6, 2624.79e6),
    "S1": ("1680455600", "s1-dev", 1968.75e6, 2843.54e6),
}[BLOCK]
RELABEL_PY = r"""
import json, sys
import numpy as np
from casacore.tables import table
src, dst, scans, names, lo, hi = sys.argv[1:7]
names, lo, hi = json.loads(names), float(lo), float(hi)
t = table(src, ack=False)
t.query("SCAN_NUMBER in [%s]" % scans).copy(dst, deep=True).close()
t.close()
for sub in ("FIELD", "SOURCE"):
    try:
        s = table(dst + "/" + sub, readonly=False, ack=False)
    except RuntimeError:
        continue
    if s.nrows():
        s.putcol("NAME", [names.get(n, n) for n in s.getcol("NAME")])
    s.close()
w = table(dst + "/SPECTRAL_WINDOW", readonly=False, ack=False)
n = w.getcol("CHAN_FREQ").shape[1]
width = (hi - lo) / n
freq = lo + width * (np.arange(n) + 0.5)
w.putcol("CHAN_FREQ", freq[None])
for c in ("CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"):
    w.putcol(c, np.full((1, n), width))
w.putcol("REF_FREQUENCY", np.array([freq[0]]))
w.putcol("TOTAL_BANDWIDTH", np.array([hi - lo]))
w.close()
m = table(dst, ack=False)
print(dst, m.nrows(), sorted(set(m.getcol("SCAN_NUMBER"))), list(names.values()))
m.close()
"""


def sub(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f"config edit not unique: {old!r}")
    return text.replace(old, new)


def config(name):
    t = (FROZEN / name).read_text(encoding="utf-8")
    t = sub(t, "  size: [6144, 6144]\n", "  size: [1024, 1024]\n")
    t = sub(t, "  multiscale: true\n", "  multiscale: false\n")
    return f"# sg_dryrun.py: {name} on relabelled A1 small (sband-gate.md 8.3).\n" + t


def main(a1, out):
    a1, out = Path(a1).resolve(), Path(out).resolve()
    (out / "cfg").mkdir(parents=True)
    (out / "src").mkdir()
    sys.path.insert(0, str(HERE))
    import sg

    P, B = sg.P, sg.B
    names = {"J1939-6342": B["fcal"], "3C286-SIM": B["xcal"], "SIM-GCAL": B["gcal"],
             "SIM-TARGET": B["target"]}  # fmt: skip
    (out / "relabel.py").write_text(RELABEL_PY, encoding="utf-8")
    (out / "names.json").write_text(json.dumps(names), encoding="utf-8")
    for half, scans in (("dev", "1,2,3,4,5,6,7"), ("heldout", "23")):
        rc = P.docker(out, P.FORMATS_IMAGE, [(a1.parent, "/a"), (out, "/o")],
                      f"{P.QC_PY} -I /o/relabel.py /a/{a1.name} /o/src/{CB}-{half}.ms {scans} "
                      f"\"$(cat /o/names.json)\" {LO} {HI}", f"relabel-{half}", 1)  # fmt: skip
        if rc:
            raise SystemExit((out / f"relabel-{half}.out").read_text()[-2000:])
        print((out / f"relabel-{half}.out").read_text())
    strategy = "mk_rfi_flagging_calibrator_fields_firstpass.yaml"
    shutil.copy(RES / "e2n-scripts" / strategy, out / "cfg" / strategy)
    for name in (f"{CFG}.yaml", f"{CFG}-3c.yaml"):
        (out / "cfg" / name).write_text(config(name), encoding="utf-8")
    ms = out / "src" / f"{CB}-dev.ms"
    h = dict(P.flag_hash(ms), ms=str(ms))
    (out / "input-dev.json").write_text(json.dumps(h, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
