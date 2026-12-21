"""Issue #109: `config check CONFIG MS` warns for a B or K term at solint
inf without `combine: scan` on a field with several scans (solved per scan,
interpolated in time into the target); a message only."""

import numpy as np
from snel import core_ms_write, core_pipeline
from test_w2_commands import make_ms, pytestmark, write_config  # noqa: F401

TERMS = """\
calibrate:
  primary:
    terms:
      - {type: K, solint: inf}
      - {type: B, solint: inf}
      - {type: B, name: Bc, solint: inf, combine: scan}
      - {type: B, name: Bs, solint: inf, scan: 1}
      - {type: B, name: Bt, solint: 60s}
"""


def _config(tmp_path):
    path = write_config(tmp_path, name="base.yaml")
    text = path.read_text(encoding="utf-8")
    head = text[: text.index("calibrate:")]
    tail = text[text.index("image:") :]
    config = tmp_path / "config.yaml"
    config.write_text(head + TERMS + tail, encoding="utf-8")
    return config


def test_per_scan_b_and_k_are_named(tmp_path):
    ms = make_ms(tmp_path / "x.ms")
    config = _config(tmp_path)
    _, _, warnings = core_pipeline.check_config(config, ms, ["calibrate"])
    assert not [w for w in warnings if "solved per scan" in w]  # CAL: one scan
    with core_ms_write.open_table(ms, readonly=False) as t:
        field = t.getcol("FIELD_ID")
        scan = t.getcol("SCAN_NUMBER")
        cal = np.flatnonzero(field == 0)
        scan[cal[len(cal) // 2 :]] = 3
        t.putcol("SCAN_NUMBER", scan)
    _, _, warnings = core_pipeline.check_config(config, ms, ["calibrate"])
    found = [w for w in warnings if "solved per scan" in w]
    assert len(found) == 2, found
    assert found[0].startswith("calibrate.primary.terms[0] (K, solint inf")
    assert found[1].startswith("calibrate.primary.terms[1] (B, solint inf")
    assert "field CAL has 2 scans (1, 3)" in found[1]
    assert "combine: scan" in found[1]
    # not for the other stages
    _, _, warnings = core_pipeline.check_config(config, ms, ["image"])
    assert not [w for w in warnings if "solved per scan" in w]
