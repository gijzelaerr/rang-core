# SPDX-License-Identifier: MIT
"""Issue #555: on an MSv4 store the flag stage's FLAG writes are counted,
as on an MSv2, so that a flag stage that runs after apply (its first run on
the store, nothing restored) drops apply's saved flag version: apply's
rerun then starts from the flags the flag stage left instead of restoring
the flags from before it. Skips without the `[msv4]` extra."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import test_msv4_calibrate as cal_tests
from snel import core_writeback, msv4

pytestmark = pytest.mark.skipif(
    not msv4.has_msv4(), reason="the [msv4] extra is absent"
)

STRATEGY = (
    Path(__file__).resolve().parents[1]
    / "research"
    / "results"
    / "e2-acceptance-scripts"
    / "mk_rfi_flagging_calibrator_fields_firstpass.yaml"
)
CONFIG = f"""\
version: 1
run: {{stages: [calibrate, apply]}}
flag: {{strategy: {STRATEGY.as_posix()}}}
calibrate:
  primary:
    field: [all]
    terms:
      - {{type: complex, name: TA, solint: int, freqint: 4, max_iterations: 30}}
apply:
  targets: [{{field: [all], tables: [TA]}}]
"""


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return cal_tests.store.__wrapped__(tmp_path_factory)


def _cli(*argv):
    from snel import core_cli

    return core_cli.dispatch(["--no-pin-threads", *[str(a) for a in argv]])


def _flags(s):
    source = msv4.StoreSource(s)
    return source.getcol_rows("FLAG", np.arange(source.nrows))


def _state(s):
    run = Path(str(s) + ".snel-run")
    return json.loads((run / "state.json").read_text(encoding="utf-8"))["stages"]


def test_a_store_write_session_counts_its_flag_writes(store, tmp_path):
    from snel import msv4_flags

    s = tmp_path / "s.ps.zarr"
    shutil.copytree(store, s)
    before = core_writeback.flag_writes()
    with msv4_flags.WriteSession(s, flag_backup="v", stage="t") as w:
        w.mark_flag_write("p0")
        w.mark_flag_write("p1")
    assert core_writeback.flag_writes() - before == 2


def test_flag_after_apply_on_a_store_keeps_its_flags_through_apply_rerun(
    store, tmp_path
):
    s = tmp_path / "s.ps.zarr"
    shutil.copytree(store, s)
    config = tmp_path / "c.yaml"
    config.write_text(CONFIG, encoding="utf-8")
    _cli("calibrate", config, s)
    _cli("apply", config, s)
    assert _state(s)["apply"]["flag_version"].startswith("snel_apply_")
    before_flag = _flags(s)
    _cli("flag", config, s)  # its first run on the store: nothing restored
    stages = _state(s)
    assert stages["flag"]["summary"]["restored_before"] is None
    after_flag = _flags(s)
    assert (after_flag & ~before_flag).any(), "the strategy flagged nothing new"
    assert stages["apply"]["status"] == "stale"
    assert "flag_version" not in stages["apply"]
    _cli("run", config, s)  # calibrate and apply, both stale
    # apply started from the flag stage's flags, not the ones saved before it
    assert not (after_flag & ~_flags(s)).any()
