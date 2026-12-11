# SPDX-License-Identifier: MIT
"""Issue #493 (research/results/f-preapply-flags/README.md): an antenna
flagged in one interval of a pre-applied K, G or B ended up flagged at
every gain-calibrator time in F's solve, or F wrote no solutions, while
Gsec with the same pre-apply and `linearvalid` interpolated past it.

F's own pre-apply equals Gsec's (the same `cal_gain.gaincal` arguments).
The flags came from the A step between them: it applied K, B and Gsec with
`linear` (its default) and, with applymode calflag, wrote the flags of
CASA's `linear` around the flagged solution into FLAG, which F then solved
on. An A term without `interp` now takes the section's one mode
(`core_pipeline.section_interp`)."""

from pathlib import Path

import numpy as np
import pytest
from rang import applycal, cal_apply, core_ms, core_ms_write, core_pipeline
from rang.formats import caltable

needs_writer = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _t(kind, preapply=(), interp=()):
    return {"type": kind, "preapply": list(preapply), "interp": list(interp)}


def test_section_interp_rule():
    si = core_pipeline.section_interp
    assert si([]) == "linear"
    assert si([_t("K")]) == "linear"  # nothing pre-applied
    assert si([_t("K"), _t("G", ["K"])]) == "linear"  # empty interp is linear
    lv = ["linearvalid", "linearvalid"]
    assert si([_t("G", ["K", "B"], lv)]) == "linearvalid"
    assert si([_t("G", ["K", "B"], lv), _t("A")]) == "linearvalid"
    # Parsed, not as text: the frequency part defaults to linear.
    assert si([_t("G", ["K", "B"], ["linearvalid", "linearvalid,linear"])]) == (
        "linearvalid"
    )
    assert si([_t("G", ["K", "B"], ["linear", "linear,linear"])]) == "linear"
    # Mixed modes, or one table left at linear: CASA's linear, as before.
    assert si([_t("G", ["K", "B"], ["linearvalid", "linear"])]) == "linear"
    assert si([_t("G", ["K"], ["linearvalid"]), _t("B", ["K", "G"])]) == "linear"
    assert si([_t("G", ["K", "B"], ["nearestvalid", "linearvalid"])]) == "linear"


CONFIG = """\
version: 1
fields: {{fcal: [CAL], gcal: [TGT]}}
flag: {{strategy: strategy.yaml}}
calibrate:
  refant: m000
  minblperant: 2
  primary:
    terms:
      - {{type: K, name: K}}
      - {{type: G, name: G, preapply: [K], interp: [{m}]}}
      - {{type: B, name: B, combine: scan, fillgaps: 2, preapply: [K, G],
          interp: [{m}, {m}]}}
  secondary:
    terms:
      - {{type: G, name: Gsec, preapply: [K, B], interp: [{m}, {m}]}}
      - {{type: A, name: Asec}}
      - {{type: F, name: F, preapply: [K, B], interp: [{m}, {m}]}}
run:
  stages: [calibrate]
"""


def four_scans(path, bad="all"):
    """`calibrator_ms` re-laid as CAL scan 1, TGT scan 2, CAL scan 3, TGT
    scan 4 (10 integrations each; TGT at 0.6 of CAL), with CAL scan 3
    flagged: every row (`bad="all"`) or the rows of antenna `bad`."""
    from test_c2e_calibrate import calibrator_ms

    ms = calibrator_ms(path)
    with core_ms.open_table(ms) as t:
        a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
        flag, data = t.getcol("FLAG"), t.getcol("DATA")
    integ = np.arange(len(a1)) // 6
    scan = 1 + integ // 10
    field = (scan % 2 == 0).astype(np.int32)
    data[integ >= 20] /= 0.6  # calibrator_ms's TGT scale, moved
    data[field == 1] *= 0.6
    rows = scan == 3
    if bad != "all":
        rows &= (a1 == bad) | (a2 == bad)
    flag[rows] = True
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FIELD_ID", field)
        t.putcol("SCAN_NUMBER", scan.astype(np.int32))
        t.putcol("FLAG", flag)
        t.putcol("DATA", data)
    return ms


def _calibrate(tmp_path, monkeypatch, mode, bad):
    from test_w2_commands import STRATEGY, cli

    seen = []
    real = applycal.applycal

    def spy(ms, tables, *args, **kwargs):
        seen.append(list(kwargs.get("interp") or []))
        return real(ms, tables, *args, **kwargs)

    monkeypatch.setattr(applycal, "applycal", spy)
    ms = four_scans(tmp_path / "x.ms", bad)
    (tmp_path / "strategy.yaml").write_text(STRATEGY, encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(CONFIG.format(m=mode), encoding="utf-8")
    state = cli("calibrate", config, ms)
    return state, ms.with_name("x.ms.rang-run") / "calibrate", seen


def _solution_flags(table, field):
    """{(scan, antenna): any flag} of `table`'s rows of `field`."""
    keep = table.column("FIELD_ID") == field
    flags = table.flags[:, 0, :].any(-1)
    return {
        (int(s), int(a)): bool(f)
        for s, a, f, k in zip(
            table.column("SCAN_NUMBER"), table.column("ANTENNA1"), flags, keep
        )
        if k
    }


@needs_writer
@pytest.mark.parametrize("bad", ["all", 2])
def test_f_flags_as_gsec_under_linearvalid(tmp_path, monkeypatch, bad):
    """The issue's two cases: CAL scan 3 all flagged (F wrote no solutions)
    and antenna 2 flagged in it (antenna 2 flagged at both TGT scans in F,
    in neither in Gsec). Fails before the fix."""
    state, out, seen = _calibrate(tmp_path, monkeypatch, "linearvalid", bad)
    assert state["stages"]["calibrate"]["status"] == "done"
    gsec = _solution_flags(caltable.read(out / "Gsec"), 1)
    f = _solution_flags(caltable.read(out / "F.append"), 1)
    assert gsec == f
    assert not any(f.values())  # linearvalid bridges scan 3 for every antenna
    assert seen == [["linearvalid"] * 3]  # Asec, the section's mode


@needs_writer
def test_linear_section_is_unchanged(tmp_path, monkeypatch):
    """Guard (passes before and after): a section left at `linear` keeps A
    on `linear`, and Gsec and F both lose antenna 2 next to the flagged
    solution, as CASA's `linear` does."""
    state, out, seen = _calibrate(tmp_path, monkeypatch, "linear", 2)
    assert state["stages"]["calibrate"]["status"] == "done"
    assert seen == [["linear"] * 3]
    gsec = _solution_flags(caltable.read(out / "Gsec"), 1)
    f = _solution_flags(caltable.read(out / "F.append"), 1)
    assert gsec == f
    assert {k for k, v in f.items() if v} == {(2, 2), (4, 2)}


def test_resolved_a_term(tmp_path):
    """The resolved chain: A takes the section's mode and records where it
    came from; with every entry linear its term is as before (no key)."""
    from test_w2_commands import STRATEGY

    (tmp_path / "strategy.yaml").write_text(STRATEGY, encoding="utf-8")
    info = {"fields": ["CAL", "TGT"]}
    for mode, want in (("linearvalid", "linearvalid"), ("linear", None)):
        terms = _resolved(tmp_path, mode, info)
        a = next(t for t in terms if t["type"] == "A")
        assert a.get("interp") == want, mode
        assert a.get("interp_from") == (want and "section"), mode
        cal_apply.parse_interp(a.get("interp", "linear"))


def _resolved(tmp_path, mode, info):
    from rang import core_config

    text = CONFIG.format(m=mode)
    path = Path(tmp_path) / f"{mode}.yaml"
    path.write_text(text, encoding="utf-8")
    config, problems = core_config.resolve(core_config.load(path))
    assert problems == []
    return core_pipeline.chain_terms(config, info, path)
