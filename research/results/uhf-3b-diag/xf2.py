import numpy as np

nu, pr, pc = np.load("xf.npy")
ok = np.isfinite(pr) & np.isfinite(pc)


def dev(ph, w=15):
    # deviation from a running median of the arm's own unflagged neighbours (+-w channels), complex-safe
    z = np.exp(1j * np.radians(ph))
    d = np.full(ph.size, np.nan)
    for i in np.where(np.isfinite(ph))[0]:
        lo, hi = max(0, i - w), min(ph.size, i + w + 1)
        nb = z[lo:hi]
        nb = nb[np.isfinite(nb)]
        ref = np.median(nb.real) + 1j * np.median(nb.imag)
        d[i] = np.degrees(abs(np.angle(z[i] / ref)))
    return d


dr, dc = dev(pr), dev(pc)
dx = np.degrees(np.abs(np.angle(np.exp(1j * np.radians(pr - pc)))))
for lo, hi in [
    (544, 571),
    (571, 580),
    (580, 900),
    (900, 925),
    (925, 962),
    (962, 1050),
    (1050, 1088),
]:
    m = ok & (nu >= lo * 1e6) & (nu < hi * 1e6)
    if m.sum() == 0:
        print(lo, hi, "none")
        continue
    print(
        f"{lo}-{hi} MHz n {m.sum():4d}: |dXf| med {np.median(dx[m]):6.2f} p95 {np.percentile(dx[m], 95):6.2f} | roughness rang med {np.nanmedian(dr[m]):6.2f} p95 {np.nanpercentile(dr[m], 95):6.2f} | casa med {np.nanmedian(dc[m]):6.2f} p95 {np.nanpercentile(dc[m], 95):6.2f}"
    )
m = ok & (dx > 2)
print(
    "channels >2 deg:",
    m.sum(),
    "rang rougher in",
    int((dr[m] > dc[m]).sum()),
    "casa rougher in",
    int((dc[m] > dr[m]).sum()),
)
print(
    "Xf p95 excluding 925-962 MHz and <580 MHz:",
    np.percentile(dx[ok & ~((nu > 925e6) & (nu < 962e6)) & (nu > 580e6)], 95),
    "n",
    int((ok & ~((nu > 925e6) & (nu < 962e6)) & (nu > 580e6)).sum()),
)
print(
    "Xf p95 excluding only 925-962 MHz:",
    np.percentile(dx[ok & ~((nu > 925e6) & (nu < 962e6))], 95),
)
