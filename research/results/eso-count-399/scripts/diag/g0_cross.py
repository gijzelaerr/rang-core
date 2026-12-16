import numpy as np
from rang import cal_gain

orig = cal_gain.sigma_weights_rows


def cross1(s, shape):
    s = np.array(s, np.float64)
    s[..., 1:3] = 1.0
    return orig(s, shape)


cal_gain.sigma_weights_rows = cross1
try:
    _, sol, _ = cal_gain.gaincal(
        "avg.ms",
        field_id=0,
        scan=[9],
        calmode="ap",
        refant="m048",
        minsnr=0.0,
        uvrange=">150",
        weight_column=None,
        average_time=True,
        gaintable=["run-di/calibrate/K0"],
        interp=["linear"],
    )
    print(
        "K0 avg, real parallel SIGMA, cross SIGMA=1: flags",
        np.asarray(sol.flags).mean(),
    )
except cal_gain.NoSolutions as e:
    print("error", type(e).__name__, e)
