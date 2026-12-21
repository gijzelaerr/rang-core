# SPDX-License-Identifier: MIT
"""Issue #594: `formats convert` joins every QuartiCal partition and keeps
its flags as H5parm weights; `h5parm.write` refuses names it would truncate
and leaves no partial file; sky lists refuse a spectral index without a
positive finite freq0 and negative or non-finite Gaussian axes."""

import numpy as np
import pytest
from snel.formats import cli, quartical_store, sky


def _part(t, flags, scan, rng):
    g = rng.standard_normal((len(t), 2, 3, 1, 2, 2)) + 1j * rng.standard_normal(
        (len(t), 2, 3, 1, 2, 2)
    )
    return g, quartical_store.complex_partition(
        g, flags, t, [1e9, 2e9], ["a", "b", "c"], scan=scan
    )


def test_convert_joins_partitions_and_keeps_flags(tmp_path):
    pytest.importorskip("h5py")
    from snel.formats import h5parm

    rng = np.random.default_rng(594)
    f0 = np.zeros((2, 2, 3, 1), bool)
    f1 = np.zeros((3, 2, 3, 1), bool)
    f1[1, 0, 2, 0] = True
    g0, p0 = _part([1.0, 2.0], f0, 1, rng)
    g1, p1 = _part([3.0, 4.0, 5.0], f1, 2, rng)
    quartical_store.write({"G": [p0, p1]}, tmp_path / "s.qc")
    cli.convert(tmp_path / "s.qc", tmp_path / "s.h5")
    st = h5parm.read(tmp_path / "s.h5")["sol000"].soltabs["amplitude000"]
    assert st.axis_values["time"].tolist() == [1.0, 2.0, 3.0, 4.0, 5.0]
    g = np.concatenate([g0, g1])
    assert np.allclose(st.val[..., 0], np.abs(g[..., 0, 0]))
    w = st.weight
    assert w.shape == st.val.shape
    assert (w[3, 0, 2, 0] == 0).all() and w.sum() == w.size - 2


def test_convert_refuses_partitions_on_other_frequencies(tmp_path):
    rng = np.random.default_rng(1)
    _, p0 = _part([1.0], np.zeros((1, 2, 3, 1), bool), 1, rng)
    g = np.ones((1, 2, 3, 1, 2, 2), complex)
    p1 = quartical_store.complex_partition(
        g, np.zeros((1, 2, 3, 1), bool), [2.0], [3e9, 4e9], ["a", "b", "c"]
    )
    quartical_store.write({"G": [p0, p1]}, tmp_path / "s.qc")
    with pytest.raises(SystemExit, match="gain_freq"):
        cli.convert(tmp_path / "s.qc", tmp_path / "s.h5")


def test_h5parm_write_refuses_long_names_and_leaves_no_file(tmp_path, monkeypatch):
    pytest.importorskip("h5py")
    from snel.formats import h5parm

    gains = np.ones((1, 1, 1, 1, 2), complex)
    ss = h5parm.diagonal_solset(gains, [1.0], [1e9], ["m" * 17])
    with pytest.raises(ValueError, match="16 bytes"):
        h5parm.write(tmp_path / "a.h5", {"sol000": ss})
    assert not (tmp_path / "a.h5").exists()
    ss = h5parm.diagonal_solset(gains, [1.0], [1e9], ["m000"])
    real = h5parm._array

    def failing(t, name, *a):
        if name == "weight":
            raise OSError("disk full")
        return real(t, name, *a)

    monkeypatch.setattr(h5parm, "_array", failing)
    with pytest.raises(OSError, match="disk full"):
        h5parm.write(tmp_path / "b.h5", {"sol000": ss})
    assert not (tmp_path / "b.h5").exists()
    (tmp_path / "c.h5").write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        h5parm.write(tmp_path / "c.h5", {"sol000": ss})
    assert (tmp_path / "c.h5").read_bytes() == b"keep"


WS = "Format = Name, Type, Ra, Dec, I, SpectralIndex, LogarithmicSI, ReferenceFrequency='1e9', MajorAxis, MinorAxis, Orientation\n"


@pytest.mark.parametrize(
    ("row", "match"),
    [
        ("s0,POINT,0:0:0,0.0.0,1,[-0.7],true,0,,,", "reference frequency"),
        ("s0,POINT,0:0:0,0.0.0,1,[-0.7],true,nan,,,", "reference frequency"),
        ("s0,GAUSSIAN,0:0:0,0.0.0,1,[],true,1e9,-10,5,0", "emaj"),
        ("s0,GAUSSIAN,0:0:0,0.0.0,1,[],true,1e9,10,nan,0", "emin"),
    ],
)
def test_wsclean_refuses_bad_freq0_and_axes(row, match):
    with pytest.raises(ValueError, match=match):
        sky.loads_wsclean(WS + row + "\n")


def test_wsclean_keeps_good_rows_and_freq0_without_spectrum():
    out = sky.loads_wsclean(WS + "s0,POINT,0:0:0,0.0.0,1,[],true,0,,,\n")
    assert out[0].freq0 == 0.0 and not out[0].spi


@pytest.mark.parametrize(
    ("line", "match"),
    [
        ("s0 0 0 0 0 0 0 1 -0.7 0", "reference frequency"),
        ("s0 0 0 0 0 0 0 1 -0.7 -1e9", "reference frequency"),
    ],
)
def test_lsm_refuses_spectrum_without_positive_freq0(line, match):
    columns = {k: i for i, k in enumerate(
        ["name", "ra_h", "ra_m", "ra_s", "dec_d", "dec_m", "dec_s", "i", "spi", "freq0"])}  # fmt: skip
    with pytest.raises(ValueError, match=match):
        sky.parse_line(line, columns)


def test_lsm_refuses_negative_axis():
    columns = {k: i for i, k in enumerate(["name", "ra_h", "ra_m", "ra_s", "dec_d", "dec_m", "dec_s", "i", "emaj_s", "emin_s"])}  # fmt: skip
    with pytest.raises(ValueError, match="emaj"):
        sky.parse_line("s0 0 0 0 0 0 0 1 -3 2", columns)
