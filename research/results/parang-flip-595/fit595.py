# SPDX-License-Identifier: MIT
"""Issue #595: is the scan-to-scan change of 3C 286's angle geometric
(parallactic or feed angle) or Faraday rotation?

Reads a rang `polcheck` per-scan block listing (the reporter's
polcheck-perscan.txt for 1700804152; not committed) and fits, per scan and
for the scan difference, chi = chi0 + RM lambda^2 over bins at or above
--fmin MHz (above the Xf half turn of #527). A parallactic-angle or
feed-angle error is frequency independent and shows in the intercept of the
difference; Faraday rotation goes to zero at lambda^2 = 0. Also prints psi,
elevation and local time per scan from astropy (MeerKAT array centre).

    python -I fit595.py polcheck-perscan.txt [--fmin 830]
"""
import argparse
import json
import re

import numpy as np

C = 299.792458  # m * MHz


def read_scans(path):
    scans, cur = {}, None
    for line in open(path):
        m = re.match(r"=== (\S+) scan (\d+): .*MJD ([\d.]+)", line)
        if m:
            cur = int(m.group(2))
            scans[cur] = {"mjd": float(m.group(3)), "f": [], "chi": []}
            continue
        if line.startswith("==="):
            cur = None
            continue
        parts = line.split()
        if cur is not None and len(parts) == 6 and parts[0][0].isdigit():
            if parts[4] != "nan":
                scans[cur]["f"].append(float(parts[0]))
                scans[cur]["chi"].append(float(parts[4]))
    return scans


def fit(l2, chi_deg):
    a = np.c_[np.ones_like(l2), l2]
    y = np.radians(chi_deg)
    p, *_ = np.linalg.lstsq(a, y, rcond=None)
    r = y - a @ p
    cov = np.linalg.inv(a.T @ a) * (r @ r) / (len(y) - 2)
    return {
        "chi0_deg": float(np.degrees(p[0])),
        "chi0_err_deg": float(np.degrees(np.sqrt(cov[0, 0]))),
        "rm_rad_m2": float(p[1]),
        "rm_err_rad_m2": float(np.sqrt(cov[1, 1])),
        "rms_deg": float(np.degrees(np.sqrt((r**2).mean()))),
        "bins": len(y),
    }


def geometry(mjd):
    try:
        import astropy.units as u
        from astropy.coordinates import AltAz, EarthLocation, SkyCoord
        from astropy.time import Time
    except ImportError:
        return None
    loc = EarthLocation.from_geodetic(21.4430 * u.deg, -30.7130 * u.deg, 1038 * u.m)
    src = SkyCoord("13h31m08.288s", "+30d30m32.96s")  # 3C 286 J2000
    t = Time(mjd, format="mjd")
    aa = src.transform_to(AltAz(obstime=t, location=loc))
    h = (t.sidereal_time("apparent", longitude=loc.lon) - src.ra).wrap_at(180 * u.deg).rad
    d, lat = src.dec.rad, loc.lat.rad
    q = np.degrees(np.arctan2(np.sin(h), np.tan(lat) * np.cos(d) - np.sin(d) * np.cos(h)))
    return {"psi_deg": float(q), "el_deg": float(aa.alt.deg),
            "utc": t.iso[:16], "sast": Time(mjd + 2 / 24, format="mjd").iso[11:16]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("polcheck")
    ap.add_argument("--fmin", type=float, default=830.0)
    a = ap.parse_args()
    scans = read_scans(a.polcheck)
    out, sel = {}, {}
    for s, v in scans.items():
        f, chi = np.array(v["f"]), np.array(v["chi"])
        k = f >= a.fmin
        sel[s] = dict(zip(f[k], chi[k]))
        out[s] = {"fit": fit((C / f[k]) ** 2, chi[k]), "geometry": geometry(v["mjd"])}
    s1, s2 = sorted(scans)[:2]
    common = sorted(set(sel[s1]) & set(sel[s2]))
    f = np.array(common)
    d = np.array([sel[s2][x] - sel[s1][x] for x in common])
    out[f"diff_{s2}_minus_{s1}"] = {"fit": fit((C / f) ** 2, d)}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
