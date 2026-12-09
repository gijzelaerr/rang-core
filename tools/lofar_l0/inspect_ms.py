# SPDX-License-Identifier: MIT
"""Inspect a LOFAR MS (read only): storage managers, stations, times, channels, correlations.

Run with python -I inside the oracle image (python-casacore). Prints JSON.
"""

import json
import sys

import casacore.tables as pt
import numpy as np


def inspect(path):
    t = pt.table(path, ack=False)
    dm = t.getdminfo()
    sm = {v["NAME"]: {"TYPE": v["TYPE"], "COLUMNS": v["COLUMNS"]} for v in dm.values()}
    out = {
        "path": path,
        "nrows": t.nrows(),
        "columns": t.colnames(),
        "storage_managers": sm,
    }
    tm = np.unique(t.getcol("TIME"))
    out["ntimes"] = int(tm.size)
    out["time_first_last_mjds"] = [float(tm[0]), float(tm[-1])]
    out["interval"] = float(np.median(t.getcol("INTERVAL")))
    out["exposure_median"] = float(np.median(t.getcol("EXPOSURE")))
    a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
    out["autocorr_rows"] = int((a1 == a2).sum())
    ant = pt.table(path + "/ANTENNA", ack=False)
    out["antennas"] = list(ant.getcol("NAME"))
    spw = pt.table(path + "/SPECTRAL_WINDOW", ack=False)
    f = spw.getcol("CHAN_FREQ")
    out["nspw"] = spw.nrows()
    out["nchan"] = int(f.shape[1])
    out["freq_first_last_hz"] = [float(f[0, 0]), float(f[0, -1])]
    out["chan_width_hz"] = float(spw.getcol("CHAN_WIDTH")[0, 0])
    pol = pt.table(path + "/POLARIZATION", ack=False)
    out["corr_type"] = pol.getcol("CORR_TYPE").tolist()
    fld = pt.table(path + "/FIELD", ack=False)
    out["field"] = {
        "name": list(fld.getcol("NAME")),
        "phase_dir_rad": fld.getcol("PHASE_DIR").tolist(),
    }
    obs = pt.table(path + "/OBSERVATION", ack=False)
    out["telescope"] = list(obs.getcol("TELESCOPE_NAME"))
    for c in ("LOFAR_ANTENNA_SET", "LOFAR_FILTER_SELECTION", "LOFAR_TARGET"):
        if c in obs.colnames():
            v = obs.getcol(c)
            out[c] = v if isinstance(v, (list, str)) else str(v)
    fl = t.getcol("FLAG")
    out["flag_fraction"] = float(fl.mean())
    out["data_shape"] = list(t.getcol("DATA", 0, 1).shape)
    return out


if __name__ == "__main__":
    res = [inspect(p) for p in sys.argv[1:]]
    if len(res) > 1:
        brief = res[0]
        brief["others_freq_first_hz"] = [r["freq_first_last_hz"][0] for r in res[1:]]
        brief["others_same_shape"] = all(
            (r["ntimes"], r["nchan"], len(r["antennas"]))
            == (brief["ntimes"], brief["nchan"], len(brief["antennas"]))
            for r in res[1:]
        )
        res = brief
    print(json.dumps(res, indent=1, default=str))
