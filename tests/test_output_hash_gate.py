# SPDX-License-Identifier: MIT
"""The output-hash gate's canonical hashing and comparison (issue #367,
tools/output_hash_gate.py, research/determinism-matrix.md) and the
determinism matrix's difference measure (issue #390,
tools/determinism_matrix.py). The gate itself runs as the `output-hashes`
step of the full and quick checks; these tests are fast and need no MS."""

import importlib.util
import json
import platform
import re
import sys
from pathlib import Path

import numpy as np
from snel import legacy

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    path = ROOT / "tools" / f"{name}.py"
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate = _load("output_hash_gate")
matrix = _load("determinism_matrix")


def test_array_digest_is_byte_order_free_and_keeps_dtype_and_shape():
    a = np.arange(12, dtype="<f4").reshape(3, 4)
    assert gate.array_digest(a) == gate.array_digest(a.astype(">f4"))
    assert gate.array_digest(a) == gate.array_digest(np.asfortranarray(a))
    assert gate.array_digest(a) != gate.array_digest(a.astype("<f8"))
    assert gate.array_digest(a) != gate.array_digest(a.reshape(4, 3))
    b = a.copy()
    b[1, 2] = np.nextafter(b[1, 2], np.float32(np.inf))
    assert gate.array_digest(a) != gate.array_digest(b)  # one ulp shows


def test_strings_hash_by_value():
    names = np.asarray(["K", "G"], dtype=object)
    assert gate.array_digest(names) == gate.array_digest(np.asarray(["K", "G"]))
    assert gate.array_digest(names) != gate.array_digest(np.asarray(["G", "K"]))


def test_fits_header_leaves_out_the_volatile_cards():
    from astropy.io import fits

    h1, h2 = fits.Header(), fits.Header()
    for h, date in ((h1, "2026-12-09T08:00:00"), (h2, "2026-12-10T09:30:00")):
        h["BMAJ"] = 0.008
        h["DATE"] = date
        h["ORIGIN"] = "snelkat " + date
        h.add_history("made at " + date)
    assert gate.fits_header_text(h1) == gate.fits_header_text(h2)
    h2["BMAJ"] = 0.009
    assert gate.fits_header_text(h1) != gate.fits_header_text(h2)


def test_compare_names_missing_new_and_changed_items():
    want = {"flag": {"ms:FLAG": "a", "ms:FLAG_ROW": "b"}, "image": {"x": "c"}}
    got = {"flag": {"ms:FLAG": "a", "ms:FLAG_ROW": "B"}, "image": {"y": "c"}}
    assert gate.compare(got, want) == [
        "flag ms:FLAG_ROW (differs)",
        "image x (missing)",
        "image y (new)",
    ]
    assert gate.compare(want, want) == []


def test_the_reference_records_provenance_for_each_platform():
    ref = json.loads(gate.REFERENCE.read_text(encoding="utf-8"))
    assert ref["schema"] == "rang-output-hashes" and ref["platforms"]
    for key, entry in ref["platforms"].items():
        # issue #508: keyed by platform and C runtime
        assert key == gate.reference_key(entry["platform"], entry["runtime"]), key
        assert entry["runtime"], key
        prov = entry["provenance"]
        assert prov["commit"] and prov["host"] and prov["recorded_utc"], key
        # Recorded before the rename to snelkat: RANG_* names.
        simd = {legacy.variable(k): v for k, v in prov["simd"].items()}
        assert prov["threads"] == gate.THREADS and simd == gate.SIMD, key
        assert set(entry["hashes"]) == set(gate.CASES), key
        assert all(entry["hashes"][s] for s in gate.CASES), key
        # issue #459: the Sd case ran the solver_flags pass at its default
        flags = entry["hashes"][gate.SD_CASE]["summary:solver_flags"]
        assert flags != gate.text_digest("absent"), key
        # issue #515: the lightcurve case wrote every output it hashes
        lightcurve = entry["hashes"][gate.LC_CASE]
        absent = gate.text_digest("absent")
        assert len(lightcurve) == 11 and absent not in lightcurve.values(), key


def test_runtime_key_names_the_c_runtime():
    """Issue #508: glibc's version on Linux, ucrtbase's build on Windows."""
    key = gate.runtime_key()
    if sys.platform.startswith("linux") and platform.libc_ver()[0] == "glibc":
        assert re.fullmatch(r"glibc\d+\.\d+", key), key
    elif sys.platform == "win32":
        assert re.fullmatch(r"ucrt\d+\.\d+\.\d+", key), key
    assert gate.reference_key("linux-x86_64", "glibc2.39") == "linux-x86_64-glibc2.39"
    assert gate.reference_key("linux-x86_64", "") == "linux-x86_64"


def _reference():
    hashes = {"calibrate": {"a": "1"}}
    entry = {"platform": "linux-x86_64", "runtime": "glibc2.39", "hashes": hashes}
    return {"platforms": {"linux-x86_64-glibc2.39": entry}}


def test_find_entry_matches_platform_and_runtime_or_also():
    ref = _reference()
    name, entry = gate.find_entry(ref, "linux-x86_64", "glibc2.39")
    assert name == "linux-x86_64-glibc2.39" and entry is not None
    assert gate.find_entry(ref, "linux-x86_64", "glibc2.43") == (None, None)
    assert gate.find_entry(ref, "linux-aarch64", "glibc2.39") == (None, None)
    entry["also"] = ["glibc2.41"]
    assert gate.find_entry(ref, "linux-x86_64", "glibc2.41")[0] == name
    assert gate.find_entry(ref, "linux-x86_64", "")[0] is None
    assert gate.runtimes_of(ref, "linux-x86_64") == ["glibc2.39", "glibc2.41"]


def test_update_adds_an_agreeing_runtime_to_also(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "REFERENCE", tmp_path / "ref.json")
    monkeypatch.setattr(gate, "provenance", lambda seconds: {"seconds": seconds})
    ref = _reference()
    same = {"calibrate": {"a": "1"}}
    msg = gate.update(ref, "linux-x86_64", "glibc2.41", same, {}, 1.0)
    assert "also" in msg
    assert list(ref["platforms"]) == ["linux-x86_64-glibc2.39"]
    assert ref["platforms"]["linux-x86_64-glibc2.39"]["also"] == ["glibc2.41"]
    other = {"calibrate": {"a": "2"}}
    gate.update(ref, "linux-x86_64", "glibc2.43", other, {}, 1.0)
    new = ref["platforms"]["linux-x86_64-glibc2.43"]
    assert new["runtime"] == "glibc2.43" and new["hashes"] == other
    # re-recording an entry drops the runtimes it was not checked on
    gate.update(ref, "linux-x86_64", "glibc2.39", {"calibrate": {"a": "3"}}, {}, 1.0)
    assert "also" not in ref["platforms"]["linux-x86_64-glibc2.39"]
    assert json.loads(gate.REFERENCE.read_text(encoding="utf-8")) == ref


def test_lightcurve_items_leave_out_wall_times_and_the_scratch_path(tmp_path):
    """Issue #515: `lightcurve.json` is hashed without `seconds` and `ms`,
    the CSVs as text, and a file that is not there shows as `absent`."""

    def write(root, seconds, flux):
        out = root / "lightcurve"
        out.mkdir(parents=True)
        record = {"ms": str(root / "a.ms"), "seconds": {"total": seconds}}
        record["flux_jy"] = [[flux]]
        (out / "lightcurve.json").write_text(json.dumps(record), encoding="utf-8")
        (out / "lightcurve.csv").write_bytes(f"flux_jy\n{flux!r}\n".encode())
        return out

    def hashed(out):
        return {n: gate.digest(v) for n, v in gate.lightcurve_items(out)}

    one = hashed(write(tmp_path / "one", 1.0, 0.5))
    assert one == hashed(write(tmp_path / "two", 2.0, 0.5))
    assert set(one) == {
        "csv:lightcurve/lightcurve.csv",
        "csv:lightcurve/dynspec.csv",
        "json:lightcurve/lightcurve.json",
    }
    assert one["csv:lightcurve/dynspec.csv"] == gate.text_digest("absent")
    other = hashed(write(tmp_path / "three", 1.0, float(np.nextafter(0.5, 1.0))))
    changed = {n for n in one if one[n] != other[n]}
    assert changed == {
        "csv:lightcurve/lightcurve.csv",
        "json:lightcurve/lightcurve.json",
    }


def test_the_checks_run_the_gate():
    from snel import check

    names = [s[0] for s in check.steps("py")]
    assert names[-2:] == ["gain-hashes", "output-hashes"]


def test_matrix_difference_measures_abs_and_rel():
    b = np.array([1.0, 2.0, 0.0, 4.0], dtype=np.float32)
    assert matrix.difference(b, b.copy()) == {"identical": True}
    a = b.copy()
    a[1] = 2.5
    d = matrix.difference(a, b)
    assert d["elements"] == 1 and d["max_abs"] == 0.5 and d["max_rel"] == 0.25
    flags = np.array([True, False, True])
    d = matrix.difference(flags, ~flags)
    assert d == {"identical": False, "elements": 3, "of": 3}
    assert matrix.difference("A=1", "A=1") == {"identical": True}
    assert not matrix.difference(b, b.reshape(2, 2))["identical"]


def test_matrix_labels():
    m = matrix.LABEL.match("t16-p2-c500-r2")
    assert m and m.groups() == ("16", "2", "500", None, None)
    assert matrix.LABEL.match("t4-p1").groups() == ("4", "1", None, None, None)
    # Issue #468: the averaged arm and a memory limit.
    m = matrix.LABEL.match("t4-p1-m0.72-avg-r2")
    assert m and m.groups() == ("4", "1", None, "0.72", "-avg")
    assert not matrix.LABEL.match("t4")


def test_matrix_overlay_merges_mappings_and_replaces_lists(tmp_path):
    """Issue #434: `--config` overlays the gate's configuration."""
    import yaml

    base = {"image": {"niter": 5, "pol": "I"}, "selfcal": {"terms": [{"type": "Sp"}]}}
    over = {"image": {"multiscale": True}, "selfcal": {"terms": [{"type": "Sd"}]}}
    got = matrix.merge(base, over)
    assert got["image"] == {"niter": 5, "pol": "I", "multiscale": True}
    assert got["selfcal"]["terms"] == [{"type": "Sd"}]
    assert base["image"] == {"niter": 5, "pol": "I"}  # not modified
    path = matrix.write_config(tmp_path, 4, 1, None, overlay=over)
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert config["image"]["multiscale"] is True
    assert config["image"]["threads"] == 4
    assert config["selfcal"]["terms"] == [{"type": "Sd"}]


def test_matrix_overlays_are_valid_configurations(tmp_path):
    """Every overlay in tools/determinism/ gives a configuration that the
    schema accepts, and the chain ends with the lightcurve case."""
    from snel import core_config

    overlays = sorted((gate.ROOT / "tools" / "determinism").glob("*.yaml"))
    assert {p.stem for p in overlays} >= {
        "pol",
        "selfcal-sp-sa",
        "selfcal-sd",
        "multiscale-joined",
    }
    for p in overlays:
        path = matrix.write_config(tmp_path, 1, 1, None, overlay=matrix.read_overlay(p))
        core_config.validate_file(path, list(gate.STAGES[1:]))  # raises
    assert matrix.CHAIN[-1] == gate.LC_CASE
    assert matrix.chain_of({}) == matrix.OLD_CHAIN
    assert matrix.START[gate.LC_CASE] == "selfcal"
