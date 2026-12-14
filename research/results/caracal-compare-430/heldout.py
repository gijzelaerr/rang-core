# SPDX-License-Identifier: MIT
"""caracal-compare-430: flag #65's held-out channels B in place (caracal-compare-430.md 3.3).

    python heldout.py MS

Channel c is in B when c mod 8 is in {3, 4, 5, 6} (selfcal-caracal-65.md section 2; the
same function as its prep.py). Used on K's live target MS before K's selfcal, where a
copy (prep.py arm) would change what CARACal reads.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "selfcal-caracal-65"))
import prep

if __name__ == "__main__":
    ms = sys.argv[1]
    from casacore import tables as pt

    nchan = pt.table(f"{ms}/SPECTRAL_WINDOW", ack=False).getcell("NUM_CHAN", 0)
    prep.flag_channels(ms, prep.held_out(nchan))
    print(json.dumps({"ms": ms, "held_out_channels": int(prep.held_out(nchan).sum())}))
