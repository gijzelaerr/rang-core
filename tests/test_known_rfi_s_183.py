# SPDX-License-Identifier: MIT
"""Issue #183: `flag.known_rfi: meerkat_s`, the Globalstar band (SARAO's
S-band page) on every baseline of MeerKAT S-band data."""

import numpy as np
import pytest
from snel import core_config, core_pipeline, meerkat

# SARAO's S-band sub-bands (MHz), 875 MHz each.
SUB_BANDS = {"S0": 1750.0, "S1": 1968.75, "S2": 2187.5, "S3": 2406.25, "S4": 2625.0}


def _band(lo_mhz, nchan=4096):
    width = np.full(nchan, 875e6 / nchan)
    freq = lo_mhz * 1e6 + (np.arange(nchan) + 0.5) * width
    return freq, width


@pytest.mark.parametrize("name", sorted(SUB_BANDS))
def test_selects_globalstar_and_nothing_else(name):
    freq, width = _band(SUB_BANDS[name])
    every, short = meerkat.known_rfi_s("MeerKAT", freq, width)
    assert not short.any()
    lo, hi = freq - width / 2, freq + width / 2
    inside = (hi > 2483.5e6) & (lo < 2495.0e6)
    if name == "S4":
        assert not every.any()  # 2625-3500 MHz holds no Globalstar channel
    else:
        assert inside.any()
        # the band's interior channels, and nothing far from it
        core = (lo >= 2483.5e6) & (hi <= 2495.0e6)
        assert every[core].all()
        assert not every[(hi < 2483.0e6) | (lo > 2495.5e6)].any()
        assert every.sum() <= inside.sum()


def test_refuses_other_data():
    freq, width = _band(SUB_BANDS["S1"])
    with pytest.raises(ValueError, match="not MeerKAT"):
        meerkat.known_rfi_s("ASKAP", freq, width)
    lfreq = 856e6 + (np.arange(1024) + 0.5) * 856e6 / 1024
    with pytest.raises(ValueError, match="S band"):
        meerkat.known_rfi_s("MeerKAT", lfreq, np.full(1024, 856e6 / 1024))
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
    freq, width = _band(SUB_BANDS["S1"], 1024)
    every, short = meerkat.known_rfi_s("MeerKAT", freq, width)
    nrow = 4
    flag = np.zeros((nrow, len(freq), 4), bool)
    uvw = np.zeros((nrow, 3))
    uvw[:, 0] = [0, 100, 700, 7000]
    w = _Session(flag, uvw, np.array([0, 0, 0, 1]), np.array([0, 1, 2, 2]))
    rec = core_pipeline.known_rfi_pass(
        w, np.arange(nrow), (every, short, 0.0), 3, "meerkat_s"
    )
    for r in range(nrow):
        out = w.cols["FLAG"][r]
        assert out[every].all() and not out[~every].any()
    assert rec["preset"] == "meerkat_s" and rec["short_m"] == 0.0
    assert rec["channels_all"] == int(every.sum()) > 0


def _config(**flag):
    raw = {"schema": "snel-config", "version": 1, "flag": {"strategy": "s.yaml"}}
    raw["flag"].update(flag)
    config, errors = core_config.resolve(raw)
    assert not errors, errors
    return config


def test_choice_changes_only_the_flag_hash():
    off = _config()
    on = _config(known_rfi="meerkat_s")
    for stage in core_config.STAGES:
        same = core_config.stage_hash(on, stage) == core_config.stage_hash(off, stage)
        assert same == (stage != "flag"), stage
