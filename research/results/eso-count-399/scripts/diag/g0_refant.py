import json

import numpy as np
from rang import cal_gain

ms = "avg.ms"
with open("ants-split.json") as fh:
    a = json.load(fh)["per_field_scan"][0]["per_antenna"]
ref = min(a, key=a.get)
print("refant", ref, a[ref])
for label, kw in [
    ("noK", {}),
    ("K0", {"gaintable": ["run-di/calibrate/K0"], "interp": ["linear"]}),
]:
    for wc in (None,):
        try:
            _, sol, _ = cal_gain.gaincal(
                ms,
                field_id=0,
                scan=[9],
                calmode="ap",
                refant=ref,
                minsnr=0.0,
                uvrange=">150",
                weight_column=wc,
                average_time=True,
                **kw,
            )
            snr = np.asarray(getattr(sol, "snr", np.nan))
            g = np.asarray(sol.gains) if hasattr(sol, "gains") else None
            print(
                label,
                "flags",
                np.asarray(sol.flags).mean(),
                "snr med",
                np.nanmedian(snr) if snr.size else None,
                "snr<3",
                np.mean(snr < 3) if snr.size else None,
                "|g| med",
                np.nanmedian(np.abs(g)) if g is not None else None,
            )
        except cal_gain.NoSolutions as e:
            print(label, "error", type(e).__name__, e)
