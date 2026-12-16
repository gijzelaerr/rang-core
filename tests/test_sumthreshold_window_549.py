# SPDX-License-Identifier: MIT
"""Issue #549: `sum_threshold` window validation when `average_freq` exceeds a
frequency window (`core_flag.encode_steps`, `core_pipeline.strategy_problems`,
and `rang-core config check`), plus byte-identity on shipped and valid
strategies."""

import hashlib
from pathlib import Path

import numpy as np
import pytest
from rang import core_cli, core_flag, core_pipeline, strategies


def _synthetic(nchan=64, ntime=8):
    rng = np.random.default_rng(5492026)
    antenna1, antenna2, times = [], [], []
    pairs = [(0, 0), (0, 1), (1, 1)]
    for t in range(ntime):
        for a1, a2 in pairs:
            antenna1.append(a1)
            antenna2.append(a2)
            times.append(1.0e9 + 8.0 * t)
    nrow = len(times)
    data = (
        rng.normal(size=(nrow, nchan, 4)) + 1j * rng.normal(size=(nrow, nchan, 4))
    ).astype(np.complex64)
    data[:, :, 0] += 40.0
    data[:, :, 3] += 40.0
    cross = np.flatnonzero((np.array(antenna1) == 0) & (np.array(antenna2) == 1))
    data[cross[2], 16:20, 1] += 350.0
    flags = np.zeros((nrow, nchan, 4), dtype=bool)
    meta = {
        "antenna1": np.array(antenna1, np.int32),
        "antenna2": np.array(antenna2, np.int32),
        "times": np.array(times),
        "antenna_position": np.array([[0.0, 0.0, 0.0], [120.0, 0.0, 0.0]]),
        "chan_freq": 1.0e9 + 1.0e6 * np.arange(nchan),
        "chan_width": np.full(nchan, 1.0e6),
        "corr_type": np.array([9, 10, 11, 12], np.int32),
    }
    return data, flags, meta


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        # Omitting windows_freq inherits [1, 2, 4, 8]; 1 < average_freq=2 -> 0 bins.
        ({"average_freq": 2}, "windows_freq entry 1 < average_freq \\(2\\)"),
        (
            {"average_freq": 4, "windows_freq": [2, 4, 8, 16]},
            "windows_freq entry 2 < average_freq \\(4\\)",
        ),
        ({"average_freq": 0}, "average_freq must be an integer >= 1"),
        ({"average_freq": -2}, "average_freq must be an integer >= 1"),
        ({"average_freq": True}, "average_freq must be an integer >= 1"),
        ({"average_freq": 1.5}, "average_freq must be an integer >= 1"),
        ({"windows_freq": [0, 2, 4]}, "windows_freq entries must be >= 1"),
        ({"windows_freq": [-1, 2]}, "windows_freq entries must be >= 1"),
        ({"windows_freq": [True, 2]}, "windows_freq entries must be >= 1"),
        ({"windows_time": [0, 2, 4]}, "windows_time entries must be >= 1"),
        ({"windows_time": [-1, 2]}, "windows_time entries must be >= 1"),
        ({"windows_time": [False, 2]}, "windows_time entries must be >= 1"),
    ],
)
def test_encode_steps_refuses_sub_bin_or_nonpositive_sum_threshold_windows(
    kwargs, match
):
    with pytest.raises(ValueError, match=match):
        core_flag.encode_steps([{"task": "sum_threshold", "kwargs": kwargs}])


def test_config_check_refuses_strategy_with_average_freq_above_windows_freq(
    tmp_path: Path, capsys
):
    bad_strategy = tmp_path / "bad_avg.yaml"
    bad_strategy.write_text(
        """strategies:
  - name: broad_avg
    task: sum_threshold
    kwargs:
      average_freq: 4
      windows_freq: [2, 4, 8, 16]
""",
        encoding="utf-8",
    )
    problems = core_pipeline.strategy_problems(bad_strategy.read_text(encoding="utf-8"))
    assert len(problems) == 1
    assert "step 1 (broad_avg, sum_threshold)" in problems[0]
    assert "windows_freq entry 2 < average_freq (4)" in problems[0]

    cfg = tmp_path / "rang.yaml"
    cfg.write_text(
        f"""version: 1
run:
  stages: [flag]
flag:
  strategy: {bad_strategy.as_posix()}
""",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc:
        core_cli.dispatch(["config", "check", str(cfg)])
    assert exc.value.code != 0
    err = capsys.readouterr().err
    assert "broad_avg" in err
    assert "average_freq (4)" in err


def test_valid_scaled_windows_and_shipped_default_pass_and_run_cleanly(tmp_path: Path):
    good_strategy = tmp_path / "good_avg.yaml"
    good_strategy.write_text(
        """strategies:
  - name: avg2
    task: sum_threshold
    kwargs:
      average_freq: 2
      windows_freq: [2, 3, 4, 8]
      windows_time: [1, 2, 4]
      num_major_iterations: 2
  - name: time_only_avg4
    task: sum_threshold
    kwargs:
      average_freq: 4
      windows_freq: []
      windows_time: [1, 2]
      num_major_iterations: 1
""",
        encoding="utf-8",
    )
    text = good_strategy.read_text(encoding="utf-8")
    assert core_pipeline.strategy_problems(text) == []

    cfg = tmp_path / "good.yaml"
    cfg.write_text(
        f"""version: 1
run:
  stages: [flag]
flag:
  strategy: {good_strategy.as_posix()}
""",
        encoding="utf-8",
    )
    core_cli.dispatch(["config", "check", str(cfg)])

    data, flags, meta = _synthetic()
    res = core_flag.flag_rows(
        data,
        flags,
        meta["antenna1"],
        meta["antenna2"],
        meta["times"],
        meta["antenna_position"],
        meta["chan_freq"],
        meta["chan_width"],
        meta["corr_type"],
        core_flag.parse_strategy(text),
        masks=[],
    )
    cross = np.flatnonzero((meta["antenna1"] == 0) & (meta["antenna2"] == 1))
    assert res["flags"][cross[2], 16:20].all()

    # Shipped `tricolour:default` parses, validates, and runs deterministically.
    default_text = strategies.path("tricolour:default").read_text(encoding="utf-8")
    assert core_pipeline.strategy_problems(default_text) == []
    masks = [core_flag.load_static_mask(p) for p in core_flag.static_mask_files()]
    r1 = core_flag.flag_rows(
        data,
        flags,
        meta["antenna1"],
        meta["antenna2"],
        meta["times"],
        meta["antenna_position"],
        meta["chan_freq"],
        meta["chan_width"],
        meta["corr_type"],
        core_flag.parse_strategy(default_text),
        masks=masks,
    )["flags"]
    r2 = core_flag.flag_rows(
        data,
        flags,
        meta["antenna1"],
        meta["antenna2"],
        meta["times"],
        meta["antenna_position"],
        meta["chan_freq"],
        meta["chan_width"],
        meta["corr_type"],
        core_flag.parse_strategy(default_text),
        masks=masks,
    )["flags"]
    assert hashlib.sha256(np.ascontiguousarray(r1).tobytes()).hexdigest() == (
        hashlib.sha256(np.ascontiguousarray(r2).tobytes()).hexdigest()
    )
