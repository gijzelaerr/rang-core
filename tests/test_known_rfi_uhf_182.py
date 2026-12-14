"""Issue #182: `flag.known_rfi: meerkat_uhf`, the shipped static masks on
every baseline of MeerKAT UHF data (research/gsec-scan3.md, `staticall`)."""

import numpy as np
import pytest
from rang import core_config, core_flag, core_pipeline, meerkat


def _uhf(nchan=1024):
    width = np.full(nchan, 544e6 / nchan)
    freq = 544e6 + (np.arange(nchan) + 0.5) * width
    return freq, width


def test_selects_the_site_lines_and_nothing_else():
    freq, width = _uhf()
    every, short = meerkat.known_rfi_uhf("MeerKAT", freq, width)
    assert not short.any()
    mhz = freq / 1e6
    gsm = (mhz > 917) & (mhz < 959)
    assert every[gsm].all()
    for line in (1030.0, 1040.9, 1051.9, 1086.0):
        assert every[np.argmin(np.abs(mhz - line))]
    assert not every[mhz < 915].any()
    assert not every[(mhz > 962) & (mhz < 1029)].any()


@pytest.mark.parametrize("nchan", [256, 1024, 4096])
def test_channels_equal_the_core_static_mask(nchan):
    # The core's apply_static_mask with a uv range covering every baseline is
    # the `staticall` arm; the preset must pick the same channels.
    freq, width = _uhf(nchan)
    every, _ = meerkat.known_rfi_uhf("MKAT", freq, width)
    nant, ntime = 3, 2
    a1, a2 = np.triu_indices(nant, 1)
    a1 = np.tile(a1, ntime)
    a2 = np.tile(a2, ntime)
    times = np.repeat(np.arange(ntime, dtype=float), len(a1) // ntime)
    pos = np.array([[0.0, 0, 0], [100.0, 0, 0], [5000.0, 0, 0]])
    data = np.ones((len(a1), nchan, 4), np.complex64)
    out = core_flag.flag_rows(
        data,
        np.zeros(data.shape, bool),
        a1,
        a2,
        times,
        pos,
        freq,
        width,
        np.array([9, 10, 11, 12], np.int32),
        core_flag.parse_strategy(
            "strategies:\n  - name: mask\n    task: apply_static_mask\n"
            "    kwargs:\n      accumulation_mode: or\n      uvrange: 0~1e9\n"
        ),
        want_intensity=False,
        want_stages=False,
    )
    flags = np.asarray(out["flags"])[..., 0]
    assert (flags == every[None, :]).all()


def test_refuses_other_data():
    freq, width = _uhf()
    with pytest.raises(ValueError, match="not MeerKAT"):
        meerkat.known_rfi_uhf("ASKAP", freq, width)
    lfreq = 856e6 + (np.arange(1024) + 0.5) * 856e6 / 1024
    with pytest.raises(ValueError, match="UHF band"):
        meerkat.known_rfi_uhf("MeerKAT", lfreq, np.full(1024, 856e6 / 1024))
    # and L refuses UHF data, as before
    with pytest.raises(ValueError, match="L band"):
        meerkat.known_rfi_l("MeerKAT", freq, width)


class _Session:
    def __init__(self, flag, uvw, a1, a2):
        self.cols = {"FLAG": flag, "UVW": uvw, "ANTENNA1": a1, "ANTENNA2": a2}

    def read(self, name, start, n):
        return self.cols[name][start : start + n].copy()

    def write_flags(self, start, flag):
        self.cols["FLAG"][start : start + len(flag)] = flag


def test_pass_flags_every_baseline_and_records_the_preset():
    freq, width = _uhf(256)
    every, short = meerkat.known_rfi_uhf("MeerKAT", freq, width)
    nrow = 4
    flag = np.zeros((nrow, len(freq), 4), bool)
    uvw = np.zeros((nrow, 3))
    uvw[:, 0] = [0, 100, 700, 7000]
    a1 = np.array([0, 0, 0, 1])
    a2 = np.array([0, 1, 2, 2])
    w = _Session(flag, uvw, a1, a2)
    rec = core_pipeline.known_rfi_pass(
        w, np.arange(nrow), (every, short, 0.0), 3, "meerkat_uhf"
    )
    out = w.cols["FLAG"]
    for r in range(nrow):
        assert out[r][every].all() and not out[r][~every].any()
    assert rec["preset"] == "meerkat_uhf" and rec["short_m"] == 0.0
    assert rec["channels_all"] == int(every.sum()) and rec["channels_short"] == 0


def _config(**flag):
    raw = {"schema": "rang-config", "version": 1, "flag": {"strategy": "s.yaml"}}
    raw["flag"].update(flag)
    config, errors = core_config.resolve(raw)
    assert not errors, errors
    return config


def test_choice_changes_only_the_flag_hash():
    off = _config()
    assert off["flag"]["known_rfi"] == "none"
    on = _config(known_rfi="meerkat_uhf")
    for stage in core_config.STAGES:
        same = core_config.stage_hash(on, stage) == core_config.stage_hash(off, stage)
        assert same == (stage != "flag"), stage
