# SPDX-License-Identifier: MIT
"""The selfcal-strategy options P3, P4 and P6 (research/selfcal-strategy.md):
off by default and unchanged when off; their argv, records and the averaged
copy when on. Engineering tests only; the measurement is on UHF run D."""

import importlib.util
import json
import textwrap
from pathlib import Path

import numpy as np
import pytest
from rang import core_cli, core_config, core_ms, selfcal_copy
from rang import core_pipeline as pipe

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"tests/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


c5 = _load("test_c5_selfcal")
c5b = _load("test_c5b_selfcal_masks")

BASE = """\
    version: 1
    image: {size: 64, scale: 2asec, mgain: 0.9, multiscale: true}
    """


def _resolved(text):
    return core_config.resolve(core_config._yaml().safe_load(textwrap.dedent(text)))


def _refused(text):
    config, errors = _resolved(text)
    assert errors == []
    return {r.path: r.text for r in core_config.refusals(config, ["selfcal"])}


def test_defaults_are_off_and_leave_the_stage_hash():
    config, errors = _resolved(BASE)
    assert errors == []
    sc = config["selfcal"]
    assert sc["intermediate_nmiter"] is None
    assert sc["average_copy"] is False
    assert sc["warm_start"] is False
    # A configuration as main resolves it (without the keys) hashes the same.
    main = {**config, "selfcal": dict(sc)}
    for key in ("intermediate_nmiter", "average_copy", "warm_start"):
        del main["selfcal"][key]
    assert core_config.stage_hash(config, "selfcal") == core_config.stage_hash(
        main, "selfcal"
    )
    on, _ = _resolved(BASE + "selfcal: {warm_start: true}\n")
    assert core_config.stage_hash(on, "selfcal") != core_config.stage_hash(
        config, "selfcal"
    )
    for k in (1, 2, 3):
        assert core_config.selfcal_image_settings(config, k) == config["image"]


def test_p3_sets_nmiter_of_the_round_images_only():
    config, errors = _resolved(
        BASE.replace("mgain: 0.9", "mgain: 0.9, nmiter: 7")
        + "selfcal: {rounds: 2, intermediate_nmiter: 2}\n"
    )
    assert errors == []
    got = [core_config.selfcal_image_settings(config, k)["nmiter"] for k in (1, 2, 3)]
    assert got == [2, 2, 7]
    argv = c5b.argv_of(config, 1)
    assert argv[argv.index("-nmiter") + 1] == "2"
    _, errors = _resolved(BASE + "selfcal: {intermediate_nmiter: 0}\n")
    assert ("selfcal.intermediate_nmiter", "must be at least 1") in errors


def test_p4_and_p6_refusals():
    got = _refused(BASE + "selfcal: {average_copy: true}\n")
    assert "average_channels of 2" in got["selfcal.average_copy"]
    got = _refused(
        BASE.replace("mgain: 0.9", "mgain: 0.9, average_channels: 4")
        + "selfcal: {average_copy: true, terms: [{type: Sp, freqint: 4}]}\n"
    )
    assert "freqint must be inf" in got["selfcal.terms[0].freqint"]
    assert "selfcal.average_copy" not in got
    got = _refused(
        BASE.replace(", multiscale: true", "") + "selfcal: {warm_start: true}\n"
    )
    assert "multiscale only" in got["selfcal.warm_start"]
    assert _refused(BASE + "selfcal: {warm_start: true}\n") == {}


def test_the_average_matches_numpy():
    rng = np.random.default_rng(7)
    data = rng.standard_normal((5, 10, 4)) + 1j * rng.standard_normal((5, 10, 4))
    flag = rng.uniform(size=data.shape) < 0.4
    flag[0, 0:4] = True  # a whole group flagged
    avg, f, w = selfcal_copy.average(data.astype(np.complex64), flag, 4)
    assert avg.shape == (5, 3, 4)  # 4 + 4 + 2 channels
    for g, (a, b) in enumerate(selfcal_copy.groups(10, 4)):
        keep = ~flag[:, a:b]
        n = keep.sum(axis=1)
        want = np.where(
            n > 0,
            (data[:, a:b] * keep).sum(axis=1) / np.maximum(n, 1),
            data[:, a:b].mean(axis=1),
        )
        np.testing.assert_allclose(avg[:, g], want, rtol=1e-6, atol=1e-6)
        np.testing.assert_array_equal(f[:, g], n == 0)
        np.testing.assert_array_equal(w[:, g], n)


def test_the_copy_holds_the_rows_averaged(tmp_path):
    ms, _, _ = c5.make_ms(tmp_path / "x.ms", "pa")
    with core_ms.open_table(ms) as t:
        nrows = t.nrows
    rows = np.arange(3, nrows, 2)
    rec = selfcal_copy.write(ms, tmp_path / "copy.ms", rows, "DATA", 2, chunk_rows=7)
    assert rec["rows"] == len(rows) and rec["channels"] == c5.NCHAN // 2
    info = pipe.inspect_ms(tmp_path / "copy.ms")
    assert info["cell"] == (c5.NCHAN // 2, 4)
    with core_ms.open_table(ms) as t:
        data, flag = t.getcol_rows("DATA", rows), t.getcol_rows("FLAG", rows)
        time_ = t.getcol_rows("TIME", rows)
    avg, f, w = selfcal_copy.average(data, flag, 2)
    with core_ms.open_table(tmp_path / "copy.ms") as t:
        np.testing.assert_array_equal(t.getcol("DATA"), avg)
        np.testing.assert_array_equal(t.getcol("FLAG"), f)
        np.testing.assert_array_equal(t.getcol("WEIGHT_SPECTRUM"), w)
        np.testing.assert_array_equal(t.getcol("TIME"), time_)
    np.testing.assert_allclose(
        info["chan_freq"], pipe.inspect_ms(ms)["chan_freq"].reshape(-1, 2).mean(axis=1)
    )
    with pytest.raises(FileExistsError):
        selfcal_copy.write(ms, tmp_path / "copy.ms", rows, "DATA", 2)


def _run(tmp_path, name, options):
    ms, _, _ = c5.make_ms(tmp_path / f"{name}.ms", "pa")
    gem = c5b.fake_gemclean(tmp_path).as_posix()
    text = textwrap.dedent(
        f"""\
        version: 1
        fields: {{target: [TGT]}}
        data: {{weights: uniform}}
        image: {{gemclean: '{gem}', size: 32, scale: 2asec, mgain: 0.9,
                 multiscale: true, average_channels: 2}}
        selfcal:
          rounds: 2
          terms: [{{type: Sp, solint: 3}}, {{type: Sa, solint: 3}}]
          refant: m001
          input_column: DATA
        """
    )
    for key, value in options.items():
        text += f"  {key}: {json.dumps(value)}\n"
    config = tmp_path / f"{name}.yaml"
    config.write_text(text, encoding="utf-8")
    core_cli.dispatch(["selfcal", str(config), str(ms)])
    run = Path(str(ms) + ".rang-run")
    summary = json.loads((run / "selfcal" / "summary.json").read_text())
    (field,) = summary["fields"]
    images = [r["image"] for r in field["rounds"]] + [field["final_image"]]
    return ms, summary, field, images


def test_the_options_off_add_no_record_keys(tmp_path):
    _, summary, _, images = _run(tmp_path, "off", {})
    assert "average_copy" not in summary
    for i in images:
        assert not {"nmiter", "start_model", "ms"} & set(i)
        assert "-start-model" not in i["argv"]


def test_p3_and_p6_argv(tmp_path):
    _, _, _, images = _run(
        tmp_path, "p36", {"intermediate_nmiter": 2, "warm_start": True}
    )
    nm = [i["argv"][i["argv"].index("-nmiter") + 1] if "-nmiter" in i["argv"] else None
          for i in images]  # fmt: skip
    assert nm == ["2", "2", None]
    assert [i.get("nmiter") for i in images] == [2, 2, None]
    starts = [i.get("start_model") for i in images]
    assert starts[0] is None
    prefixes = [i["argv"][i["argv"].index("-name") + 1] for i in images]
    assert starts[1:] == prefixes[:2]
    for i in images[1:]:
        argv = i["argv"]
        assert argv[argv.index("-start-model") + 1] == i["start_model"]
        assert argv[-1].endswith("p36.ms")  # the MS stays last


def test_p4_rounds_on_the_copy_and_the_same_corrected_data(tmp_path):
    base_ms, _, _, _ = _run(tmp_path, "base", {})
    ms, summary, field, images = _run(tmp_path, "p4", {"average_copy": True})
    copy = summary["average_copy"]
    assert copy["factor"] == 2 and copy["channels"] == c5.NCHAN // 2
    for i in images[:2]:
        argv = i["argv"]
        assert argv[-1] == copy["ms"] == i["ms"]
        assert "-average-channels" not in argv
        assert "-unit-weights" not in argv  # the copy's WEIGHT_SPECTRUM
    final = images[2]["argv"]
    assert final[-1] == str(ms)
    assert final[final.index("-average-channels") + 1] == "2"
    assert "-unit-weights" in final
    rounds = field["rounds"]
    assert rounds[0]["apply"]["ms"] == copy["ms"]
    assert "ms" not in rounds[1]["apply"]  # the last round's gains on the full MS
    assert rounds[1]["apply"]["rows"] == rounds[1]["solve"]["rows"]
    (want,) = c5.columns(base_ms, "CORRECTED_DATA")
    (got,) = c5.columns(ms, "CORRECTED_DATA")
    np.testing.assert_allclose(got, want, atol=1e-4 * c5.FLUX)
