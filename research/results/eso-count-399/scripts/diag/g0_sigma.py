import numpy as np
from rang import cal_gain

orig = cal_gain.sigma_weights_rows


def run(label, avg, patch):
    cal_gain.sigma_weights_rows = patch or orig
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
            average_time=avg,
            gaintable=["run-di/calibrate/K0"],
            interp=["linear"],
        )
        print(label, "flags", np.asarray(sol.flags).mean())
    except cal_gain.NoSolutions as e:
        print(label, "error", type(e).__name__, e)


ones = lambda s, shape: orig(np.ones_like(np.asarray(s)), shape)
scaled = lambda s, shape: orig(np.asarray(s) * np.sqrt(41.5), shape)
run("K0 avg sigma=1", True, ones)
run("K0 avg sigma*sqrt(41.5)", True, scaled)
run("K0 noavg real sigma", False, None)
