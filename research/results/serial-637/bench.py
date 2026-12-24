# SPDX-License-Identifier: MIT
"""Selfcal wall on C5. Use a fresh output directory for each arm."""

import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import numpy as np
import snel

# Only the parent imports the changed files. GeMClean is unchanged.
if __name__ == "__main__" and sys.argv[2].endswith("A"):
    snel.__path__.insert(0, str(Path(sys.argv[1]) / "base"))

sys.path.insert(0, str(Path("tests").resolve()))
import test_c5_selfcal as c5
from snel import (
    cal_chunks,
    cal_selfcal,
    core_cli,
    core_pipeline,
    core_writeback,
    rusage,
)

CONFIG = """version: 1
fields: {target: [TGT]}
data: {memory_limit_gb: 4, chunk_rows: 7812}
image:
  size: 1024
  scale: 15asec
  niter: 1000
  mgain: 0.9
  auto_mask: 6
  channels_out: 3
  join_channels: true
  fit_spectral_pol: 2
  extra_args: [-major-iteration-mode, single]
selfcal:
  rounds: 1
  input_column: DATA
  terms: [{type: Sd, solint: 4}]
  refant: m001
"""


def make(path):
    start = perf_counter()
    c5.NANT, c5.NINT, c5.NCHAN = 63, 8, 512
    ms, _, bins = c5.make_ms(path / "cut.ms", "delay", block=4, noise=0.05)
    rng = np.random.default_rng(637)
    with c5.core_ms_write.open_table(ms, readonly=False) as t:
        data = t.getcol("DATA")
        data[::31, 111, 0] += 5
        t.putcol("DATA", data)
        del data
    with core_writeback.WriteBack(ms, stage="test") as w:
        w.ensure_column("WEIGHT_SPECTRUM")
        for first, n in w.chunks(1024):
            flags = rng.random((n, c5.NCHAN, 1)) < 0.74
            w.write_flags(first, np.repeat(flags, 4, axis=-1))
    (path / "config.yaml").write_text(CONFIG)
    print(len(bins), perf_counter() - start, rusage.peak_rss_mb())


def manifest(root):
    return {
        p.relative_to(root).as_posix(): core_cli._file_sha256(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def verify(path, root, receipt):
    # Replay both hash schedules on the SAME stage products. Each process
    # has its own paths, times, lock records and MS modification times.
    spec = importlib.util.spec_from_file_location(
        "snel.serial_cli", path / "base/core_cli.py"
    )
    serial = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serial)
    before = manifest(root)
    summary = json.loads((root / "run/selfcal/summary.json").read_bytes())
    (field,) = summary["fields"]
    (step,) = field["rounds"]
    for name, record in (("round-1", step["image"]), ("final", field["final_image"])):
        directory = root / "run/selfcal/TGT" / name
        assert record["files"] == {
            p.name: serial._file_sha256(p) for p in directory.glob("image-*")
        }
    assert any("gains.qc/" in key for key in before)
    # Feed back only the three measured counters. Leave every field in
    # the actual written receipt, including its original tree digests.
    raw = (root / "receipt.json").read_bytes()
    counters = json.loads(raw)["timings"]
    receipt.clock = 0
    with (
        patch.object(
            serial.time, "perf_counter", return_value=counters["wall_seconds"]
        ),
        patch.object(rusage, "cpu_seconds", return_value=counters["cpu_seconds"]),
        patch.object(rusage, "peak_rss_mb", return_value=counters["peak_rss_mb"]),
    ):
        expected = serial.Receipt.record(receipt, 0)
    with tempfile.TemporaryDirectory(dir=path) as check:
        replay = Path(check) / "receipt.json"
        serial._write_json(replay, expected)
        assert raw == replay.read_bytes()
    assert before == manifest(root)
    return before


def run(path, arm, root):
    source = path / "base" if arm.endswith("A") else Path("python/snel")
    for module in (core_cli, core_pipeline):
        assert Path(module.__file__).parent.samefile(source)
    ms = root / "x.ms"
    shutil.copytree(path / "cut.ms", ms)
    times = Counter()
    counts = Counter()
    receipts = []

    def timer(module, name, label):
        orig = getattr(module, name)

        def timed(*args, **kw):
            if label == "receipt":
                receipts.append(args[0])
            start = perf_counter()
            result = orig(*args, **kw)
            times[label] += perf_counter() - start
            counts[label] += 1
            if label == "receipt_paths" and kw["content"]:
                times["output_paths"] += perf_counter() - start
            return result

        setattr(module, name, timed)

    timer(cal_chunks, "_read", "solve_read")
    timer(cal_selfcal._Fold, "__call__", "solver_flags")
    timer(cal_selfcal, "solve", "solve")
    timer(core_pipeline, "_or_flags", "or_flags")
    timer(core_writeback.WriteBack, "read", "apply_read")
    timer(core_writeback.WriteBack, "_put", "apply_put")
    timer(cal_selfcal, "apply", "apply")
    timer(core_pipeline, "run_gemclean", "image")
    timer(core_pipeline, "_selfcal_image", "imaging_stage")
    timer(core_cli, "_path_record", "receipt_paths")
    timer(core_cli.Receipt, "record", "receipt")
    start = perf_counter()
    core_cli.dispatch(
        [
            "--receipt",
            str(root / "receipt.json"),
            "selfcal",
            str(path / "config.yaml"),
            str(ms),
            "--run-dir",
            str(root / "run"),
        ]
    )
    times["wall"] = perf_counter() - start
    times["stage_sha"] = times["imaging_stage"] - times["image"]
    data = {
        "arm": arm,
        "j": int(os.environ["RAYON_NUM_THREADS"]),
        "seconds": times,
        "calls": counts,
        "rss_mb": rusage.peak_rss_mb(),
    }
    print(json.dumps(data), flush=True)
    stamp = perf_counter()
    data["hashes"] = verify(path, root, receipts[0])
    data["check"] = perf_counter() - stamp
    (path / (arm + ".json")).write_text(json.dumps(data, indent=2))


def compare(path, prefix, pairs):
    """Report every cross-run difference. Replay in verify() covers the
    volatile files too, with their paths, times and process IDs held fixed.
    """
    variable = {
        "receipt.json",
        "run/selfcal/summary.json",
        "run/state.json",
        "x.ms.flagversions/FLAG_VERSION_LIST",
        "x.ms.flagversions/snel-writeback.json",
        "x.ms.flagversions/flags.snel_selfcal_/table.dat",
    }
    for directory in ("final", "round-1"):
        for name in ("gemclean.log", "image-report.json"):
            variable.add(f"run/selfcal/TGT/{directory}/{name}")
    reference = None
    savings = []
    for i in range(pairs):
        wall = []
        for arm in "AB":
            tag = f"{prefix}_{i}{arm}"
            data = json.loads((path / f"{tag}.json").read_bytes())
            wall.append(data["seconds"]["wall"])
            # Match the two backup trees by role. Compare the stored bytes
            # of the version list and the timestamped table header too.
            files = {
                re.sub(
                    r"flags\.snel_selfcal_\d{8}T\d{6}Z/", "flags.snel_selfcal_/", k
                ): v
                for k, v in data["hashes"].items()
            }
            if reference is None:
                reference = files
            assert len(files) == len(data["hashes"])
            assert files.keys() == reference.keys()
            changed = {k for k, value in files.items() if value != reference[k]}
            print(tag, len(files), sorted(changed))
            assert changed <= variable, changed - variable
        savings.append(100 * (1 - wall[1] / wall[0]))
    print("paired savings (%)", savings, "median", median(savings))


if __name__ == "__main__":
    path = Path(sys.argv[1])
    if sys.argv[2] == "make":
        make(path)
    elif sys.argv[2] == "compare":
        compare(path, sys.argv[3], int(sys.argv[4]))
    else:
        with tempfile.TemporaryDirectory(dir=path) as temp:
            run(path, sys.argv[2], Path(temp))
