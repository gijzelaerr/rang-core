# SPDX-License-Identifier: MIT
"""flux-gap-65 (research/flux-gap-65.md section 3): check a copy of #65's base MS.

    python verify_base.py MANIFEST.json COPY_MS SOURCE_MS

1. The files of the storage managers that hold DATA, FLAG and WEIGHT_SPECTRUM
   equal #65's manifest (SHA-256). The manifest predates #65's FLAG_CATEGORY
   column (amendment 1, fix 1), which changed table.dat and the scalar
   manager's files, so those are not compared with it.
2. Every file of the copy equals the source base (SHA-256).
"""

import json
import sys
from pathlib import Path

from casacore import tables as pt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "selfcal-caracal-65"))
from prep import sha_files

COLUMNS = ("DATA", "FLAG", "WEIGHT_SPECTRUM")


def manager_files(names, seqnr):
    out = []
    for k in names:
        if "/" in k:
            continue
        for n in seqnr:
            if k in (f"table.f{n}", f"table.f{n}i") or k.startswith(f"table.f{n}_"):
                out.append(k)
    return sorted(out)


manifest, copy, source = sys.argv[1:4]
man = json.loads(Path(manifest).read_text())["sha256"]
t = pt.table(copy, ack=False)
seqnr = [d["SEQNR"] for d in t.getdminfo().values() if set(d["COLUMNS"]) & set(COLUMNS)]
t.close()
got = sha_files(copy)
data_files = manager_files(got, seqnr)
bad_manifest = [k for k in data_files if man.get(k) != got[k]]
src = sha_files(source)
bad_source = sorted(k for k in set(src) | set(got) if src.get(k) != got.get(k))
print(
    json.dumps(
        {
            "data_files": data_files,
            "differ_from_manifest": bad_manifest,
            "files": len(got),
            "differ_from_source": bad_source,
        }
    )
)
sys.exit(1 if bad_manifest or bad_source or not data_files else 0)
