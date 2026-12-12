# SPDX-License-Identifier: MIT
"""tools/batch_run.py and tools/image_terms.py (research/batch-run.md): the
list, the plan of arms, the bisect, the terms and the drift bookkeeping. No
pipeline stage runs here."""

import importlib.util
import sys
import types
from pathlib import Path

import numpy as np
import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


batch_run = load("batch_run")
image_terms = load("image_terms")


def option(ident, **fields):
    return {"id": ident, "stage": "image", **fields}


def test_conflicts_name_the_pair_and_the_key():
    options = [
        option("a", set={"image.nmiter": 1}),
        option("b", set={"image.nmiter": 2, "image.mgain": 0.8}),
        option("c", set={"image.mgain": 0.8}, append={"image.extra_args": ["-x"]}),
        option("d", set={"image.extra_args": ["-y"]}),
    ]
    assert batch_run.conflicts(options) == [
        ("a", "b", "image.nmiter"),
        ("c", "d", "image.extra_args"),
    ]


def test_options_set_and_append_in_list_order():
    config = {"image": {"extra_args": ["-base"], "nmiter": 8}}
    options = [
        option("a", append={"image.extra_args": ["-a"]}),
        option("b", set={"image.nmiter": 1}, append={"image.extra_args": ["-b"]}),
        option("c", append={"selfcal.extra": ["-c"]}),
    ]
    out = batch_run.apply_options(config, options)
    assert out["image"] == {"extra_args": ["-base", "-a", "-b"], "nmiter": 1}
    assert out["selfcal"] == {"extra": ["-c"]}
    assert config == {"image": {"extra_args": ["-base"], "nmiter": 8}}


def test_arm_names():
    ids = ("a", "b", "c")
    assert batch_run.arm_name((), ids) == "defaults"
    assert batch_run.arm_name(ids, ids) == "all"
    assert batch_run.arm_name(("b",), ids) == "on-b"
    pair = batch_run.arm_name(("a", "b"), ids)
    assert pair.startswith("on-") and pair != batch_run.arm_name(("a", "c"), ids)


def culprits_of(ids, bad_sets):
    """Bisect with: a group reads worse when it holds every id of one of
    `bad_sets`. Returns (culprits, arms run)."""
    asked = []

    def worse_many(groups):
        asked.extend(groups)
        return [any(set(bad) <= set(g) for bad in bad_sets) for g in groups]

    return batch_run.bisect(ids, worse_many), asked


@pytest.mark.parametrize(
    "bad, expected",
    [
        ([("c",)], [("c",)]),
        ([("a",), ("e",)], [("a",), ("e",)]),
        (
            [("a",), ("b",), ("c",), ("d",), ("e",)],
            [("a",), ("b",), ("c",), ("d",), ("e",)],
        ),
        # b and d are worse only together: no half holds both
        ([("b", "d")], [("a", "b", "c", "d", "e")]),
        # b and c are worse only together, inside one half
        ([("b", "c")], [("a", "b", "c")]),
    ],
)
def test_bisect(bad, expected):
    ids = ("a", "b", "c", "d", "e")
    found, asked = culprits_of(ids, bad)
    assert found == expected
    assert len(asked) <= 2 * len(ids)


def test_bisect_single_option():
    assert culprits_of(("a",), [("a",)]) == ([("a",)], [])


def test_load_options_refuses_bad_rows(tmp_path):
    path = tmp_path / "list.yaml"
    path.write_text(
        "options:\n- {id: a, stage: image, set: {x.y: 1}}\n", encoding="utf-8"
    )
    assert [o["id"] for o in batch_run.load_options(path)] == ["a"]
    for text in (
        "options:\n- {id: a, stage: image, set: {x: 1}}\n- {id: a, stage: flag, set: {x: 2}}\n",
        "options:\n- {id: all, stage: image, set: {x: 1}}\n",
        "options:\n- {id: a, stage: imaging, set: {x: 1}}\n",
        "options:\n- {id: a, stage: image}\n",
        "options:\n- {id: a, stage: image, append: {x: 1}}\n",
    ):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(SystemExit):
            batch_run.load_options(path)
    path.write_text("options: []\n", encoding="utf-8")
    assert batch_run.load_options(path) == []


def test_the_committed_list_loads():
    assert isinstance(batch_run.load_options(batch_run.LIST), list)


class FakeRun(batch_run.Run):
    """A run whose arms are not executed: an arm is worse when it holds
    every id of one of `bad`."""

    def __init__(self, ids, bad, singletons=6, only_defaults=False):
        args = types.SimpleNamespace(
            jobs=2, singletons=singletons, only_defaults=only_defaults, root="unused"
        )
        entry = {"name": "e", "score": "none"}
        super().__init__(args, entry, [option(i, set={i: 1}) for i in ids], {})
        self.bad, self.executed = bad, []

    def execute(self, ids):
        self.executed.append(tuple(ids))
        return batch_run.arm_name(ids, self.ids), {"options": list(ids), "seconds": 1.0}

    def read_many(self, groups):
        groups = [tuple(g) for g in groups]
        for group in groups:
            if group not in self.records:
                self.records[group] = self.execute(group)
            if group:
                worse = any(set(b) <= set(group) for b in self.bad)
                self.readings[group] = {"reading": "worse" if worse else "not worse"}
        return [self.readings.get(g, {"reading": "base"}) for g in groups]


def test_run_bisects_when_all_is_worse_and_confirms_the_rest():
    run = FakeRun(("K1", "I1", "I4"), [("K1",), ("I4",)])
    report = run.run()
    assert report["culprits"] == [["K1"], ["I4"]]
    assert report["rest"] == ["I1"]
    assert report["arms"]["on-I1"]["reading"] == "not worse"
    assert report["arms"]["all"]["reading"] == "worse"
    assert report["arms"]["defaults"]["reading"] == "base"
    assert len(run.executed) == len(set(run.executed))


def test_run_gives_each_option_its_own_arm_when_all_is_not_worse():
    run = FakeRun(("a", "b", "c"), [])
    report = run.run()
    assert report["culprits"] == []
    assert sorted(report["arms"]) == ["all", "defaults", "on-a", "on-b", "on-c"]
    assert sorted(FakeRun(("a", "b", "c"), [], singletons=2).run()["arms"]) == [
        "all",
        "defaults",
    ]
    assert sorted(FakeRun(("a",), []).run()["arms"]) == ["all", "defaults"]
    assert sorted(FakeRun(("a", "b"), [], only_defaults=True).run()["arms"]) == [
        "defaults"
    ]
    assert sorted(FakeRun((), []).run()["arms"]) == ["defaults"]


def batch_of(run):
    return {
        "date": "2026-12-12",
        "commit": "abc",
        "options": run.options,
        "entries": {"e": run.run()},
    }


def test_the_options_left_get_their_own_arms_after_a_bisect():
    run = FakeRun(("a", "b", "c", "d", "e"), [("c",)])
    batch = batch_of(run)
    report = batch["entries"]["e"]
    assert report["culprits"] == [["c"]] and report["rest"] == ["a", "b", "d", "e"]
    for ident in "abde":
        assert report["arms"][f"on-{ident}"]["reading"] == "not worse"
    rows = batch_run.log_rows(batch)
    assert [("worse |" in r) for r in rows] == [False, False, True, False, False]
    assert all("not worse alone" in r for i, r in enumerate(rows) if i != 2)
    assert len(run.executed) == len(set(run.executed))


def test_the_rest_is_read_on_its_arm_when_it_is_too_long_for_own_arms():
    batch = batch_of(FakeRun(("a", "b", "c", "d", "e"), [("c",)], singletons=2))
    report = batch["entries"]["e"]
    assert not any(f"on-{i}" in report["arms"] for i in "abde")
    rows = batch_run.log_rows(batch)
    assert "`a` | not worse with b, d, e on | needs its own arm" in rows[0]
    assert "`c` | worse |" in rows[2]


def test_a_rest_that_reads_worse_is_bisected_again():
    # c is worse alone; b and d only together, and never in one half
    run = FakeRun(("a", "b", "c", "d", "e"), [("c",), ("b", "d")])
    batch = batch_of(run)
    report = batch["entries"]["e"]
    assert report["culprits"] == [["c"], ["a", "b", "d", "e"]]
    assert report["interactions"] == [["a", "b", "d", "e"]] and report["rest"] == []
    rows = batch_run.log_rows(batch)
    assert "`b` | worse (with a, d, e) |" in rows[1]


def test_a_rest_with_a_pair_inside_one_half_leaves_the_others():
    run = FakeRun(("a", "b", "c", "d", "e", "f"), [("f",), ("a", "b")])
    report = batch_of(run)["entries"]["e"]
    assert sorted(report["culprits"]) == [["a", "b"], ["f"]]
    assert report["rest"] == ["c", "d", "e"]
    assert all(report["arms"][f"on-{i}"]["reading"] == "not worse" for i in "cde")


def test_log_rows():
    batch = {
        "date": "2026-12-12",
        "commit": "abc",
        "options": [option("K1"), option("I1"), option("I4")],
        "entries": {"e": FakeRun(("K1", "I1", "I4"), [("K1",), ("I4",)]).run()},
    }
    rows = batch_run.log_rows(batch)
    assert len(rows) == 3
    assert "`K1` | worse |" in rows[0] and "`I1` | not worse alone |" in rows[1]
    batch["entries"] = {"e": FakeRun(("K1", "I1", "I4"), [("K1", "I4")]).run()}
    assert "worse (with I1, I4)" in batch_run.log_rows(batch)[0]


def test_next_commit_bisects_to_the_first_changed():
    commits = [f"c{i}" for i in range(8)]  # c7 is the new run: changed
    first, marks, steps = "c5", {}, 0
    while True:
        what, commit = batch_run.next_commit(commits, marks)
        if what == "first":
            break
        marks[commit] = (
            "changed" if commits.index(commit) >= commits.index(first) else "same"
        )
        steps += 1
    assert commit == first and steps <= 3
    assert batch_run.next_commit(["only"], {}) == ("first", "only")
    with pytest.raises(SystemExit):
        batch_run.next_commit(commits, {"c2": "changed", "c4": "same"})


def test_changed_files():
    old = {"a": "1", "b": "2", "c": "3"}
    assert batch_run.changed_files(old, dict(old)) == []
    assert batch_run.changed_files({"a": "1", "b": "x", "d": "4"}, old) == [
        "b",
        "c",
        "d",
    ]


def test_max_filter_is_the_window_maximum():
    rng = np.random.default_rng(1)
    a = rng.normal(size=(23, 31))
    out = image_terms.max_filter(a, 5)
    for y, x in ((0, 0), (11, 15), (22, 30), (3, 29)):
        assert out[y, x] == a[max(0, y - 2) : y + 3, max(0, x - 2) : x + 3].max()


def write_image(tmp_path, name, rng, noise, peak=1.0, shift=0.0):
    """A 400 x 400 field at 6 arcsec: three compact sources, a residual of
    `noise` Jy and a model; the sources' flux is `peak`."""
    from astropy.io import fits

    n = 400
    y, x = np.indices((n, n))
    sky = np.zeros((n, n))
    spots = [(200, 200), (120, 260), (300, 90)]
    for (sy, sx), flux in zip(spots, (1.0, 0.5, 0.2), strict=True):
        sky += peak * flux * np.exp(-((y - sy) ** 2 + (x - sx) ** 2) / (2 * 1.5**2))
    residual = rng.normal(scale=noise, size=(n, n))
    model = np.zeros((n, n))
    model[200, 200], model[10, 10] = peak, -0.01 + shift
    header = fits.Header({"CDELT1": -6 / 3600, "CDELT2": 6 / 3600})
    for kind, data in (
        ("image", sky + residual),
        ("residual", residual),
        ("model", model),
    ):
        fits.writeto(
            tmp_path / f"{name}-MFS-{kind}.fits", data.astype(np.float32), header
        )
    return tmp_path / name, spots


RADII = (12.0, 19.0, 10.0, 19.0)  # the 40 arcmin field of write_image


def test_image_terms_readings(tmp_path):
    base_prefix, spots = write_image(tmp_path, "base", np.random.default_rng(2), 1e-4)
    base, _ = image_terms.measure(base_prefix, RADII)
    assert sorted(map(tuple, base["spots"])) == sorted(spots)
    assert base["sigma_ujy"] == pytest.approx(100, rel=0.05)
    assert base["negative_model_jy"] == pytest.approx(-0.01)

    same, _ = write_image(tmp_path, "same", np.random.default_rng(2), 1e-4)
    noisy, _ = write_image(tmp_path, "noisy", np.random.default_rng(2), 1.1e-4)
    faint, _ = write_image(tmp_path, "faint", np.random.default_rng(2), 1e-4, peak=0.97)
    readings = {}
    for prefix in (same, noisy, faint):
        _, arm, compared = image_terms.read(base_prefix, prefix, RADII)
        assert arm["spots"] == base["spots"]
        readings[prefix.name] = compared
    assert readings["same"]["batch"] == "not worse"
    assert readings["same"]["ratios"]["1_ring_rms"] == pytest.approx(1.0)
    assert readings["noisy"]["batch"] == "worse"
    assert readings["noisy"]["wide_mask"] == "worse"
    assert readings["noisy"]["ratios"]["1_ring_rms"] == pytest.approx(1.1, rel=1e-3)
    assert readings["faint"]["batch"] == "changed"
    assert readings["faint"]["wide_mask"] == "worse"
    assert readings["faint"]["ratios"]["4_compact_max_rel"] == pytest.approx(
        0.03, abs=2e-3
    )


def test_image_terms_compare_needs_the_base_spots():
    record = {"spots": [[1, 1]], "spot_values_jy": [1.0]}
    with pytest.raises(ValueError):
        image_terms.compare({"spots": [[2, 2]], "spot_values_jy": [1.0]}, record)


def test_stage_hashes_ignore_times_paths_and_receipts(tmp_path):
    import json

    def arm(name, seconds, pixel):
        folder = tmp_path / name / "arm"
        run = folder / "x.ms.rang-run"
        (run / "image").mkdir(parents=True)
        (run / "receipts").mkdir()
        (run / "receipts" / f"image-{name}.rang-receipt.json").write_text("{}")
        (run / "config.resolved.json").write_text(json.dumps({"ms": str(folder)}))
        (run / "image" / "a.fits").write_bytes(bytes([pixel]) * 16)
        (run / "image" / "run.log").write_text(name)
        report = {
            "seconds": seconds,
            "name": str(folder / "a"),
            "posix": folder.as_posix(),
        }
        (run / "image" / "report.json").write_text(json.dumps(report))
        return batch_run.stage_hashes(run, ["image", "selfcal"], folder)

    first, again, other = arm("one", 1.0, 1), arm("two", 2.0, 1), arm("three", 1.0, 2)
    assert sorted(first) == ["image/a.fits", "image/report.json"]
    assert batch_run.changed_files(again, first) == []
    assert batch_run.changed_files(other, first) == ["image/a.fits"]
