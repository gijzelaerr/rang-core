# Image your MeerKAT Measurement Set

From an L-band MS with linear feeds to FITS images, through `snel run`.
Every key is listed by `snel config defaults` and on {doc}`../cli`.

## 1. Before anything is written

- **Work on a copy** unless you mean to write into the original. Before its
  first write snelkat saves FLAG as the CASA flag version `snel_original`,
  but no visibility column is backed up. CORRECTED_DATA and MODEL_DATA are
  overwritten.
- **Supported data:** MeerKAT linear feeds (XX, XY, YX, YY); L band is
  validated. UHF and S band run with one warning that names the band and its
  gate note, and are not validated: the gate rows they miss are on
  {doc}`../limits` ({gh}`research/uhf-gate.md`, {gh}`research/sband-gate.md`).
  Circular feeds are refused with exit 2 before anything is written; other
  telescopes run with a warning, untested ({gh}`research/meerkat-scope.md`,
  {gh}`research/w4-unsupported.md`).
- **MVFv4 archives** are read by `snel.meerkat` (the `meerkat` extra) into
  arrays, not into an MS; the chain itself takes a Measurement Set
  ({gh}`research/mk1-katdal.md`).

## 2. Write the configuration

```sh
snel config defaults > config.yaml
```

Set at least:

```yaml
fields:                       # FIELD names or ids by role
  fcal: [J1939-6342]          # flux calibrator; bpcal defaults to it
  gcal: [J1833-2103]          # gain calibrator(s)
  xcal: [J1331+3030]          # polarisation-angle calibrator (full polarisation only)
  target: [MY-TARGET]
flag:
  strategy: caracal:calibrator_firstpass   # or a path relative to config.yaml
image:
  size: [4096, 4096]          # required, even
  scale: 1.5asec              # required, with a unit (a third of the beam or finer)
```

The default `run.stages` is `[flag, calibrate, apply, image]`, a 1GC image
(issue #362). Add `selfcal` to self-calibrate; use `[image]` for data that are
already calibrated (then `image.column: auto` takes CORRECTED_DATA only after
this run's `apply`, otherwise DATA, so set `image.column: CORRECTED_DATA`).

The calibration sections are the bulk of the file: {doc}`calibrate` gives
CARACal's 1GC chain and its full-polarisation chain as snelkat configurations.
{gh}`examples/ms-to-image/config.yaml` (Stokes I, the quickstart) and
{gh}`research/results/e2-acceptance-scripts/e2b.yaml` (full polarisation, the
frozen E2-B configuration on LUNO) are complete files to start from.

## 3. Check it against the MS

```sh
snel config check config.yaml my.ms
snel config check config.yaml my.ms --all    # for every stage, not only run.stages
```

It validates the whole file and resolves every field against the MS, reports
every problem at once and exits 2 if there is one. A refusal names the reason;
it means the feature is not implemented, so do not work around it.

Without the MS it still refuses a strategy (`flag.strategy`, an A term's
`strategy`), sky model (`calibrate.model.lsm`) or FITS mask (`image.fits_mask`,
a selfcal `cleanmask_method` path) that does not exist, and a strategy with a
step the flagger cannot run (an unknown task, an unused or bad keyword), naming
the step. Relative paths are relative to the configuration file. With the MS
it also refuses a reference antenna (`calibrate.refant`, a term's `refant`,
`selfcal.refant`) that is not in the ANTENNA table: a name must be one of the
antenna names, a number an antenna index.

## 4. Run

```sh
snel run config.yaml my.ms
```

| Option | Effect |
| --- | --- |
| `--run-dir DIR` | state and outputs in `DIR` instead of `<ms>.snel-run` |
| `--force STAGE` | rerun a finished stage (repeatable; `all` for every stage); a forced `flag` first restores the flags saved before its earlier attempt |
| `--keep-stale-code` | keep a finished stage that a later release would rerun (below) |
| `snel --no-receipt run ...` | write no receipt (a global option, before the command) |

A rerun skips every finished stage whose configuration hash is unchanged,
reruns a failed or interrupted one, and refuses a stage whose configuration
changed until you `--force` it. It refuses in the same way a stage whose input
files changed since it ran: the strategy, the sky model and the FITS masks are
recorded by SHA-256 in `state.json` (by size and modification time above
1 GiB), so editing a file in place is not ignored. A stage finished before
v0.7.0 has no record; it takes the files as they are when the run resumes
(the flag stage compares its recorded strategy digest first).

Each stage also records the code that made it (snelkat version, `git
describe` of a checkout, the extension's SHA-256). Resuming with other code
prints a warning and keeps the stage unless a release between the two
versions changed that stage's outputs. In that case the stage is stale and
runs again, along with all later stages. The CHANGELOG lists these changes.

| Release | Stages that run again |
| --- | --- |
| 0.5.0 | calibrate, image, selfcal |
| 0.6.0 | image, selfcal |
| 0.7.0 | calibrate, apply, image, selfcal |
| 0.8.0 | calibrate, apply with a `nearest` gainfield, line with `line.imcontsub`, and image, selfcal or line cubes using fast Högbom loops explicitly or by default. Image and selfcal also rerun for an automatic mask without an automatic threshold, including options in `extra_args`. |

`--keep-stale-code` keeps stages made by older code. Changes to configuration
or input files still require `--force`. Releases up to 0.6.0 recorded no version. A stage without
one counts as made by 0.6.0 or earlier. The single stages (`snel flag`, `calibrate`, `apply`,
`image`, `selfcal`) take the same arguments.

**Threads and memory.** `data.memory_limit_gb` (8 GiB by default) bounds what
flag, calibrate and apply hold; they read in chunks within it. `auto` takes
the smallest of the heavy-lock booking, the cgroup limit, the Slurm job's
memory and 80 % of the memory available, and the run logs which; results do
not depend on it. `data.processes: auto` runs the chunk tasks of flag, the complex
solve and apply in one process per 4 booked cores (and per 2 GiB).
`RAYON_NUM_THREADS` sets the core's threads, `image.threads` GeMClean's;
`image.threads` and `data.threads` left null follow `RAYON_NUM_THREADS`, and
with it unset every core is used. On a host shared with other heavy jobs, run
under `tools/heavy_lock.py` from a checkout ({doc}`../contributing`):
`heavy_lock.py run --slots N` sets `RAYON_NUM_THREADS`, `OMP_NUM_THREADS`,
`MKL_NUM_THREADS` and `OPENBLAS_NUM_THREADS` to N where the environment leaves
them unset (an exclusive run gets what the lock books, the host's cores), so
the defaults stay within the booking. An explicit `image.threads` above N
still runs, with a warning at start, and `heavy_lock.py status` marks the hold
CPU OVER.

## 5. What it writes

In the MS: FLAG, CORRECTED_DATA, MODEL_DATA (calibrator models; target model
only with `image.write_model: true` or in selfcal). Beside it,
`<ms>.flagversions/`. In `<ms>.snel-run/`:

| Path | Contents |
| --- | --- |
| `state.json`, the resolved configuration | per stage: status, wall time, configuration hash, input file digests, code version, flag version saved |
| `<stage>/summary.json` | what the stage did and the SHA-256 of what it wrote |
| `calibrate/<name>/` | one CASA calibration table per term, named by `name` |
| `image/<field>/` | `image-image.fits` (restored), `-model`, `-residual`, `-dirty`, `-psf`, `image-report.json`, `gemclean.log` |
| `receipts/` | one `snel.receipt` per command, and `index.json`: the receipt that counts per stage |

The image stage's `summary.json` records the exact `gemclean` command line.

## 6. Or image directly with gemclean

`gemclean` takes WSClean-style options ({doc}`../cli`, end of page):

```sh
gemclean -name out/img -size 4096 4096 -scale 1.5asec -weight briggs 0 \
    -niter 100000 -auto-threshold 3 -no-update-model-required my.ms
```

By default it images CORRECTED_DATA when present, else DATA, and writes the
model column after imaging, as WSClean does; `-no-update-model-required`
leaves the MS untouched. It refuses `-model-column DATA` and the column being
imaged. Multiscale (`-multiscale`), masks (`-auto-mask`, `-fits-mask`),
Stokes (`-pol IQUV`, `-join-polarizations`) and channels (`-channels-out`,
`-join-channels`) follow WSClean 3.7; the refused options are on
{doc}`../limits`.

With `-mgain` or `-minor-to-threshold` as the stopping rule, Högbom CLEAN
now selects candidate pixels at the start of each minor loop and allows up
to 12 major cycles after making an automatic mask. To search all allowed
pixels and restore the two-cycle limit, pass `-no-fast-subminor`. An explicit
`-auto-mask-nmiter` overrides either limit. Multiscale keeps its own loop
and two-cycle default.

For `snel image` and selfcal, set `image.fast_subminor: false` to opt out.
The default `null` follows the stopping rule. With `image.mgain: null` and
no rule in `extra_args`, the measured rule still applies. Options in
`extra_args` come last, so a switch there overrides `image.fast_subminor`.
Line cubes supply
`-mgain` by default and take `line.cube.extra_args: [-no-fast-subminor]`
to opt out.

Next: {doc}`check-results`.
