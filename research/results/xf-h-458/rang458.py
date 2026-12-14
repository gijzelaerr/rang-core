#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #458, the rang side (README.md here, section "Rang-side arms"):
rang's own Xf solve on the J1331+3030 copy (`nash.sh copy caltables
setjy`), with one setting toggled at a time, to find which part of rang's
solve makes the 873-877 MHz step that CASA's solve on the same tables does
not make.

    python rang458.py solve CONFIG RUN TABLES ARM...   -> RUN/rarms/<TABLES>-<ARM>/Xf
    python rang458.py model CONFIG RUN                 rang's 3C 286 model into
                                                       the copy's MODEL_DATA
    python rang458.py score GATE_R RUN                 -> JSON on stdout

CONFIG is H's configuration (`uhf-heldout.yaml` as the gate ran it), RUN the
run root holding `h3c286.ms` and `tables/{rang,casa}`, TABLES `rang` or
`casa` (the five pre-applied tables K, G, B, Gpol, Kcross).

ARM is a setting of rang's Xf solve, the rest as H's run (`average_time` on,
`xf_calwt` off):

- `gate`: as H's run. With TABLES rang and rang's model, it must reproduce
  the stored rang Xf; with CASA's setjy model, it shows the model's share.
- `noavg`: `average_time` off (no time pre-averaging; rang averages within
  a scan and a 5-degree span of P's angle, CASA's polcal within `preavg`).
- `calwt`: `xf_calwt` on (cells weighted as CASA's calwt scales them by the
  pre-applied tables; off in H's run).
- `noavg_calwt`: both.

The model is whatever MODEL_DATA the copy holds: CASA's setjy (the gate's
call, `nash.sh setjy`), or rang's after `model`. Run every CASA-model arm
first, then `model`, then the `gate` arm again under another name
(`gate_rangmodel`, accepted as an alias of `gate`).
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

ORDER = ("K", "G", "B", "Gpol", "Kcross")
ARMS = {
    "gate": {"average_time": True, "xf_calwt": False},
    "gate_rangmodel": {"average_time": True, "xf_calwt": False},
    "noavg": {"average_time": False, "xf_calwt": False},
    "calwt": {"average_time": True, "xf_calwt": True},
    "noavg_calwt": {"average_time": False, "xf_calwt": True},
}


def _setup(config_path, ms):
    from rang import cal_refant, core_chunks, core_config, core_pipeline

    raw = core_config.load(config_path)
    config = core_config.validate(raw, ["calibrate"], source=Path(config_path))
    config, _ = cal_refant.resolve_config(config, ms)
    info = core_pipeline.inspect_ms(ms)
    terms = core_pipeline.chain_terms(config, info, Path(config_path))
    (xf,) = [t for t in terms if t.get("name") == "Xf"]
    plan = core_chunks.budget(config, info)
    weight = core_pipeline.chain_weight_column(config, info)
    return config, info, xf, plan, weight


def solve(config_path, run, which, *arms):
    """rang's Xf on the copy, the five tables read from RUN/tables/WHICH."""
    from rang import cal_chain
    from rang.formats import caltable

    run = Path(run)
    ms = run / "h3c286.ms"
    _, _, xf, plan, weight = _setup(config_path, ms)
    if list(xf["preapply"]) != list(ORDER):
        raise SystemExit(f"Xf pre-applies {xf['preapply']}, expected {ORDER}")
    tables = {
        n: {"table": caltable.read(run / "tables" / which / n), "type": n}
        for n in ORDER
    }
    for arm in arms:
        settings = ARMS[arm]
        out = run / "rarms" / f"{which}-{arm}"
        if out.exists():
            raise SystemExit(f"{out} exists")
        out.mkdir(parents=True)
        common = {"model_column": "MODEL_DATA", "weight_column": weight,
                  "budget": plan.chain()}  # fmt: skip
        if settings["average_time"]:
            common["average_time"] = True
        if settings["xf_calwt"]:
            common["xf_calwt"] = True
        (field,) = xf["fields"]
        t0 = time.perf_counter()
        table, record = cal_chain._solve_pol(ms, dict(xf), field, tables, common)
        seconds = time.perf_counter() - t0
        caltable.write(table, out / "Xf")
        receipt = {"tables": which, "arm": arm, "settings": settings,
                   "term": xf, "seconds": round(seconds, 1), "record": record}  # fmt: skip
        (out / "receipt.json").write_text(
            json.dumps(receipt, indent=1, default=str) + "\n", encoding="utf-8"
        )
        print(f"{which}-{arm} {seconds:.1f} s", flush=True)
    return 0


def model(config_path, run):
    """rang's polcal model (CARACal's nrao_xcal.yml 3C 286, as H's run wrote
    it) into the copy's MODEL_DATA."""
    from rang import calmodels

    run = Path(run)
    ms = run / "h3c286.ms"
    config, _info, xf, _, _ = _setup(config_path, ms)
    name = config["calibrate"]["polcal"]["model"]["name"]
    spec = calmodels.caracal_xcal(name)
    receipt = calmodels.set_model(ms, list(xf["fields"]), spec)
    (run / "rang-model.json").write_text(
        json.dumps({"name": name, "spec": repr(spec), "receipt": receipt},
                   indent=1, default=str) + "\n", encoding="utf-8",
    )  # fmt: skip
    return 0


def score(gate_r, run):
    """Each rang-side arm against the stored CASA and rang Xf (score458's
    metric), and against CASA's solve on the same tables (the swap arms
    `arms/<tables>/Xf`: `rang` for rang's tables, `casa` for CASA's)."""
    import score458
    from rang import core_ms
    from rang.formats import caltable

    gate_r, run = Path(gate_r), Path(run)
    with core_ms.open_table(str(run / "h3c286.ms" / "SPECTRAL_WINDOW")) as t:
        nu = np.asarray(t.getcol("CHAN_FREQ"))[0]
    rd, cd = gate_r / "rang-run" / "calibrate", gate_r / "casa" / "tables"
    xr_t, xc_t = caltable.read(rd / "Xf"), caltable.read(cd / "Xf")
    kept = score458.kept_mask(caltable.read(rd / "B"), xr_t, nu.size)
    xr, xc = score458.first_unflagged(xr_t), score458.first_unflagged(xc_t)
    step = (nu >= 873e6) & (nu < 877e6)
    out = {"kept_channels": int(kept.sum()), "arms": {}}
    signed = {"nu_mhz": (nu / 1e6).round(4).tolist()}
    for d in sorted((run / "rarms").glob("*-*")):
        which = d.name.split("-", 1)[0]
        xa = score458.first_unflagged(caltable.read(d / "Xf"))
        rec = {}
        rec["vs_stored_casa"], _s_c = score458.compare(xa, xc, nu, kept)
        rec["vs_stored_rang"], s_r = score458.compare(xa, xr, nu, kept)
        twin = run / "arms" / which / "Xf"
        if twin.is_dir():
            xt = score458.first_unflagged(caltable.read(twin))
            rec["vs_casa_same_tables"], s_t = score458.compare(xa, xt, nu, kept)
            a = np.abs(np.asarray(s_t))
            rec["vs_casa_same_tables"]["step_873_877_kept"] = score458.stats(
                a[kept & step]
            )
            signed[f"{d.name}-vs-casa-same-tables"] = list(s_t)
        signed[f"{d.name}-vs-stored-rang"] = list(s_r)
        out["arms"][d.name] = rec
    (run / "rsigned.json").write_text(
        json.dumps(signed).replace("NaN", "null") + "\n", encoding="utf-8"
    )
    print(json.dumps(out, indent=1))
    return 0


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "solve":
        return solve(*rest)
    if cmd == "model":
        return model(*rest)
    if cmd == "score":
        return score(*rest)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
