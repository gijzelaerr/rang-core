# SPDX-License-Identifier: MIT
"""Issue #406. Synthetic dev_bench.py receipts, with no fixture or build."""

import importlib.util
import json
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "bench_history.py"
if not TOOL.exists():
    pytest.skip("tools/ is not in this tree", allow_module_level=True)
_spec = importlib.util.spec_from_file_location("bench_history", TOOL)
history = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(history)


def bench(day, wall=2.0):
    return {
        "schema": "snel.dev-bench",
        "fixture": "dev-cal",
        "fixture_manifest": "/fixtures/dev-cal/manifest.json",
        "fixture_column_sha256": {"DATA": "0" * 64},
        "host": "nash",
        "host_load": [0.1, 0.2, 0.3],
        "threads": 8,
        "snel_cli": "/tree/.venv/bin/snel",
        "snel_version": "0.7.0",
        "snel_commit": "v0.6.0-123-gabcd1234",
        "env": {},
        "config": "/out/dev-cal.yaml",
        "set": {},
        "copy_seconds": 0.2,
        "sync": False,
        "date": f"2026-12-{day:02d}T04:00:00+0200",
        "stages": {
            "calibrate": {
                "rc": 0,
                "seconds": wall,
                "max_rss_gb": 1.5,
                "cpu_seconds": 8.3,
                "io": {"host_io_some_seconds": 0.1},
                "sha256": {"summary.json": "a" * 64},
                "ms_sha256": {"table.dat": "b" * 64},
                "flagversions_sha256": {"FLAG_VERSION_LIST": "c" * 64},
                "hash_seconds": 0.5,
            }
        },
        "total_seconds": wall + 0.7,
    }


@pytest.fixture
def archive(tmp_path, monkeypatch):
    path = tmp_path / "results" / "history.jsonl"
    monkeypatch.setattr(history, "HISTORY", path)
    return path


@pytest.fixture
def record(tmp_path, archive):
    def add(receipt, *args):
        path = tmp_path / "bench.json"
        path.write_text(json.dumps(receipt), encoding="utf-8")
        assert history.main(["record", str(path), *args]) == 0

    return add


def test_record_idempotent_per_run(archive, record):
    receipt = bench(1)
    record(receipt)
    first = archive.read_bytes()
    row = json.loads(first)
    assert row["commit"] == receipt["snel_commit"]
    assert row["fixture"] == "dev-cal" and row["host"] == "nash"
    assert row["started"] == "2026-12-01T02:00:00+00:00"
    assert row["threads"] == 8 and row["host_load"] == [0.1, 0.2, 0.3]
    stage = row["stages"]["calibrate"]
    assert (stage["seconds"], stage["cpu_seconds"], stage["max_rss_gb"]) == (
        2,
        8.3,
        1.5,
    )
    for key in ("sha256", "ms_sha256", "flagversions_sha256"):
        assert stage[key] == receipt["stages"]["calibrate"][key]
    record(receipt)
    record(dict(receipt, date="2026-12-01T02:00:00Z"))
    assert archive.read_bytes() == first
    record(receipt, "--host", "glacier")
    record(dict(receipt, fixture="dev-smoke"))
    record(dict(receipt, snel_commit="abcd5678"))
    record(bench(2))
    record(receipt)
    rows = [json.loads(line) for line in archive.read_text().splitlines()]
    assert len(rows) == 5
    assert rows[1]["host"] == "glacier"


@pytest.mark.parametrize(
    "wall, delta, flagged",
    [
        (2.3, "+15.0%", False),
        (1.7, "-15.0%", False),
        (2.4, "+20.0%", True),
        (1.6, "-20.0%", True),
    ],
)
def test_medians_in_time_order(record, capsys, wall, delta, flagged):
    # Each triple has a large outlier. Import the oldest record last.
    for day, value in [(2, 1.0), (3, 99.0), (4, wall), (5, 0.5), (6, 42.0), (1, 2.0)]:
        record(bench(day, value))
    assert history.main(["report"]) == int(flagged)
    text = capsys.readouterr().out
    assert f"| calibrate | 42.0 | 8.3 | 1.5 | {wall} | 2.0 | {delta} |" in text
    assert ("**wall**" in text) == flagged
    assert history.main(["report", "--last", "5"]) == 0
    assert f"| {wall} | - | - |" in capsys.readouterr().out


@pytest.mark.parametrize(
    "key, path, action",
    [
        ("sha256", "summary.json", "changed"),
        ("ms_sha256", "table.dat", "removed"),
        ("flagversions_sha256", "flags.new/table.dat", "added"),
    ],
)
def test_hash_change_and_revert(record, capsys, key, path, action):
    receipt = bench(2)
    hashes = receipt["stages"]["calibrate"][key]
    if action == "removed":
        del hashes[path]
    else:
        hashes[path] = "f" * 64
    record(bench(1))
    record(receipt)
    assert history.main(["report"]) == 1  # no timing baseline yet
    text = capsys.readouterr().out
    assert "**hash**" in text and key in text and path in text
    record(bench(3))
    record(bench(4))
    assert history.main(["report"]) == 1
    assert history.main(["report", "--last", "2"]) == 0


def test_last_is_per_fixture_and_host(record, capsys):
    for day in range(1, 7):
        record(bench(day, 20.0 if day <= 3 else 40.0))
    other = bench(7)
    other["stages"]["calibrate"]["sha256"] = {}
    other.pop("host_load")
    record(other, "--host", "glacier")
    record(dict(other, fixture="dev-smoke"))
    assert history.main(["report", "--last", "6"]) == 1
    text = capsys.readouterr().out
    assert "dev-cal on glacier" in text and "dev-smoke on nash" in text
    assert "+100.0%" in text and "**hash**" not in text


def test_stages_are_independent_and_missing_load_stays_unknown(record, capsys):
    for day in range(1, 7):
        receipt = bench(day)
        receipt["fixture"] = "dev-smoke"
        receipt.pop("host_load")
        receipt["stages"]["apply"] = dict(
            receipt["stages"]["calibrate"], seconds=0 if day <= 3 else 1
        )
        record(receipt)
    assert history.main(["report"]) == 1
    text = capsys.readouterr().out
    assert "| apply | 1 | 8.3 | 1.5 | 1 | 0 | from zero | **wall** |" in text
    assert "| calibrate | 2.0 | 8.3 | 1.5 | 2.0 | 2.0 | +0.0% | - |" in text
    assert "Load averages" not in text


def test_incomplete_checkpoint_and_failed_stage(archive, record, capsys):
    assert history.main(["report"]) == 0
    receipt = bench(1)
    del receipt["total_seconds"]
    with pytest.raises(SystemExit) as error:
        record(receipt)
    assert error.value.code == 2
    assert not archive.exists()
    for day in range(1, 6):
        record(bench(day))
    failed = bench(6)
    failed["stages"]["calibrate"]["rc"] = 1
    record(failed)
    assert history.main(["report"]) == 1
    assert "| - | 2.0 | - | **exit 1**" in capsys.readouterr().out
