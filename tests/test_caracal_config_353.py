# SPDX-License-Identifier: MIT
"""Issue #353: `snel config from-caracal`."""

import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from snel import caracal_config, core_config, legacy
from snel.core_cli import main

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "research" / "results"
# The three frozen pairs: CARACal's arm and snelkat's hand-written configuration.
PAIRS = [
    ("uhf-gate/caracal-uhf-dev.yml", "uhf-gate/uhf-dev.yaml"),
    ("uhf-gate/caracal-uhf-heldout.yml", "uhf-gate/uhf-heldout.yaml"),
    ("sband-gate/caracal-s0-dev.yml", "sband-gate/s0-dev.yaml"),
]
# Where the converted configuration may differ from the hand-written one,
# and why (the hand-written files are the gates' choices, not CARACal's):
LISTED = {
    # the gates flag every field in one pass; CARACal's flag worker flags
    # the calibrators (its flag__2 the target)
    "flag.fields",
    # CARACal's b_fillgaps: 70; the gates left snelkat's default
    "calibrate.primary.terms.2.fillgaps",
    # the gates image and self-calibrate; these CARACal arms do not
    "image",
    "selfcal",
    "run.stages",
}
# Per pair: the UHF gate reads Hugo (2021)'s field model from a file, the
# S-band gate Perley and Butler (2013)'s 3C 286; the held-out UHF block
# corrects the check field J0408-6545, in no role, like the secondary.
LISTED_PER_PAIR = {
    "uhf-gate/uhf-dev.yaml": {"calibrate.model"},
    "uhf-gate/uhf-heldout.yaml": {"calibrate.model", "apply.targets.0.field"},
    "sband-gate/s0-dev.yaml": {"calibrate.polcal.model"},
}


def _diff(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            p = f"{path}.{k}" if path else str(k)
            if k not in a or k not in b:
                out.append(p)
            else:
                out += _diff(a[k], b[k], p)
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [
            d for i, (x, y) in enumerate(zip(a, b)) for d in _diff(x, y, f"{path}.{i}")
        ]
    return [] if a == b else [path]


@pytest.mark.parametrize(("caracal", "snel"), PAIRS)
def test_the_gate_pairs_agree_apart_from_listed_keys(caracal, snel):
    converted = caracal_config.convert(caracal_config.load(RESULTS / caracal))
    hand = yaml.safe_load((RESULTS / snel).read_text(encoding="utf-8"))
    # The archived hand-written files are from before the rename.
    hand["schema"] = legacy.schema(hand["schema"])
    differ = _diff(converted.config, hand)
    listed = LISTED | LISTED_PER_PAIR[snel]
    assert [
        d for d in differ if not any(d == x or d.startswith(x + ".") for x in listed)
    ] == []


@pytest.mark.parametrize(("caracal", "snel"), PAIRS)
def test_the_conversion_validates_for_its_stages(caracal, snel):
    converted = caracal_config.convert(caracal_config.load(RESULTS / caracal))
    config = converted.config
    core_config.validate(config, config["run"]["stages"])
    assert yaml.safe_load(converted.yaml()) == config


def test_every_unmapped_key_has_a_reason():
    converted = caracal_config.convert(
        caracal_config.load(RESULTS / "uhf-gate/caracal-uhf-dev.yml")
    )
    paths = [p for p, _ in converted.unmapped]
    assert all(reason for _, reason in converted.unmapped)
    assert "schema_version" in paths
    assert any(p.startswith("transform") for p in paths)
    # mapped keys are not listed
    assert not any(p.startswith(("crosscal.primary.order", "obsconf")) for p in paths)
    assert any("crystalball" in n for n in converted.notes)


# A CARACal configuration written for this test (not one of CARACal's own
# files): roles by intent, a target flag pass, AOFlagger, selfcal on.
BY_INTENT = """
schema_version: 1.2.0
general: {prefix: test}
obsconf: {refant: '0'}
prep: {enable: true, specweights: {enable: true, mode: uniform}}
flag:
  enable: true
  flag_autocorr: {enable: true}
  flag_spw: {enable: true, chans: '*:856~880MHz'}
  flag_rfi: {enable: true, flagger: tricolour,
             tricolour: {strategy: mk_rfi_flagging_calibrator_fields_firstpass.yaml}}
flag__2:
  enable: true
  field: target
  flag_rfi: {enable: true, flagger: aoflagger, aoflagger: {strategy: firstpass_QUV.rfis}}
crosscal:
  uvrange: '>150'
  primary: {order: KGB, solint: [inf, inf, inf], calmode: [a, ap, ap],
            combine: ['', '', scan]}
  secondary: {order: GAF, apply: KB, solint: [inf, null, inf],
              calmode: [ap, null, ap], combine: ['', null, '']}
inspect: {enable: false}
selfcal:
  enable: true
  img_npix: 1024
  img_cell: 3
  img_multiscale: true
  img_multiscale_scales: '0,5,15'
  cal_niter: 3
  calibrate: {gain_matrix_type: [GainDiagPhase, GainDiagPhase, Fslope],
              gsols_timeslots: [120, 60], gsols_chan: [0]}
  image: {cleanmask_method: [wsclean, breizorro, sofia], cleanmask_thr: [10, 6, 5],
          clean_cutoff: [0.5, 0.5, 0.3]}
"""


@pytest.fixture(scope="module")
def a1_small(tmp_path_factory):
    # A fresh process, as tests/test_a1_simtruth.py: the generator forks a
    # pool, and a fork from a threaded pytest-xdist worker can hang on Linux.
    out = tmp_path_factory.mktemp("a1")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "snel.simtruth_ms",
            "generate",
            "small",
            str(out),
            "--workers",
            "1",
        ],
        check=True,
        capture_output=True,
        timeout=600,
    )
    return out / "a1-small.ms"


def test_roles_from_the_ms_intents(a1_small):
    roles = caracal_config.roles_from_ms(a1_small)
    assert roles["fcal"]["longest"] == ["J1939-6342"]
    assert roles["bpcal"]["all"] == ["J1939-6342"]
    assert roles["gcal"]["nearest"] == ["SIM-GCAL"]
    assert roles["xcal"]["longest"] == ["3C286-SIM"]
    assert roles["target"]["all"] == ["SIM-TARGET"]


def test_by_intent_with_selfcal(a1_small, tmp_path):
    caracal = tmp_path / "caracal.yml"
    caracal.write_text(BY_INTENT, encoding="utf-8")
    out = tmp_path / "config.yaml"
    main(
        ["config", "from-caracal", str(caracal), "-o", str(out), "--ms", str(a1_small)]
    )
    config = core_config.load(out)
    assert config["fields"]["fcal"] == ["J1939-6342"]
    assert config["fields"]["target"] == ["SIM-TARGET"]
    assert "xcal" in config["fields"]
    assert config["calibrate"]["refant"] == 0
    assert config["flag"]["fields"] == ["fcal", "bpcal", "gcal", "xcal"]
    secondary = config["calibrate"]["secondary"]["terms"]
    assert [t["name"] for t in secondary] == ["Gsec", "Asec", "F"]
    assert secondary[0]["preapply"] == ["K", "B"]
    assert config["image"]["size"] == [1024, 1024]
    assert config["image"]["scale"] == "3asec"
    assert config["image"]["multiscale_scales"] == [0, 5, 15]
    sc = config["selfcal"]
    assert sc["rounds"] == 3
    assert [t["type"] for t in sc["terms"]] == ["Sp", "Sp", "Sd"]
    assert [t["solint"] for t in sc["terms"]] == [120, 60, 60]
    assert sc["cleanmask_method"] == ["wsclean", "breizorro", "wsclean"]
    assert config["run"]["stages"] == ["flag", "calibrate", "apply", "selfcal"]
    core_config.validate(config, config["run"]["stages"], source=out)
    text = out.read_text(encoding="utf-8")
    assert "flag__2.flag_rfi" in text  # AOFlagger is listed, not mapped
    assert "sofia is not in snelkat" in text


def test_selectors_without_an_ms_are_named(tmp_path):
    converted = caracal_config.convert(yaml.safe_load(BY_INTENT))
    assert converted.config["fields"]["target"] == []
    assert any("pass --ms" in n for n in converted.notes)


def test_refuses_what_is_not_caracal(tmp_path, capsys):
    bad = tmp_path / "x.yml"
    bad.write_text("schema: snel-config\nversion: 1\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main(["config", "from-caracal", str(bad)])
    assert exc.value.code == 2
    assert "not a CARACal configuration" in capsys.readouterr().err
