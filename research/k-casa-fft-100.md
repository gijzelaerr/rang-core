# K with CASA's FFT estimator (issue #100)

Status 2026-12-14: **built and checked against CASA on A1 small; off by
default.** A K term with `estimator: casa` writes CASA's K table. Without the
key, K is rang's `delay_and_offset` fit as before (same stage hash).

## What it does

`rang.cal_kfft`, called by `rang.cal_delay.solve(kind="casa")`:

- per interval, delay bin and hand, for each antenna `a` with an unflagged
  baseline to the first refant `r`: the data divided by the model per cell,
  the weight multiplied by `|M|^2` (a cell whose model is 0 keeps its datum
  and weight), `V_(a, r)` (conjugated where `r` is the first antenna), and
  per channel `S = sum w V / sum w` over the interval's rows;
- `S` zero-padded to 8 nchan points and Fourier transformed; the first
  maximum of `|FFT|` in centred order, refined by a parabola through it and
  its neighbours; `tau_a - tau_r = (k - n/2) / n / dnu`;
- no Gauss-Newton step and no offset; `r` is unflagged at 0 when any
  antenna has data, and an interval where `r` has no data is flagged whole
  (CASA's K: no flex or strict fallback, `refantmode` and `k_zero_start` not
  used);
- PARAMERR is rang's least-squares phase-slope error of `S` (CASA writes
  0).

The same FFT and parabola as the KCROSS port (`core/src/cal/crosshand.rs`
`fft_peak_delay`), written in NumPy from the description in
[c2b-delay.md](c2b-delay.md) section 1 and
[uhf-3b-diag.md](uhf-3b-diag.md) section 1; no CASA code was read for it.

## Against CASA 6.7.6.14

`gaincal(vis, field='J1939-6342', gaintype='K', refant=..., minsnr=3,
minblperant=4)` from PyPI casatools/casatasks 6.7.6.14 (the O-CASA lock,
`tools/oracles/casa/requirements.lock`) in a cloud container, unit model in
both arms, against `rang-core run` with the configurations in
[results/k-casa-fft-100/](results/k-casa-fft-100/) (`casa_k.py`,
`compare.py`):

| Case | Rows | Flags | max abs(dtau) | max abs(dTIME) |
| --- | --- | --- | --- | --- |
| A1 small, solint inf, refant m000, no flags | 32 | equal (0, 0) | 2.4e-6 ns | 1.2e-5 s |
| A1 small after the flag stage (tricolour:default), m020's rows flagged in four integrations, a 10-channel block of m003 flagged in five, solint int, refant m020 | 192 | equal (24, 24) | 2.9e-6 ns | 6.7e-6 s |

The delays agree to float32 rounding of FPARAM; the four intervals without
the refant are flagged whole on both sides. The issue's tolerance (0.01 /
0.03 ns, the 3b K row) is met by four orders of magnitude on these cases.

## Not done

- The 3b K row on UHF D's tables (the issue's validation on real data):
  needs D's MS on nash. Predicted to meet it (uhf-3b-diag.md section 1).
- Several spectral windows and `combine='spw'`: one window only, as rang's K.
- Truth: E2-A puts CASA's estimator further from simulated truth than rang's
  ([e2a-3b-k.md](e2a-3b-k.md)), so this stays a parity option, not a default.
