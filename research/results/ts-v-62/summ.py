# SPDX-License-Identifier: MIT
import json, sys
r = json.load(open(sys.argv[1]))
out = {"arm": r["arm"], "sigma_v_median": r["sigma_v_median_jy"]}
for k in ["V1", "V2a", "V2b", "V2c", "D1", "D2", "D4"]:
    if k in r:
        out[k] = r[k].get("max_relative", r[k].get("max_over_sigma"))
out["V2c_pix_eq"] = all(r.get("V2c", {}).get("pixels_equal_rang", [False]))
out["V3_maxabs"] = max(abs(v) for v in r["V3"]["per_source"].values())
out["V3"] = {k: round(v, 4) for k, v in r["V3"]["per_source"].items()}
out["V3b"] = {k: round(v, 3) for k, v in r["V3b"]["per_source"].items()}
out["V3b_range"] = [round(x, 3) for x in r["V3b"]["range"]]
out["D3"] = {k: (round(v["bias_over_sigma"], 4), round(v["bound"], 4)) for k, v in r["D3"]["per_source"].items()}
out["V3d"] = [(p["source"], p["start"], round(p["peak_v_over_sigma"], 1), round(min(p["signed_snr_meas"]), 1), p["pass"]) for p in r["V3d"]["pulses"]]
for t in ["teeth_flag_row", "teeth_sign", "teeth_weights"]:
    if t in r:
        out[t] = (r[t]["max_over_sigma"], r[t]["shows_difference"])
out["D5"] = r["D5"]["empty_groups"]
out["all_pass"] = r["all_pass"]
print(json.dumps(out, indent=0))
