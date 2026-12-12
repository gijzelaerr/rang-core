# SPDX-License-Identifier: MIT
"""The MCP tools on an MSv4 store (issue 472): a store is taken where
`rang-core run` and `gemclean` take one (config_check, run_status, run,
a read-only gemclean) and refused, saying why, where they do not (listobs,
a gemclean that writes the store, an image prefix inside a store).

The refusals need only a directory that `rang.msv4.is_store` calls a store
and run without the `[msv4]` extra; the plans and jobs use the public
fixture's xradio store of m05 (tests/data/msv4/m05.zip) and skip without it."""

import os
import shutil
import zipfile
from pathlib import Path

import pytest
from rang import mcp_tools, msv4

DATA = Path(__file__).resolve().parent / "data" / "msv4"
STRATEGY = (
    Path(__file__).resolve().parents[1]
    / "research"
    / "results"
    / "e2-acceptance-scripts"
    / "mk_rfi_flagging_calibrator_fields_firstpass.yaml"
)
needs_msv4 = pytest.mark.skipif(
    not msv4.has_msv4(), reason="the [msv4] extra is absent"
)


def _files(path):
    return {
        p.relative_to(path).as_posix(): p.read_bytes()
        for p in sorted(Path(path).rglob("*"))
        if p.is_file()
    }


@pytest.fixture(params=["zarr.json", ".zgroup"])
def bare(tmp_path, request):
    """A directory `rang.msv4.is_store` calls a store (zarr v3 or v2)."""
    store = tmp_path / "bare.ps.zarr"
    (store / "part_0" / "FLAG" / "c").mkdir(parents=True)
    (store / request.param).write_text("{}", encoding="utf-8")
    (store / "part_0" / "FLAG" / "c" / "0").write_bytes(b"\0" * 8)
    assert msv4.is_store(store)
    return store


# --- without the extra -------------------------------------------------------------


def test_ms_takes_a_store_and_still_refuses_other_directories(bare, tmp_path):
    tools = mcp_tools.Tools()
    assert tools._ms(bare) == bare.resolve()
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(
        mcp_tools.ToolError, match="not a Measurement Set .* nor an MSv4"
    ):
        tools._ms(plain)
    with pytest.raises(mcp_tools.ToolError, match="does not exist"):
        tools._ms(tmp_path / "absent.ps.zarr")
    # A store that has a table.dat is a table (rang.msv4.is_store's rule).
    (bare / "table.dat").write_bytes(b"")
    assert not msv4.is_store(bare)


def test_roots_bound_a_store(bare, tmp_path):
    inside = tmp_path / "inside"
    inside.mkdir()
    with pytest.raises(mcp_tools.ToolError, match="outside the server's roots"):
        mcp_tools.Tools(roots=[inside])._ms(bare)
    assert mcp_tools.Tools(roots=[tmp_path])._ms(bare) == bare.resolve()


def test_listobs_refuses_a_store(bare):
    with pytest.raises(mcp_tools.ToolError, match="is an MSv4 store: listobs reads"):
        mcp_tools.Tools().listobs(bare)


def test_run_status_on_a_store_creates_nothing(bare, tmp_path):
    before = _files(tmp_path)
    out = mcp_tools.Tools().run_status(ms=bare)
    assert out["run_dir"] == str(bare.resolve()) + ".rang-run"
    assert out["exists"] is False and out["flag_versions"] == []
    assert _files(tmp_path) == before


def test_gemclean_refuses_to_write_a_store(bare, tmp_path):
    tools = mcp_tools.Tools(allow_write=True)
    for options in ([], ["-update-model-required"], ["-predict"]):
        with pytest.raises(mcp_tools.ToolError, match="-no-update-model-required"):
            tools.gemclean(bare, tmp_path / "img", options)
    for prefix in (bare / "img", bare / "part_0" / "img"):
        with pytest.raises(mcp_tools.ToolError, match="inside the MSv4 store"):
            tools.gemclean(bare, prefix, ["-no-update-model-required"])
    assert not list(tmp_path.glob("img*"))


def test_store_fingerprint_sees_a_chunk_deep_inside(bare):
    first = mcp_tools._fingerprint(bare)
    assert first[0] == "msv4"
    chunk = bare / "part_0" / "FLAG" / "c" / "0"
    chunk.write_bytes(b"\1" * 9)
    assert mcp_tools._fingerprint(bare) != first


# --- with the extra: the public fixture's store -------------------------------------


@pytest.fixture(scope="module")
def m05(tmp_path_factory):
    top = tmp_path_factory.mktemp("m05")
    with zipfile.ZipFile(DATA / "m05.zip") as z:
        z.extractall(top)
    return top / "m05.ps.zarr"


@pytest.fixture
def store(tmp_path, m05):
    out = tmp_path / "s.ps.zarr"
    shutil.copytree(m05, out)
    return out


def _config(path, extra=""):
    path.write_text(
        f"version: 1\n{extra}flag: {{strategy: {STRATEGY.as_posix()}}}\n",
        encoding="utf-8",
    )
    return path


@needs_msv4
def test_config_check_on_a_store(store, tmp_path):
    tools = mcp_tools.Tools()
    config = _config(tmp_path / "c.yaml", "run: {stages: [flag]}\n")
    good = tools.config_check(config, store)
    assert good["valid"] and good["stages"] == ["flag"], good
    bad = tools.config_check(config, store, stages=["selfcal"])
    assert not bad["valid"] and "is an MSv4 store" in bad["report"]


@needs_msv4
def test_run_on_a_store_plans_then_flags(store, tmp_path):
    tools = mcp_tools.Tools(allow_write=True)
    config = _config(tmp_path / "c.yaml", "run: {stages: [flag]}\n")
    before = _files(store)
    first = tools.run(config, store)
    plan = first["plan"]
    assert plan["msv4_store"] and plan["writes_ms"] and plan["stages"] == ["flag"]
    assert plan["writes_flags_in"] == ["flag"]
    assert plan["flag_versions_saved_first"][0] == "rang_original"
    assert _files(store) == before and not Path(str(store) + ".flagversions").exists()
    # A change deep in the store between plan and confirm refuses the token
    # (the same plan gives the same token).
    second = tools.run(config, store)
    assert second["confirm"] == first["confirm"]
    chunk = next(
        p
        for p in sorted(store.rglob("*"))
        if p.is_file() and len(p.relative_to(store).parts) > 2
    )
    stat = chunk.stat()
    os.utime(chunk, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
    with pytest.raises(mcp_tools.ToolError, match="changed since the plan"):
        tools.run(config, store, confirm=second["confirm"])
    third = tools.run(config, store)
    out = tools.run(config, store, confirm=third["confirm"], wait_seconds=300)
    log = tools.job_log(out["job_file"])["log"]
    assert out["job"]["state"] == "done", log
    assert out["job"]["flag_versions_saved"] == ["rang_original"]
    status = tools.run_status(ms=store)
    assert status["stages"]["flag"]["status"] == "done"
    names = [v["name"] for v in status["flag_versions"]]
    assert names[0] == "rang_original" and names[1].startswith("rang_flag_")


@needs_msv4
def test_run_on_a_store_refuses_other_stages(store, tmp_path):
    tools = mcp_tools.Tools(allow_write=True)
    config = _config(tmp_path / "c.yaml", "run: {stages: [flag, selfcal]}\n")
    out = tools.run(config, store)
    assert out["plan"] is None and "is an MSv4 store" in out["refused"]["report"]


@pytest.fixture
def image_store(tmp_path):
    """test_msv4_image's synthetic store: one window (m05 has two, which
    gemclean refuses on a store as on an MS)."""
    import test_msv4_image as image
    import xarray as xr

    image._core()
    p0, a0, f0 = image._partition(1, "CAL", ["1", "1", "1", "2", "2", "2"], 1.6e9)
    p1, a1, f1 = image._partition(2, "TGT", ["3"] * 6, 1.6e9 + 100.0)
    tree = xr.DataTree.from_dict(
        {
            "/p0": p0,
            "/p0/antenna_xds": a0,
            "/p0/field_and_source_base_xds": f0,
            "/p1": p1,
            "/p1/antenna_xds": a1,
            "/p1/field_and_source_base_xds": f1,
        }
    )
    path = tmp_path / "img.ps.zarr"
    tree.to_zarr(str(path))
    return path


@needs_msv4
def test_gemclean_reads_a_store(image_store, tmp_path):
    store = image_store
    tools = mcp_tools.Tools(allow_write=True)
    options = [
        "-size", "64", "64", "-scale", "60asec", "-niter", "10", "-j", "1",
        "-no-update-model-required",
    ]  # fmt: skip
    prefix = tmp_path / "img"
    before = _files(store)
    first = tools.gemclean(store, prefix, options)
    plan = first["plan"]
    assert plan["msv4_store"] and not plan["writes_ms"]
    assert plan["flag_versions_saved_first"] == [] and plan["ms_columns"] == []
    out = tools.gemclean(
        store, prefix, options, confirm=first["confirm"], wait_seconds=300
    )
    log = tools.job_log(out["job_file"])["log"]
    assert out["job"]["state"] == "done", log
    assert out["job"]["flag_versions_saved"] == []
    assert Path(str(prefix) + "-image.fits").is_file()
    assert _files(store) == before
