# SPDX-License-Identifier: MIT
"""`snel config check`, `run` and `execute` hygiene (v0.7.0 first wave):
missing or malformed strategy, LSM and mask files refused without an MS
(#323); explicit reference antennas checked against ANTENNA (#322); the
contents of referenced files compared when a run resumes (#274); a stage
made by code a later release changed marked stale (#272)."""

import json
from pathlib import Path

import pytest
from snel import core_config
from snel import core_pipeline as pipe

ROOT = Path(__file__).resolve().parents[1]
STRATEGY = ROOT / "examples" / "ms-to-image" / "strategy.yaml"
GOOD = STRATEGY.read_text(encoding="utf-8")


def _config(tmp_path, text):
    path = tmp_path / "c.yaml"
    path.write_text("version: 1\n" + text, encoding="utf-8")
    return path


# -- #323: strategy, LSM and mask files -----------------------------------------


def test_config_check_refuses_a_missing_strategy_without_an_ms(tmp_path):
    path = _config(tmp_path, "run: {stages: [flag]}\nflag: {strategy: nothere.yaml}\n")
    with pytest.raises(pipe.Refused) as err:
        pipe.check_config(path)
    assert "flag.strategy: no file" in str(err.value)
    assert str(tmp_path / "nothere.yaml") in str(err.value)
    (tmp_path / "nothere.yaml").write_text(GOOD, encoding="utf-8")
    pipe.check_config(path)


def test_config_check_refuses_an_unknown_task_and_unused_kwargs(tmp_path):
    (tmp_path / "s.yaml").write_text(
        "strategies:\n"
        "  - name: one\n    task: sum_threshold\n    kwargs:\n      bogus: 3\n"
        "  - name: two\n    task: no_such_task\n",
        encoding="utf-8",
    )
    path = _config(tmp_path, "run: {stages: [flag]}\nflag: {strategy: s.yaml}\n")
    with pytest.raises(pipe.Refused) as err:
        pipe.check_config(path)
    text = str(err.value)
    assert "step 1 (one, sum_threshold): unused kwargs" in text and "bogus" in text
    assert "step 2 (two): unknown task 'no_such_task'" in text


def test_strategy_problems_accepts_the_shipped_strategies():
    for path in (ROOT / "examples").rglob("*strategy*.yaml"):
        assert pipe.strategy_problems(path.read_text(encoding="utf-8")) == [], path


def test_an_a_term_strategy_is_checked_when_calibrate_runs(tmp_path):
    path = _config(
        tmp_path,
        "run: {stages: [calibrate]}\n"
        f"flag: {{strategy: {STRATEGY.as_posix()}}}\n"
        "calibrate:\n  primary:\n    terms:\n"
        "      - {type: G}\n      - {type: A, strategy: gone.yaml}\n",
    )
    config = core_config.validate(core_config.load(path), ["calibrate"])
    missing = pipe._missing_model_files(config, path, ["calibrate"])
    assert len(missing) == 1
    assert missing[0].startswith("calibrate.primary.terms[1].strategy: no file")
    assert pipe._missing_model_files(config, path, ["image"]) == []


def test_config_check_refuses_a_missing_mask_without_an_ms(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = _config(
        tmp_path,
        "run: {stages: [image]}\nimage: {size: [64, 64], scale: 1asec, "
        "fits_mask: m.fits}\n",
    )
    with pytest.raises(pipe.Refused) as err:
        pipe.check_config(path)
    assert "image.fits_mask: no file" in str(err.value)
    (tmp_path / "m.fits").write_bytes(b"")
    pipe.check_config(path)


# -- #322: reference antennas -----------------------------------------------------

ANTENNAS = [f"m{i:03d}" for i in range(64)]


def _refant_config(**calibrate):
    raw = {"version": 1, "calibrate": calibrate}
    config, errors = core_config.resolve(raw)
    assert errors == [], errors
    return config


def test_an_unknown_refant_name_is_refused():
    config = _refant_config(refant="m999")
    (text,) = pipe.refant_problems(config, ANTENNAS, ["calibrate"])
    assert text.startswith("calibrate.refant: no antenna named 'm999'")
    assert "64 antennas" in text
    assert pipe.refant_problems(config, ANTENNAS, ["image"]) == []


def test_known_names_indices_and_auto_pass():
    for refant in ("m000", ["m010", "m020"], 3, "auto", None):
        config = _refant_config(refant=refant)
        assert pipe.refant_problems(config, ANTENNAS, ["calibrate"]) == [], refant


def test_an_index_out_of_range_and_a_term_refant_are_refused():
    config = _refant_config(
        refant=64,
        primary={"terms": [{"type": "G", "refant": ["m001", "x9"]}]},
    )
    out = pipe.refant_problems(config, ANTENNAS, ["calibrate"])
    assert out[0].startswith("calibrate.refant: no antenna 64")
    assert out[1].startswith("calibrate.primary.terms[0].refant: no antenna named 'x9'")


def test_selfcal_checks_its_own_refant_else_calibrates():
    config = _refant_config(refant="m999")
    (text,) = pipe.refant_problems(config, ANTENNAS, ["selfcal"])
    assert text.startswith("calibrate.refant:")
    config["selfcal"]["refant"] = ["nope"]
    (text,) = pipe.refant_problems(config, ANTENNAS, ["selfcal"])
    assert text.startswith("selfcal.refant: no antenna named 'nope'")


def test_preflight_refuses_an_unknown_refant(monkeypatch):
    config = _refant_config(refant="m999")
    monkeypatch.setattr(pipe, "check_data", lambda *a: [])
    monkeypatch.setattr(pipe, "resolve_fields", lambda *a, **k: [0])
    monkeypatch.setattr(pipe, "_selection_problems", lambda *a: [])
    monkeypatch.setattr(pipe, "_setjy_problems", lambda *a: [])
    monkeypatch.setattr(pipe, "_polcal_problems", lambda *a: [])
    monkeypatch.setattr(pipe, "memory_problems", lambda *a: [])
    monkeypatch.setattr(pipe.cal_refant, "problems", lambda *a: [])
    info = {"ms": Path("sim.ms"), "antennas": ANTENNAS, "columns": ["DATA"]}
    with pytest.raises(pipe.Refused, match="no antenna named 'm999'"):
        pipe.preflight(config, info, ["calibrate"])


# -- #274 and #272: resuming a run -------------------------------------------------

CODE = {"snelkat": "0.6.0", "git": "v0.6.0-1-gabc", "extension_sha256": "e" * 64}


@pytest.fixture
def harness(tmp_path, monkeypatch):
    """execute with MS inspection, preflight and stage work replaced."""
    ms = tmp_path / "x.ms"
    ms.mkdir()
    ran = []
    info = {"ms": ms, "telescope": "MeerKAT", "antennas": ANTENNAS}
    monkeypatch.setattr(pipe, "inspect_ms", lambda ms: info)
    monkeypatch.setattr(pipe, "preflight", lambda *a: None)

    def stage(name):
        def run(ctx):
            ran.append(name)
            return {"stage": name}

        return run

    monkeypatch.setattr(
        pipe, "STAGE_FUNCTIONS", {s: stage(s) for s in core_config.STAGES}
    )
    (tmp_path / "s.yaml").write_text(GOOD, encoding="utf-8")
    path = _config(
        tmp_path,
        "run: {stages: [flag, image]}\nflag: {strategy: s.yaml}\n"
        "image: {size: [64, 64], scale: 1asec}\n",
    )
    config = core_config.validate(core_config.load(path), ["flag", "image"])

    def go(stages=("flag", "image"), **kw):
        del ran[:]
        lines = []
        pipe.execute(
            config,
            path,
            ms,
            list(stages),
            run_dir=tmp_path / "run",
            log=lines.append,
            **kw,
        )
        return list(ran), lines

    go.path, go.tmp, go.state = path, tmp_path, tmp_path / "run" / "state.json"
    go.config = config
    go.code = dict(CODE)
    monkeypatch.setattr(pipe, "code_identity", lambda: dict(go.code))
    return go


def test_the_state_records_inputs_and_code(harness):
    assert harness()[0] == ["flag", "image"]
    state = json.loads(harness.state.read_text(encoding="utf-8"))
    flag = state["stages"]["flag"]
    assert flag["code"] == CODE
    assert set(flag["inputs"]) == {"flag.strategy"}
    assert flag["inputs"]["flag.strategy"]["sha256"] == pipe._sha256_file(
        harness.tmp / "s.yaml"
    )
    assert state["stages"]["image"]["inputs"] == {}
    assert harness()[0] == []


def test_an_edited_strategy_refuses_until_forced(harness):
    harness()
    (harness.tmp / "s.yaml").write_text(GOOD + "\n# edited\n", encoding="utf-8")
    with pytest.raises(pipe.Refused) as err:
        harness()
    assert "flag finished with other contents of flag.strategy" in str(err.value)
    assert "--force flag" in str(err.value)
    assert harness(force=("flag",))[0] == ["flag", "image"]  # image went stale
    assert harness()[0] == []


def test_a_stage_from_before_274_adopts_its_inputs(harness):
    harness()
    state = json.loads(harness.state.read_text(encoding="utf-8"))
    del state["stages"]["flag"]["inputs"]
    harness.state.write_text(json.dumps(state), encoding="utf-8")
    assert harness()[0] == []
    state = json.loads(harness.state.read_text(encoding="utf-8"))
    assert "inputs_adopted" in state["stages"]["flag"]
    (harness.tmp / "s.yaml").write_text(GOOD + "\n# edited\n", encoding="utf-8")
    with pytest.raises(pipe.Refused, match="other contents of flag.strategy"):
        harness()


def test_a_stage_from_before_274_compares_the_summary_strategy_digest(harness):
    import hashlib

    harness()
    state = json.loads(harness.state.read_text(encoding="utf-8"))
    del state["stages"]["flag"]["inputs"]
    old = hashlib.sha256(b"another strategy").hexdigest()
    state["stages"]["flag"]["summary"]["strategy_sha256"] = old
    harness.state.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(pipe.Refused, match="other contents of flag.strategy"):
        harness()


# -- #276: an MS changed between stages ------------------------------------------


def test_an_ms_changed_after_a_stage_warns_or_refuses(harness):
    ms = harness.tmp / "x.ms"
    (ms / "table.dat").write_bytes(b"t")
    (ms / "table.f0").write_bytes(b"0" * 8)
    harness(stages=("flag",))
    state = json.loads(harness.state.read_text(encoding="utf-8"))
    fp = state["stages"]["flag"]["ms_fingerprint"]["files"]
    assert set(fp) == {"table.dat", "table.f0"}
    # casacore's lock file is rewritten by every open: not part of it
    (ms / "table.lock").write_bytes(b"lock")
    ran, lines = harness(stages=("flag", "image"))
    assert ran == ["image"] and not any("changed after" in t for t in lines)
    # a write outside snel: another size of a storage manager's file
    (ms / "table.f0").write_bytes(b"0" * 16)
    with pytest.raises(pipe.Refused, match="changed after image finished"):
        harness(stages=("image",), force=("image",), strict_inputs=True)
    ran, lines = harness(stages=("image",), force=("image",))
    assert ran == ["image"]
    assert any(
        "warning: x.ms changed after image finished" in t and "table.f0" in t
        for t in lines
    )
    # nothing runs, so nothing is compared
    (ms / "table.f0").write_bytes(b"1" * 32)
    assert harness(strict_inputs=True)[0] == []


def test_other_code_warns_and_keeps_the_stage(harness):
    harness()
    harness.code = dict(CODE, git="v0.6.0-9-gdef")
    ran, lines = harness()
    assert ran == []
    assert any(
        "warning: flag was made by snelkat 0.6.0, git v0.6.0-1-gabc" in t for t in lines
    )


def test_a_release_that_changed_the_stage_marks_it_stale(harness):
    harness.code = dict(CODE, snelkat="0.5.0")
    harness()
    harness.code = dict(CODE)
    ran, lines = harness()
    assert ran == ["image"]  # 0.6.0 changed image, not flag
    assert any("image: stale: snelkat 0.6.0 changed its outputs" in t for t in lines)
    harness.code = dict(CODE, snelkat="0.5.0")
    harness()
    harness.code = dict(CODE)
    ran, _ = harness(keep_stale_code=True)
    assert ran == []


def test_a_stage_without_a_recorded_version_is_0_6_0_or_older(harness):
    """Releases up to 0.6.0 recorded no code: the rows of later releases
    apply, those up to 0.6.0 do not (the version is not known)."""
    harness()
    state = json.loads(harness.state.read_text(encoding="utf-8"))
    for entry in state["stages"].values():
        del entry["code"]
    text = json.dumps(state)
    harness.state.write_text(text, encoding="utf-8")
    ran, lines = harness()  # 0.6.0 itself
    assert ran == [] and any("rang-core 0.6.0 or earlier" in t for t in lines)
    harness.state.write_text(text, encoding="utf-8")
    harness.code = dict(CODE, snelkat="0.7.0")
    assert harness(keep_stale_code=True)[0] == []
    harness.state.write_text(text, encoding="utf-8")
    ran, lines = harness()
    assert ran == ["image"]
    assert any("image: stale: snelkat 0.7.0 changed its outputs" in t for t in lines)


RUN_060 = ROOT / "tests" / "data" / "run-060"
OLD_HASHES = [
    (
        "0.5.0",
        "image",
        "empty",
        "b3bc65e71d8beedc1e987f9329e6f4736a632b3f3591def5ddd6caea07f96b0f",
    ),
    (
        "0.5.0",
        "selfcal",
        "empty",
        "1dbf989074530090239c03792eff6ca40dcea60a590c8bb745b3e2d15166c3f9",
    ),
    (
        "0.6.0",
        "calibrate",
        "on",
        "e06e08c5c173f9b238ad9792c37eefbe26d34dbef575ab99b79954f56a448b94",
    ),
    (
        "0.6.0",
        "calibrate",
        "off",
        "47d3294e299e9ae81aba006478755f4379143e0a70bf40a6bacde2a2de7b4874",
    ),
    (
        "0.6.0",
        "apply",
        "on",
        "757624ae8c08ef7b2455a5b627a7c91ea267c81ebb9ab041193c6a3ea62ea3c0",
    ),
]
CHANGED_070 = ["calibrate", "apply", "image", "selfcal"]


def _resume_060(tmp_path, monkeypatch, made_by=None, running="0.7.0", edit=None):
    """`run` in `running` on the state of a run that rang-core 0.6.0 finished
    (written by the PyPI wheel), the stages' work replaced; `made_by` records
    another version as the one that made its stages; `edit` changes the text of
    the configuration it resumes with."""
    ms = tmp_path / "x.ms"
    ms.mkdir()
    run = tmp_path / "x.ms.rang-run"
    run.mkdir()
    state = json.loads((RUN_060 / "state.json").read_text(encoding="utf-8"))
    assert all("code" not in e for e in state["stages"].values())
    state["ms"] = str(ms.resolve())
    if made_by:
        config = core_config.validate(
            core_config.load(RUN_060 / "config.yaml"), list(state["stages"])
        )
        for stage, entry in state["stages"].items():
            entry["code"] = dict(CODE, snelkat=made_by)
            entry["config_sha256"] = core_config.stage_hash(config, stage)
    (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
    path = tmp_path / "config.yaml"
    text = (RUN_060 / "config.yaml").read_text(encoding="utf-8")
    path.write_text(edit(text) if edit else text, encoding="utf-8")
    (tmp_path / "strategy.yaml").write_text(GOOD, encoding="utf-8")
    stages = list(state["stages"])
    config = core_config.validate(core_config.load(path), stages)
    info = {"ms": ms, "telescope": "MeerKAT", "antennas": ANTENNAS}
    monkeypatch.setattr(pipe, "inspect_ms", lambda ms: info)
    for name in ("preflight", "stage_version"):
        monkeypatch.setattr(pipe, name, lambda *a: None)
    for name in ("scope_warnings", "image_warnings", "strategy_width_warnings"):
        monkeypatch.setattr(pipe, name, lambda *a: [])
    monkeypatch.setattr(pipe, "_missing_model_files", lambda *a: [])
    monkeypatch.setattr(pipe, "_malloc_limit", lambda *a: 2**33)
    monkeypatch.setattr(pipe, "code_identity", lambda: dict(CODE, snelkat=running))
    ran, lines = [], []
    monkeypatch.setattr(
        pipe,
        "STAGE_FUNCTIONS",
        {s: lambda ctx, s=s: ran.append(s) or {"stage": s} for s in stages},
    )
    pipe.execute(config, path, ms, stages, log=lines.append)
    return ran, lines


def test_a_finished_0_6_0_run_reruns_the_stages_0_7_0_changed(tmp_path, monkeypatch):
    ran, lines = _resume_060(tmp_path, monkeypatch)
    stale = [t.split(": ")[1] for t in lines if ": stale: snelkat 0.7.0 " in t]
    assert stale == CHANGED_070  # each by the table, before anything runs
    assert ran == CHANGED_070
    assert any("flag: done" in t and "skipped" in t for t in lines)


def test_a_finished_0_7_0_calibrate_reruns_in_0_8_0(tmp_path, monkeypatch):
    """Issue #615: the polarisation models' Stokes I changed, so calibrate is
    stale and the stages after it follow; flag is kept. This run's apply
    has a `nearest` gainfield (#671)."""
    ran, lines = _resume_060(tmp_path, monkeypatch, "0.7.0", "0.8.0")
    stale = [t.split(": ")[1] for t in lines if ": stale: snelkat 0.8.0 " in t]
    assert stale == ["calibrate", "apply"]
    assert ran == ["calibrate", "apply", "image", "selfcal"]
    assert any("flag: done" in t and "skipped" in t for t in lines)


@pytest.mark.parametrize("made_by", [None, "0.7.0"])
@pytest.mark.parametrize(
    "stage, old, new",
    [
        ("apply", "calwt: false", "calwt: true"),
        ("calibrate", "refant: ", "refant: m001 # "),
        ("image", "auto_threshold: ", "auto_threshold: 9 # "),
        ("selfcal", "rounds: 2", "rounds: 3"),
    ],
)
def test_an_edited_run_is_refused_also_where_a_release_changed_it(
    tmp_path, monkeypatch, made_by, stage, old, new
):
    """Every kind of stale mark comes after the check for edits."""

    def edit(text):
        head, mark, tail = text.partition(f"\n{stage}:\n")
        assert mark and old in tail, (stage, old)
        return head + mark + tail.replace(old, new, 1)

    with pytest.raises(pipe.Refused, match=f"{stage} finished with a different conf"):
        _resume_060(tmp_path, monkeypatch, made_by, "0.8.0", edit)


def test_a_default_that_a_release_changed_is_no_edit():
    """The hashes that 0.6.0 and 0.5.0 wrote for a configuration still match
    it, but no other one's do."""
    state = json.loads((RUN_060 / "state.json").read_text(encoding="utf-8"))
    raw = core_config.load(RUN_060 / "config.yaml")
    config = core_config.validate(raw, list(state["stages"]))
    matches = core_config.stage_hash_matches
    for stage, entry in state["stages"].items():
        assert matches(config, stage, entry["config_sha256"], "0.6.0"), stage
    old = state["stages"]["selfcal"]["config_sha256"]
    assert not matches(config, "selfcal", old, "0.7.0")  # there `auto` existed
    for section, change in (
        ("selfcal", {"cleanmask_dilate": 3}),
        ("selfcal", {"solver_flags": {**config["selfcal"]["solver_flags"], "sigma": 7}}),
        ("image", {"niter": 7}),
    ):  # fmt: skip
        edited = {**config, section: {**config[section], **change}}
        assert not matches(edited, "selfcal", old, "0.6.0"), change
    # An empty configuration's hashes, written by the 0.5.0 and 0.6.0 code;
    # `on` with calibrate.xf_calwt: true, off by default then.
    empty, errors = core_config.resolve({"version": 1})
    assert not errors
    on = core_config.resolve({"version": 1, "calibrate": {"xf_calwt": True}})[0]
    off = core_config.resolve({"version": 1, "calibrate": {"xf_calwt": False}})[0]
    for release, stage, configuration, digest in OLD_HASHES:
        given = {"empty": empty, "on": on, "off": off}[configuration]
        assert matches(given, stage, digest, release), (release, stage, configuration)
        assert not matches(given, stage, digest, "0.7.0")


def test_0_6_0_stage_hashes_hold_except_for_changed_defaults():
    """A new key at its default must leave the hash, or a finished 0.6.0
    stage is refused instead of kept. selfcal differs: the all-Sd default
    changed (issue #436), and the table reruns it."""
    state = json.loads((RUN_060 / "state.json").read_text(encoding="utf-8"))
    config = core_config.validate(
        core_config.load(RUN_060 / "config.yaml"), list(state["stages"])
    )
    differ = [
        s
        for s, e in state["stages"].items()
        if e["config_sha256"] != core_config.stage_hash(config, s)
    ]
    assert differ == ["selfcal"]


def test_behaviour_changes_table():
    assert core_config.behaviour_changes("0.5.0", "0.6.0", "image") == ["0.6.0"]
    assert core_config.behaviour_changes("0.6.0", "0.5.0", "image") == ["0.6.0"]
    assert core_config.behaviour_changes("0.4.0", "0.6.0", "calibrate") == ["0.5.0"]
    assert core_config.behaviour_changes("0.5.0", "0.6.0", "flag") == []
    for stage in core_config.STAGES:
        changed = core_config.behaviour_changes("0.6.0", "0.7.0", stage)
        assert changed == (["0.7.0"] if stage in CHANGED_070 else [])
        changed = core_config.behaviour_changes("0.7.0", "0.8.0", stage)
        assert changed == (["0.8.0"] if stage == "calibrate" else [])  # #615
    assert core_config.behaviour_changes(None, "0.6.0", "image") == []
    assert core_config.behaviour_changes("0.6.0", "0.6.0", "image") == []


@pytest.mark.parametrize(
    "stage, on",
    [
        ("apply", {"targets": [{"gainfield": ["", " nearest "]}]}),
        ("line", {"cube": {"enable": True}, "imcontsub": {"enable": True}}),
    ],
)
def test_behaviour_changes_of_some_configurations(stage, on):
    """#671 and #646 changed apply only with a `nearest` gainfield and line
    only with imcontsub on a cube."""

    def changed(section, made_by="0.7.0"):
        return core_config.behaviour_changes_if(
            made_by, "0.8.0", stage, {stage: section}
        )

    assert changed(on) == ["0.8.0"] and changed(on, "0.8.0") == []
    if stage == "apply":
        assert changed({"targets": [{"gainfield": ["0"]}]}) == []
    for part in on if stage == "line" else ():
        assert changed({**on, part: {"enable": False}}) == []


@pytest.mark.parametrize(
    "stage, image, selfcal, rerun",
    [
        ("image", {"abs_auto_mask": 0.405}, {}, True),
        ("image", {"auto_mask": 5}, {}, True),
        ("image", {"auto_mask": 5, "auto_threshold": 3}, {}, False),
        # No threshold at all is an absolute one of 0 Jy.
        ("image", {"auto_mask": 5, "threshold": None}, {}, True),
        ("image", {"abs_auto_mask": 0.3, "threshold": None}, {}, True),
        ("image", {"threshold": None}, {}, False),
        ("selfcal", {"auto_mask": 5, "threshold": None}, {}, True),
        ("image", {}, {}, False),
        ("image", {"extra_args": ["-abs-auto-mask", "0.3"]}, {}, True),
        (
            "image",
            {"extra_args": ["-auto-mask", "5", "-auto-threshold", "0"]},
            {},
            False,
        ),
        (
            "image",
            {
                "threshold": None,
                "extra_args": ["-auto-mask", "5", "-abs-threshold", "0.002"],
            },
            {},
            True,
        ),
        ("selfcal", {"auto_mask": 5}, {}, True),
        ("selfcal", {"auto_mask": 5}, {"clean_cutoff": [1]}, False),
        ("selfcal", {"abs_auto_mask": 0.3}, {"cleanmask_method": ["none"]}, False),
        (
            "selfcal",
            {"threshold": None, "extra_args": ["-threshold", "0.002"]},
            {"cleanmask_method": ["none", "wsclean", "none"], "cleanmask_thr": [5]},
            True,
        ),
        # Only the final selfcal image uses an automatic mask.
        (
            "selfcal",
            {},
            {
                "cleanmask_method": ["none", "none", "breizorro"],
                "cleanmask_shallow": [5],
            },
            True,
        ),
        # The cube uses its own mandatory auto_threshold.
        ("line", {"abs_auto_mask": 0.3}, {}, False),
    ],
)
def test_mask_threshold_resume_uses_each_stages_settings(
    harness, stage, image, selfcal, rerun
):
    raw = core_config.load(harness.path)
    # Isolate #675 from the change to the Högbom default.
    raw["image"].update(mgain=0.8, threshold=0.002, auto_threshold=None)
    raw["image"].update(image)
    raw["image"]["extra_args"] = [*image.get("extra_args", []), "-no-fast-subminor"]
    raw["selfcal"] = selfcal
    raw["line"] = {"cube": {"extra_args": ["-threshold", "0.002", "-no-fast-subminor"]}}
    harness.config.update(core_config.validate(raw, [stage]))
    harness.code = dict(CODE, snelkat="0.7.0")
    assert harness([stage])[0] == [stage]
    harness.code = dict(CODE, snelkat="0.8.0")
    assert harness([stage], keep_stale_code=True)[0] == []
    assert harness([stage])[0] == ([stage] if rerun else [])
    assert harness([stage])[0] == []


FAST = ["-fast-subminor"]
NO_FAST = ["-no-fast-subminor"]


@pytest.mark.parametrize(
    "stage, image, cube, rerun",
    [
        ("image", FAST, [], True),
        ("selfcal", FAST, [], True),
        ("line", [], FAST, True),
        ("image", [], [], True),
        ("selfcal", [], [], True),
        ("line", [], [], True),
        ("image", NO_FAST, FAST, False),
        ("line", FAST, NO_FAST, False),
        ("image", [*FAST, "-no-fast-subminor"], [], False),
        ("image", ["-no-fast-subminor", *FAST], [], True),
        ("image", ["-no-multiscale-fast-subminor"], [], True),
        ("image", ["-multiscale"], [], False),
        ("image", ["-stale-rule", "2"], [], False),
        ("image", ["-stop-rule", "certified"], [], False),
        ("image", ["-niter", "0"], [], False),
        ("image", ["-nmiter", "0", "-nmiter", "10"], [], True),
        ("image", ["-mgain-misfit", "0.5"], [], False),
        ("image", ["-mgain-misfit", "0.5", "-minor-to-threshold"], [], True),
        ("flag", FAST, FAST, False),
    ],
)
def test_fast_subminor_images_of_0_7_0_are_made_again(
    harness, stage, image, cube, rerun
):
    """#674 changed explicit fast runs. #541 changes eligible implicit ones."""
    raw = core_config.load(harness.path)
    raw["image"].update(mgain=0.8, extra_args=image)
    raw["line"] = {"cube": {"extra_args": cube}}
    harness.config.update(core_config.validate(raw, [stage]))
    harness.code = dict(CODE, snelkat="0.7.0")
    assert harness([stage])[0] == [stage]
    harness.code = dict(CODE, snelkat="0.8.0")
    assert harness([stage], keep_stale_code=True)[0] == []
    assert harness([stage])[0] == ([stage] if rerun else [])
    assert harness([stage])[0] == []


@pytest.mark.parametrize(
    "image, rerun",
    [
        ({}, False),
        ({"extra_args": ["-minor-to-threshold"]}, True),
        ({"extra_args": ["-mgain", "0.8"]}, True),
        ({"mgain": 0.8, "niter": 0}, False),
        ({"mgain": 0.8, "multiscale": True}, False),
        ({"mgain": 0.8, "fast_subminor": False}, False),
        ({"mgain": 0.8, "fast_subminor": False, "extra_args": FAST}, True),
    ],
)
def test_fast_subminor_resume_follows_the_effective_rule(image, rerun):
    config, errors = core_config.resolve({"version": 1, "image": image})
    assert not errors
    for stage in ("image", "selfcal"):
        changed = core_config.behaviour_changes_if("0.7.0", "0.8.0", stage, config)
        assert changed == (["0.8.0"] if rerun else [])


def test_line_resume_combines_the_cube_and_imcontsub_rules():
    config = core_config.validate({"version": 1}, ["line"])
    line = config["line"]

    def changed():
        return core_config.behaviour_changes_if("0.7.0", "0.8.0", "line", config)

    cube = line["cube"]
    cube["extra_args"] = ["-abs-threshold", "0.002", "-no-fast-subminor"]
    assert changed() == []
    # Exercise both predicates if the cube ever allows no auto-threshold.
    cube["auto_threshold"] = None
    assert changed() == ["0.8.0"]
    line["imcontsub"]["enable"] = True
    assert changed() == ["0.8.0"]
    cube["enable"] = False
    assert changed() == []


@pytest.mark.parametrize("edit", ["configuration", "input"])
def test_mask_threshold_upgrade_still_requires_force_for_edits(harness, edit):
    mask = harness.tmp / "m.fits"
    mask.write_bytes(b"mask")
    img = harness.config["image"]
    img.update(
        mgain=0.8,
        threshold=0.002,
        auto_threshold=None,
        auto_mask=5,
        fits_mask=mask.name,
    )
    harness.code = dict(CODE, snelkat="0.7.0")
    harness(["image"])
    before = harness.state.read_bytes()
    harness.code = dict(CODE, snelkat="0.8.0")
    if edit == "configuration":
        img["threshold"] = 0.001
        reason = "different configuration"
    else:
        mask.write_bytes(b"edited")
        reason = "other contents of image.fits_mask"
    with pytest.raises(pipe.Refused, match=reason + ".*--force image"):
        harness(["image"])
    assert harness.state.read_bytes() == before
    assert harness(["image"], force=["image"])[0] == ["image"]


@pytest.mark.parametrize("edit", [None, "configuration", "input"])
def test_a_changed_stage_is_refused_before_a_release_makes_it_stale(
    harness, monkeypatch, edit
):
    """An upgrade must not rerun a stage whose settings or files changed too:
    that takes --force, as without the upgrade."""
    monkeypatch.setitem(
        core_config.BEHAVIOUR_CHANGES_IF, "0.8.0", {"flag": lambda config: True}
    )
    harness.code = dict(CODE, snelkat="0.7.0")
    harness()
    harness.code = dict(CODE, snelkat="0.8.0")
    if edit == "input":
        (harness.tmp / "s.yaml").write_text(GOOD + "\n# edited\n", encoding="utf-8")
    elif edit == "configuration":
        state = json.loads(harness.state.read_text(encoding="utf-8"))
        state["stages"]["flag"]["config_sha256"] = "0" * 64
        harness.state.write_text(json.dumps(state), encoding="utf-8")
    if edit:
        with pytest.raises(pipe.Refused, match="flag finished with (a diff|other)"):
            harness()
        return
    assert harness(keep_stale_code=True)[0] == []
    ran, lines = harness()
    assert ran == ["flag", "image"]
    assert any("flag: stale: snelkat 0.8.0 changed its outputs" in t for t in lines)


def test_an_edited_fast_subminor_stage_still_needs_force(harness):
    harness.config["image"].update(mgain=0.8, extra_args=FAST)
    harness.code = dict(CODE, snelkat="0.7.0")
    harness(["image"])
    harness.code = dict(CODE, snelkat="0.8.0")
    harness.config["image"]["mgain"] = 0.7
    with pytest.raises(pipe.Refused, match="different configuration.*--force image"):
        harness(["image"])
    assert harness(["image"], force=["image"])[0] == ["image"]


def test_the_stage_hash_does_not_include_file_contents(harness):
    """Configurations keep their stage hashes: the contents are compared
    separately (state `inputs`), not hashed into `config_sha256`."""
    config = core_config.validate(core_config.load(harness.path), ["flag"])
    before = core_config.stage_hash(config, "flag")
    (harness.tmp / "s.yaml").write_text(GOOD + "\n# edited\n", encoding="utf-8")
    assert core_config.stage_hash(config, "flag") == before


def test_stage_inputs_name_the_masks_and_the_sky_model(tmp_path):
    for name in ("m.fits", "sky.lsm"):
        (tmp_path / name).write_bytes(name.encode())
    path = _config(
        tmp_path,
        "image: {size: [64, 64], scale: 1asec, fits_mask: m.fits}\n"
        "calibrate: {model: {source: lsm, lsm: sky.lsm}}\n",
    )
    config, errors = core_config.resolve(core_config.load(path))
    assert errors == []
    assert set(pipe.stage_inputs(config, path, "image")) == {"image.fits_mask"}
    assert set(pipe.stage_inputs(config, path, "selfcal")) == {"image.fits_mask"}
    assert set(pipe.stage_inputs(config, path, "calibrate")) == {"calibrate.model.lsm"}
    assert pipe.stage_inputs(config, path, "apply") == {}


def test_snel_profile_off_writes_nothing(harness, monkeypatch):
    # Issue #443: unset, the run directory and state.json are as before.
    monkeypatch.delenv("SNEL_PROFILE", raising=False)
    harness()
    state = json.loads(harness.state.read_text(encoding="utf-8"))
    assert not (harness.tmp / "run" / "profile").exists()
    assert all("profile" not in e for e in state["stages"].values())


def test_snel_profile_writes_a_file_per_stage(harness, monkeypatch):
    monkeypatch.setenv("SNEL_PROFILE", "1")
    assert harness()[0] == ["flag", "image"]
    state = json.loads(harness.state.read_text(encoding="utf-8"))
    for stage in ("flag", "image"):
        assert state["stages"][stage]["profile"] == f"profile/{stage}.json"
        record = json.loads(
            (harness.tmp / "run" / "profile" / f"{stage}.json").read_text(
                encoding="utf-8"
            )
        )
        assert record["stage"] == stage and record["outcome"] == "done"
        assert record["wall_seconds"] >= 0
        assert set(record["cpu"]) == {"self", "children"}
        assert record["memory"]["peak_rss_bytes"] > 0


def test_snel_profile_spy_without_py_spy_says_so(harness, monkeypatch):
    monkeypatch.setenv("SNEL_PROFILE", "spy")
    monkeypatch.setattr("shutil.which", lambda name: None)
    harness(stages=("flag",))
    record = json.loads(
        (harness.tmp / "run" / "profile" / "flag.json").read_text(encoding="utf-8")
    )
    assert record["spy"]["speedscope"] is None
    assert "not on the PATH" in record["spy"]["note"]


def test_snel_profile_refuses_an_unknown_value(harness, monkeypatch):
    monkeypatch.setenv("SNEL_PROFILE", "yes")
    with pytest.raises(pipe.Refused, match="SNEL_PROFILE"):
        harness()


def test_the_pipeline_imports_without_resource():
    # X1 (python/snel/rusage.py): Windows has no `resource` module; nothing
    # the commands import may need it at load (issue #443's first hand-back).
    import subprocess
    import sys

    code = (
        "import sys; sys.modules['resource'] = None; "
        "import snel.core_pipeline, snel.core_stage_profile"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_snel_profile_on_windows_has_no_posix_fields(harness, monkeypatch):
    from snel import core_stage_profile, rusage

    monkeypatch.setenv("SNEL_PROFILE", "1")
    monkeypatch.setitem(__import__("sys").modules, "resource", None)
    monkeypatch.setattr(core_stage_profile.sys, "platform", "win32")
    monkeypatch.setattr(rusage, "peak_rss_bytes", lambda: 123)
    harness(stages=("flag",))
    record = json.loads(
        (harness.tmp / "run" / "profile" / "flag.json").read_text(encoding="utf-8")
    )
    assert record["memory"]["peak_rss_bytes"] == 123
    assert record["memory"]["major_faults"] is None
    assert record["cpu"]["self"]["user_seconds"] >= 0
