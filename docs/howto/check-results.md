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
- `<run>/selfcal/summary.json` gives, for each round's image and the final one, a `quality` record
  (issue #120). It holds the residual's robust rms over the whole image, inside a quarter of the
  image's side and outside 0.4 of it, the peak and peak over rms, and the model's total and negative
  flux. It also holds the solve's gain phase rms per antenna (median, maximum, worst antenna), the
  amplitude rms, the flagged fraction and the clipped count. These numbers are a report only: they
  change no image.
- `<run>/image/<field>/image-report.json` and `gemclean.log`: GeMClean's own
  record: its argv, the column and field imaged, and per channel and
  polarisation the weight sum, visibilities and rows gridded, components and
  major cycles.

Keep the configuration, `state.json` and the receipts with the images; they
are what makes the run reproducible.

## One page for a run

```sh
rang-core report my.ms            # or the run directory
```

writes `<run>/report/report.json` and `report.html` (issue #342). The page is static and has no
scripts, so it opens from disk or as a mail attachment. It holds:

- each stage's status, attempts and time, and the wall time and peak memory of the command that
  last ran it;
- the flag fractions before and after each flag-writing stage and per field and scan;
- from the MS now: the cross-correlation flag fraction per field, antenna, channel and baseline
  length, read in row chunks (`--no-ms` skips the read);
- per calibration table, the flagged fraction and, per antenna, the median amplitude and phase (K:
  the delays in ns), with amplitude against time and a bandpass's amplitude against frequency; per
  gain store, the same from the gains' diagonal;
- per image (`*-image.fits` under the run), the rms (1.4826 x MAD of the residual, or of the
  image), peak, dynamic range, deepest negative, beam and the model's total flux;
- each selfcal round's term and the numbers of its solve record.

`--out DIR` writes elsewhere. `run` does not write it yet.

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
- **Astrometry and flux scale against the surveys** (issue #394):

  ```console
  $ rang-core qa run-image.fits --residual run-residual.fits \
      --racs racs.csv --nvss nvss.tsv --sumss sumss.tsv
  RACS-low: 412 of 530 matched; offset RA +0.31" Dec -0.12"; flux ratio 0.982
  ```

  - **Sources.** rang finds them itself: islands above 3 rms that peak above 5 rms, PyBDSF's defaults. The
    position is the flux-weighted centroid, and the flux is the island's sum over the beam area. Alternatively,
    `--sources` reads a PyBDSF source list.
  - **Catalogue files.** Give each survey's catalogue as a file: a VizieR export (TSV, CSV, FITS or VOTable;
    NVSS VIII/65, SUMSS VIII/81B) or a CASDA one (RACS). rang-core does not fetch them.
  - **Matching.** Each catalogue source in the image is matched to its nearest image source within `--radius`
    (10″), one to one.
  - **Output.** The command writes `<image>.qa.json`. For each survey it holds the offsets (image minus
    catalogue) and the flux ratios, with the catalogue's flux scaled to the image frequency by `--alpha` (−0.7).
    It also holds the rms and the dynamic range. A receipt, `<image>.qa.rang-receipt.json`, keeps the same
    numbers without the per-match list. The MCP server's `qa` tool returns the record without writing a file.
  - **Not compared yet.** The comparison with aimfast and PyBDSF on real fields is still to come.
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
