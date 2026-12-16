# SPDX-License-Identifier: MIT
import inspect
import json
import os
import re
import subprocess
import sys
import threading
from hashlib import sha256
from pathlib import Path

import pytest
from rang import core_cli

ROOT = Path(__file__).resolve().parents[1]
CORE_RECIPES = sorted((ROOT / "recipes").glob("core-*.yaml"))
FROZEN_RECIPES = sorted((ROOT / "history/recipes").glob("tv-flagging*.yaml"))


def test_audited_stage_writes_side_effects_and_reports(tmp_path, capsys):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "state.npz").write_bytes(b"state")
    run_dir = tmp_path / "run"

    def action():
        run_dir.mkdir()
        (run_dir / "result.json").write_text("{}")
        return {"seconds_total": 1.5, "actual_QC_solves": 3}

    summary = core_cli._audited("demo", run_dir, [inputs], action)
    audit = json.loads((run_dir / "side-effects.json").read_text())
    assert audit["stage"] == "demo"
    assert audit["input_files_checked"] == 1
    assert audit["inputs_unchanged"] is True
    assert audit["only_result_written"] is True
    assert audit["run_dir_files"] == ["result.json"]
    assert summary["solves"] == 3 and summary["seconds_total"] == 1.5
    assert json.loads(capsys.readouterr().out)["inputs_unchanged"] is True


def test_audited_stage_detects_input_changes(tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "state.npz").write_bytes(b"state")
    run_dir = tmp_path / "run"

    def action():
        run_dir.mkdir()
        (inputs / "state.npz").write_bytes(b"changed!")
        (run_dir / "result.json").write_text("{}")
        (run_dir / "extra.json").write_text("{}")
        return {}

    core_cli._audited("demo", run_dir, [inputs], action)
    audit = json.loads((run_dir / "side-effects.json").read_text())
    assert audit["inputs_unchanged"] is False
    assert audit["only_result_written"] is False


def test_main_dispatches_stage_arguments(monkeypatch):
    calls = {}
    monkeypatch.setitem(
        core_cli.COMMANDS, "injections", lambda **kw: calls.setdefault("inj", kw)
    )
    monkeypatch.setitem(
        core_cli.COMMANDS, "signal", lambda **kw: calls.setdefault("sig", kw)
    )
    # The legacy form (the verb `run` implied) and the P9 form are the same call.
    for argv in (
        ["research", "injections", "out", "prep", "--strengths", "3", "--seed", "5"],
        [
            "research",
            "injections",
            "run",
            "out",
            "prep",
            "--strengths",
            "3",
            "--seed",
            "5",
        ],
    ):
        calls.clear()
        core_cli.main(["--no-receipt", *argv])
        assert calls["inj"] == {
            "run_dir": "out",
            "prepared_dir": "prep",
            "seed": 5,
            "strengths": [3.0],
            "patterns": list(core_cli.PATTERNS),
            "iterations": 50,
        }
    core_cli.main(["--no-receipt", "research", "signal", "out", "inputs", "uvw"])
    assert calls["sig"] == {
        "run_dir": "out",
        "inputs_dir": "inputs",
        "uvw_dir": "uvw",
        "iterations": 50,
    }
    with pytest.raises(SystemExit):
        core_cli.main(["--no-receipt", "unknown"])
    with pytest.raises(SystemExit):
        core_cli.main(["--no-receipt", "research", "injections", "nonsense-verb-free"])


def test_environment_records_quartical_absence_or_presence(tmp_path):
    record = core_cli.environment(tmp_path)
    saved = json.loads((tmp_path / "environment.json").read_text())
    assert saved["python"] == record["python"]
    assert isinstance(record["quartical_importable"], bool)
    assert isinstance(record["quartical_distribution_installed"], bool)
    assert "rang.core_cli" in record["rang_modules_imported"]
    for module in record["modules_with_quartical_references"]:
        assert record["rang_modules_imported"][module]["quartical_references"] > 0


def test_compare_runs_the_script_and_records_its_hash(tmp_path, monkeypatch):
    script = tmp_path / "compare_core_demo.py"
    script.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "def main():\n"
        "    result, oracle, receipt = sys.argv[1:4]\n"
        "    same = Path(result).read_text() == Path(oracle).read_text()\n"
        "    Path(receipt).write_text(json.dumps({'passed': same, 'argv': sys.argv[4:]}))\n"
        "    if not same:\n"
        "        raise SystemExit(1)\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    )
    monkeypatch.setattr(core_cli, "ROOT", tmp_path)
    monkeypatch.setitem(core_cli.COMPARATORS, "demo", script.name)
    (tmp_path / "examples").mkdir()
    (tmp_path / "examples" / script.name).write_text(script.read_text())
    result, oracle = tmp_path / "result.json", tmp_path / "oracle.json"
    result.write_text("{}")
    oracle.write_text("{}")
    receipt = tmp_path / "receipt.json"
    comparator = core_cli.compare("demo", result, oracle, receipt, True)
    saved = json.loads(receipt.read_text())
    assert saved["passed"] is True
    assert saved["argv"] == ["--posthoc-slope-scale"]
    assert saved["comparator"] == comparator
    assert comparator["exit"] == 0 and len(comparator["sha256"]) == 64
    oracle.write_text('{"other": 1}')
    with pytest.raises(SystemExit):
        core_cli.compare("demo", result, oracle, receipt)
    assert json.loads(receipt.read_text())["comparator"]["exit"] == 1


def test_core_recipes_sit_beside_the_frozen_ones_and_never_name_quartical():
    assert [p.name for p in CORE_RECIPES] == [
        "core-actions.yaml",
        "core-cabs.yaml",
        "core-imaging.yaml",
        "core-injections.yaml",
        "core-prospective.yaml",
        "core-signal.yaml",
        "core-trend.yaml",
    ]
    assert len(FROZEN_RECIPES) == 23
    assert not {p.name for p in CORE_RECIPES} & {p.name for p in FROZEN_RECIPES}
    for recipe in CORE_RECIPES:
        assert "quartical" not in recipe.read_text().lower(), recipe.name
    # The CLI names the solver only where it checks for its absence.
    checks = inspect.getsource(core_cli.environment) + inspect.getsource(
        core_cli._rang_modules
    )
    whole = (ROOT / "python/rang/core_cli.py").read_text().lower()
    assert whole.count("quartical") == checks.lower().count("quartical")


def test_core_recipe_cabs_match_cli_signatures():
    # Static contract, as tests/test_flagging_next.py does for the frozen
    # recipe: no YAML dependency in the base test environment.
    pattern = re.compile(
        r"^  (?P<cab>rang-core-[\w-]+):\n(?P<body>(?:    .*\n)+)", re.MULTILINE
    )
    seen = set()
    for recipe in CORE_RECIPES:
        text = recipe.read_text()
        if recipe.name != "core-cabs.yaml":
            assert "_include: core-cabs.yaml" in text
            assert "backend: {select: native}" in text
            assert "DEFAULT: " + recipe.stem in text
        for match in pattern.finditer(text):
            body = match.group("body")
            command = re.search(r"command: (\S+)", body).group(1)
            module, function = command.rsplit(".", 1)
            if recipe.name == "core-imaging.yaml":
                # Task I's cabs call rang.core_imaging and are checked by
                # tests/test_core_imaging.py (research/core-i-imaging-replay.md).
                assert module == "rang.core_imaging"
                continue
            assert module == "rang.core_cli"
            parameters = inspect.signature(getattr(core_cli, function)).parameters
            names = re.findall(r"\n      ([\w]+): \{", body)
            assert set(names) == set(parameters), (recipe.name, function)
            seen.add(function)
    assert seen == {
        "environment",
        "compare",
        "injections",
        "actions",
        "trend_mirror",
        "trend",
        "prospective",
        "signal",
    }


def test_frozen_consumer_and_comparators_are_the_phase3_files():
    # Since P6 the driver is core_trend.run, which calls the frozen
    # flagging_trend.run unedited (research/p6-python-hotspots.md); since P11
    # its verbatim copy in core_trend_run (research/p11-extract.md).
    assert core_cli.trend_run.__module__ == "rang.core_trend"
    from rang import core_trend

    assert core_trend.flagging_trend.run.__module__ == "rang.core_trend_run"
    for stage, script in core_cli.COMPARATORS.items():
        assert (ROOT / "examples" / script).is_file(), stage


# --- Task P9 (research/p9-cli.md): one CLI, receipts, archives, pinning, check.


def _trend_pair(tmp_path, value=1.0):
    result = tmp_path / "result.json"
    oracle = tmp_path / "oracle.json"
    result.write_text(json.dumps({"records": [{"primary_polar_TV": value}]}))
    oracle.write_text(
        json.dumps({"raw_result": {"records": [{"primary_polar_TV": 1.0}]}})
    )
    return result, oracle


def test_stage_compare_writes_the_comparator_receipt_and_a_rang_receipt(
    tmp_path, capsys
):
    result, oracle = _trend_pair(tmp_path)
    out = tmp_path / "compare.json"
    verdict = core_cli.dispatch(
        ["research", "trend", "compare", str(result), str(oracle), str(out)]
    )
    printed = json.loads(capsys.readouterr().out)
    assert printed["passed"] is True and printed["classes"]["float"]["compared"] == 1
    assert verdict["passed"] is True and verdict["exit"] == 0
    assert verdict["counts"] == {"classes": {"float": 1}, "excluded": 0}
    # The comparator's own receipt carries no CLI additions.
    assert "comparator" not in json.loads(out.read_text())
    receipt = json.loads((tmp_path / "compare.compare.rang-receipt.json").read_text())
    assert receipt["schema"] == "rang.receipt" and receipt["version"] == 6
    assert (receipt["stage"], receipt["verb"], receipt["exit"]) == (
        "trend",
        "compare",
        0,
    )
    assert receipt["verdict"] == verdict
    assert [i["path"] for i in receipt["inputs"]] == [
        result.as_posix(),
        oracle.as_posix(),
    ]
    assert receipt["inputs"][0]["sha256"] == sha256(result.read_bytes()).hexdigest()
    assert receipt["outputs"][0]["path"] == out.as_posix()
    assert receipt["outputs"][0]["sha256"] == sha256(out.read_bytes()).hexdigest()
    env = receipt["environment"]
    assert set(core_cli.THREAD_CAPS) <= set(env["threads"])
    assert env["platform"] and env["machine"]
    assert set(receipt["timings"]) == {"wall_seconds", "cpu_seconds", "peak_rss_mb"}
    assert set(receipt["commit"]) == {"head", "dirty"}
    # Version 3 (task W4-1): the registry's variables and the source.
    from rang import core

    assert list(env["rang_environment"]) == [
        v.name for v in core.environment_variables()
    ]
    assert {"RANG_SOLVE_OPTIONS", "RANG_GRIDDER_DEVICE", "RANG_GPU_ADAPTER"} <= set(
        env["rang_environment"]
    )
    assert receipt["source"]["checkout"] == ROOT.as_posix()
    assert receipt["source"]["distribution"] == "rang-core"
    assert receipt["source"]["extension_sha256"] == env["extension"]["sha256"]


def test_receipt_records_a_set_variable_when_the_command_starts(monkeypatch):
    """W4R-01 (r02): a result-affecting variable appears in the receipt."""
    monkeypatch.setenv("RANG_SOLVE_OPTIONS", "qp_weights=transposed")
    monkeypatch.delenv("RANG_GRIDDER_DEVICE", raising=False)
    receipt = core_cli.Receipt(["rang-core", "x"], "x", None, [], [])
    monkeypatch.setenv("RANG_SOLVE_OPTIONS", "changed later")
    env = receipt.record(0)["environment"]["rang_environment"]
    assert env["RANG_SOLVE_OPTIONS"] == "qp_weights=transposed"
    assert env["RANG_GRIDDER_DEVICE"] is None
    assert "RANG_CARTA_SESSION_ID" not in env and "RANG_MS_FIXTURE" not in env
    # Read live when called directly, as r02 does.
    live = core_cli._environment_record([])["rang_environment"]
    assert live["RANG_SOLVE_OPTIONS"] == "changed later"


def test_receipt_records_dependency_versions_and_cpu_dispatch(monkeypatch):
    """Issue 315: the libraries, IERS table and kernel levels behind a result."""
    import importlib.metadata
    import sys

    monkeypatch.delitem(sys.modules, "katdal", raising=False)
    env = core_cli.Receipt(["rang-core", "x"], "x", None, [], []).record(0)[
        "environment"
    ]
    deps = env["dependencies"]
    for name in core_cli.RECEIPT_DISTRIBUTIONS:
        assert name in deps
    assert deps["numpy"] == importlib.metadata.version("numpy")
    assert deps["astropy"] == importlib.metadata.version("astropy")
    assert "katdal" not in deps  # optional ones only when imported
    monkeypatch.setitem(sys.modules, "katdal", object())
    assert "katdal" in core_cli._dependency_versions()
    cpu = env["cpu"]
    assert set(cpu) == {"model", "features", "simd"}
    avx2_families = {
        "cal_apply",
        "cal_diag",
        "cal_delay_offset",
        "cal_crosshand",
        "multiscale",
        "ms_write",
    }
    assert set(cpu["simd"]) == {"wgridder", "gemclean", "leakage"} | avx2_families
    assert cpu["simd"]["wgridder"] in {"avx512", "avx2", "baseline"}
    assert cpu["simd"]["gemclean"] in {"avx512", "avx2", "scalar"}
    expected_avx2 = "avx2" if "avx2" in cpu["features"] else "scalar"
    for name in avx2_families:
        assert cpu["simd"][name] == expected_avx2
    if "avx2" not in cpu["features"]:
        assert cpu["simd"]["leakage"] == "scalar"
    json.dumps(env)


def test_receipt_outside_a_checkout_records_no_commit(monkeypatch):
    """W4R-02 (r05): no checkout, no commit; the distribution identifies it."""
    from rang import core

    monkeypatch.setattr(core, "checkout_root", lambda: None)
    record = core_cli.Receipt(["rang-core", "x"], "x", None, [], []).record(0)
    assert record["commit"] is None
    assert record["source"]["checkout"] is None
    assert record["source"]["version"] == core_cli._distribution_version()
    assert record["source"]["extension_sha256"] == core_cli._extension()["sha256"]
    assert core_cli._git_status() is None


def test_failing_compare_exits_like_the_script_and_records_the_verdict(tmp_path):
    result, oracle = _trend_pair(tmp_path, value=2.0)
    out = tmp_path / "compare.json"
    receipt = tmp_path / "r.json"
    with pytest.raises(SystemExit) as exc:
        core_cli.main(
            [
                "--receipt",
                str(receipt),
                "research",
                "trend",
                "compare",
                str(result),
                str(oracle),
                str(out),
            ]
        )
    assert exc.value.code == 1
    saved = json.loads(receipt.read_text())
    assert saved["exit"] == 1 and saved["verdict"]["passed"] is False
    assert saved["verdict"]["failures"] == 1


def test_wrapper_script_and_cli_write_identical_receipts(tmp_path):
    result, oracle = _trend_pair(tmp_path)
    by_script, by_cli = tmp_path / "script.json", tmp_path / "cli.json"
    script = subprocess.run(
        [
            sys.executable,
            str(ROOT / "examples/compare_core_trend.py"),
            str(result),
            str(oracle),
            str(by_script),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    cli = subprocess.run(
        [
            sys.executable,
            "-m",
            "rang.core_cli",
            "--no-receipt",
            "research",
            "trend",
            "compare",
            str(result),
            str(oracle),
            str(by_cli),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert script.stdout == cli.stdout
    assert by_script.read_bytes() == by_cli.read_bytes()


def test_archive_is_an_oracle_for_the_comparators(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "result.json").write_text(
        json.dumps({"records": [{"primary_polar_TV": 1.0}]})
    )
    (run_dir / "side-effects.json").write_text('{"inputs_unchanged": true}')
    archive = tmp_path / "archive.json"
    core_cli.main(
        ["--no-receipt", "research", "trend", "archive", str(run_dir), str(archive)]
    )
    payload = json.loads(archive.read_text())
    assert payload["schema"] == "rang.archive" and payload["version"] == 1
    assert payload["stage"] == "trend"
    assert payload["run_files"]["side-effects.json"] == {"inputs_unchanged": True}
    assert (
        payload["result_sha256"]
        == sha256((run_dir / "result.json").read_bytes()).hexdigest()
    )
    with pytest.raises(SystemExit):  # never overwritten
        core_cli.main(
            ["--no-receipt", "research", "trend", "archive", str(run_dir), str(archive)]
        )
    verdict = core_cli.dispatch(
        [
            "--no-receipt",
            "research",
            "trend",
            "compare",
            str(run_dir / "result.json"),
            str(archive),
            str(tmp_path / "c.json"),
        ]
    )
    assert verdict["passed"] is True


def test_default_receipt_sits_beside_the_output_never_inside():
    assert core_cli.default_receipt("outputs/x/actions", "run") == Path(
        "outputs/x/actions.run.rang-receipt.json"
    )
    assert core_cli.default_receipt("outputs/x/a/compare-archive.json", "compare") == (
        Path("outputs/x/a/compare-archive.compare.rang-receipt.json")
    )


def test_pin_threads_defaults_only_where_unset():
    environ = {"OPENBLAS_NUM_THREADS": "8"}
    pinned = core_cli.pin_threads(environ)
    assert environ["OPENBLAS_NUM_THREADS"] == "8"
    assert pinned == ["OMP_NUM_THREADS", "MKL_NUM_THREADS", "XLA_FLAGS"]
    assert environ["OMP_NUM_THREADS"] == "1"
    assert core_cli.pin_threads(environ) == []


def test_cli_pins_before_numpy_and_honours_the_opt_out(tmp_path):
    probe = (
        "import sys\n"
        "import rang.core_cli as c\n"
        "assert 'numpy' not in sys.modules, 'core_cli imported NumPy'\n"
        "c.main(sys.argv[1:])\n"
        "import numpy, os\n"
        "print(os.environ.get('OPENBLAS_NUM_THREADS'))\n"
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in core_cli.THREAD_CAPS and k != "RANG_PIN_THREADS"
    }
    pinned = subprocess.run(
        [sys.executable, "-c", probe, "--no-receipt", "check", "--only", "nonexistent"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert "unknown step" in pinned.stderr
    run = [sys.executable, "-c", probe, "--no-receipt", "-h"]
    out = subprocess.run(run, capture_output=True, text=True, env=env, check=True)
    assert out.stdout.strip().splitlines()[-1] == "1"
    opt_out = [sys.executable, "-c", probe, "--no-pin-threads", "--no-receipt", "-h"]
    out = subprocess.run(opt_out, capture_output=True, text=True, env=env, check=True)
    assert out.stdout.strip().splitlines()[-1] == "None"


def test_stage_table_names_existing_drivers_and_engine_comparators():
    from rang import core_compare

    for stage, entry in core_cli.STAGES.items():
        assert entry["help"], stage
        for verb, spec in entry.items():
            if verb == "help":
                continue
            if spec["kind"] == "script":
                assert (ROOT / "examples" / spec["script"]).is_file(), (stage, verb)
            elif spec["kind"] == "engine":
                assert spec["name"] in core_compare.COMPARATORS, (stage, verb)
    wrappers = sorted(p.stem for p in (ROOT / "examples").glob("compare_core_*.py"))
    # Comparators merged after P9's branch point that are not on the engine
    # yet (research/p9-cli.md, "For the coordinator"); each stays a script.
    pending = {"compare_core_wgridder"}
    engine = sorted(f"compare_core_{n}" for n in core_compare.COMPARATORS)
    assert sorted(set(wrappers) - pending) == engine
    for wrapper in sorted(set(wrappers) - pending):
        text = (ROOT / "examples" / f"{wrapper}.py").read_text()
        assert f'sys.exit(main("{wrapper.removeprefix("compare_core_")}"))' in text
    assert "check" in core_cli.TOP_LEVEL
    assert "environment" in core_cli.RESEARCH_TOP_LEVEL


def test_legacy_forms_map_onto_stage_verb():
    assert core_cli._legacy(["trend-mirror", "m", "s"]) == ["trend", "mirror", "m", "s"]
    assert core_cli._legacy(["actions", "r", "p"]) == ["actions", "run", "r", "p"]
    assert core_cli._legacy(["actions", "compare", "a"]) == ["actions", "compare", "a"]
    assert core_cli._legacy(["weights", "compare", "b"]) == ["weights", "compare", "b"]


EXPECTED_STEPS = [
    # The cheap steps first (research/check-speed.md).
    "root-fmt",
    "core-fmt",
    "ext-fmt",
    "ruff",
    "ruff-format",
    "diff-check",
    "root-build",
    "root-test",
    "root-clippy",
    "core-build",
    "core-test",
    "core-clippy",
    "core-clippy-gpu",
    "core-test-gpu",
    "ext-build",
    "ext-clippy",
    "pytest",
    "gain-hashes",  # task C2a: the C-stream gate (research/c2a-gain.md)
    "output-hashes",  # issue #367: every stage on A1 small (research/determinism-matrix.md)
]


def test_check_has_the_nineteen_steps_of_check_all_in_order():
    from rang import check

    table = check.steps()
    assert [s[0] for s in table] == EXPECTED_STEPS
    labels = {s[0]: s[5] for s in table}
    assert labels["root-build"] == (
        f"cargo +{check.TOOLCHAIN} build --offline --locked --release -q"
    )
    assert labels["core-test"] == "rust_test --manifest-path core/Cargo.toml"
    assert labels["core-test-gpu"] == (
        "rust_test --manifest-path core/Cargo.toml --features gpu"
    )
    assert "--features gpu -- -D warnings" in labels["core-clippy-gpu"]
    assert labels["ruff"] == ".venv/bin/ruff check python examples tests"
    for name, _, _, argv, _, _ in table:
        assert isinstance(argv, list) and all(isinstance(a, str) for a in argv), name
    wrapper = (ROOT / "tools/check-all.sh").read_text()
    assert "exec flock" in wrapper and "-m rang.check" in wrapper


def test_check_runs_every_step_and_reports_failures(tmp_path, monkeypatch, capsys):
    from rang import check

    monkeypatch.delenv("RANG_CHECKALL_LOCKED", raising=False)
    monkeypatch.setenv("RANG_CHECKALL_LOCK", str(tmp_path / "lock"))
    seen = []

    def runner(kind, argv, cwd, env):
        seen.append((kind, env.get("RANG_CHECKALL_LOCKED")))
        return 1 if argv[-3:] == ["python", "examples", "tests"] else 0

    receipt = tmp_path / "steps.json"
    code = check.main(["--json", str(receipt)], runner=runner, root=ROOT)
    out = capsys.readouterr().out.splitlines()
    assert code == 1
    assert [line[3:] for line in out if line.startswith("## ")] == [
        *EXPECTED_STEPS,
        "overall: FAIL",
    ]
    assert "FAILED: .venv/bin/ruff check python examples tests" in out
    assert len(seen) == len(EXPECTED_STEPS) and all(locked == "1" for _, locked in seen)
    assert json.loads(receipt.read_text())["pass"] is False
    assert (tmp_path / "lock").exists()
    code = check.main(["--rust"], runner=lambda *a: 0, root=ROOT)
    out = capsys.readouterr().out
    assert code == 0 and "## pytest" not in out and out.endswith("## overall: PASS\n")
    assert "## ext-clippy" in out and "## ext-build" not in out


def test_check_never_counts_a_gpu_skip_as_parity(tmp_path, monkeypatch, capsys):
    """Issue #368: the GPU tests' lines decide the verdict; a skipped or
    deselected GPU step says "not run", and GPU hosts require an adapter."""
    from rang import check

    ran = "GPU parity ran: RTX (Vulkan, F64)\ntest result: ok. 401 passed\n"
    skip = "GPU parity not run: no adapter\ntest result: ok. 401 passed\n"
    assert check.gpu_parity(ran, 0) == "ran (RTX (Vulkan, F64))"
    assert check.gpu_parity(skip, 0) == "not run (no adapter)"
    assert check.gpu_parity(ran + skip, 0).startswith("partly run (")
    assert check.gpu_parity("test result: ok. 1 passed", 0) == "not reported"
    assert check.gpu_parity(skip, 101).startswith("failed (")
    assert check.gpu_host("glacier", wsl=False) and check.gpu_host(
        "Glacier.local", wsl=False
    )
    assert not check.gpu_host("glacier", wsl=True)  # WSL on glacier: no Vulkan
    assert not check.gpu_host("nash")

    monkeypatch.delenv("RANG_CHECKALL_LOCKED", raising=False)
    monkeypatch.delenv("RANG_REQUIRE_GPU", raising=False)
    monkeypatch.setenv("RANG_CHECKALL_LOCK", str(tmp_path / "lock"))
    seen = {}

    def runner(kind, argv, cwd, env):
        seen[kind] = env.get("RANG_REQUIRE_GPU")
        if kind == "gpu_test":
            check.GPU_PARITY["verdict"] = "not run (no adapter)"
        return 0

    receipt = tmp_path / "steps.json"
    monkeypatch.setattr(check, "gpu_host", lambda name=None: True)
    check.main(["--only", "core-test-gpu,core-test", "--json", str(receipt)],
               runner=runner, root=ROOT)  # fmt: skip
    assert seen == {"gpu_test": "1", "rust_test": None}
    steps = json.loads(receipt.read_text())["steps"]
    assert [s.get("gpu_parity") for s in steps] == [None, "not run (no adapter)"]
    capsys.readouterr()
    check.main(["--only", "core-test"], runner=lambda *a: 0, root=ROOT)
    out = capsys.readouterr().out
    assert "GPU parity: not run (core-test-gpu not selected)" in out


def test_check_fail_fast_stops_after_the_first_failure(tmp_path, monkeypatch, capsys):
    from rang import check

    monkeypatch.setenv("RANG_CHECKALL_LOCKED", "1")
    seen = []

    def runner(kind, argv, cwd, env):
        seen.append(argv)
        return 1 if argv[-3:] == ["python", "examples", "tests"] else 0

    assert check.main(["--fail-fast"], runner=runner, root=ROOT) == 1
    out = capsys.readouterr().out.splitlines()
    # root-fmt, core-fmt, ext-fmt, then ruff fails: nothing after it runs.
    assert [line[3:] for line in out if line.startswith("## ")] == [
        *EXPECTED_STEPS[:4],
        "overall: FAIL",
    ]
    assert len(seen) == 4


def test_check_pytest_uses_xdist_only_when_installed(monkeypatch):
    import importlib.util

    from rang import check

    real = importlib.util.find_spec
    for present in (True, False):
        monkeypatch.setattr(
            importlib.util,
            "find_spec",
            lambda name, present=present: (
                (real("json") if present else None) if name == "xdist" else real(name)
            ),
        )
        argv = {s[0]: s[3] for s in check.steps("py")}["pytest"]
        extra = ["-n", str(check.pytest_workers())] if present else []
        assert argv == ["py", "-m", "pytest", "-q", *extra]


def test_check_ext_stamp_follows_inputs_and_the_installed_extension(tmp_path):
    from rang import check

    root = tmp_path / "tree"
    (root / "core/src").mkdir(parents=True)
    (root / "python/rang").mkdir(parents=True)
    (root / "core/src/lib.rs").write_text("fn a() {}\n")
    (root / "Cargo.toml").write_text("[package]\n")
    (root / "notes.md").write_text("not an input\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    env = dict(os.environ)
    argv = ["py", "-m", "maturin", "develop"]
    inputs = check.ext_inputs(root, argv, env)
    if inputs is None:
        pytest.skip(f"no rustc +{check.TOOLCHAIN} on this host")
    assert inputs == check.ext_inputs(root, argv, env)
    # Files outside EXT_INPUTS do not count; sources, untracked files under
    # an input, the argument list and the build environment do.
    (root / "notes.md").write_text("changed\n")
    assert check.ext_inputs(root, argv, env) == inputs
    assert check.ext_inputs(root, [*argv, "--release"], env) != inputs
    assert check.ext_inputs(root, argv, {**env, "RUSTFLAGS": "-Cx"}) != inputs
    (root / "core/src/new.rs").write_text("\n")
    assert check.ext_inputs(root, argv, env) != inputs
    (root / "core/src/new.rs").unlink()
    (root / "core/src/lib.rs").write_text("fn b() {}\n")
    assert check.ext_inputs(root, argv, env) != inputs
    (root / "core/src/lib.rs").write_text("fn a() {}\n")
    assert check.ext_inputs(root, argv, env) == inputs

    stamp = tmp_path / "stamp.json"
    assert not check.ext_build_fresh(inputs, root, stamp)  # no stamp yet
    # No extension installed in the tree: the stamp is not written.
    check.write_ext_stamp(inputs, root, stamp)
    assert not stamp.exists()
    (root / "python/rang/_core.pyd").write_bytes(b"built")
    if check.ext_installed(root) is None:
        pytest.skip("rang-core is not installed in this interpreter")
    # No cargo dep-info yet: no stamp either.
    check.write_ext_stamp(inputs, root, stamp)
    assert not stamp.exists()
    dep_info = root / check.EXT_DEP_INFO
    dep_info.parent.mkdir(parents=True)
    dep_info.write_text(
        f"x.dll: {root / 'core/src/lib.rs'}\n", encoding="utf-8", newline="\n"
    )
    check.write_ext_stamp(inputs, root, stamp)
    assert check.ext_build_fresh(inputs, root, stamp)
    assert not check.ext_build_fresh(None, root, stamp)
    assert not check.ext_build_fresh("other", root, stamp)
    # A different extension in place (an outer debug `maturin develop`).
    (root / "python/rang/_core.pyd").write_bytes(b"debug build")
    assert not check.ext_build_fresh(inputs, root, stamp)


def test_check_ext_inputs_cover_every_file_cargo_read(tmp_path):
    from rang import check

    root = tmp_path / "tree"
    for rel in ("core/src/lib.rs", "data/x.txt", "notes/y.txt", "core/target/o.rs"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("\n", encoding="utf-8", newline="\n")
    dep = tmp_path / "x.d"
    deps = [root / r for r in ("core/src/lib.rs", "data/x.txt", "core/target/o.rs")]
    dep.write_text(
        f"out.dll: {' '.join(str(p) for p in deps)} {tmp_path / 'registry.rs'}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert check.ext_uncovered(root, dep) == []
    dep.write_text(f"out.dll: {root / 'notes/y.txt'}\n", encoding="utf-8", newline="\n")
    assert check.ext_uncovered(root, dep) == ["notes/y.txt"]
    assert check.ext_uncovered(root, tmp_path / "absent.d") is None
    # This checkout's own extension build, when there is one.
    assert check.ext_uncovered(ROOT) in (None, [])


def test_check_skips_ext_build_only_when_fresh(tmp_path, monkeypatch, capsys):
    from rang import check

    monkeypatch.setenv("RANG_CHECKALL_LOCKED", "1")
    monkeypatch.setattr(check, "ext_inputs", lambda root, argv, env: "digest")
    monkeypatch.setattr(check, "ext_stamp_path", lambda: tmp_path / "stamp.json")
    monkeypatch.setattr(check, "set_aside_launchers", list)
    written = []
    monkeypatch.setattr(
        check, "write_ext_stamp", lambda inputs, root: written.append(inputs)
    )
    ran = []

    def runner(kind, argv, cwd, env):
        ran.append(argv)
        return 0

    for fresh, flags, builds in (
        (False, [], 1),
        (True, [], 0),
        (True, ["--rebuild"], 1),
    ):
        monkeypatch.setattr(check, "ext_build_fresh", lambda i, r, f=fresh: f)
        monkeypatch.setattr(check, "run_step", runner)
        ran.clear()
        receipt = tmp_path / "r.json"
        args = ["--only", "ext-build", "--json", str(receipt), *flags]
        assert check.main(args, runner=runner, root=ROOT) == 0
        assert len(ran) == builds
        step = json.loads(receipt.read_text())["steps"][0]
        assert step["cached"] is (builds == 0)
        assert ("not rebuilt" in capsys.readouterr().out) is (builds == 0)
    assert written == ["digest", "digest"]


def test_check_finds_the_checkout():
    from rang import check

    assert check.find_root(ROOT / "python" / "rang") == ROOT


def test_check_sets_running_launchers_aside_for_the_reinstall(tmp_path):
    from rang import check

    (tmp_path / "rang-core.exe").write_bytes(b"launcher")
    (tmp_path / "rang-core.exe.1.old").write_bytes(b"stale")
    (tmp_path / "python.exe").write_bytes(b"python")
    moved = check.set_aside_launchers(tmp_path)
    assert [p.name for p in moved] == [f"rang-core.exe.{os.getpid()}.old"]
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "python.exe",
        "rang-core.exe",
        f"rang-core.exe.{os.getpid()}.old",
    ]
    assert (tmp_path / "rang-core.exe").read_bytes() == b"launcher"


def test_check_writes_a_receipt_only_when_asked(tmp_path, monkeypatch, capsys):
    from rang import check

    def fake(argv=None, runner=None, root=None):
        args = list(argv)
        path = args[args.index("--json") + 1]
        Path(path).write_text(
            json.dumps({"steps": [{"step": "ruff", "status": 1, "wall_seconds": 0.5}]})
        )
        return 1

    monkeypatch.setattr(check, "main", fake)
    receipt = tmp_path / "check.json"
    with pytest.raises(SystemExit) as exc:
        core_cli.dispatch(["--receipt", str(receipt), "check", "--only", "ruff"])
    assert exc.value.code == 1
    saved = json.loads(receipt.read_text())
    assert saved["stage"] == "check" and saved["exit"] == 1
    assert saved["verdict"]["passed"] is False and saved["verdict"]["failures"] == 1
    assert saved["verdict"]["counts"]["steps"] == {"ruff": 1}
    assert saved["commit"]["dirty"] in (True, False)


def test_receipt_walk_survives_a_job_file_being_replaced(tmp_path):
    """`rang-core run` records its output directory in a receipt by listing
    every file and then reading each one's size and time (or content). The
    MCP job file lives in that directory (`<run>/mcp/jobs/`) and its runner
    writes it while the run starts, so a `<job>.json.tmp` listed by the walk
    can be gone a moment later: CI run 48309930942 failed so with
    FileNotFoundError at `p.stat()` (issue 438). A file that vanishes
    between the listing and the read is left out of the record."""
    from rang import mcp_tools

    run = tmp_path / "obs.ms.rang-run"
    jobs = run / "mcp" / "jobs"
    jobs.mkdir(parents=True)
    (run / "stable.txt").write_text("x", encoding="utf-8")
    job = jobs / "run-1.json"
    mcp_tools._write_json(job, {"i": -1})
    errors, stop = [], threading.Event()

    def writer():
        i = 0
        try:
            while not stop.is_set():
                mcp_tools._write_json(job, {"i": i})
                i += 1
        except OSError as exc:
            errors.append(exc)

    t = threading.Thread(target=writer)
    t.start()
    try:
        for i in range(400):
            record = core_cli._path_record(run, content=bool(i % 2))
            # stable.txt, plus the job file and its .tmp when the walk saw
            # them: on Windows both names can be missing during a replace.
            assert record["files"] in (1, 2, 3)
    finally:
        stop.set()
        t.join()
    assert not errors
    record = core_cli._path_record(run, content=False)
    assert record["files"] == 2
