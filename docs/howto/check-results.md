# Check the results

What a run records, how to read it, and how to compare it with the tools you
already trust.

## What was run

- `<run>/state.json`: per stage, its status, wall time, the SHA-256 of the
  configuration sections it depends on, and the flag version saved before it
  wrote.
- `<run>/<stage>/summary.json`: what the stage did, with the hashes of the
  flags, solutions and images written and the tables and settings behind
  each written column; the image stage's holds the exact `gemclean` command.
- `<run>/receipts/*.rang-receipt.json` (schema `rang.receipt`, version 5): the
  command, inputs, environment with every `RANG_*` variable, the commit
  (null outside a source checkout), and the MS identified by its file sizes
  and mtimes. A pipeline command's receipt also names the stage `attempts`
  it ran and the receipt each one `supersedes`; `<run>/receipts/index.json`
  names the one receipt that counts for each stage, so a resumed run reads
  as an uninterrupted one (issue #280). `rang-core watch` and the MCP
  `run_status` show it.
- `<run>/image/<field>/image-report.json` and `gemclean.log`: GeMClean's own
  record: its argv, the column and field imaged, and per channel and
  polarisation the weight sum, visibilities and rows gridded, components and
  major cycles.

Keep the configuration, `state.json` and the receipts with the images; they
are what makes the run reproducible.

## Flags

```sh
rang-core flagdata my.ms mode=summary
```

prints CASA's flagdata summary as JSON (`total` and `flagged` cells, and the
same per antenna, field, scan, spectral window and correlation) and writes
nothing. It reads FLAG in chunks of rows, so it fits in memory on a
4k-channel MeerKAT MS. The same in Python, a chunk at a time (FLAG of a whole
MeerKAT MS is tens of GB):

```python
from rang import core_ms

flagged = total = 0
with core_ms.open_table("my.ms") as t:
    for start in range(0, t.nrows, 10_000):
        flag = t.getcol("FLAG", start, min(10_000, t.nrows - start))
        flagged += int(flag.sum())
        total += flag.size
print(f"flagged {flagged / total:.3f}")
```

Compare with `rang_original` through `rang.formats.flagversions.load(ms, name,
startrow, nrow)` to see what each stage added ({doc}`flag`).

## Calibration tables

They are CASA tables: open them in CASA (`plotms`, `tb`), or summarise them
without CASA:

```sh
rang-core formats check my.ms.rang-run/calibrate/G
```

`rang.formats.caltable` reads them into arrays with CASA's VisCal semantics.
Solutions agree with CASA's and QuartiCal's on their gating sets within the
tolerances of {gh}`research/c2e-calibrate.md` and
{gh}`research/c6w-polwire.md`; the known differences are on {doc}`../limits`.

## Images

The FITS files carry WSClean's names, axes and beam cards (`BMAJ`, `BMIN`,
`BPA`) and open in CARTA, DS9 or astropy. Measure on the files:

- **Residual rms against thermal.** The radiometer equation gives the thermal
  noise ({doc}`../tutorials/notebooks/i1-radio-sky`). On the real ESO 137-006
  pilot the residual floor is 40–60 × thermal in every imager tried,
  WSClean included, for a reason not found ({gh}`research/clean-overview.md`).
- **Flux of known sources** against a catalogue or a calibrator model.
- **Against WSClean.** Image the same MS and column with WSClean 3.7 and the
  same options (`gemclean` takes WSClean's spelling). Dirty images and PSFs
  agree within 4e-7 of the peak on the gating sets
  ({gh}`research/g9-stokes.md`, {gh}`research/g4-masks.md`); the restoring
  beam follows WSClean 3.7's fit ({gh}`research/g7-defaults.md`).

## Against CARACal

Two comparisons with CARACal on the same data have reported:

- **The whole chain (task E3).** CARACal's shipped MeerKAT strategy on E2-B
  (LUNO, full polarisation): CARACal 6,926 s against rang 6,195 s (branch
  `e3-caracal`; {doc}`../limits`). E2-A (ESO 137-006) has no recorded result.
- **Self-calibration (issue #65).** rang's selfcal against CARACal's sequence
  (WSClean 3.7 and QuartiCal 0.2.7) on a cut of one MeerKAT block. With #65's
  first settings rang's image read low on source flux (Q3 1.0375, a loss);
  with CARACal's madmax flags (`selfcal.solver_flags: quartical`) and
  WSClean's `-padding 1.3` it gave CARACal's final image: Q3 1.0001, Q2
  0.9997, Q1 1.0002 over 23 sources ({gh}`research/flux-gap-65-repeat.md`).
  Selfcal took 2,196 s against CARACal's 2,712 s on that cut (a cut timing on
  a shared host; {gh}`research/STATE.md`).

The comparison of the whole chain on more blocks is in progress (issue #430).
For your own data, run your usual pipeline beside rang and compare the
products above; report a difference with the command, configuration, receipt
and the numbers ({doc}`../contributing`, "Reporting an issue").
