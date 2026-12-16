# SPDX-License-Identifier: MIT
"""Issue #546: `rang-core ingest` writes SIGMA and SIGMA_SPECTRUM as +inf
where the weight is zero (mvftoms' `weight ** -0.5`). Kept on purpose
(research/zero-weight-sigma-546.md): +inf is the only one of the values in
use (+inf, 0, -1) that CASA's initweights(wtmode="sigma") turns back into a
zero weight, and every rang reader of SIGMA gives it weight 0."""

import numpy as np
import pytest
from rang import applycal, cal_gain, core_ms, meerkat
from rang.core_cli import main

SIGMAS = np.array([np.inf, 0.0, -1.0, np.nan, 0.5], np.float32)
WANT = np.array([0, 0, 0, 0, 4], np.float32)


def test_rang_readers_give_nonpositive_or_infinite_sigma_zero_weight():
    shape = (1, 2, 5)  # rows, channels, correlations
    sigma = SIGMAS[None, :]
    w = cal_gain.sigma_weights(sigma, shape)
    assert np.array_equal(w, np.broadcast_to(WANT, shape))
    with np.errstate(invalid="raise", divide="raise", over="raise"):
        row, _ = applycal._reset_weights(sigma, None, 2, False)
        _, spectrum = applycal._reset_weights(
            None, np.repeat(sigma[:, None], 2, 1), 2, True
        )
    assert np.array_equal(row, WANT[None, :])
    assert np.array_equal(spectrum, np.broadcast_to(WANT, shape))


@pytest.mark.parametrize("extra", [[], ["--chanbin", "4"]])
def test_ingest_zero_weight_sigma(tmp_path, monkeypatch, extra):
    pytest.importorskip("katdal", reason="needs the [meerkat] extra")
    archive = meerkat.write_synthetic_mvf(
        tmp_path / "mvf", n_ants=4, n_dumps=12, n_chans=24, dump_chunk=4, chan_chunk=8
    )
    chunks = meerkat.MvfLoader.iter_chunks

    def zeroed(self, dumps=None):
        for chunk in chunks(self, dumps=dumps):
            ws = chunk["WEIGHT_SPECTRUM"]
            ws[0] = 0.0  # a whole row
            ws[1, :4] = 0.0  # one chanbin-4 bin, all correlations
            ws[2, :, 1:3] = 0.0  # the cross hands
            yield chunk

    monkeypatch.setattr(meerkat.MvfLoader, "iter_chunks", zeroed)
    out = tmp_path / "x.ms"
    main(["ingest", archive["rdb"], str(out), "--quack", "0", *extra])
    with core_ms.open_table(str(out)) as t:
        ws, ss, w, s = (
            t.getcol(c)
            for c in ("WEIGHT_SPECTRUM", "SIGMA_SPECTRUM", "WEIGHT", "SIGMA")
        )
    assert (ws == 0).any() and (w == 0).any()
    assert np.all(np.isinf(ss[ws == 0])) and np.all(np.isfinite(ss[ws > 0]))
    if extra:  # rang-core split's rule: SIGMA 0 where the row weight is 0
        assert np.all(s[w == 0] == 0)
    else:  # mvftoms': the channel mean's weight ** -0.5
        assert np.all(np.isinf(s[w == 0]))
    assert np.all(np.isfinite(s[w > 0]) & (s[w > 0] > 0))
    sigma_w = cal_gain.sigma_weights(ss, ss.shape)
    assert np.array_equal(sigma_w == 0, ws == 0)
