import pickle, numpy as np

for arm in ("p1", "line"):
    t = pickle.load(open(f"tab-N1-{arm}.pkl", "rb"))
    stop3 = [x for x in t if not x["V"] and x["wr"][2] == 0 and x["wr"][3] > 0]
    r = np.array([[x["sd"][k] / x["sd"][k - 1] for k in (1, 2, 3)] for x in stop3])
    print(
        arm,
        "N1 smooth planes exact at 3, worse at 4:",
        len(stop3),
        "ratio sd2/sd1, sd3/sd2, sd4/sd3 quantiles 5/50/95%:",
    )
    print(np.round(np.quantile(r, [0.05, 0.5, 0.95], axis=0), 3))
    nex = np.array([[x["nex"][k] for k in range(5)] for x in stop3])
    print("  excluded per fit (median)", np.median(nex, 0))
    for s in ("d04",):
        for x in pickle.load(open(f"tab-{s}-{arm}.pkl", "rb")):
            print(
                f"  {s} {x['i']:10s} best fit {int(np.argmin(x['wr'])) + 1} wr {x['wr']} ratios {np.round(np.array(x['sd'][1:]) / np.array(x['sd'][:-1]), 3).tolist()} nex {x['nex']}"
            )
