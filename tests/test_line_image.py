# SPDX-License-Identifier: MIT
"""Step L8 (#208, #210): `rang-core line image`: a cube made in channel
batches equals one-channel gemclean runs byte for byte, and a mask cube
gives each channel the one-channel run with its own plane."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from rang import core_cli, core_ms_write, line_image

fits = pytest.importorskip("astropy.io.fits")
pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("g8", ROOT / "tests/test_g8_gemclean.py")
g8 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g8)
OPTS = [
    "-size", "64", "64", "-scale", "8asec", "-weight", "briggs", "0",
    "-niter", "50", "-gain", "0.1", "-mgain", "0.8", "-auto-threshold", "0.5",
    "-data-column", "DATA", "-no-update-model-required", "-j", "1",
]  # fmt: skip


def one_channel(ms, name, c, extra=()):
    done = subprocess.run(
        [sys.executable, "-m", "rang.gemclean", "-name", str(name),
         "-channel-range", str(c), str(c + 1), *OPTS, *map(str, extra), str(ms)],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]


def test_batches_equal_one_channel_runs(tmp_path):
    ms = g8.tiny_ms(tmp_path / "x.ms")
    out = line_image.run(ms, tmp_path / "cube" / "c", OPTS, channels=(1, 6), batch=2)
    assert out["planes"] == 5 and out["batches"] == 3
    for k, c in enumerate(range(1, 6)):
        one_channel(ms, tmp_path / f"s{c}", c)
        for kind in line_image.KINDS:
            got = fits.getdata(tmp_path / "cube" / f"c-{k:04d}-{kind}.fits")
            want = fits.getdata(tmp_path / f"s{c}-{kind}.fits")
            assert got.tobytes() == want.tobytes(), (c, kind)
    assert not list((tmp_path / "cube").glob("*MFS*"))
    assert not list((tmp_path / "cube").glob("rang-line-image-*"))


def test_a_mask_cube_gives_each_channel_its_plane(tmp_path):
    ms = g8.tiny_ms(tmp_path / "x.ms")
    h = fits.Header()
    h["CTYPE3"], h["CRVAL3"], h["CDELT3"], h["CRPIX3"] = "FREQ", 1.28e9, 2e5, 1.0
    mask = np.zeros((3, 64, 64), np.float32)
    mask[0, 30:34, 30:34] = 1  # the source at the centre
    mask[1, 0:4, 0:4] = 1  # a corner: nothing cleaned there
    mask[2, 28:36, 28:36] = 1
    fits.PrimaryHDU(mask, h).writeto(tmp_path / "m.fits")
    line_image.run(ms, tmp_path / "c", OPTS, channels=(2, 5), batch=8,
                   mask=tmp_path / "m.fits")  # fmt: skip
    for k, c in enumerate(range(2, 5)):
        plane = tmp_path / f"p{k}.fits"
        line_image._write_plane(h, mask[k], plane)
        one_channel(ms, tmp_path / f"s{c}", c, ["-fits-mask", plane])
        for kind in ("model", "residual", "image"):
            got = fits.getdata(tmp_path / f"c-{k:04d}-{kind}.fits")
            want = fits.getdata(tmp_path / f"s{c}-{kind}.fits")
            assert got.tobytes() == want.tobytes(), (c, kind)
    model = np.squeeze(fits.getdata(tmp_path / "c-0001-model.fits"))
    assert np.count_nonzero(model[4:, 4:]) == 0  # cleaned only in its corner
    with pytest.raises(line_image.LineImageError, match="one mask plane per channel"):
        line_image.run(
            ms, tmp_path / "d", OPTS, channels=(0, 4), mask=tmp_path / "m.fits"
        )


def test_refusals_and_command_line(tmp_path):
    ms = g8.tiny_ms(tmp_path / "x.ms")
    with pytest.raises(line_image.LineImageError, match="set by line image"):
        line_image.run(ms, tmp_path / "c", [*OPTS, "-channels-out", "2"])
    with pytest.raises(line_image.LineImageError, match="the MS has 0~7"):
        line_image.run(ms, tmp_path / "c", OPTS, channels=(4, 9))
    out = core_cli.dispatch(
        ["line", "image", str(ms), "--name", str(tmp_path / "k"), "--channels", "6~7",
         "--", *OPTS]
    )  # fmt: skip
    assert out["planes"] == 2
    assert (tmp_path / "k-0001-image.fits").is_file()


def test_a_channel_without_weighted_visibilities_gets_empty_planes(tmp_path):
    """Gate L-1 row L8 (#208): gemclean refuses a batch with an output
    channel that has no weighted visibilities; `line image` writes that
    channel's planes empty, as WSClean does, and the others are the
    one-channel runs byte for byte."""
    from rang import core_ms_write as cmw
    from rang import line_cube

    ms = g8.tiny_ms(tmp_path / "x.ms")
    with cmw.open_table(ms, readonly=False) as t:
        flag = t.getcol("FLAG")
        flag[:, 3] = True  # channel 3: every row flagged
        flag[:, 5] = True
        t.putcol("FLAG", flag)
    out = line_image.run(ms, tmp_path / "c", OPTS, channels=(1, 7), batch=4)
    assert out["empty"] == [2, 4] and out["planes"] == 6
    for k, c in enumerate(range(1, 7)):
        for kind in line_image.KINDS:
            got = tmp_path / f"c-{k:04d}-{kind}.fits"
            if c in (3, 5):
                assert not np.any(fits.getdata(got)), (c, kind)
                h = fits.getheader(got)
                assert "BMAJ" not in h
                assert h.get("WSCNVIS", 0) == 0
                continue
            one_channel(ms, tmp_path / f"s{c}", c)
            want = tmp_path / f"s{c}-{kind}.fits"
            assert fits.getdata(got).tobytes() == fits.getdata(want).tobytes()
    # The empty planes sit at their own frequencies: the cube stacks them.
    files = line_cube.channel_files(tmp_path / "c", "image")
    done = line_cube.assemble(files, tmp_path / "cube.fits")
    assert done["blanked"] == [2, 4]
    # A batch with no weight in any channel goes channel by channel.
    with cmw.open_table(ms, readonly=False) as t:
        flag[:, 0:3] = True
        t.putcol("FLAG", flag)
    out = line_image.run(ms, tmp_path / "e", OPTS, channels=(0, 5), batch=3)
    assert out["empty"] == [0, 1, 2, 3]
    assert np.any(fits.getdata(tmp_path / "e-0004-dirty.fits"))
    # Every channel empty: refused.
    with cmw.open_table(ms, readonly=False) as t:
        t.putcol("FLAG", np.ones_like(flag))
    with pytest.raises(line_image.LineImageError, match="no channel has weighted"):
        line_image.run(ms, tmp_path / "d", OPTS, channels=(0, 2), batch=2)
