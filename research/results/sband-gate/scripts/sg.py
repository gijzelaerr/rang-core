# SPDX-License-Identifier: MIT
"""The S-band gate's post steps (research/sband-gate.md, amendment 2), on nash, on
the block's own copy of the development MS. The UHF gate's steps (uhf-gate/scripts/
ug.py) are imported, not copied, with S band's frozen values put in their place:
fields (section 2), bins (5.3), the scorer's field limit 0.4 deg (5.2), and the
polarisation calibrator's `setjy manual` numbers (section 3, amendment 1.2).

    python sg.py STEP MS R [ARGS]         SG_BLOCK = S0 or S1 is required

Steps of ug.py used unchanged: c3-flag, c3-unit, ws3c, score3c, rows-snap,
casa-model, casa-prep-a, casa-run-a, casa-prep-b, casa-run-b, casa-corr-prep,
casa-applycal, target-wsclean, target-score, selfcal-score, reported.

New or changed here:
    copy-ms MS R SRC INPUT   a real copy (no link) of the development MS, every
                             file's SHA-256 (table.lock included) equal to the
                             source's, FLAG and FLAG_ROW
                             hashes equal to the conversion's       -> R/copy-ms.json
    data-state MS R          section 8.2's probe: primary and polarisation calibrator,
                             channels 2,048-2,079, the first 800 rows -> R/data-state.json
    model-row MS R           5.2's primary-model row: rang's MODEL_DATA on 2,000 rows of
                             the primary against numpy's float64 evaluation of the
                             standard (coefficients from CARACal 8f7bb363's
                             southern_calibrators.txt; a point at the phase centre)
                                                                    -> R/model-row.json
                             and the polarisation calibrator's rows saved for xcal-model
    xcal-model MS R          5.2's 3C 286 row (S0): those saved rows against CASA setjy
                             manual's MODEL_DATA (after casa-run-a); on S1 the same for
                             3C 138, reported                       -> R/xcal-model.json
    score3b MS R             gate 3b's score with the block's names -> R/g3b.json
    rows-score MS R          ug.py's, plus section 5.4's reading of the polarisation
                             calibrator beside its model            -> R/rows.json
"""

import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RES = ROOT / "research" / "results"
BLOCK = os.environ["SG_BLOCK"]
NRAO_3C138 = {
    "fluxdensity": [8.33843, 0.0, 0.0, 0.0],
    "spix": [-0.4981, -0.1552, -0.0102, 0.0223],
    "reffreq": "1.47GHz",
    "polindex": [0.078],
    "polangle": [-0.16755],
    "rotmeas": 0.0,
}
PB2013_3C286 = {
    "fluxdensity": [14.7172, 0.0, 0.0, 0.0],
    "spix": [-0.4507, -0.1798, 0.0357],
    "reffreq": "1.47GHz",
    "polindex": [0.096101, 0.016379, -0.004472],
    "polangle": [0.575959],
    "rotmeas": 0.0,
}
# `primary`: log10(S/Jy) = sum c_k log10(nu/MHz)^k, southern_calibrators.txt of
# CARACal 8f7bb363, lines 19 (PKS1934-63, epoch 1994) and 17 (0408-65, epoch 2016)
BLOCKS = {
    "S0": {"fcal": "J1939-6342", "xcal": "J1331+3030", "gcal": "J1311-2216",
           "target": "A3528S", "leak": None,
           "edges": [1.75e9 + 1e8 * k for k in range(9)],
           "primary": (-30.7667, 26.4908, -7.0977, 0.605334), "x": PB2013_3C286},
    "S1": {"fcal": "PKS0408-658", "xcal": "3C138", "gcal": "J0825-5010",
           "target": "NGC2997", "leak": None,
           "edges": [1.97e9 + 1e8 * k for k in range(9)],
           "primary": (-0.9790, 3.3662, -1.1216, 0.0861), "x": NRAO_3C138},
}  # fmt: skip
B = BLOCKS[BLOCK]
E2N = {"E2N_FCAL": B["fcal"], "E2N_XCAL": B["xcal"], "E2N_GCAL": B["gcal"],
       "E2N_TARGET": B["target"], "E2N_LEAK": ""}  # fmt: skip

os.environ["UG_BLOCK"] = "D"  # ug.py's table lookup at import; replaced below
sys.path.insert(0, str(RES / "uhf-gate" / "scripts"))
import ug

os.environ.update(E2N)  # ug.py set D's; the e2n scripts read these at their import
del os.environ["UG_BLOCK"]
ug.BLOCK = BLOCK
ug.FIELDS = {k: B[k] for k in ("fcal", "xcal", "gcal", "target", "leak")}
ug.EDGES = B["edges"]
ug.RADIUS_DEG = 0.4
ug.X286 = B["x"]
P = ug.P
MODEL_TOL, MODEL_ROWS = ug.MODEL_TOL, ug.MODEL_ROWS


def primary_flux(nu):
    """The primary's Stokes I (Jy) at `nu` (Hz), independent of rang."""
    x = np.log10(np.asarray(nu, np.float64) / 1e6)
    return 10.0 ** sum(c * x**k for k, c in enumerate(B["primary"]))


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(1 << 24):
            h.update(block)
    return h.hexdigest()


def copy_ms(ms, r, src, input_json):
    ms, src = Path(ms), Path(src).resolve()
    if ms.resolve() == src or src in ms.resolve().parents:
        raise SystemExit("the copy is the source")
    t0 = time.perf_counter()
    if ms.exists():
        if (Path(str(ms) + ".rang-run")).exists():
            raise SystemExit(f"{ms} has a rang run: not copied over")
        shutil.rmtree(ms)  # an unfinished copy of this step
    ms.parent.mkdir(parents=True, exist_ok=True)
    # every file, table.lock included: an mvftoms-written table keeps state there that
    # its table.dat lacks (without it the copy's DATA_DESCRIPTION read 0 rows, 2026-12-04)
    shutil.copytree(src, ms)
    differ, files = [], 0
    for p in sorted(src.rglob("*")):
        if p.is_file():
            files += 1
            q = ms / p.relative_to(src)
            if not q.is_file() or p.samefile(q) or _sha(p) != _sha(q):
                differ.append(p.relative_to(src).as_posix())
    extra = sorted(q.relative_to(ms).as_posix() for q in ms.rglob("*")
                   if q.is_file() and not (src / q.relative_to(ms)).is_file())  # fmt: skip
    differ += [f"only in the copy: {x}" for x in extra]
    got = P.flag_hash(ms)
    want = json.loads(Path(input_json).read_text())
    same = all(got[k] == want[k] for k in ("flag_sha256", "flag_row_sha256", "rows"))
    rec = {"source": str(src), "files": files, "differ": differ, "hash": got,
           "equals_conversion": same, "seconds": time.perf_counter() - t0}  # fmt: skip
    ug.write(Path(r) / "copy-ms.json", rec)
    return 0 if same and not differ else 3


STATE_PY = r"""
import json, sys
import numpy as np
sys.path.insert(0, "/n")
from casacore.tables import table
from e2n_datastate import stats
ms, names, out = sys.argv[1], sys.argv[2].split(","), sys.argv[3]
freq = table(ms + "/SPECTRAL_WINDOW", ack=False).getcol("CHAN_FREQ")[0]
c0 = 2048 if len(freq) == 4096 else len(freq) // 2
c1 = min(c0 + 31, len(freq) - 1)
fields = list(table(ms + "/FIELD", ack=False).getcol("NAME"))
t = table(ms, ack=False)
fid = t.getcol("FIELD_ID")
res = {"channels": [c0, c1], "freq_hz": [float(freq[c0]), float(freq[c1])], "fields": {}}
for name in names:
    rows = np.flatnonzero(fid == fields.index(name))[:800]
    r0, n = int(rows[0]), int(rows[-1] - rows[0] + 1)
    sl = ([c0, 0], [c1, 3])
    pick = rows - r0
    res["fields"][name] = stats(
        {"DATA": t.getcolslice("DATA", *sl, startrow=r0, nrow=n)[pick]},
        t.getcol("ANTENNA1", r0, n)[pick], t.getcol("ANTENNA2", r0, n)[pick],
        t.getcolslice("FLAG", *sl, startrow=r0, nrow=n)[pick])["DATA"]
coh = res["fields"][names[0]].get("xxyy_coh")
res["verdict"] = (None if coh is None else "native, unphased" if coh < 0.5
                  else "observatory-phased" if coh >= 0.9 else "partly phased")
json.dump(res, open(out, "w"), indent=1)
print(res["verdict"], coh)
"""


def data_state(ms, r):
    ms, r = Path(ms), Path(r)
    (r / "sg_state.py").write_text(STATE_PY, encoding="utf-8")
    return P.docker(r, P.FORMATS_IMAGE, [*P.inplace_mounts(ms, r), (RES / "e2n-scripts", "/n")],
                    f"{P.QC_PY} -I /p/sg_state.py /c/{ms.name} {B['fcal']},{B['xcal']} "
                    "/p/data-state.json", "data-state", 1)  # fmt: skip


def _model_rows(ms, field, rows=None):
    """(rows, MODEL_DATA) on MODEL_ROWS rows at a fixed stride of the field's first scan."""
    from rang import core_ms

    with core_ms.open_table(ms) as t:
        if rows is None:
            first = ug.scans_of(ms, field)[0]
            sel = np.flatnonzero((np.asarray(t.getcol("FIELD_ID")) == ug.field_id(ms, field))
                                 & (np.asarray(t.getcol("SCAN_NUMBER")) == first))  # fmt: skip
            rows = sel[:: max(1, len(sel) // MODEL_ROWS)][:MODEL_ROWS]
        return rows, np.stack(
            [np.asarray(t.getcol("MODEL_DATA", int(x), 1))[0] for x in rows]
        )


def model_row(ms, r):
    ms, r = Path(ms), Path(r)
    rows, model = _model_rows(ms, B["fcal"])
    np.save(r / "model-row-rang.npy", model)  # casa-model compares with these
    np.save(r / "model-row-rows.npy", rows)
    xrows, xmodel = _model_rows(ms, B["xcal"])
    np.save(r / "xcal-model-rang.npy", xmodel)
    np.save(r / "xcal-model-rows.npy", xrows)
    nu = ug.freqs(ms)
    i = primary_flux(nu)
    want = np.zeros((len(nu), 4))
    want[:, 0] = want[:, 3] = i
    d = np.abs(model.astype(np.complex128) - want)
    worst = float(d.max() / i.max())
    ug.write(r / "model-row.json", {
        "ms": str(ms), "field": B["fcal"], "rows": len(rows), "channels": len(nu),
        "peak_jy": float(i.max()), "i_jy_first_last": [float(i[0]), float(i[-1])],
        "max_abs_diff_over_peak": worst,
        "per_correlation": [float(d[..., k].max() / i.max()) for k in range(4)],
        "tolerance": MODEL_TOL, "met": worst <= MODEL_TOL,
        "standard": "log10 cubic in MHz, CARACal 8f7bb363 southern_calibrators.txt"})  # fmt: skip
    return 0


def xcal_model(ms, r):
    """MODEL_DATA here is CASA's setjy manual (casa-run-a's first task): `restore`
    dropped rang's column and casa-model wrote the primary's rows only."""
    ms, r = Path(ms), Path(r)
    tasks = json.loads((r / "casa3b-a-tasks.json").read_text())
    if tasks[0]["task"] != "setjy" or tasks[0]["error"]:
        raise SystemExit(f"casa-run-a's first task is not a clean setjy: {tasks[0]}")
    rows = np.load(r / "xcal-model-rows.npy")
    rang = np.load(r / "xcal-model-rang.npy").astype(np.complex128)
    _, casa = _model_rows(ms, B["xcal"], rows)
    peak = float(np.abs(casa).max())
    d = np.abs(rang - casa)
    worst = float(d.max() / peak)
    ug.write(r / "xcal-model.json", {
        "field": B["xcal"], "rows": len(rows), "peak_jy": peak,
        "max_abs_diff_over_peak": worst,
        "per_correlation": [float(d[..., k].max() / peak) for k in range(4)],
        "tolerance": MODEL_TOL, "met": worst <= MODEL_TOL, "gated": BLOCK == "S0"})  # fmt: skip
    return 0


def rows_score(ms, r):
    rc = ug.rows_score(ms, r)
    r = Path(r)
    res = json.loads((r / "rows.json").read_text())
    mid = np.array([(a + b) / 2 for a, b in zip(ug.EDGES[:-1], ug.EDGES[1:])])
    x = mid / 1.47e9 - 1
    pm = sum(c * x**k for k, c in enumerate(B["x"]["polindex"]))
    bins = res["parity"]["bins"]
    same = {"bin_centre_hz": mid.tolist(), "p_model": pm.tolist()}
    if BLOCK == "S0":
        same["label"] = "same scan, not a transfer"
        rd = [{"dp_points": 100 * (b["p_rang"] - float(p)),
               "dchi_deg": float((b["chi_deg_rang"] - 33.0 + 90) % 180 - 90),
               "scored": b["scored"]} for b, p in zip(bins, pm)]  # fmt: skip
        sc = [b for b in rd if b["scored"]]
        ok = bool(sc) and all(
            abs(b["dp_points"]) <= 0.6 and abs(b["dchi_deg"]) <= 5 for b in sc
        )
        same.update(bins=rd, reading="inside the window" if ok else "outside")
    else:
        same["label"] = "variable source, 2010 epoch, not a check"
        same["pb2013_december_2010"] = {"ghz": [1.95, 2.45, 2.95], "p": [0.090, 0.104, 0.107],
                                        "chi_deg": [-10, -9, -10]}  # fmt: skip
    res["reported"]["xcal_same_scan"]["label"] = same["label"]
    res["reported"]["xcal_against_model"] = same
    res["reported"]["fcal_second_over_model"]["note"] = (
        "no second primary scan in an S-band development half"
    )
    ug.write(r / "rows.json", res)
    return rc


def score3b(ms, r):
    """e2n_score3b.py with this block's names: e2_score3b.py hard-codes J1939-6342
    and J1331+3030, and e2n_score3b.py replaces the secondary only (found by the
    dry run's S1 shape). The limits are e2_score3b.py's."""
    import e2_score3b as S

    S.FCAL, S.XCAL, S.GCAL = B["fcal"], B["xcal"], B["gcal"]
    S.guard = lambda r, dev: None
    return S.main([str(r), str(ms)])


STEPS = {
    k: ug.STEPS[k]
    for k in ("c3-flag", "c3-unit", "ws3c", "score3c", "rows-snap", "casa-model",
              "casa-prep-a", "casa-run-a", "casa-prep-b", "casa-run-b", "casa-corr-prep",
              "casa-applycal", "target-wsclean", "target-score", "selfcal-score", "reported")
}  # fmt: skip
STEPS.update({"copy-ms": copy_ms, "data-state": data_state, "model-row": model_row,
              "xcal-model": xcal_model, "rows-score": rows_score,
              "score3b": score3b})  # fmt: skip

if __name__ == "__main__":
    for key, val in E2N.items():
        assert os.environ[key] == val, (key, os.environ[key], val)
    step, ms, r, *rest = sys.argv[1:]
    Path(r).mkdir(parents=True, exist_ok=True)
    P.log(r, f"sg {BLOCK} {step} {ms} {rest}")
    sys.exit(STEPS[step](ms, r, *rest))
