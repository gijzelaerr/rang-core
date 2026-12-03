"""Probe (msv4-image, before the freeze; MSv2 side only, no store read):
for each case and option arm, the image stage on an MS copy and on the
same MS with its rows rewritten in (TIME, ANTENNA1, ANTENNA2) order.
Records per FITS: bytes equal, values equal, max |diff| / max |a|,
differing header cards; per report: differing keys; CLEAN path."""
import json, shutil, subprocess, sys, time
from pathlib import Path
import numpy as np
from astropy.io import fits

PY = r"C:\Users\gijsm\Github\rang\.venv\Scripts\python.exe"
ROOT = Path(sys.argv[1]); ROOT.mkdir(parents=True, exist_ok=True)
FIX = Path(r"D:\rang\outputs\msv4-20261116")
CASES = {
    "c1": FIX / "fixture/outer_scans/1672727931_sdp_l0_scan_1.ms",
    "c5": FIX / "fixture/outer_scans/1672727931_sdp_l0_scan_9.ms",
    "c8": FIX / "ms/c8-scan9-gaps.ms",
    "c11": FIX / "ms/c11-corrected-model.ms",
    "c13": FIX / "ms/c13-no-spectrum-weights.ms",
    "c6x": Path(r"D:\rang\outputs\msv4-next-20261125\ms-src\c6x.ms"),
}
ARMS = {
    "default": "",
    "natural": "  weight: natural\n",
    "uniform": "  weight: uniform\n",
    "chan2join": "  channels_out: 2\n  join_channels: true\n",
    "avg2": "  average_channels: 2\n",
    "iquv": "  pol: IQUV\n  join_polarizations: true\n  extra_args: [-reorder]\n",
    "multiscale": "  multiscale: true\n",
    "minuvw": "  minuvw_m: 100.0\n",
    "unitw": "",
    "uvw": "",
    "scans": "",
}
cases = sys.argv[2].split(",") if len(sys.argv) > 2 else list(CASES)
arms = sys.argv[3].split(",") if len(sys.argv) > 3 else list(ARMS)
permute = Path(__file__).with_name("permute_ms.py")

def run(cfg, ms):
    t = time.perf_counter()
    p = subprocess.run([PY, "-m", "rang.core_cli", "image", str(cfg), str(ms)], capture_output=True, text=True)
    return p.returncode, time.perf_counter() - t, p.stderr[-400:]

def cmp_fits(a, b):
    ha, da = fits.getheader(a), fits.getdata(a).astype(np.float64)
    hb, db = fits.getheader(b), fits.getdata(b).astype(np.float64)
    cards = sorted({k for k in set(ha) | set(hb) if ha.get(k) != hb.get(k)})
    m = np.abs(da).max()
    return {"bytes_equal": a.read_bytes() == b.read_bytes(), "values_equal": bool(np.array_equal(da, db)),
            "max_rel": float(np.abs(da - db).max() / m) if m else 0.0,
            "support_equal": bool(np.array_equal(da != 0, db != 0)), "cards": cards}

def flat(d, p=""):
    out = {}
    if isinstance(d, dict):
        for k, v in d.items(): out.update(flat(v, f"{p}.{k}"))
    elif isinstance(d, list):
        for i, v in enumerate(d): out.update(flat(v, f"{p}[{i}]"))
    else: out[p] = d
    return out

result = {}
for c in cases:
    base = ROOT / c; base.mkdir(exist_ok=True)
    ms, perm = base / f"{c}.ms", base / f"{c}-perm.ms"
    if not ms.exists(): shutil.copytree(CASES[c], ms)
    if not perm.exists():
        subprocess.run([PY, str(permute), str(ms), str(perm)], check=True)
    scale = "10asec" if c == "c6x" else "20asec"
    for arm in arms:
        cfg = base / f"{arm}.yaml"
        data = "data: {weights: uniform}\n" if arm == "unitw" else ""
        if arm == "scans":
            data = "data: {scans: [9]}\n" if c != "c6x" else "data: {scans: [1, 2, 3, 4, 6, 8]}\n"
        extra = ARMS[arm]
        if arm == "uvw":
            extra = "  minuvw_m: 35.0\n  maxuvw_m: 65.0\n" if c != "c6x" else "  minuvw_m: 300.0\n  maxuvw_m: 3000.0\n"
        cfg.write_text(f"version: 1\nrun: {{stages: [image]}}\n{data}image:\n  fields: [all]\n  size: [256, 256]\n  scale: {scale}\n  threads: 4\n  name: {arm}\n" + extra)
        rec = {}
        for m in (ms, perm):
            shutil.rmtree(Path(str(m) + ".rang-run"), ignore_errors=True)
            rec[m.name] = run(cfg, m)
        key = f"{c}/{arm}"
        out = {"rc": [rec[ms.name][0], rec[perm.name][0]], "seconds": [rec[ms.name][1], rec[perm.name][1]]}
        if any(out["rc"]):
            out["stderr"] = rec[ms.name][2] + " || " + rec[perm.name][2]
            result[key] = out; print(key, out); continue
        ia, ib = Path(str(ms) + ".rang-run/image"), Path(str(perm) + ".rang-run/image")
        out["fields"] = {}
        for fd in sorted(p for p in ia.iterdir() if p.is_dir()):
            f = {}
            for a in sorted(fd.glob("*.fits")):
                f[a.name] = cmp_fits(a, ib / fd.name / a.name)
            ra = flat(json.loads((fd / f"{arm}-report.json").read_text()))
            rb = flat(json.loads((ib / fd.name / f"{arm}-report.json").read_text()))
            f["report_keys_differing"] = sorted(k for k in set(ra) | set(rb) if ra.get(k) != rb.get(k))
            la = (fd / "gemclean.log").read_text().splitlines()[-2]
            lb = (ib / fd.name / "gemclean.log").read_text().splitlines()[-2]
            f["clean_line"] = [la, lb]
            out["fields"][fd.name] = f
        result[key] = out
        worst = max((v["max_rel"] for fv in out["fields"].values() for v in fv.values() if isinstance(v, dict) and "max_rel" in v), default=0)
        same = all(fv["clean_line"][0].split(";")[0] == fv["clean_line"][1].split(";")[0] for fv in out["fields"].values())
        print(key, "worst max_rel", worst, "clean path equal", same, flush=True)
(ROOT / f"arms-{'_'.join(cases)}.json").write_text(json.dumps(result, indent=1))
