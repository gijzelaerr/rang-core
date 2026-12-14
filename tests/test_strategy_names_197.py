"""Issue #197: strategy names. `tricolour:default` ships (Tricolour 0.2.1's
BSD-3-Clause conf/default.yaml); `caracal:<name>` is fetched once into a
cache and checked by SHA-256. Flags are byte-identical to the same file
given by path."""

import io
import shutil
import urllib.request
from pathlib import Path

import numpy as np
import pytest
from rang import core_pipeline, strategies
from test_w2_commands import cli, column, make_ms, pytestmark  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
CARACAL_COPY = (
    ROOT
    / "research/results/e2-acceptance-scripts"
    / "mk_rfi_flagging_calibrator_fields_firstpass.yaml"
)


def _config(tmp_path, name, strategy):
    path = tmp_path / name
    path.write_text(
        f"version: 1\nfields: {{fcal: [CAL], target: [TGT]}}\n"
        f"flag: {{strategy: '{strategy}'}}\n",
        encoding="utf-8",
    )
    return path


def _same_flags(tmp_path, name, path):
    a = make_ms(tmp_path / "a.ms")
    b = tmp_path / "b.ms"
    shutil.copytree(a, b)
    cli("--no-receipt", "flag", _config(tmp_path, "n.cfg", name), a)
    cli("--no-receipt", "flag", _config(tmp_path, "p.cfg", path), b)
    return np.array_equal(column(a, "FLAG"), column(b, "FLAG"))


def test_tricolour_default_is_shipped_and_flags_as_its_path(tmp_path):
    shipped = strategies.path("tricolour:default")
    assert strategies._sha256(shipped.read_bytes()) == (
        "d02b6ca53a3121e013db67a2258c3a52225936505c5878f991d4147a75c426dd"
    )
    copy = tmp_path / "default.yaml"
    shutil.copy(shipped, copy)
    assert _same_flags(tmp_path, "tricolour:default", copy)


@pytest.fixture
def fake_caracal(tmp_path, monkeypatch):
    """CARACal served from the research copy (the pinned file's bytes)."""
    if not CARACAL_COPY.is_file():
        pytest.skip("needs the research copy of CARACal's strategy")
    monkeypatch.setenv("RANG_STRATEGY_CACHE", str(tmp_path / "cache"))
    calls = []

    def urlopen(url, timeout=None):
        calls.append(url)
        assert url.startswith("https://raw.githubusercontent.com/caracal-pipeline/")
        return io.BytesIO(CARACAL_COPY.read_bytes())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return calls


def test_a_caracal_name_is_fetched_once_and_flags_as_its_path(tmp_path, fake_caracal):
    assert _same_flags(tmp_path, "caracal:calibrator_firstpass", CARACAL_COPY)
    assert len(fake_caracal) == 1  # config check, then the run: one download
    cached = strategies.path("caracal:calibrator_firstpass", fetch=False)
    assert cached.read_bytes() == CARACAL_COPY.read_bytes()


def test_a_wrong_download_or_cache_is_refused(tmp_path, fake_caracal):
    # target_firstpass has another hash: the research copy is refused
    with pytest.raises(ValueError, match="SHA-256"):
        strategies.path("caracal:target_firstpass")
    assert not list((tmp_path / "cache").rglob("*.yaml"))
    good = strategies.path("caracal:calibrator_firstpass")
    good.write_bytes(good.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="delete it to fetch it again"):
        strategies.path("caracal:calibrator_firstpass")


def test_an_unknown_name_is_refused_by_config_check(tmp_path, capsys):
    config = _config(tmp_path, "c.cfg", "caracal:nope")
    problems = core_pipeline._missing_model_files(
        core_pipeline.core_config.validate_file(config, ["flag"]), config, ["flag"]
    )
    assert problems and "unknown strategy name 'caracal:nope'" in problems[0]
    assert "caracal:calibrator_firstpass" in problems[0]
