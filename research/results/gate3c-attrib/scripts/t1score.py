"""Tier 1 scoring (research/gate3c-attrib.md A2): the 3c scorer's `compact`
and `dirty_linf`, unchanged, on two arms of the dev-img-3k cut.

    python t1score.py ARM_A ARM_B OUT.json [--dirty]

An arm is DIR:PREFIX, with PREFIX-0000-image.fits etc. inside DIR. ARM_A takes
the scorer's rang role, ARM_B its oracle role (sigma, candidates' mean).
"""

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "e2-acceptance-scripts"))
import e2_score3c_a as S

KINDS = ("image", "model", "residual", "psf", "dirty")
CH = [f"{i:04d}" for i in range(8)] + ["MFS"]


def link(arm, dst, prefix_out, dirty_style=False):
    d, p = arm.split(":")
    for c in CH:
        for k in KINDS:
            src = Path(d) / f"{p}-{c}-{k}.fits"
            if src.exists():
                (dst / f"{prefix_out}-{c}-{k}.fits").symlink_to(src)
                if k == "dirty" and dirty_style:
                    (dst / f"T-dirty-{c}-dirty.fits").symlink_to(src)


def main(a, b, out, *flags):
    with tempfile.TemporaryDirectory() as t:
        ra, ob = Path(t) / "a", Path(t) / "b"
        ra.mkdir()
        ob.mkdir()
        link(a, ra, "image")
        link(b, ob, "T-clean", dirty_style=True)
        res = {"a": a, "b": b, "compact": S.compact(ra, ob, "T", 8)}
        if "--dirty" in flags:
            res["dirty"] = S.dirty_linf(ra, ob, "T", 8)
    g = res["compact"]["gated"]
    Path(out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"gated": g, "dirty": res.get("dirty", {}).get("max_over_peak")}))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
