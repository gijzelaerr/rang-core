# SPDX-License-Identifier: MIT
"""Arm O's CASA 6.7.6.14 steps of gate L-1 (research/l1-line-gate.md), run
in R/venv-casa (casatasks from public PyPI). Settings are the README's run
plan, frozen before the first measurement.

  casa_ops.py cut SRC OUT CHANS        mstransform: every field and row, spw '0:CHANS', datacolumn all
  casa_ops.py uvcontsub IN OUT FITSPEC uvcontsub (new task): datacolumn corrected, fitorder 1
  casa_ops.py regrid IN OUT INTERP NCHAN START WIDTH [FIELD]
                                       mstransform regridms, mode frequency, outframe BARY;
                                       FIELD selects one field (L6 rerun rule 2, 2026-12-14, post hoc)
  casa_ops.py flaghi MS FIELD SPW      flagdata manual on FIELD, spw SPW (no backup)
"""

import json
import sys
import time

from casatasks import flagdata, mstransform, uvcontsub, version_string


def say(step, started, **kw):
    print(
        json.dumps(
            {
                "step": step,
                "casatasks": version_string(),
                "seconds": round(time.perf_counter() - started, 2),
                **kw,
            }
        )
    )


def main(argv):
    verb, args = argv[0], argv[1:]
    t0 = time.perf_counter()
    if verb == "cut":
        src, out, chans = args
        mstransform(
            vis=src, outputvis=out, spw=f"0:{chans}", datacolumn="all", keepflags=True
        )
        say("cut", t0, src=src, out=out, spw=f"0:{chans}")
    elif verb == "uvcontsub":
        vis, out, fitspec = args
        uvcontsub(
            vis=vis, outputvis=out, datacolumn="corrected", fitspec=fitspec, fitorder=1
        )
        say("uvcontsub", t0, vis=vis, out=out, fitspec=fitspec, fitorder=1)
    elif verb == "regrid":
        vis, out, interp, nchan, start, width, *fld = args
        sel = {"field": fld[0]} if fld else {}
        mstransform(
            **sel,
            vis=vis,
            outputvis=out,
            datacolumn="corrected",
            regridms=True,
            mode="frequency",
            nchan=int(nchan),
            start=start,
            width=width,
            outframe="BARY",
            interpolation=interp,
        )
        say(
            "regrid",
            t0,
            vis=vis,
            out=out,
            interpolation=interp,
            nchan=int(nchan),
            start=start,
            width=width,
            outframe="BARY",
            **sel,
        )
    elif verb == "flaghi":
        vis, field, spw = args
        flagdata(vis=vis, mode="manual", field=field, spw=spw, flagbackup=False)
        say("flaghi", t0, vis=vis, field=field, spw=spw)
    else:
        raise SystemExit(f"unknown verb {verb}")


if __name__ == "__main__":
    main(sys.argv[1:])
