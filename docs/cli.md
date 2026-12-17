# Command line

`rang-core` (also `python -m rang.core_cli`) has two parts.

**Your own Measurement Set** ({gh}`research/w2-commands.md`):
`rang-core flag | calibrate | apply | image | selfcal | run CONFIG MS`. One
YAML configuration (schema `rang-config`, version 1; every key and default
is listed under `config` below) drives every stage. The commands validate
the whole configuration first and refuse what is not implemented yet
(`rang-core config check --all CONFIG` checks the configuration for every stage). Today `flag` runs the Tricolour port and
writes FLAG, `calibrate` writes calibrator models (setjy, manual, lsm) to
MODEL_DATA and either solves the `complex` term into a QuartiCal gain store
or runs CARACal's K, G, B, A and F terms in order into CASA tables, its A
steps flagging the corrected calibrators ({gh}`research/c2e-calibrate.md`),
then the polcal section's Gpol, KCROSS, Xf and Df
({gh}`research/c6w-polwire.md`), `apply` applies those solutions to
CORRECTED_DATA, with the parallactic angle when `apply.parang` is set, and `image` runs
`gemclean`; `selfcal` runs CARACal's self-calibration rounds (image, model
into MODEL_DATA, an Sp, Sa or Sd solve, apply; {gh}`research/c5-selfcal.md`).
State and outputs go into a run directory (default `<ms>.rang-run`):
`rang-core run` skips finished stages and resumes at a failed one. Before
the first write to an MS its flags are saved as the CASA flag version
`rang_original`, and before each stage writes flags as
`rang_<stage>_<UTC time>` (the MODEL_DATA that image and selfcal write
leaves FLAG alone and saves none).
The Stimela2 recipe `recipes/rang-chain.yaml` runs `flag`, `calibrate`,
`apply` and `image` in order, each as the command above
(`stimela run recipes/rang-chain.yaml config=config.yaml ms=my.ms`; the cabs
are in `recipes/rang-cabs.yaml`, {gh}`research/w5-stimela.md`), and so does
the Stimela Ninja recipe `recipes/rang_ninja.py` ({doc}`howto/stimela`). The tutorial
{doc}`tutorials/notebooks/00-ms-to-image` runs `rang-core run` and `gemclean`
on a simulated MS and explains each section of the configuration and each
output ({gh}`examples/ms-to-image/config.yaml`).

**The research chains:** `rang-core research STAGE VERB ARGS...`
({gh}`research/p9-cli.md`). Each stage has `run` (the driver), `compare`
(one comparator engine: the verdict and counts against an archive) and
`archive` (a versioned `rang.archive` file). Most stages replay a frozen
campaign and need its archived inputs under `outputs/`; the stage help and
the linked reports say which. The research recipes `recipes/core-*.yaml`
(Stimela2, each marked `# rang-recipe: research`) call the same functions;
they replay frozen campaigns and are not recipes for your own MS.

**CASA's tasks** ({gh}`research/v8-open-casa.md`): `rang-core listobs MS`
summarises a Measurement Set as CASA's `listobs` does, read-only, as text or
`--json` ({gh}`research/v8a-listobs.md`); `rang.tasks.listobs(vis=...)` is
the same in Python under CASA's keyword names. {doc}`casa-users` maps CASA's
tasks to rang's. `rang-core flagversions MS list | save | restore | delete`
is CASA's `flagmanager` on an MS or an MSv4 store.

**Time series** ({gh}`research/ts-p1.md`): `rang-core lightcurve MS
--position NAME=RA,DEC --out DIR` gives light curves at given positions from
the residual (data column minus MODEL_DATA) after `rang-core run`, one point
per integration by default: the exact DFT flux, the nearest pixel of the
snapshot dirty image and its robust rms. It reads the MS only.

**Spectral line** ({gh}`research/spectral-line-scope.md`,
{gh}`research/l1-line-gate.md`): `rang-core line subtract MS` subtracts
MODEL_DATA from CORRECTED_DATA once (a column keyword refuses a second
subtraction; `--add` puts the model back); `rang-core line uvcontsub MS
--exclude SEL` subtracts a polynomial continuum fitted per row and
correlation over the line-free channels, before the regrid as CARACal runs
it; `rang-core line regrid MS OUT --outframe BARY --nchan N --start F --width
W` writes a new MS Doppler-regridded per row to BARY or LSRK (nearest or
linear), as CASA `mstransform` regridms; `rang-core line doppler-factors MS
OUT` writes every row's frame factor for gemclean's `-doppler-factors` (each
visibility gridded at its own frame frequency, no resampled MS; equal to a
nearest regrid at the input width, issue #226); `rang-core line cube NAME` stacks
gemclean's per-channel files into one FITS cube with per-plane beams, and
`rang-core line imcontsub CUBE --mask MASK` subtracts contsub's per-pixel
B-spline continuum; `rang-core line qa CUBE --ms MS` writes the per-channel
rms against the predicted natural noise, flag fraction and continuum
residual; `rang-core line image MS --name NAME --batch K -- OPTIONS` makes
the cube with gemclean in channel batches (each channel as a one-channel
run, `--mask` a mask cube); `rang-core line mask CUBE` makes that mask by
smooth+clip (SoFiA-2's algorithm in Rust, CARACal's kernels) and `rang-core
line sofia CUBE --outdir DIR` runs an installed SoFiA-2 for the catalogue; `rang-core
line transfer-model MS --name NAME --channels-out N [--spectral-pol K]` predicts
the continuum model of the averaged selfcal copy into MODEL_DATA at the line
MS's native channels; `rang-core line caracal FILE` maps a CARACal line
section onto the `line` stage of `rang-core run`.

**Agents** ({doc}`mcp`): `rang-core mcp` serves `listobs`, `config check`,
run status, receipts and FITS statistics to an agent over the Model Context
Protocol (stdio, extra `rang-core[mcp]`); `--allow-write` adds `run` and
`gemclean`, each confirmed by a token and preceded by a flag-version backup.

`rang-core check` runs the full local checks on any platform. Every call
writes a receipt (schema `rang.receipt` version 6: the command, its inputs,
the environment with every recorded `RANG_*` variable, the versions of
NumPy, astropy, its IERS tables and the optional libraries the command
imported, the CPU model and the SIMD level each kernel family chose, the
working directory, and the commit, null outside a source checkout; a Measurement Set it modified is recorded by a
hash of its file sizes and mtimes; the stage summaries hash the flags, gain
solutions and images written, and name the tables and settings behind a
written column), unless `--no-receipt` is given: a research
stage beside its output as `<output>.<verb>.rang-receipt.json`, a command
on a Measurement Set in `<run>/receipts/`. The OpenBLAS, OpenMP, MKL and
XLA thread pools are capped at one thread where their variables are unset,
unless `--no-pin-threads` is given or `RANG_PIN_THREADS=0` is set;
`RAYON_NUM_THREADS` sets the core's own threads.

`gemclean`, the imager the `image` stage runs, is its own command with
WSClean-style options; its usage is at the end of this page
({gh}`research/gemclean.md`, {gh}`research/g8-wheel.md`).

This page is generated by `docs/gen_cli.py` from the help texts below and
checked against them by the test suite.

## Overview

```text
$ rang-core -h
usage: rang-core [--receipt PATH | --no-receipt] [--no-pin-threads] COMMAND ...

commands for a Measurement Set (each takes a config.yaml and an MS):
  flag            CONFIG MS: flag with the Tricolour port, writing FLAG (an MSv4 store too)
  calibrate       CONFIG MS: solve the calibration terms, writing tables (an MSv4 store too: complex terms)
  apply           CONFIG MS: apply the complex solutions, writing CORRECTED_DATA (an MSv4 store too)
  image           CONFIG MS: image with gemclean (an MSv4 store too, read only)
  selfcal         CONFIG MS: self-calibrate in rounds (image, model, solve, apply)
  run             CONFIG MS: the stages of run.stages in order, resuming

other commands:
  config          defaults | check CONFIG [MS] | from-caracal CARACAL.yml: the configuration schema
  example         ms-to-image DIR: write a worked example (data and configuration)
  ingest          SOURCE OUT.ms: a MeerKAT MVF archive into an MS, as mvftoms.py (needs [meerkat])
  sdp-cal         SOURCE MS OUT: SDP's K, B, G solutions as CASA tables for the MS (needs [meerkat])
  listobs         MS [--json] [--listfile PATH]: summarise an MS as CASA's listobs
  split           MS OUT [--field F] [--chanbin N] [--timebin S]: select and average into a new MS
  flagdata        MS [key=value ...]: CASA's flagdata modes, CASA's keywords
  flagversions    MS list | save NAME | restore NAME | delete NAME: as CASA's flagmanager
  weightversions  MS list | restore [NAME]: the weights saved before rang changed them
  mask            IMAGE [-o MASK] [-t SIGMA ...]: a clean mask from a restored image (breizorro)
  pbcor           IMAGE OUT [--beam katbeam|mauch]: divide a restored image by the primary beam
  mosaic          OUT IMAGE... [--beam katbeam|mauch]: a beam-squared-weighted linear mosaic
  line            VERB MS ...: spectral-line steps (rang-core line -h)
  lightcurve      MS --position RA,DEC --out DIR: residual snapshot light curves
  research        STAGE VERB ARGS...: the research chains (rang-core research -h)
  check           [--rust | --python | --all]: the full local checks, portable
  formats         check PATH | convert IN OUT: read and write the tools' formats
  mcp             [--allow-write] [--root DIR]: serve these tools to an agent (MCP, stdio)
  watch           PATH... [--once] [--json]: follow run or output directories, read-only
  report          RUN [--out DIR] [--no-ms]: report.json and a static report.html of a run
  replay          RECEIPT --into DIR [--input RECORDED=PATH] [--check]: rerun a receipt's command and compare its outputs
  qa              IMAGE [--racs F] [--nvss F] [--sumss F]: astrometry and flux scale against survey catalogues
  stability       K --out DIR [--amplitude A] -- GEMCLEAN ARGS: how far a clean moves under input changes far below the noise
  polfromgain     MS TABLE [--caltable OUT]: a calibrator's Q, U from a G table (CASA's polfromgain)
  spool           submit | status | stop SPOOL: spool workers, local or by Slurm or PBS
  dask            script CONFIG: the Dask executor's Slurm or PBS worker job script

`rang-core COMMAND -h` describes a command. `rang-core config defaults`
prints every configuration key with its default.
```

## `flag`

```text
$ rang-core flag -h
usage: rang-core flag [-h] [--run-dir RUN_DIR] [--force] [--keep-stale-code]
                      [--strict-inputs]
                      config ms

flag with the Tricolour port, writing FLAG (an MSv4 store too). Validates the
configuration for the stages it runs first. A finished stage is skipped, or
refused when its configuration or the contents of its input files (strategy,
sky model, masks) changed, unless forced. A failed or stale one runs again; a
finished one made by a version before a release that changed its outputs is
stale.

positional arguments:
  config             the configuration (rang-core config defaults)
  ms                 the Measurement Set, written in place (flag, calibrate,
                     apply, image and run: or an MSv4 store, those stages
                     only)

options:
  -h, --help         show this help message and exit
  --run-dir RUN_DIR  the run directory with state.json (default: <ms>.rang-run
                     beside the MS)
  --force            run the stage again if it finished
  --keep-stale-code  keep a finished stage made by a rang-core version before
                     a release that changed its outputs, instead of running it
                     again (issue #272)
  --strict-inputs    refuse, instead of warning, when the MS changed after the
                     last finished stage (a write outside rang-core; issue
                     #276)
```

## `calibrate`

```text
$ rang-core calibrate -h
usage: rang-core calibrate [-h] [--run-dir RUN_DIR] [--force]
                           [--keep-stale-code] [--strict-inputs]
                           config ms

solve the calibration terms, writing tables (an MSv4 store too: complex
terms). Validates the configuration for the stages it runs first. A finished
stage is skipped, or refused when its configuration or the contents of its
input files (strategy, sky model, masks) changed, unless forced. A failed or
stale one runs again; a finished one made by a version before a release that
changed its outputs is stale.

positional arguments:
  config             the configuration (rang-core config defaults)
  ms                 the Measurement Set, written in place (flag, calibrate,
                     apply, image and run: or an MSv4 store, those stages
                     only)

options:
  -h, --help         show this help message and exit
  --run-dir RUN_DIR  the run directory with state.json (default: <ms>.rang-run
                     beside the MS)
  --force            run the stage again if it finished
  --keep-stale-code  keep a finished stage made by a rang-core version before
                     a release that changed its outputs, instead of running it
                     again (issue #272)
  --strict-inputs    refuse, instead of warning, when the MS changed after the
                     last finished stage (a write outside rang-core; issue
                     #276)
```

## `apply`

```text
$ rang-core apply -h
usage: rang-core apply [-h] [--run-dir RUN_DIR] [--force] [--keep-stale-code]
                       [--strict-inputs]
                       config ms

apply the complex solutions, writing CORRECTED_DATA (an MSv4 store too).
Validates the configuration for the stages it runs first. A finished stage is
skipped, or refused when its configuration or the contents of its input files
(strategy, sky model, masks) changed, unless forced. A failed or stale one
runs again; a finished one made by a version before a release that changed its
outputs is stale.

positional arguments:
  config             the configuration (rang-core config defaults)
  ms                 the Measurement Set, written in place (flag, calibrate,
                     apply, image and run: or an MSv4 store, those stages
                     only)

options:
  -h, --help         show this help message and exit
  --run-dir RUN_DIR  the run directory with state.json (default: <ms>.rang-run
                     beside the MS)
  --force            run the stage again if it finished
  --keep-stale-code  keep a finished stage made by a rang-core version before
                     a release that changed its outputs, instead of running it
                     again (issue #272)
  --strict-inputs    refuse, instead of warning, when the MS changed after the
                     last finished stage (a write outside rang-core; issue
                     #276)
```

## `image`

```text
$ rang-core image -h
usage: rang-core image [-h] [--run-dir RUN_DIR] [--force] [--keep-stale-code]
                       [--strict-inputs]
                       config ms

image with gemclean (an MSv4 store too, read only). Validates the
configuration for the stages it runs first. A finished stage is skipped, or
refused when its configuration or the contents of its input files (strategy,
sky model, masks) changed, unless forced. A failed or stale one runs again; a
finished one made by a version before a release that changed its outputs is
stale.

positional arguments:
  config             the configuration (rang-core config defaults)
  ms                 the Measurement Set, written in place (flag, calibrate,
                     apply, image and run: or an MSv4 store, those stages
                     only)

options:
  -h, --help         show this help message and exit
  --run-dir RUN_DIR  the run directory with state.json (default: <ms>.rang-run
                     beside the MS)
  --force            run the stage again if it finished
  --keep-stale-code  keep a finished stage made by a rang-core version before
                     a release that changed its outputs, instead of running it
                     again (issue #272)
  --strict-inputs    refuse, instead of warning, when the MS changed after the
                     last finished stage (a write outside rang-core; issue
                     #276)
```

## `selfcal`

```text
$ rang-core selfcal -h
usage: rang-core selfcal [-h] [--run-dir RUN_DIR] [--force]
                         [--keep-stale-code] [--strict-inputs]
                         config ms

self-calibrate in rounds (image, model, solve, apply). Validates the
configuration for the stages it runs first. A finished stage is skipped, or
refused when its configuration or the contents of its input files (strategy,
sky model, masks) changed, unless forced. A failed or stale one runs again; a
finished one made by a version before a release that changed its outputs is
stale.

positional arguments:
  config             the configuration (rang-core config defaults)
  ms                 the Measurement Set, written in place (flag, calibrate,
                     apply, image and run: or an MSv4 store, those stages
                     only)

options:
  -h, --help         show this help message and exit
  --run-dir RUN_DIR  the run directory with state.json (default: <ms>.rang-run
                     beside the MS)
  --force            run the stage again if it finished
  --keep-stale-code  keep a finished stage made by a rang-core version before
                     a release that changed its outputs, instead of running it
                     again (issue #272)
  --strict-inputs    refuse, instead of warning, when the MS changed after the
                     last finished stage (a write outside rang-core; issue
                     #276)
```

## `run`

```text
$ rang-core run -h
usage: rang-core run [-h] [--run-dir RUN_DIR] [--force STAGE]
                     [--keep-stale-code] [--strict-inputs]
                     config ms

the stages of run.stages in order, resuming. Validates the configuration for
the stages it runs first. A finished stage is skipped, or refused when its
configuration or the contents of its input files (strategy, sky model, masks)
changed, unless forced. A failed or stale one runs again; a finished one made
by a version before a release that changed its outputs is stale.

positional arguments:
  config             the configuration (rang-core config defaults)
  ms                 the Measurement Set, written in place (flag, calibrate,
                     apply, image and run: or an MSv4 store, those stages
                     only)

options:
  -h, --help         show this help message and exit
  --run-dir RUN_DIR  the run directory with state.json (default: <ms>.rang-run
                     beside the MS)
  --force STAGE      run a finished stage of run.stages again (repeatable;
                     all: every stage of run.stages; average: write
                     average.out again)
  --keep-stale-code  keep a finished stage made by a rang-core version before
                     a release that changed its outputs, instead of running it
                     again (issue #272)
  --strict-inputs    refuse, instead of warning, when the MS changed after the
                     last finished stage (a write outside rang-core; issue
                     #276)
```

## `config`

```text
$ rang-core config -h
usage: rang-core config [-h] {defaults,from-caracal,check} ...

positional arguments:
  {defaults,from-caracal,check}
    defaults            print every key with its default and comment
    from-caracal        a configuration from a CARACal one (rang-core config
                        from-caracal -h)
    check               validate a configuration

options:
  -h, --help            show this help message and exit
```

The configuration, every key at its default:

```text
$ rang-core config defaults
# rang-core configuration, every key at its default.
# Required: flag.strategy (for flag), image.size and image.scale (for image).
schema: rang-config  # always rang-config
version: 1  # required: the schema version; this rang-core reads 1
fields:
  fcal: []  # flux calibrators: FIELD names or ids
  bpcal: []  # bandpass calibrators (empty: the fcal fields): FIELD names or ids
  gcal: []  # gain (secondary) calibrators: FIELD names or ids
  xcal: []  # polarisation-angle calibrators: FIELD names or ids
  target: []  # targets: FIELD names or ids
data:
  weights: as_is  # as_is: WEIGHT_SPECTRUM, else WEIGHT per channel; uniform: 1 (CARACal's prep.specweights), used in memory by calibrate
  write_weights: false  # true (needs weights: uniform): the apply stage first writes WEIGHT, SIGMA and WEIGHT_SPECTRUM = 1 (and SIGMA_SPECTRUM if present) on every row, as CASA initweights(wtmode='ones', dowtsp=True) and CARACal's prep.specweights: uniform, so tools reading the MS later see the weights rang used; the original weights are kept as weight version rang_original (rang-core weightversions; issue #536) (issue #48, research/calwt-48.md)
  scans: []  # SCAN_NUMBERs to use (empty: every scan)
  memory_limit_gb: 8.0  # peak resident memory a stage may use, GiB; flag, calibrate and apply chunk by time and row to stay within it (research/w3-chunking.md); gemclean (image, selfcal) refuses when its estimate is above it (research/gemclean-memlimit.md); auto: the smallest of the heavy-lock booking, the cgroup limit, the Slurm job's memory and 80 % of the memory available (issue #251)
  chunk_rows: null  # a cap on the rows of every chunk (null: what memory_limit_gb allows); a solve chunk still holds one solution interval
  executor: local  # where chunk tasks run: local, this machine (research/chunk-task-api.md); spool, workers on any nodes serving data.spool (research/multinode-executor.md); dask, Dask workers through distributed, an optional dependency (research/multinode-4.md)
  spool: null  # executor spool: an absolute directory on a filesystem every worker mounts; start workers with python -m rang.core_spool worker DIR
  spool_wait_s: 600.0  # executor spool: seconds to wait with no live worker before failing
  dask_address: null  # executor dask: the scheduler of workers you started (tcp://host:8786; null: start the cluster data.dask_cluster names)
  dask_cluster: local  # executor dask without dask_address: local, data.processes worker processes on this machine; slurm or pbs, one dask-jobqueue job per worker (docs/howto/cluster.md)
  dask_threads: null  # executor dask: the rayon threads (cores) of each worker, which runs one Dask thread; needed for slurm and pbs (null with local: data.threads shared out among the workers)
  dask_memory_gb: null  # dask_cluster slurm or pbs: memory of each worker job, GB (null: memory_limit_gb / processes + 2)
  dask_walltime: "04:00:00"  # dask_cluster slurm or pbs: each worker job's walltime
  dask_queue: null  # dask_cluster slurm or pbs: the partition or queue
  dask_account: null  # dask_cluster slurm or pbs: the account or project
  dask_directives: []  # dask_cluster slurm or pbs: more #SBATCH or #PBS header lines, as given
  dask_prologue: []  # dask_cluster slurm or pbs: shell lines run before the worker starts (module load, source of a venv)
  dask_interface: null  # dask_cluster slurm or pbs: the network interface workers and the scheduler use (such as ib0)
  dask_wait_s: 600.0  # executor dask: seconds to wait for a first worker before failing
  processes: 1  # processes for the chunk tasks of flag, the complex solve and complex apply (1: in this process; executor spool: the workers planned for; executor dask: the workers planned for, and started by a local, slurm or pbs cluster); each plans its chunks under memory_limit_gb / processes; results do not depend on it; auto (executor local): the booked or job cores / 4, at most one per 2 GiB of memory_limit_gb (issue #289)
  threads: null  # the rayon threads the processes share when processes > 1 (null: RAYON_NUM_THREADS, which tools/heavy_lock.py run sets to the hold's slots, else the CPU count)
flag:
  flagger: tricolour  # the Tricolour 0.2.1 port (research/core-d-tricolour.md)
  strategy: null  # required: a Tricolour strategy YAML, such as CARACal's mk_rfi_flagging_calibrator_fields_firstpass.yaml (relative to this file), or a name: tricolour:default (shipped), caracal:calibrator_firstpass, caracal:calibrator_secondpass, caracal:target_firstpass (fetched once, SHA-256 checked; issue #197), or a map from roles, calibrators or FIELD names to one of those each, such as {calibrators: cal.yaml, target: tricolour:default} (issue #199)
  fields: ["all"]  # fields to flag: all, roles or FIELD names or ids
  pre: []  # flagdata calls run in order before the strategy, in the stage's write-back session and flag version (issue #201), such as [{mode: shadow}, {mode: quack, quackinterval: 8}]: CASA's keywords, as rang-core flagdata takes them, on their own selection (not flag.fields)
  column: DATA  # the visibilities flagged
  static_masks: tricolour  # tricolour: the two masks shipped with Tricolour 0.2.1; none
  write: replace  # replace: FLAG becomes the strategy's flags, as Tricolour writes them; or: OR with the flags already there
  known_rfi: none  # a known-RFI preset OR-ed into FLAG before the strategy (issue #59, research/solver-flags.md 3.3): none; meerkat_l: MeerKAT L band, three ranges on all baselines and 15 satellite and transmitter bands below 600 m (oxkat's lists, rang.meerkat.KNOWN_RFI_L); meerkat_uhf: MeerKAT UHF band, the static masks' site lines (GSM-900, aviation, DME) on every baseline (issue #182); meerkat_s: MeerKAT S band, the Globalstar band 2483.5-2495.0 MHz (SARAO's S-band page) on every baseline (issue #183)
  calibrator_model:
    mode: none  # none; smooth: on the calibrator fields (fcal, bpcal, gcal, xcal), the strategy flags the visibilities minus a per-baseline smooth model a(t) S(f) (research/cal-avg-flag.md), so that the uncalibrated band shape does not exceed noise-relative thresholds; experimental: measured no pass (loses antenna-local RFI; with a strategy whose windows are not scaled for averaging it flags more than native)
    width_mhz: 16.0  # smooth: the running-median width of S(f) in MHz; features narrower than half of it stay out of the model
  line_safe:
    protect: []  # spectral line (#196, research/l1-line-gate.md): channel ranges, CASA-style (`1419.8~1421.3MHz`, `100~200`), where the strategy may not change a flag; after it, a row and correlation with more than growfreq % of the other channels flagged is flagged across them
    growfreq: 50.0  # protect: the per cent of unprotected channels flagged above which the protected channels of that row and correlation are flagged (CASA flagdata extend's growfreq)
    galactic_hi: none  # none; calibrators: flag the channels overlapping 1419.8-1421.3 MHz on the calibrator fields (fcal, bpcal, gcal, xcal) before the strategy, so that the bandpass does not see Galactic HI (unmeasured at full size)
  residual:
    mode: "off"  # residual flagging inside calibrate, then a re-solve (issue #51, research/flag-residual.md): off; calibrators: the calibrator fields against their per-scan median
    method: rang  # rang: antenna-factorised noise, persistence and guard; quartical: QuartiCal 0.2.7's mad_flags on the same residual
    sigma: 5.0  # cell threshold (quartical: threshold_bl)
    global_sigma: 10.0  # quartical only: threshold_global
    persist: 3.0  # rang only: a baseline's channel or dump whose mean z^2 exceeds this times the block's median
    guard: 0.8  # rang only: no calibrator baseline is pushed past this flagged fraction
    tripwire: 0.05  # fail the stage when the flagged fraction of the K, G, B, Gsec or F solutions rises by more than this in the re-solve
  learned:
    mode: "off"  # off, or a learned mode (propose is the documented default when learning is on; replace only for products labelled approximate)
    weights: null  # the ONNX weights file of the learned mode
    force: false  # run a mode whose gates the weights file has not passed, or outside its envelope (experiments only; recorded in the receipt)
calibrate:
  solver_flags:
    mode: "off"  # residual flags at the gain solve (issue #58, research/solver-flags.md): after each G or B solve, flags on the residual d - g_p m g_q^* per solution interval, then a re-solve; off; quartical: QuartiCal 0.2.7's mad_flags rule; rang: antenna-factorised noise and persistence
    terms: ["G", "B"]  # the terms flagged: a type, G (every G term, such as G and Gsec) or B, or the name of a G or B term, such as Gsec
    rounds: 2  # flag passes, each followed by a re-solve of the term
    sigma: 5.0  # cell threshold (QuartiCal: threshold_bl)
    global_sigma: 10.0  # quartical only: threshold_global
    persist: 3.0  # rang only: a baseline's channel or dump whose mean z^2 exceeds this times the interval's median
    guard: 0.8  # no baseline is pushed past this flagged fraction within a solution interval (1: off)
    min_cells: 8  # a baseline with fewer unflagged cells in an interval gets none
    tripwire: 0.05  # fail the stage when a term's flagged-solution fraction rises by more than this between its first solve and its last re-solve
  model:
    source: unity  # unity: a 1 Jy point at the phase centre; column: an existing column; setjy, manual, lsm: written to MODEL_DATA on the primary fields (rang.calmodels), then solved against
    column: MODEL_DATA  # the model column for source: column
    standard: null  # setjy flux standard: Stevens-Reynolds 2016 (SR2016, the default), Perley-Butler 2010 (PB2010), Perley-Butler 2017 (PB2017), Baars, CARACal 2016 (caracal); for a manual model use source: manual
    extrapolate: false  # setjy: evaluate the standard's polynomial outside its valid frequency range (warned, and recorded in the calibrate receipt); false refuses channels outside it
    flux_jy: null  # manual: Stokes I, Q, U, V in Jy at reffreq_hz
    spix: null  # manual: spectral index coefficients (log10)
    reffreq_hz: null  # manual: the reference frequency
    polindex: null  # manual: fractional polarisation
    polangle: null  # manual: polarisation angle, radians
    rotmeas: null  # manual: rotation measure, rad m^-2
    lsm: null  # a Tigger .lsm sky model, such as pks1934-638.lsm
  refant: null  # reference antenna: a name, an id, a list, auto (CARACal's choice) or auto-quality (by the calibrators' flags and amplitudes, issue #96); null: auto, or antenna 0 when no antenna qualifies (task E2)
  refantmode: flex  # flex or strict, as CASA; for K, flex also falls back along the refant list (issue #53)
  refant_maxdist: 1000.0  # refant auto: metres from the array centre at most (CARACal's maxdist)
  refant_minbase: 150.0  # refant auto: metres to every other antenna at least (CARACal's minbase)
  uvrange: ""  # baselines used by G, B, F and polcal solves, such as >150
  minsnr: null  # solutions below this SNR are flagged (CASA: 3)
  minblperant: null  # baselines per antenna needed (CASA: 4)
  average_time: false  # K, G, B, F, Gpol, KCROSS, Xf and Df solve on data and model averaged in time within each solution interval (CASA's pre-averaging: weighted means after the pre-applies and P, weight the sum, per baseline, channel and correlation; Gpol, KCROSS, Xf and Df with P never across scans or more than 5 deg of parallactic angle); false: every row solved (task E2)
  average_freq: false  # G, F and Gpol solve on data and model averaged over the window's channels (CASA's G-type estimator: weighted means after the pre-applies and P, per row and correlation); false: every channel a sample of one frequency bin (task E2)
  casa_phase_weights: false  # calmode p solves (Gpol, and G with calmode p) use CASA's phase-only datum: data divided by the model per channel with weight w|M|^2, averaged, then normalised to unit amplitude with the weight times the amplitude squared; needs average_freq; false: QuartiCal's phase kernel weighting (task A3, research/e2b-misses.md 9.26)
  phase_least_squares: false  # calmode p solves (Gpol, and G with calmode p) minimise the weighted least-squares cost, as DDECal's phase-only modes: the CASA datum with weight |sum w V conj(M)| instead of its square; needs average_freq, excludes casa_phase_weights; unmeasured at full size (issue #428, research/phase-lsq-428.md)
  xf_calwt: true  # Xf solves weight each cell as CASA's calwt scales it by the pre-applied tables: times F(p) F(q), F the antenna's channel mean of |J|^2 per hand (|G|^2 times the mean |B|^2), as CASA 6.7.6.14's polcal does (default since issue #458); false: 1/SIGMA^2 unscaled, the numbers before 0.7.0 (research/xf-gap.md, research/xf-calwt-458.md)
  k_calwt: false  # K solves (not KCROSS) weight each cell as CASA's calwt scales it by the pre-applied tables that correct the data: times F(p) F(q), F per antenna and hand the product of CASA's calcWtScale per table (|B|^2's channel mean, the tables that correct a K solve's data being B only); false: unscaled (research/calwt-terms.md)
  g_calwt: false  # G solves (calmode ap or p; not F) weight each cell as CASA's calwt scales it by the pre-applied tables that correct the data: times F(p) F(q), F per antenna and hand the product of CASA's calcWtScale per table (|B|^2's channel mean of a pre-applied B (K scales by 1)); false: unscaled (research/calwt-terms.md)
  gpol_calwt: false  # Gpol solves weight each cell as CASA's calwt scales it by the pre-applied tables that correct the data: times F(p) F(q), F per antenna and hand the product of CASA's calcWtScale per table (|B|^2's channel mean of a pre-applied B (G, K scale by 1)); false: unscaled (research/calwt-terms.md)
  kcross_calwt: false  # KCROSS solves weight each cell as CASA's calwt scales it by the pre-applied tables that correct the data: times F(p) F(q), F per antenna and hand the product of CASA's calcWtScale per table (|B|^2's channel mean of a pre-applied B); false: unscaled (research/calwt-terms.md)
  df_calwt: false  # Df solves weight each cell as CASA's calwt scales it by the pre-applied tables that correct the data: times F(p) F(q), F per antenna and hand the product of CASA's calcWtScale per table (|G|^2 times |B|^2's channel mean); false: unscaled (research/calwt-terms.md)
  k_error: diagonal  # the delay error of delay_and_offset K solves (PARAMERR): diagonal, each antenna's own block of the Hessian with the noise the weights give (low by 1.2-2x, more where a pre-applied bandpass left the weights wrong); sandwich, the whole interval's Hessian with every antenna's covariance and the residuals' sandwich, referenced to the interval's refant, which matches the delays' scatter over noise draws (issue #101, docs/limits.md)
  k_zero_start: false  # K solves also run from zero delays and keep, per solution interval, the run with the lower weighted residual; guards against the FFT start (refant baselines only) landing on a sidelobe of a sparsely sampled interval; false: the FFT start alone (research/calchain-floor.md section 12)
  bandpass_model_divided: false  # B solves divide the pre-applied data by the model (which the K and G pre-applies corrupt) before averaging, with weight w|M|^2 and model 1, as CASA's divideCorrByModel; matters with average_time and K or G varying inside the B interval; false: data and model averaged separately (task e2a-3b-diag, research/e2a-3b-diag.md)
  primary:
    field: ["fcal"]  # fields of the primary solves
    terms: [{type: complex}]  # terms solved in order
  secondary:
    field: ["gcal"]  # fields of the secondary solves
    terms: []  # terms solved in order, such as G, A, F
  polcal:
    field: ["xcal"]  # fields of the polarisation solves
    terms: []  # Gpol, KCROSS, Xf on xcal; Df with field: fcal
    model:
      source: nrao  # the model Gpol, KCROSS and Xf solve against: nrao, CARACal's nrao_xcal.yml (3C286, 3C138; rang.calmodels.NRAO_XCAL) written to MODEL_DATA on their fields; pb2013, Perley and Butler (2013) for 3C286 at 1.45-3.75 GHz (S band; rang.calmodels.PB2013_XCAL); column: an existing column
      name: null  # nrao: 3C286, 3C138 or an alias such as J1331+3030; pb2013: 3C286 or an alias (null: the field's name)
      column: MODEL_DATA  # the model column for column
    frame: casa  # the parallactic-angle frame (rang.cal_pol; C6's provisional owner decision 1): casa, CASA's parang=True; rang, geodetic and ICRS north
    feed_angle_rotation: null  # degrees: the RECEPTOR_ANGLE of both receptors of every antenna used for P, in memory (CARACal writes it into FEED; MeerKAT: -90); null: FEED's
    extendflags: false  # CASA flagdata mode=extend with CARACal's settings on the Gpol, KCROSS and Xf fields, then the Df fields, before the polcal solves
  learned:
    mode: "off"  # off, or a learned mode (propose is the documented default when learning is on; replace only for products labelled approximate)
    weights: null  # the ONNX weights file of the learned mode
    force: false  # run a mode whose gates the weights file has not passed, or outside its envelope (experiments only; recorded in the receipt)
apply:
  column: CORRECTED_DATA  # the column written
  applymode: calflag  # as CASA applycal
  calwt: false  # scale the weights by the gains (CASA: G, T and B only; no effect on complex)
  parang: false  # correct by the parallactic angle after the tables, in calibrate.polcal.frame (needed when Gpol, KCROSS, Xf or Df are applied)
  parang_flags: spread  # P's flags: spread, CASA's (a cell with any correlation flagged after the tables is flagged in all four); none, the tables' flags only
  targets: []  # what is applied to which fields (empty: every complex term to the fields it was solved on)
  target_flag:
    strategy: null  # issue #184: a Tricolour strategy (a name such as tricolour:default or caracal:<name>, or a path relative to this file) run on the corrected data of target_flag.fields after the tables, its flags OR'd into FLAG in apply's write-back session (CARACal's flag worker on the corrected target); null: no pass
    fields: ["target"]  # target_flag: fields to flag: roles or FIELD names or ids
    subtract_model: false  # target_flag: flag apply.column - MODEL_DATA (the residual) rather than apply.column
  reweight:
    mode: "off"  # empirical weights after apply (issue #55, research/apply-reweight.md): off; stokes_v, from V = (XY - YX)/2i of the corrected data (linear feeds, empty V sky); stokes_v_diff, from adjacent dumps' V differences, which cancel slowly varying V (issue #417, unmeasured on real data); residual, from CORRECTED_DATA - MODEL_DATA, as CASA statwt(datacolumn='residual')
    chanbin: 16  # reweight: channels per block
    timebin: scan  # reweight: scan (one block per scan) or seconds, such as 120s
    statistic: clipped  # reweight: mad, (1.4826 MAD)^2, robust; classic, CASA statwt's variance; clipped, a 3-sigma clipped variance, robust and as efficient as classic (issue #48, research/weights-48.md)
    minsamp: 200  # reweight: valid samples a block needs, else it is filled or 0
    smooth: 5  # reweight: running median over channel blocks that fills short blocks, then the baseline's median (0: none, short blocks get weight 0)
    fill: true  # reweight: fill blocks still short after smooth from the same baseline pooled over the field's scans, then the scan's median over baselines (issue #48); false: they get weight 0, as statwt
  learned:
    mode: "off"  # off, or a learned mode (propose is the documented default when learning is on; replace only for products labelled approximate)
    weights: null  # the ONNX weights file of the learned mode
    force: false  # run a mode whose gates the weights file has not passed, or outside its envelope (experiments only; recorded in the receipt)
image:
  imager: gemclean  # the imager
  gemclean: auto  # the gemclean to run; auto: the installed extension's (python -m rang.gemclean), else the path of a gemclean binary
  fields: ["target"]  # one image per field
  column: auto  # auto: CORRECTED_DATA once this run's apply has finished, else DATA
  name: image  # the file prefix in <run>/image/<field>/
  size: null  # required: width and height in pixels, even
  scale: null  # required: pixel size with a unit (mas, asec, amin, deg), such as 2asec
  weight: briggs  # natural, uniform or briggs
  robust: 0.0  # Briggs robustness
  niter: 1000000  # maximum number of components
  auto_threshold: 3.0  # stop at this many robust sigma of the residual
  threshold: null  # stop at this many Jy
  gain: null  # loop gain (null: gemclean's 0.1)
  mgain: null  # major-cycle gain (null: gemclean's measured rule)
  nmiter: null  # maximum major cycles (null: gemclean's 20)
  threads: null  # worker threads (null: gemclean's default, RAYON_NUM_THREADS, which tools/heavy_lock.py run sets to the hold's slots, else all cores)
  wgridder_accuracy: 0.0001  # gridder accuracy (single precision at 1e-5 or coarser; task G7)
  extra_args: []  # more gemclean options, passed as given
  channels_out: 1  # output channels
  join_channels: false  # join the output channels
  fit_spectral_pol: null  # terms of the polynomial fit across joined channels
  average_channels: 1  # adjacent channels averaged before imaging (rang's own)
  average_channels_max_loss: null  # average fewer channels when the predicted peak loss at the image half-width is above this fraction (research/gate3c-averaging.md; null: average_channels as given, with a warning above 1 %)
  auto_mask: null  # radler's automatic mask at this many sigma (WSClean's -auto-mask; needs mgain)
  abs_auto_mask: null  # the automatic mask at this many Jy (-abs-auto-mask)
  auto_mask_nmiter: null  # major cycles after the mask is made (null: WSClean's 2)
  fits_mask: null  # a FITS mask of the image's size, one plane (relative to this file); with multiscale it confines the component centres, not the scale shapes
  taper_gaussian: null  # a Gaussian taper, such as 10asec (a plain number is asec)
  taper_tukey: null  # Tukey transition below maxuv_l, wavelengths
  taper_inner_tukey: null  # Tukey transition above minuv_l, wavelengths
  minuv_l: null  # shortest uv distance imaged, wavelengths
  maxuv_l: null  # longest uv distance imaged, wavelengths
  minuvw_m: null  # shortest baseline |uvw| imaged, metres
  maxuvw_m: null  # longest baseline |uvw| imaged, metres
  uvrange: ""  # refused when set: use minuv_l, maxuv_l, minuvw_m and maxuvw_m
  multiscale: false  # multiscale CLEAN (WSClean's -multiscale)
  multiscale_scales: null  # scales in pixels (null: WSClean's automatic scales)
  multiscale_max_scales: null  # at most this many automatic scales (null: all that fit)
  multiscale_scale_bias: null  # bias towards larger scales, lower is stronger (null: 0.6)
  multiscale_shape: tapered-quadratic  # the scale shape
  multiscale_gain: null  # a sub-minor loop takes its peak down by this (null: 0.2)
  multiscale_fourier_resync: null  # the minor loop's resync as one Fourier product per channel: the same image up to rounding, faster, one more cache (null: on where it applies, else the per-loop resync; true: refused where it cannot; false: the per-loop resync)
  pol: I  # polarisations, such as I or IQUV
  join_polarizations: false  # join the polarisations
  write_model: false  # predict the model images into MODEL_DATA after imaging, as WSClean does (through write-back; task G6)
  primary_beam: none  # none, katbeam or mauch: also write <name>-pb.fits (the Stokes I power beam, azimuthally averaged) and <name>-image-pb.fits (the restored image divided by it) per channel and MFS, as WSClean's -apply-primary-beam (issue #166; Stokes I only; S band has no katbeam model)
  primary_beam_limit: 0.005  # image-pb pixels where the beam is below this are blank (WSClean's -primary-beam-limit)
  alpha_pb: false  # also write <name>-alpha-pb.fits and <name>-alpha-pb-error.fits: the spectral index fitted per pixel over the beam-corrected channel images (issue #167; needs primary_beam and two or more output channels)
  alpha_snr: 10.0  # alpha_pb pixels need the MFS image at least this many times its residual rms
  learned:
    mode: "off"  # off, or a learned mode (propose is the documented default when learning is on; replace only for products labelled approximate)
    weights: null  # the ONNX weights file of the learned mode
    force: false  # run a mode whose gates the weights file has not passed, or outside its envelope (experiments only; recorded in the receipt)
selfcal:
  rounds: 2  # calibration rounds (CARACal's cal_niter): each images, predicts the model, solves and applies; a final image follows
  terms: [{type: Sp}, {type: Sa}]  # one term per round, the last repeating (CARACal's gain_matrix_type): phase then amplitude (owner decision 1 of C1); Sd is CARACal's Fslope; a term's own minuvw_m and gain_clip replace the stage's for its rounds
  input_column: CORRECTED_1GC  # the 1GC-corrected data solved; CORRECTED_1GC is copied from apply.column after this run's apply
  model_column: MODEL_DATA  # the model of each round's image, solved against when write_model is true
  write_model: false  # predict each round's model into model_column and solve against the column; false: predicted in memory inside the solve, the same solutions, model_column not written (P9, research/p9-selfcal-io.md)
  apply_in_imager: false  # rounds before the last write FLAG only, not output_column; the next round's image reads input_column with the round's gains applied by GeMClean's reader, the same values (P9 apply half, research/p9-selfcal-io.md section 6); false: every round writes output_column
  output_column: CORRECTED_DATA  # the column written
  refant: null  # reference antenna (null: calibrate.refant); auto: the first of CARACal's choice
  average_time: false  # Sp and Sa solve on data and model averaged in time within each solution interval (calibrate.average_time's estimator; CubiCal solves every sample); false: every row solved (task E2)
  gain_clip: [0.5, 2.0]  # gain amplitudes kept, [low, high] (CARACal's cal_gain_cliplow and cliphigh); [] for none
  minuvw_m: 0.0  # baselines shorter than this (metres) are not solved
  clean_cutoff: []  # per image, the auto_threshold (sigma) of image 1, 2, ..., the final image, the last repeating (CARACal's clean_cutoff); []: image.auto_threshold
  cleanmask_method: []  # per image, the mask: wsclean (gemclean's -auto-mask at cleanmask_thr), breizorro (rang.mask on the image before, above cleanmask_thr times its noise map; for image 1 the image stage's image of the same run), none, or a FITS mask path (relative to this file; {field} is the field name); the last repeating (CARACal's cleanmask_method); []: image's mask settings
  cleanmask_thr: []  # per image, the automatic mask's sigma where cleanmask_method is wsclean and the mask threshold where it is breizorro (there 6.5 when not given), the last repeating (CARACal's cleanmask_thr)
  cleanmask_shallow: []  # per image, where cleanmask_method is breizorro: clean to this many sigma without the mask first (gemclean -auto-mask with -fits-mask-after-auto), then inside the automatic mask or the breizorro mask; the last repeating; []: the breizorro mask from the first component
  cleanmask_boxsize: 50  # breizorro masks: the side of the noise map's box in pixels
  cleanmask_dilate: 0  # breizorro masks: grow the mask by a disc of this radius in pixels
  cleanmask_fill_holes: false  # breizorro masks: fill the closed holes of the mask
  solver_flags:
    mode: auto  # residual flags after each selfcal solve (research/selfcal-madflags.md, CARACal's madmax): quartical: QuartiCal 0.2.7's mad_flags rule on d - g_p m g_q^* per solution interval, OR-ed into FLAG before the apply, one pass and no re-solve, Sd terms only; auto (default): quartical when every term is Sd (CARACal's Fslope), off otherwise; off: no pass
    sigma: 10.0  # cell threshold (QuartiCal: threshold_bl)
    global_sigma: 10.0  # global threshold (QuartiCal: threshold_global)
  learned:
    mode: "off"  # off, or a learned mode (propose is the documented default when learning is on; replace only for products labelled approximate)
    weights: null  # the ONNX weights file of the learned mode
    force: false  # run a mode whose gates the weights file has not passed, or outside its envelope (experiments only; recorded in the receipt)
line:
  field: ["target"]  # the line field: target or FIELD names or ids
  line_name: HI  # a name for the cubes (CARACal line_name)
  restfreq: "1.420405752GHz"  # the rest frequency (velocity axis, BEAMS)
  transfer_model:
    name: null  # model images NAME-model.fits or NAME-000k-model.fits of the continuum (selfcal on an averaged copy), predicted into MODEL_DATA at the native channels first (L4); null: MODEL_DATA as it is
    channels_out: 1  # the model images' channel count
    spectral_pol: null  # a per-pixel polynomial of this degree in frequency (null: each channel takes its group's image, as WSClean -predict)
  subtract_model: true  # CORRECTED_DATA -= MODEL_DATA first (L5, CARACal subtractmodelcol); a second subtraction is skipped
  uvlin:
    enable: true  # subtract a uv polynomial continuum (L7)
    fitorder: 1  # its order
    fitspw: ""  # the line-free channels it is fitted on, CASA-style; empty: all
  doppler:
    enable: true  # regrid to a new MS in `frame` (L6)
    frame: bary  # the output frame
    changrid: auto  # auto: the grid every row covers (CARACal's rule); or 'nchan,start,width' with units (Hz or km/s)
    interpolation: nearest  # nearest (CARACal's) or linear in frequency
    one_pass: false  # subtract the model and the uv continuum as the regrid reads each chunk, writing only the regridded MS and leaving the input MS as it is (issue #221; the same output MS as the steps one by one)
  cube:
    enable: true  # image a cube channel by channel (L8, L10)
    firstchan: 0  # the first channel imaged
    nchans: 0  # channels imaged; 0: all from firstchan
    npix: [900, 900]  # image size in pixels
    cell: 2.0  # pixel size in arcsec
    padding: 1.2  # gemclean -padding
    weight: briggs  # visibility weighting
    robust: 0.0  # briggs robustness
    taper: 0.0  # Gaussian taper FWHM in arcsec; 0: none
    niter: 1000000  # clean iterations per channel
    gain: 0.1  # minor-cycle gain
    mgain: 1.0  # major-cycle gain
    auto_mask: 10.0  # gemclean -auto-mask (sigma)
    auto_threshold: 0.5  # gemclean -auto-threshold (sigma)
    multiscale: false  # multiscale clean
    multiscale_scales: []  # scales in pixels; empty: automatic
    multiscale_bias: 0.6  # gemclean -multiscale-scale-bias
    batch: 16  # channels per gemclean process (memory)
    mask_iterations: 2  # imaging runs: the first with the auto-mask, each later one with a smooth+clip mask of the previous cube (L9; CARACal wscl_sofia_niter)
    mask_converge: 1.1  # stop when the cube's rms fell by this factor or less since the previous run (CARACal wscl_sofia_converge)
    velocity: false  # a radio-velocity axis (freq_to_vel)
    drop_stokes: false  # no Stokes axis (remove_stokes_axis)
    extra_args: []  # more gemclean options
  mask:
    kernels_xy: [0.0, 3.0, 6.0]  # Gaussian FWHM in pixels
    kernels_z: [0, 3, 7, 15]  # boxcar widths in channels
    threshold: 4.0  # in sigma
    statistic: mad  # the noise estimator
    flux_range: negative  # the voxels the noise is measured on
    scale_noise: spectral  # each channel by its own noise
    radius_xy: 3  # linker merge radius, pixels
    radius_z: 3  # linker merge radius, channels
    min_xy: 2  # linker minimum size, pixels
    min_z: 2  # linker minimum size, channels
    boxcar_f64: false  # boxcar running sums in float64 (line-precision-547)
  imcontsub:
    enable: false  # image-plane continuum subtraction (L12)
    order: 3  # B-spline order
    segments: 1000.0  # knot spacing in km/s
    fit_tol: 0.0  # per cent of masked channels allowed
  qa: true  # per-channel noise and flags as JSON (L13)
average:
  chanbin: 1  # channels averaged after flag (1: no averaging)
  timebin: 0.0  # seconds averaged after flag, within scans (0: none)
  out: null  # the averaged MS (default <ms stem>-avg<chanbin>[t<timebin>].ms beside the MS)
run:
  stages: ["flag", "calibrate", "apply", "image"]  # stages of rang-core run, executed in the order flag, calibrate, apply, image, selfcal, line (default without selfcal: add it to self-calibrate; line only when listed)
# A calibration term (calibrate.*.terms, selfcal.terms):
#   type: null  # the term
#   name: null  # the table name (default: the type)
#   field: null  # fields solved (default: the section's)
#   solint: "inf"  # inf, int, N integrations, or Ns (CASA seconds)
#   freqint: "inf"  # complex, Sp, Sa: inf or N channels per solution
#   combine: ""  # CASA combine, such as scan (Xf at solint inf: scan unless given, as CASA polcal and CARACal; combine: '' solves per scan)
#   scan: null  # the scans the term solves on, CASA's gaincal scan: 21, 17,21~23 or a list (default every scan)
#   timerange: null  # the times the term solves on, CASA's gaincal timerange, such as 2026/03/01/20:10:00~20:40:00 or 20:10:00+00:30:00 (default all)
#   calmode: null  # ap, p or a
#   refant: null  # overrides calibrate.refant
#   refantmode: null  # flex or strict
#   uvrange: null  # overrides calibrate.uvrange
#   minsnr: null  # overrides calibrate.minsnr
#   minblperant: null  # overrides calibrate.minblperant
#   preapply: []  # terms applied while solving, by name
#   interp: []  # per pre-applied term: linear, nearest, linearvalid or nearestvalid (optionally <time>,<freq>); A: one, for every table it applies (default: the one mode of every table pre-applied in the section before it, else linear)
#   gainfield: []  # per pre-applied term: a field, nearest or empty
#   fillgaps: null  # B: channels bridged (CARACal: 70)
#   solnorm: null  # B: normalise
#   smodel: null  # F: a point model, such as [1, 0, 0, 0]
#   parang: null  # apply the parallactic angle while solving (default true)
#   preavg: null  # Xf, Df: pre-averaging in seconds (not ported)
#   clip: null  # Df: amplitude range kept, [-a, a] (default CARACal's [-0.6, 0.6]; [] for none)
#   estimator: null  # KCROSS: casa (CASA's FFT and parabola, the default) or refined (then Newton steps, which remove the parabola's bias); K: casa, CASA's FFT and parabola on the refant's baselines for CASA's K table (issue #100; unset: rang's delay and offset fit)
#   branch: null  # Xf: casa (each channel's closed-form 180-degree branch, the default; channels on the other branch from their neighbours are warned) or continuous (those channels moved to the branch that continues their neighbours, for a smooth instrumental cross-hand phase; issue #527)
#   poltype: null  # Xf: Xfparang+QU (CASA's: the cross-hand phase and the calibrator's fractional Q, U from its parallactic-angle coverage, for a calibrator of unknown polarisation); Df: Dflls (CASA's, written as DfLLS and applied by its full inverse). Unset: Xf, Df (issue #97)
#   reference: null  # Df with poltype Dflls: none solves the leakages with no reference antenna (CARACal's refant=''; a polarised calibrator only). Unset: the refant (issue #97)
#   exact: null  # Df with poltype Dflls: true solves against the full Jones product D_p M D_q^H instead of CASA's linear model (3 fixed-point steps; matters only on a polarised calibrator; experimental, unmeasured on real data; issue #418)
#   qu_from: null  # Gpol, Df: the name of an earlier Xf term with poltype Xfparang+QU; the solve's model is then the point model [1, Q, U, 0] with that term's fitted Q, U (CARACal's smodel S2; issue #97)
#   min_data_fraction: null  # Df: flag channels whose unflagged cross-hand fraction is below this (rang's rule, CASA has none; default off)
#   skip_filled_b: null  # Xf, Df: flag the solutions in channels where a pre-applied B is interpolated, not solved (gap-filled); KCROSS: leave those channels out of the delay fit (issue #92; default off)
#   strategy: null  # A: a Tricolour strategy for the corrected data
#   minuvw_m: null  # Sd, Sp, Sa: overrides selfcal.minuvw_m for this term (issue #126)
#   gain_clip: null  # Sd, Sp, Sa: overrides selfcal.gain_clip for this term, [low, high] or [] (issue #126)
#   solver_step: null  # Sp: least_squares takes the least-squares Gauss-Newton phase step; QuartiCal's (quartical, the default) shrinks with the visibilities' signal-to-noise and stops unconverged on noisy data (issue #533)
#   start: null  # Sd: offset starts each offset from its refant baselines at zero delay; phase from a phase-only least-squares solve over all baselines; zero (the default) starts offsets and delays at zero, from which an offset beyond +-90 degrees can send the delay to the first sidelobe, 1.43/bandwidth (issue #535, experimental)
#   max_iterations: 50  # complex, Sp, Sa: solver iterations
#   stop_criterion: 1.0e-07  # complex, Sp, Sa: convergence criterion
#   stop_fraction: 0.99  # complex, Sp, Sa: fraction converged to stop
# Term types: complex, K, G, B, A, F, Gpol, KCROSS, Xf, Df, Sd, Sp, Sa.
# Implemented: complex, K, G, B, A, F (C2e), Gpol, KCROSS, Xf, Df (C6w); in selfcal, Sd, Sp, Sa (C5).
```

```text
$ rang-core config check -h
usage: rang-core config check [-h]
                              [--stage {flag,calibrate,apply,image,selfcal,line}]
                              [--all]
                              config [ms]

positional arguments:
  config
  ms                    also resolve its fields against this MS

options:
  -h, --help            show this help message and exit
  --stage {flag,calibrate,apply,image,selfcal,line}
                        check for these stages (default: run.stages;
                        repeatable)
  --all                 check for every stage, not only run.stages: refuses
                        what this configuration sets that any stage cannot run
                        yet
```

## `formats`

```text
$ rang-core formats -h
usage: rang-core formats [-h] {check,convert} ...

`rang-core formats convert IN OUT` and `rang-core formats check PATH`
(research/dfio-formats.md).

positional arguments:
  {check,convert}
    check          read a file and print a JSON summary
    convert        read IN and write OUT in another format

options:
  -h, --help       show this help message and exit
```

```text
$ rang-core formats check -h
usage: rang-core formats check [-h] [--trust] path

positional arguments:
  path

options:
  -h, --help  show this help message and exit
  --trust     allow a DicoModel (pickle) you made
```

```text
$ rang-core formats convert -h
usage: rang-core formats convert [-h] src dst

positional arguments:
  src
  dst

options:
  -h, --help  show this help message and exit
```

## `listobs`

```text
$ rang-core listobs -h
usage: rang-core listobs [-h] [--json] [--listfile LISTFILE] [--overwrite] ms

Summarise a Measurement Set as CASA's listobs does (research/v8a-listobs.md).
Reads only; writes nothing to the MS.

positional arguments:
  ms                   the Measurement Set

options:
  -h, --help           show this help message and exit
  --json               print the record as JSON, not the text
  --listfile LISTFILE  write the text (or JSON) to this file
  --overwrite          replace an existing --listfile
```

## `flagdata`

```text
$ rang-core flagdata -h
usage: rang-core flagdata [-h] ms [key=value ...]

CASA's flagdata on a Measurement Set: modes manual, clip, quack, shadow,
elevation, extend, unflag, summary, with CASA's keyword names
(research/v8b-flagdata.md); tfcrop is refused until it reaches parity
(research/v8-tfcrop.md). Writes FLAG unless mode=summary; the flags found are
saved first as a flag version.

positional arguments:
  ms          the Measurement Set (or calibration table, for clip)
  key=value   CASA flagdata keywords, e.g. mode=quack quackinterval=8

options:
  -h, --help  show this help message and exit
```

## `flagversions`

```text
$ rang-core flagversions -h
usage: rang-core flagversions [-h] [--comment COMMENT] [--json] [--no-backup]
                              ms {list,save,restore,delete} [name]

List, save, restore or delete the flag versions of a Measurement Set
(<ms>.flagversions, as CASA's flagmanager writes them) or of an MSv4 store
(<store>.flagversions, a copy of each partition's flag variable). restore
saves the flags it replaces first, as rang_restore_<UTC time>, unless --no-
backup.

positional arguments:
  ms                    the Measurement Set or MSv4 store
  {list,save,restore,delete}
  name                  the version (save, restore, delete)

options:
  -h, --help            show this help message and exit
  --comment COMMENT     save: the version's comment
  --json                list: as JSON
  --no-backup           restore: do not save the current flags first
```

## `lightcurve`

```text
$ rang-core lightcurve -h
usage: rang-core lightcurve [-h] [--position [NAME=]RA,DEC] [--positions CSV]
                            --out OUT [--field FIELD] [--column COLUMN]
                            [--model-column MODEL_COLUMN] [--no-model]
                            [--allow-stale-model]
                            [--interval-steps INTERVAL_STEPS] [--size SIZE]
                            [--scale SCALE] [--no-images] [--fits]
                            [--candidates SIGMA] [--gridder {wgrid,wstack}]
                            [--wstack-layers N] [--wstack-kernel K]
                            [--wstack-padding P] [--device {cpu,gpu}]
                            [--channels-out M] [--weights {ms,unit}]
                            [--stokes {I,V}]
                            ms

Light curves at given positions from the residual (data column minus
MODEL_DATA) of a field after rang-core run, one point per interval of
--interval-steps integrations: the exact DFT flux at each position, the
nearest pixel of the interval's dirty snapshot image and the image's robust
rms (research/ts-p1.md). Stokes I, natural weighting, linear feeds. Reads the
MS only; writes DIR/lightcurve.csv and DIR/lightcurve.json (strict JSON: null
where a value is not a finite number, such as the flux of a fully flagged
interval). One data description: an MS whose field has rows on another
DATA_DESC_ID than 0 is refused.

positional arguments:
  ms                    the Measurement Set

options:
  -h, --help            show this help message and exit
  --position [NAME=]RA,DEC
                        a position, degrees or hh:mm:ss,dd:mm:ss (repeatable)
  --positions CSV       positions from a file with columns name, ra_deg,
                        dec_deg
  --out OUT             the output directory (new)
  --field FIELD         field id or name (default 0); as CASA, digits are an
                        id first and a name only when no such id exists;
                        "NAME" in double quotes is a name only
  --column COLUMN       data column (default CORRECTED_DATA if present, else
                        DATA)
  --model-column MODEL_COLUMN
                        subtracted (default MODEL_DATA)
  --no-model            use the data column as it is
  --allow-stale-model   subtract MODEL_DATA although the run directory shows
                        it was not written by the last image (recorded in
                        lightcurve.json)
  --interval-steps INTERVAL_STEPS
                        integrations per interval (default 1)
  --size SIZE           snapshot width and height (1024)
  --scale SCALE         snapshot pixel size (default 4asec)
  --no-images           DFT fluxes only, no snapshots
  --fits                also write each snapshot as FITS
  --candidates SIGMA    also list each snapshot's local maxima at or above
                        SIGMA times its robust rms, and those of the negated
                        image, in DIR/candidates.csv
  --gridder {wgrid,wstack}
                        snapshot gridder: the exact wgridder (default) or
                        w-stacking, which at its defaults is off by about 2 %
                        of the peak at the image edges and 0.1 % in the inner
                        half against wgrid, as WSClean's w-stacking is (issue
                        #217; --wstack-kernel 15 --wstack-padding 2 brings the
                        edges to about 0.2 %)
  --wstack-layers N     w layers of the wstack gridder (default 64)
  --wstack-kernel K     gridding kernel size of the wstack gridder, odd
                        (default 7)
  --wstack-padding P    grid padding of the wstack gridder (default 1.2;
                        raised to the next size the GPU FFT takes)
  --device {cpu,gpu}    device of the wstack gridder (gpu needs the gpu build)
  --channels-out M      also a dynamic spectrum: the DFT flux per interval in
                        M equal groups of contiguous channels (M must divide
                        the channels; WSClean's -channels-out grouping), in
                        DIR/dynspec.csv (research/ts-p2.md)
  --weights {ms,unit}   visibility weights: unit (the default), every
                        correlation 1 with flags still applied, as gemclean
                        -unit-weights; or ms, the MS's WEIGHT_SPECTRUM (else
                        WEIGHT), the default before 0.5.0, which reproduces
                        earlier light curves (research/ts-p3.md, ts-p4.md)
  --stokes {I,V}        the Stokes parameter of every output: I (the default),
                        or V, WSClean's -pol V for linear feeds, -i (XY -
                        YX)/2 with weight min(4 w_XY, 4 w_YX)
                        (research/ts-v-62.md)
```

## `line`

```text
$ rang-core line -h
usage: rang-core line VERB ...

spectral-line steps:
  subtract   MS [--add]: CORRECTED_DATA -= MODEL_DATA, guarded against a second subtraction (L5, CARACal subtractmodelcol)
  uvcontsub  MS [--fitspw SEL] [--exclude SEL] [--fitorder N]: subtract a polynomial continuum per row and correlation fitted over line-free channels (L7, CASA uvcontsub)
  regrid     MS OUT [--outframe BARY] [--nchan N --start F --width W]: Doppler-regrid to BARY or LSRK on one grid, into a new MS (L6, CASA mstransform regridms)
  doppler-factors MS OUT [--outframe BARY]: the frame factor of every row, for gemclean -doppler-factors (Doppler correction in the gridder, no resampled MS; #226), and the common grid as -doppler-grid
  cube       NAME [--kind image] [--ms MS] [--velocity] [--drop-stokes]: one FITS cube from gemclean's per-channel files, per-plane beams in a BEAMS table (L10)
  imcontsub  CUBE [--mask MASK] [--segments KMS]: image-plane continuum subtraction, contsub's per-pixel B-spline (L12, CARACal imcontsub)
  qa         CUBE [--ms MS]: per-channel rms against the predicted natural noise, flag fraction and continuum residual, as JSON (L13)
  mask       CUBE [-o MASK]: a 3-D clean mask by smooth+clip and a linker (L9, SoFiA-2's algorithm, CARACal's kernels)
  sofia      CUBE --outdir DIR [--set KEY=VALUE]: run an installed SoFiA-2 for the source catalogue (L14; GPL-3.0+, a separate program)
  transfer-model MS --name NAME [--channels-out N] [--spectral-pol K]: predict the continuum model images into MODEL_DATA at the native channels (L4)
  caracal    CONFIG: map a CARACal 1.2.2 line section onto rang's `line` keys, and name every key rang refuses
  image      MS --name NAME [--batch K] [--mask CUBE] -- OPTIONS: a cube by gemclean in channel batches, each channel as a one-channel run (L8)
```

```text
$ rang-core line subtract -h
usage: rang-core line subtract [-h] [--add] [--column COLUMN] [--model MODEL]
                               ms

CORRECTED_DATA -= MODEL_DATA, guarded against a second subtraction (L5,
CARACal subtractmodelcol)

positional arguments:
  ms               the Measurement Set, written in place

options:
  -h, --help       show this help message and exit
  --add            add the model back (undo a recorded subtraction)
  --column COLUMN  the data column (CORRECTED_DATA)
  --model MODEL    the model column (MODEL_DATA)
```

```text
$ rang-core line uvcontsub -h
usage: rang-core line uvcontsub [-h] [--fitspw FITSPW] [--exclude EXCLUDE]
                                [--fitorder FITORDER] [--column COLUMN]
                                ms

subtract a polynomial continuum per row and correlation fitted over line-free
channels (L7, CASA uvcontsub)

positional arguments:
  ms                   the Measurement Set, written in place

options:
  -h, --help           show this help message and exit
  --fitspw FITSPW      the line-free channels to fit, CASA style:
                       '0:100~400;600~900', '1400~1410MHz' (default: every
                       channel, as CARACal)
  --exclude EXCLUDE    channels to leave out of the fit (the line), same
                       syntax
  --fitorder FITORDER  polynomial order (1)
  --column COLUMN      the data column (CORRECTED_DATA)
```

```text
$ rang-core line regrid -h
usage: rang-core line regrid [-h] [--outframe {BARY,LSRK,TOPO}]
                             [--nchan NCHAN] [--start START] [--width WIDTH]
                             [--restfreq RESTFREQ]
                             [--interpolation {nearest,linear}]
                             [--datacolumn {corrected,data,all}]
                             [--weights {casa,propagated}] [--overwrite]
                             ms out

Doppler-regrid to BARY or LSRK on one grid, into a new MS (L6, CASA
mstransform regridms)

positional arguments:
  ms                    the Measurement Set (read only)
  out                   the new Measurement Set to write

options:
  -h, --help            show this help message and exit
  --outframe {BARY,LSRK,TOPO}
                        (BARY)
  --nchan NCHAN         output channels
  --start START         first output channel: 1.41GHz or -50km/s
  --width WIDTH         channel width: 26.123kHz or 5.5km/s
  --restfreq RESTFREQ   rest frequency for velocities (HI: 1.420405752GHz)
  --interpolation {nearest,linear}
                        (nearest)
  --datacolumn {corrected,data,all}
                        corrected: CORRECTED_DATA into DATA (CARACal); all:
                        every data column
  --weights {casa,propagated}
                        casa: CASA mstransform's WEIGHT_SPECTRUM rule (picked
                        or interpolated, times output over input channel
                        width); propagated: the inverse of the propagated
                        variance (casa)
  --overwrite           replace OUT if it exists
```

```text
$ rang-core line doppler-factors -h
usage: rang-core line doppler-factors [-h] [--outframe {BARY,LSRK}]
                                      [--field FIELD]
                                      ms out

the frame factor of every row, for gemclean -doppler-factors (Doppler
correction in the gridder, no resampled MS; #226), and the common grid as
-doppler-grid

positional arguments:
  ms                    the Measurement Set (read only)
  out                   the factor file to write

options:
  -h, --help            show this help message and exit
  --outframe {BARY,LSRK}
                        (BARY)
  --field FIELD         FIELD_ID whose rows set the common grid (repeat;
                        default every field)
```

```text
$ rang-core line cube -h
usage: rang-core line cube [-h] [-o OUT]
                           [--kind {image,residual,model,psf,dirty}] [--ms MS]
                           [--specsys {BARYCENT,LSRK,TOPOCENT}]
                           [--restfreq RESTFREQ] [--velocity] [--drop-stokes]
                           [--keep-empty] [--overwrite]
                           name

one FITS cube from gemclean's per-channel files, per-plane beams in a BEAMS
table (L10)

positional arguments:
  name                  gemclean's -name: reads <name>-NNNN-<kind>.fits

options:
  -h, --help            show this help message and exit
  -o, --out OUT         the cube (default <name>-<kind>-cube.fits)
  --kind {image,residual,model,psf,dirty}
                        which products to stack (repeatable; default every one
                        found)
  --ms MS               take SPECSYS from this MS's MEAS_FREQ_REF
  --specsys {BARYCENT,LSRK,TOPOCENT}
                        SPECSYS to write
  --restfreq RESTFREQ   RESTFRQ (HI: 1.420405752GHz)
  --velocity            a radio velocity axis (VRAD)
  --drop-stokes         write NAXIS = 3
  --keep-empty          keep all-zero channels as zeros (default: blanked to
                        NaN)
  --overwrite           replace existing cubes
```

```text
$ rang-core line imcontsub -h
usage: rang-core line imcontsub [-h] [--prefix PREFIX] [--mask MASK]
                                [--order ORDER] [--segments SEGMENTS]
                                [--seed SEED] [--no-jitter]
                                [--fit-tol FIT_TOL] [--overwrite]
                                cube

image-plane continuum subtraction, contsub's per-pixel B-spline (L12, CARACal
imcontsub)

positional arguments:
  cube                 the line cube (FITS, FREQ axis)

options:
  -h, --help           show this help message and exit
  --prefix PREFIX      writes PREFIX-cont.fits and PREFIX-line.fits (default
                       <cube>-contsub)
  --mask MASK          mask cube, non-zero on the line (e.g. SoFiA-2's)
  --order ORDER        spline order (3)
  --segments SEGMENTS  knot spacing in km/s (1000)
  --seed SEED          knot jitter seed (0)
  --no-jitter          knots on the grid
  --fit-tol FIT_TOL    percent masked above which a spectrum is not fitted (0:
                       fit all)
  --overwrite
```

```text
$ rang-core line qa -h
usage: rang-core line qa [-h] [--ms MS] [-o OUT] cube

per-channel rms against the predicted natural noise, flag fraction and
continuum residual, as JSON (L13)

positional arguments:
  cube           the line cube (FITS, FREQ axis)

options:
  -h, --help     show this help message and exit
  --ms MS        the MS it was made from: predicted noise, flags
  -o, --out OUT  the JSON record (default <cube>-qa.json)
```

```text
$ rang-core line mask -h
usage: rang-core line mask [-h] [-o OUT] [--kernels-xy KERNELS_XY]
                           [--kernels-z KERNELS_Z] [--threshold THRESHOLD]
                           [--replacement REPLACEMENT] [--statistic {mad,std}]
                           [--flux-range {negative,positive,full}] [--no-link]
                           [--min-xy MIN_XY] [--min-z MIN_Z] [--radius RADIUS]
                           [--keep-negative] [--scale-noise {none,spectral}]
                           [--boxcar-f64] [--overwrite]
                           cube

a 3-D clean mask by smooth+clip and a linker (L9, SoFiA-2's algorithm,
CARACal's kernels)

positional arguments:
  cube                  the line cube (FITS, 3-D or one Stokes plane)

options:
  -h, --help            show this help message and exit
  -o, --out OUT         the mask cube (default <cube>-mask.fits)
  --kernels-xy KERNELS_XY
                        Gaussian FWHM in pixels, comma-separated, 0 = none
                        (0,3,6)
  --kernels-z KERNELS_Z
                        boxcar widths in channels, odd, comma-separated, 0 =
                        none (0,3,7,15)
  --threshold THRESHOLD
                        in sigma (4)
  --replacement REPLACEMENT
                        masked voxels become ±this × rms before smoothing;
                        negative: off (2)
  --statistic {mad,std}
  --flux-range {negative,positive,full}
  --no-link             keep every detected voxel
  --min-xy MIN_XY       linker: pixels (5)
  --min-z MIN_Z         linker: channels (5)
  --radius RADIUS       linker: merge radius z,y,x (1,1,1)
  --keep-negative
  --scale-noise {none,spectral}
                        spectral: divide each channel by its own noise first
                        (SoFiA-2 scaleNoise, CARACal's default)
  --boxcar-f64          keep the boxcars' running sums in float64 (default
                        float32; research/line-precision-547.md)
  --overwrite
```

```text
$ rang-core line sofia -h
usage: rang-core line sofia [-h] --outdir OUTDIR [--name NAME]
                            [--kernels-xy KERNELS_XY] [--kernels-z KERNELS_Z]
                            [--threshold THRESHOLD] [--set KEY=VALUE]
                            [--sofia SOFIA]
                            cube

run an installed SoFiA-2 for the source catalogue (L14; GPL-3.0+, a separate
program)

positional arguments:
  cube                  the line cube (FITS)

options:
  -h, --help            show this help message and exit
  --outdir OUTDIR       SoFiA-2's output directory
  --name NAME           output file name stem (default the cube's)
  --kernels-xy KERNELS_XY
  --kernels-z KERNELS_Z
  --threshold THRESHOLD
  --set KEY=VALUE       any other SoFiA-2 parameter, repeated
  --sofia SOFIA         the SoFiA-2 executable (default sofia on PATH)
```

```text
$ rang-core line transfer-model -h
usage: rang-core line transfer-model [-h] --name NAME [--field FIELD]
                                     [--channels-out CHANNELS_OUT]
                                     [--spectral-pol SPECTRAL_POL]
                                     [--column COLUMN]
                                     ms

predict the continuum model images into MODEL_DATA at the native channels (L4)

positional arguments:
  ms                    the line Measurement Set (native channels)

options:
  -h, --help            show this help message and exit
  --name NAME           the model images: NAME-model.fits or
                        NAME-000k-model.fits
  --field FIELD         FIELD name or id (0)
  --channels-out CHANNELS_OUT
                        model images (1)
  --spectral-pol SPECTRAL_POL
                        fit a per-pixel polynomial of this degree in frequency
                        and evaluate it at every channel (default: each
                        channel takes its group's image, as WSClean -predict)
  --column COLUMN
```

```text
$ rang-core line caracal -h
usage: rang-core line caracal [-h] config

map a CARACal 1.2.2 line section onto rang's `line` keys, and name every key
rang refuses

positional arguments:
  config      a CARACal 1.2.2 configuration (or its line section)

options:
  -h, --help  show this help message and exit
```

```text
$ rang-core line image -h
usage: rang-core line image [-h] --name NAME [--channels CHANNELS]
                            [--batch BATCH] [--mask MASK]
                            ms

a cube by gemclean in channel batches, each channel as a one-channel run (L8)

positional arguments:
  ms                   the Measurement Set (line MS, one spectral window)

options:
  -h, --help           show this help message and exit
  --name NAME          writes NAME-NNNN-<kind>.fits
  --channels CHANNELS  first~last channel (default every channel)
  --batch BATCH        channels per gemclean process (16)
  --mask MASK          mask cube, one plane per channel (each channel then
                       alone)

gemclean's own options (-size, -scale, -weight, -niter, ...) follow --
```

## `mcp`

```text
$ rang-core mcp -h
usage: rang-core mcp [-h] [--allow-write] [--root DIR]

Serve rang-core's tools to an agent over the Model Context Protocol (stdio;
research/mcp-server.md). Read-only tools by default. Needs the extra: pip
install 'rang-core[mcp]'. Stages: flag, calibrate, apply, image, selfcal.

options:
  -h, --help     show this help message and exit
  --allow-write  also offer run and gemclean, each confirmed by a token from a
                 first call that writes nothing; every MS write saves a flag
                 version first
  --root DIR     accept only path arguments inside DIR (repeatable; default:
                 any path)
```

## `watch`

```text
$ rang-core watch -h
usage: rang-core watch [-h] [--once] [--json] [--interval S] PATH [PATH ...]

Follow run directories or output directories without touching them. Reports
each stage's status and time, whether its process is still there, spool tasks
and worker heartbeats, receipts, the newest file and the last log line. This
is liveness, not progress: it cannot say how far a running stage has got.

positional arguments:
  PATH          a run directory, a Measurement Set that has one beside it
                (<ms>.rang-run), a spool directory (data.spool), or any
                directory a job writes into

options:
  -h, --help    show this help message and exit
  --once        report once and exit
  --json        one JSON object per report, on one line
  --interval S  seconds between reports (default 30)
```

## `spool`

```text
$ rang-core spool -h
usage: rang-core spool [-h] {submit,status,stop} ...

Start, follow and stop the workers of a spool executor (data.executor: spool)
on this host or through Slurm or PBS (research/multinode-2.md). The MS, the
spool and this Python environment must be on a filesystem every node mounts at
the same path.

positional arguments:
  {submit,status,stop}
    submit              start workers: local processes, a Slurm job array or a
                        PBS array job
    status              workers, tasks and launches of a spool (read-only)
    stop                ask the workers to exit; --cancel also cancels the
                        jobs

options:
  -h, --help            show this help message and exit
```

```text
$ rang-core spool submit -h
usage: rang-core spool submit [-h] --scheduler {local,slurm,pbs,torque}
                              --workers WORKERS [--threads THREADS]
                              [--mem-gb MEM_GB] [--walltime WALLTIME]
                              [--idle-exit IDLE_EXIT] [--name NAME]
                              [--python PYTHON] [--dry-run] [--clear-stop]
                              [--json] [--directive DIRECTIVE]
                              spool

Write a worker script into SPOOL/launch/ and submit it (one worker per array
task). --directive adds a line to the script's header, e.g.
--directive=--account=X (Slurm) or --directive='-q normal' (PBS).

positional arguments:
  spool                 the spool directory (data.spool), absolute

options:
  -h, --help            show this help message and exit
  --scheduler {local,slurm,pbs,torque}
  --workers WORKERS     number of workers
  --threads THREADS     threads per worker
  --mem-gb MEM_GB       memory per worker, GB
  --walltime WALLTIME   [D-]HH:MM:SS per worker
  --idle-exit IDLE_EXIT
                        a worker exits after this many idle seconds (default
                        600)
  --name NAME           the job name
  --python PYTHON       the workers' interpreter (default: this one)
  --dry-run             write the script, submit nothing
  --clear-stop          remove a stop file left in SPOOL
  --json                print the launch record as JSON
  --directive DIRECTIVE
                        an extra scheduler directive for the script's header
                        (repeatable)
```

```text
$ rang-core spool status -h
usage: rang-core spool status [-h] [--json] spool

positional arguments:
  spool

options:
  -h, --help  show this help message and exit
  --json
```

```text
$ rang-core spool stop -h
usage: rang-core spool stop [-h] [--cancel] spool

positional arguments:
  spool

options:
  -h, --help  show this help message and exit
  --cancel    scancel / qdel the recorded jobs
```

## `research`

```text
$ rang-core research -h
usage: rang-core [--receipt PATH | --no-receipt] [--no-pin-threads] research STAGE VERB ARGS...

stages and verbs:
  injections      run | compare | archive
                  injection campaign (research/core-phase3.md)
  actions         run | compare | archive
                  patch-removal actions stage (research/core-phase3-actions.md)
  prospective     run | compare | archive
                  prospective track (research/core-phase3b.md)
  signal          run | compare | archive
                  signal track (research/core-phase3c-b.md)
  trend           mirror | run | compare | archive
                  trend track on a core-solved mirror (research/core-phase3-trend.md)
  imaging         run | replay | compare | archive | legacy-archive
                  imaging track replay, task I (research/core-i-imaging-replay.md)
  campaign        run | precondition | compare | archive | legacy-archive
                  LUNO campaign, task K (research/core-k-luno-campaign.md)
  campaign-array  run | precondition | compare | archive | legacy-archive
                  LUNO whole-array campaign, task L1 (research/luno-array-campaign.md)
  campaign-1830   fetch | run | precondition | compare | archive | legacy-archive
                  PKS 1830 campaign, task L2 (research/luno-1830-campaign.md)
  campaign-fieldmodel fetch | run | compare | archive | legacy-archive
                  PKS 1934-638 field-model arms, task L1-M (research/l1-model-completeness.md)
  wgridder        compare | archive
                  exact w-gridder ported from ducc0, task DF1 (research/df1-wgridder.md)
  flags           run | compare | archive
                  Tricolour strategies, task D (research/core-d-tricolour.md)
  weights         compare
                  imaging weights and Stokes I, task B (research/core-b-weighting.md)
  gridder         run | compare | archive
                  w-stacking gridder, task C (research/core-c-gridder.md)
  ms              compare
                  Measurement Set reader, task E (research/core-e-ms-reader.md)
  meerkat         fetch | compare
                  MeerKAT MVFv4 archives through katdal, task MK1 (research/mk1-katdal.md)
  section6        run | compare | archive
                  zarr-to-survey chain (research/core-section6.md)
  backends        compare
                  two suite directories, file by file (research/core-j-packaging.md)
  bench           f | p1 | p2 | p3 | p4 | p5 | p6
                  benchmarks (research/core-f-performance.md, p1-p6)

other research commands:
  environment     RUN_DIR: record the interpreter and the frozen solver's absence
  compare         STAGE RESULT ORACLE RECEIPT: legacy form (adds `comparator`)
  trend-mirror    MIRROR SOURCE: legacy form of `trend mirror`

`rang-core research STAGE -h` describes a stage's verbs. `compare` takes
the arguments of examples/compare_core_<stage>.py or of the stage's checker.
```

## `research injections`

```text
$ rang-core research injections -h
usage: rang-core research injections VERB ARGS...

injection campaign (research/core-phase3.md)

  run             rang.core_cli.injections (-h for arguments)
  compare         rang.core_compare 'injections': the arguments of examples/compare_core_injections.py
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
```

```text
$ rang-core research injections run -h
usage: rang-core research injections run [-h] [--seed SEED]
                                         [--strengths STRENGTHS [STRENGTHS ...]]
                                         [--patterns PATTERNS [PATTERNS ...]]
                                         [--iterations ITERATIONS]
                                         run_dir prepared_dir

positional arguments:
  run_dir
  prepared_dir

options:
  -h, --help            show this help message and exit
  --seed SEED
  --strengths STRENGTHS [STRENGTHS ...]
  --patterns PATTERNS [PATTERNS ...]
  --iterations ITERATIONS
```

## `research actions`

```text
$ rang-core research actions -h
usage: rang-core research actions VERB ARGS...

patch-removal actions stage (research/core-phase3-actions.md)

  run             rang.core_cli.actions (-h for arguments)
  compare         rang.core_compare 'actions': the arguments of examples/compare_core_actions.py
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
```

```text
$ rang-core research actions run -h
usage: rang-core research actions run [-h] [--seed SEED]
                                      [--action-count ACTION_COUNT]
                                      [--iterations ITERATIONS]
                                      run_dir prepared_dir

positional arguments:
  run_dir
  prepared_dir

options:
  -h, --help            show this help message and exit
  --seed SEED
  --action-count ACTION_COUNT
  --iterations ITERATIONS
```

## `research prospective`

```text
$ rang-core research prospective -h
usage: rang-core research prospective VERB ARGS...

prospective track (research/core-phase3b.md)

  run             rang.core_cli.prospective (-h for arguments)
  compare         rang.core_compare 'prospective': the arguments of examples/compare_core_prospective.py
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
```

```text
$ rang-core research prospective run -h
usage: rang-core research prospective run [-h] [--iterations ITERATIONS]
                                          run_dir inputs_dir

positional arguments:
  run_dir
  inputs_dir

options:
  -h, --help            show this help message and exit
  --iterations ITERATIONS
```

## `research signal`

```text
$ rang-core research signal -h
usage: rang-core research signal VERB ARGS...

signal track (research/core-phase3c-b.md)

  run             rang.core_cli.signal (-h for arguments)
  compare         rang.core_compare 'signal': the arguments of examples/compare_core_signal.py
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
```

```text
$ rang-core research signal run -h
usage: rang-core research signal run [-h] [--iterations ITERATIONS]
                                     run_dir inputs_dir uvw_dir

positional arguments:
  run_dir
  inputs_dir
  uvw_dir

options:
  -h, --help            show this help message and exit
  --iterations ITERATIONS
```

## `research trend`

```text
$ rang-core research trend -h
usage: rang-core research trend VERB ARGS...

trend track on a core-solved mirror (research/core-phase3-trend.md)

  mirror          rang.core_cli.trend_mirror (-h for arguments)
  run             rang.core_cli.trend (-h for arguments)
  compare         rang.core_compare 'trend': the arguments of examples/compare_core_trend.py
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
```

```text
$ rang-core research trend mirror -h
usage: rang-core research trend mirror [-h] mirror_dir source_dir

positional arguments:
  mirror_dir
  source_dir

options:
  -h, --help  show this help message and exit
```

```text
$ rang-core research trend run -h
usage: rang-core research trend run [-h] run_dir mirror_dir

positional arguments:
  run_dir
  mirror_dir

options:
  -h, --help  show this help message and exit
```

## `research imaging`

```text
$ rang-core research imaging -h
usage: rang-core research imaging VERB ARGS...

imaging track replay, task I (research/core-i-imaging-replay.md)

  run             rang.core_cli.imaging (-h for arguments)
  replay          examples/run_core_imaging.py, unchanged (run plus both comparisons)
  compare         rang.core_compare 'imaging': the arguments of examples/compare_core_imaging.py
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
  legacy-archive  examples/archive_core_imaging.py, unchanged
```

```text
$ rang-core research imaging run -h
usage: rang-core research imaging run [-h] [--archive-dir ARCHIVE_DIR]
                                      [--export-dir EXPORT_DIR]
                                      [--gridder {wstack,wgrid}]
                                      run_dir

positional arguments:
  run_dir

options:
  -h, --help            show this help message and exit
  --archive-dir ARCHIVE_DIR
  --export-dir EXPORT_DIR
  --gridder {wstack,wgrid}
```

## `research campaign`

```text
$ rang-core research campaign -h
usage: rang-core research campaign VERB ARGS...

LUNO campaign, task K (research/core-k-luno-campaign.md)

  run             rang.core_cli.campaign (-h for arguments)
  precondition    examples/precondition_luno_campaign.py, unchanged
  compare         examples/check_luno_campaign.py, unchanged (the K checker)
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
  legacy-archive  examples/archive_luno_campaign.py, unchanged
```

```text
$ rang-core research campaign run -h
usage: rang-core research campaign run [-h] [--precondition PRECONDITION]
                                       [--workers WORKERS]
                                       [--gridder {wstack,wgrid}]
                                       run_dir

positional arguments:
  run_dir

options:
  -h, --help            show this help message and exit
  --precondition PRECONDITION
  --workers WORKERS
  --gridder {wstack,wgrid}
```

## `research campaign-array`

```text
$ rang-core research campaign-array -h
usage: rang-core research campaign-array VERB ARGS...

LUNO whole-array campaign, task L1 (research/luno-array-campaign.md)

  run             examples/run_luno_array.py, unchanged (--gridder wstack|wgrid)
  precondition    examples/precondition_luno_array.py, unchanged
  compare         examples/check_luno_array.py, unchanged (the L1 checker)
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
  legacy-archive  examples/archive_luno_array.py, unchanged
```

## `research campaign-1830`

```text
$ rang-core research campaign-1830 -h
usage: rang-core research campaign-1830 VERB ARGS...

PKS 1830 campaign, task L2 (research/luno-1830-campaign.md)

  fetch           examples/fetch_luno_1830.py, unchanged
  run             examples/run_luno_1830.py, unchanged (--gridder wstack|wgrid)
  precondition    examples/precondition_luno_1830.py, unchanged
  compare         examples/check_luno_1830.py, unchanged (the L2 checker)
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
  legacy-archive  examples/archive_luno_1830.py, unchanged
```

## `research campaign-fieldmodel`

```text
$ rang-core research campaign-fieldmodel -h
usage: rang-core research campaign-fieldmodel VERB ARGS...

PKS 1934-638 field-model arms, task L1-M (research/l1-model-completeness.md)

  fetch           examples/fetch_l1m.py, unchanged
  run             examples/run_l1m.py, unchanged (--gridder wstack|wgrid)
  compare         examples/check_l1m.py, unchanged (the L1-M checker)
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
  legacy-archive  examples/archive_l1m.py, unchanged
```

## `research wgridder`

```text
$ rang-core research wgridder -h
usage: rang-core research wgridder VERB ARGS...

exact w-gridder ported from ducc0, task DF1 (research/df1-wgridder.md)

  compare         examples/compare_core_wgridder.py, unchanged (item0 | gates | threads)
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
```

## `research flags`

```text
$ rang-core research flags -h
usage: rang-core research flags VERB ARGS...

Tricolour strategies, task D (research/core-d-tricolour.md)

  run             examples/run_core_flags.py, unchanged
  compare         rang.core_compare 'flags': the arguments of examples/compare_core_flags.py
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
```

## `research weights`

```text
$ rang-core research weights -h
usage: rang-core research weights VERB ARGS...

imaging weights and Stokes I, task B (research/core-b-weighting.md)

  compare         rang.core_compare 'weights': the arguments of examples/compare_core_weights.py
```

## `research gridder`

```text
$ rang-core research gridder -h
usage: rang-core research gridder VERB ARGS...

w-stacking gridder, task C (research/core-c-gridder.md)

  run             examples/run_core_gridder.py, unchanged
  compare         rang.core_compare 'gridder': the arguments of examples/compare_core_gridder.py
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
```

## `research ms`

```text
$ rang-core research ms -h
usage: rang-core research ms VERB ARGS...

Measurement Set reader, task E (research/core-e-ms-reader.md)

  compare         examples/check_ms_reader.py, unchanged (the E checker)
```

## `research meerkat`

```text
$ rang-core research meerkat -h
usage: rang-core research meerkat VERB ARGS...

MeerKAT MVFv4 archives through katdal, task MK1 (research/mk1-katdal.md)

  fetch           examples/fetch_meerkat_mvf.py, unchanged
  compare         examples/check_meerkat_loader.py, unchanged (the MK1 checker)
```

## `research section6`

```text
$ rang-core research section6 -h
usage: rang-core research section6 VERB ARGS...

zarr-to-survey chain (research/core-section6.md)

  run             examples/prototype_section6.py, unchanged
  compare         examples/check_section6.py, unchanged (the section 6 checker)
  archive         RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a rang.archive
```

## `research backends`

```text
$ rang-core research backends -h
usage: rang-core research backends VERB ARGS...

two suite directories, file by file (research/core-j-packaging.md)

  compare         rang.core_compare 'backends': the arguments of examples/compare_core_backends.py
```

## `research bench`

```text
$ rang-core research bench -h
usage: rang-core research bench VERB ARGS...

benchmarks (research/core-f-performance.md, p1-p6)

  f               examples/bench_core_f.py, unchanged
  p1              examples/bench_p1_solver.py, unchanged
  p2              examples/bench_p2_gridder.py, unchanged
  p3              examples/bench_p3_flags.py, unchanged
  p4              examples/bench_p4_eigen.py, unchanged
  p5              examples/bench_p5_memory.py, unchanged
  p6              examples/bench_p6_hotspots.py, unchanged
```

## `research environment`

```text
$ rang-core research environment -h
usage: rang-core research environment [-h] run_dir

positional arguments:
  run_dir

options:
  -h, --help  show this help message and exit
```

## `check`

```text
$ rang-core check -h
usage: rang-core check [-h] [--rust | --python | --all] [--only ONLY]
                       [--skip SKIP] [--json JSON] [--fail-fast]
                       [--pytest-paths PYTEST_PATHS] [--rebuild]

The full local checks, portable: `rang-core check` = `python -m rang.check`

options:
  -h, --help            show this help message and exit
  --rust                the Rust steps only
  --python              the Python steps only
  --all                 every step (default)
  --only ONLY           comma-separated step names
  --skip SKIP           comma-separated step names
  --json JSON           write each step's status and wall time
  --fail-fast           stop after the first failing step
  --pytest-paths PYTEST_PATHS
                        comma-separated test files: pytest runs only these
  --rebuild             run ext-build even when its inputs and the installed
                        extension are those of the last successful build
```

## `gemclean`

```text
$ gemclean -h
gemclean: usage: gemclean [options] <ms> [<ms> ...]
       gemclean -version

  Several Measurement Sets are imaged as one, their rows concatenated in the
  order given; they must share the band and the imaged field's phase centre,
  and the model column is written to each (issue #135).

  -name <prefix>            output prefix (default gemclean)
  -size <width> <height>    image size in pixels (square, even)
  -scale <angle>            pixel size: 8asec, 1.5amin, 0.002deg, 500mas (plain number: degrees)
  -weight <mode> [robust]   natural | uniform | briggs <robust> (default uniform)
  -super-weight <f>         weight-grid cells f times the uv cell (WSClean's; default 1, below 1
                            for subpixel weighting; CASA's superuniform)
  -weighting-rank-filter <l>
                            clip weight-grid cells above l times their local mean (WSClean's;
                            default 3; below 1: off)
  -weighting-rank-filter-size <n>
                            the rank filter's window, cells (default 16)
  -niter <n>                maximum number of components (default 0: dirty image only)
  -gain <g>                 loop gain (default 0.1)
  -mgain <g>                end every minor cycle at (1 - g) of its first peak, as WSClean's -mgain
                            (without it: the measured rule below, with g = 0.95 for the first cycle)
  -mgain-misfit <f>         end it instead when a fraction f of the misfit has gone (with the forcing rule)
  -stale-rule <rho>         end it at rho times the pointwise error measured by the last major cycle,
                            per unit of flux cleaned (default 1; the first cycle uses -mgain as g);
                            wins over -mgain as a rule, whatever the order
  -stale-floor <f>          also end a later cycle at f of its first peak, under the measured rule
                            (default 0.01; 0: no floor; research/stale-floor.md)
  -stop-tolerance <e>       also end the run when the exact peak after a major cycle is below
                            (1 + e) times the threshold; the minor cycles still clean to the
                            threshold (default 0.02; 0: the exact stop; 0 and not settable with
                            -auto-mask, -multiscale and the joins; research/stop28-default.md)
  -stop-rule <rule>         certified: end a cycle at the proved rule, kappa |r_p| <= the bound on
                            the beam error at the pick (research/stop-rule-theorem.md); wins over
                            the other rules. The default is the rules above
  -stop-rule-kappa <k>      kappa of -stop-rule certified (default 0.5; descent needs k < 1 - gain/2)
  -stop-rule-samples <n>    0: the bound on Chebyshev nodes, a supremum in eta on paper (default);
                            n > 0: n uniform samples of eta, cheaper and only measured
  -stop-rule-bound <kind>   envelope (default) or radial, the cheaper and looser form
  -minor-to-threshold       never hand back before the threshold
  -nmiter <n>               maximum number of major cycles (default 20)
  -threshold <Jy>           absolute stopping threshold (alias -abs-threshold)
  -auto-threshold <sigma>   stopping threshold in robust sigma (1.4826 MAD) of the residual
  -patch <pixels>           half-width of the beam patch subtracted per step (default 64)
  -theta <t>                forcing parameter of the major-cycle rule (default 0.5)
  -drift <d>                resync when |r_p - r~_p| > d |r~_p| (default 0.1)
  -tau-min <t>              resync when the weak-greedy certificate falls below t (default 0.5)
  -resync-every <k>         resync after k components (default 2000)
  -data-column <name>       default CORRECTED_DATA if present, else DATA
  -apply-diagonal-gains <file>
                            correct every selected row by a self-calibration round's
                            diagonal gains as it is read (a sidecar the pipeline writes;
                            research/p9-selfcal-io.md section 6)
  -field <id>               field id (default 0)
  -scans <list>             only the rows of these scans, comma-separated (rang's own;
                            also the rows the model column gets; research/w6-imaging-inputs.md)
  -unit-weights             every correlation weighs 1 in place of WEIGHT_SPECTRUM or WEIGHT,
                            flags still applied (rang's own; not -weight uniform)
  -j <threads>              worker threads (default: RAYON_NUM_THREADS, which heavy_lock.py run
                            sets to the hold's slots, else all cores)
  -wgridder-accuracy <eps>  gridder accuracy (default 1e-4; research/g7-defaults.md)
  -no-wgridding             disable the w-term
  -single                   grid in single precision (the default when the accuracy is 1e-5 or
                            coarser, so 1e-4 by default; research/g7-defaults.md)
  -double                   grid in double precision (the default for an accuracy finer than
                            1e-5; -wgridder-accuracy 1e-6 alone gives the form before G7)
  -gram-operator S,THETA    major cycles without visibilities: the w-node Toeplitz
                            operator of research/gridder-theory.md, S stencil nodes
                            at phase step THETA; prototype, off by default; the final
                            residual is still one exact pass through the gridder
  -no-plan-reuse            replan every gridder call (same images, for comparison)
  -reorder                  with several polarisations: keep each polarisation's read and each
                            entry's visibilities in temporary files, read back where used (same
                            images, less memory; research/gemclean-memory2.md, -memory3.md); the
                            default with -join-polarizations; ignored, with a warning, for one
                            polarisation; with -channel-range or -average-channels > 1 each
                            polarisation is read whole first. The files take 12 B per row, channel
                            and polarisation read plus 8 B per weighted visibility and polarisation
                            (about 28 GB for 115,000 rows of 4096 channels in IQUV); a killed run
                            leaves them (<name>-*.tmp, *.spill)
  -no-reorder               keep all of that in memory, also with -join-polarizations
  -temp-dir <dir>           where -reorder's files and the joined runs' dirty-image spill files
                            (<name>-dirty-<n>.spill) go (default: the directory of -name)
  -beam-no-w                the 2n beam without the w-term (the major cycle keeps it)
  -beam-band                resyncs use the beam's spectrum only as far as the longest baseline and
                            the w-term reach; what is left out is logged
  -floor-iterations <n>     estimate Q_inf by n conjugate-gradient iterations (default 0: off)
  -audit                    recompute every exact peak by brute force and report the largest error
  -simd <level>             cap the kernels at scalar | avx2 | avx512
  -bitpix <32|64>           FITS sample format (default 32)
  -tile <pixels>            tile side of the argmax (default 64)
  -eager-tiles              rescan every tile a patch touches (same picks, for comparison)
  -no-restore               do not write the restored image
  -memory-report            print the heap held per phase and the main buffers' sizes
                            (always in -report.json)
  -memory-limit <GiB>       stop before the PSF pass when the estimated peak resident memory is
                            above GiB (rang-core passes data.memory_limit_gb); estimated with one
                            polarisation on the single-image path and for -multiscale with
                            -channels-out above 1, elsewhere not checked
                            (research/gemclean-memlimit.md, research/multiscale-memlimit.md)

Model column (research/g6-predict.md; WSClean's options):
  -update-model-required    after imaging, predict the model images just written into the
                            model column of the selected rows (the default)
  -no-update-model-required do not write the Measurement Set
  -predict                  no imaging: predict the existing <name>-model.fits (with
                            -channels-out n, <name>-0000-model.fits ...) into the model column
  -model-column <name>      the column written (default MODEL_DATA; added if missing); never
                            DATA, nor the column being imaged
  -start-model <prefix>     start from the model images of an earlier run, <prefix>-model.fits
                            (with -channels-out n, <prefix>-0000-model.fits ...) on this run's
                            grid (size, scale and phase centre; refused otherwise): the
                            residual is taken against start + what this run adds, the model
                            images written and predicted are the sum, and -dirty.fits holds
                            the residual of the start model. Stokes I; not with -predict,
                            -replay, -replay-dump, -stop-rule certified, -gram-operator,
                            -floor-iterations or -audit. The images' frequencies must be
                            this run's output channels' (within 1 kHz). With an automatic
                            mask and no <prefix>-masks.fits the masks start empty, with a
                            warning (research/selfcal-warm-start.md)

Minor-loop replay (docs/agents/dev-fixtures.md; joined channels):
  -replay-dump <dir>        also write each channel's dirty image and 2n PSF, f64, into dir
  -replay                   no visibilities: the positional argument is a -replay-dump
                            directory, deconvolved with the image-domain beam as major cycle

Channels (research/g3-spectral.md; WSClean's options):
  -channels-out <n>         image n output channels, <name>-0000-<kind>.fits and the
                            weighted MFS images <name>-MFS-<kind>.fits (default 1)
  -join-channels            deconvolve the output channels together: peaks on the
                            weighted sum, a component in every channel
  -fit-spectral-pol <n>     fit an n-term polynomial in nu/nu_ref - 1 to every
                            component's channel values (needs -join-channels)
  -channel-range <s> <e>    image the channels s to e - 1 (ascending frequency)
  -average-channels <n>     average n adjacent channels before imaging (rang's own:
                            Stokes I weighted means, the weights summed); prints the
                            predicted peak loss of the bandwidth decorrelation this adds
                            (research/gate3c-averaging.md) and warns above 1 % at the
                            image half-width
  -average-channels-max-loss <f>  average fewer channels when needed: the largest factor up
                            to -average-channels whose predicted peak loss at the image
                            half-width (natural weights) is at most f (rang's own)
  -doppler-factors <file>   grid each visibility at its own barycentric or LSRK frequency
                            (issue #226): the frame factor of every MS row, as
                            `rang-core line doppler-factors` writes it; needs -doppler-grid
                            and -no-update-model-required (rang's own, off by default)
  -doppler-grid <start> <width> <n>  the output channels in the frame: n channels
                            centred at start + j * width (Hz)
  -doppler-mode <bin|split> bin (default): a visibility goes whole to the channel
                            nearest its frame frequency (tclean's channel map); split:
                            its weight is shared between the two channels around it
  -mf-weighting             one weight grid for all output channels (the default
                            with -join-channels)
  -no-mf-weighting          weights per output channel (the default without it)

Polarisations (research/g9-stokes.md; WSClean's options, linear feeds):
  -pol <list>               I, Q, U, V, XX, YY in any combination (default I), as WSClean
                            parses it (iquv, xx,yy); several write <name>[-0000]-<pol>-<kind>.fits
                            and one <name>[-0000]-psf.fits from the first polarisation
  -join-polarizations       deconvolve the polarisations together: peaks on their
                            normalised sum (WSClean 3.7's default loop), a component in each

Multiscale (research/g5-multiscale.md; WSClean's options and defaults):
  -multiscale               clean on several scales (radler's multiscale algorithm with
                            its sub-minor loop); takes -mgain, the measured rule or
                            -minor-to-threshold
  -multiscale-scales <list> scales in pixels, comma-separated (default: 0, then 4, 8, 16, ...
                            times the theoretic beam, below half the image)
  -multiscale-max-scales <n> at most n automatic scales (default 0: all that fit)
  -multiscale-scale-bias <b> bias towards larger scales, lower is stronger (default 0.6)
  -multiscale-shape <shape> tapered-quadratic (default) or gaussian
  -multiscale-gain <g>      a sub-minor loop takes its scale's peak down by g (default 0.2)
  -multiscale-cache-gb <G>  GiB the shape convolvers and twice-convolved PSFs may hold
                            (default: the memory left under -memory-limit, else half
                            the available memory, at least 3.7; the same image)
  -fits-mask-scales         with -fits-mask and -multiscale: a scale's components only
                            where its whole shape lies in the mask, so the model has no
                            flux outside it (default: the mask confines the centres)
  -multiscale-double        the minor loop's convolutions on f64 transforms and its
                            twice-convolved PSFs held in f64: the images of versions up
                            to 0.5.0, about 1.5 times slower and 5 GiB more at 4800² x 6.
                            Use it above a dynamic range of about 1e4 when differences
                            below 1σ on the brightest sources matter
  -multiscale-single        the default since 2026-12-06: those convolutions on f32
                            transforms and the twice-convolved PSFs in f32; images, model
                            and major cycles stay f64. At a dynamic range of 12,000 the
                            image departs from the f64 one as much as two f64 runs that
                            differ in rounding do; at 170,000 1.3 to 1.5 times as much
                            (0.9σ on source), rms +0.5 % (research/speed-research-2.md,
                            4c-4e)
  -multiscale-fourier-resync the resync as one 2n FFT pair per channel with the beam's
                            and the shape's spectra, the model built once per major
                            cycle, with a third cache (research/p10-fourier-minor.md;
                            the same image up to rounding). The default, except with
                            -multiscale-shape gaussian or a kernel wider than its scale's
                            border, which keep the per-loop resync and log a line; given
                            explicitly, those are refused
  -no-multiscale-fourier-resync the per-loop resync
  -multiscale-trace <file>  a line of JSON per sub-minor loop: the scale, its pixels and
                            flux, and every scale's exact peak after it (the same
                            image; the run is slower, so not for timings)
  -no-negative              no negative components (radler's; with -multiscale only)
  -no-negative-from-scale <S>  no negative components on scales of at least S pixels, or
                            S beams with the suffix beams (4beams); scale 0 and smaller
                            scales stay signed (issue #419; off by default)

Selection and masks (research/g4-masks.md; WSClean's options):
  -padding <factor>         weight grid size over image size (WSClean's -padding, default
                            1.2): the uv cell of uniform and Briggs weighting; no image
                            padding (the gridder is exact over the field)
  -taper-gaussian <angle>   Gaussian taper of the weights, beam size (plain number: asec)
  -taper-tukey <lambda>     Tukey transition below -maxuv-l
  -taper-inner-tukey <l>    Tukey transition above -minuv-l
  -taper-edge <lambda>      zero the weights within lambda of the uv grid's edge
  -taper-edge-tukey <l>     Tukey transition inside the edge
  -minuv-l / -maxuv-l <l>   uv distance range in wavelengths (on the weight grid's cells)
  -minuvw-m / -maxuvw-m <m> baseline |uvw| range in metres (rows)
  -fits-mask <file>         clean only where the FITS image (same size, one plane) is nonzero
                            (with -multiscale: the component centres, at every scale; their
                            scale shapes reach outside the mask, as in WSClean)
  -fits-mask-after-auto     with -fits-mask and -auto-mask: clean unmasked to the auto-mask
                            threshold, then inside the automatic mask OR the FITS mask
                            (#551; without it the FITS mask bounds phase 1 and phase 2
                            uses the automatic mask alone)
  -auto-mask <sigma>        radler's automatic mask: clean to sigma times the noise, then
                            on inside the mask of what was found, to the final threshold;
                            takes -mgain or -minor-to-threshold; with
                            -join-polarizations the noise and the peaks are those of the
                            joined residual and the mask is every polarisation's
  -abs-auto-mask <Jy>       the same with an absolute mask threshold
  -auto-mask-nmiter <n>     major cycles after the mask is made (default 2)
  -save-masks               with -auto-mask or -abs-auto-mask: write the automatic masks as
                            they stand at the end to <name>-masks.fits (BITPIX 8, one plane
                            per scale with -multiscale, else one plane; what the masked phase
                            would use when the run ended before it). -start-model continues
                            them when <prefix>-masks.fits exists (same grid and scales, else
                            refused): the masked phase cleans inside the earlier masks and
                            what this run adds. One polarisation; channels joined or one
  -fast-subminor            radler's sub-minor candidate set (WSClean's default Högbom): each
                            minor loop picks only among the pixels at or above its first
                            threshold, max(threshold, (1 - mgain) peak), at the loop's start.
                            Off (-no-fast-subminor, the default): any pixel, WSClean's
                            -no-fast-subminor. Högbom only; needs -mgain or -minor-to-threshold
                            (research/major-single-541.md, section 6)
  -radler-residual          in dual mode, start the continued loop inside the automatic mask
                            from WSClean 3.7's approximate residual (the minor loop's model
                            convolved with the image-sized PSF, circularly on a 1.1x grid)
                            instead of the exact one; for comparisons with WSClean. Needs
                            -auto-mask or -abs-auto-mask; not with -multiscale or
                            -major-iteration-mode single (research/dual-gap-541.md)
  -major-iteration-mode <m>  with -auto-mask or -abs-auto-mask: dual (radler's default: each
                            major iteration continues inside the automatic mask) or single
                            (WSClean 3.6's behaviour: one minor loop per major iteration;
                            research/major-single-541.md)

WSClean options not implemented (refused, with this reason;
-major-iteration-mode takes dual or single):
  -link-polarizations
                            not implemented (research/g9-stokes.md)
  -fit-spectral-log-pol
                            not implemented (WSClean's non-linear power-law fitter is not
                            ported; research/g3-spectral.md): use -fit-spectral-pol
  -local-rms, -local-rms-strength, -local-rms-window, -local-rms-image, -local-rms-method,
  -casa-mask, -horizon-mask, -clean-border
                            not implemented (research/g4-masks.md; CARACal's selfcal leaves
                            -local-rms off by default)
  -multiscale-convolution-padding, -no-multiscale-fast-subminor
                            not implemented: gemclean's shape convolutions are linear and its
                            multiscale loop is the sub-minor one (research/g5-multiscale.md)
  -deconvolution-channels, -squared-channel-joining, -channel-division-frequencies,
  -divide-channels-by-gaps
                            not implemented (research/g3-spectral.md, owner decision 4)
```

## Environment variables

Every `RANG_*` variable that the package or the Rust core reads. Each receipt records the current value of every variable of the kinds result, input, speed, output, process and refused, null when unset (`environment.rang_environment`); the campaign receipts record the same under `rang_environment`. Kinds:

- **result**: changes computed numbers, or which code or binary computes them
- **input**: selects input data or files
- **speed**: changes speed or memory only (measured result-neutral)
- **output**: adds a diagnostic output; the results are unchanged
- **process**: changes how a command, check or notebook runs
- **refused**: removed; setting it is an error
- **viewer**: the notebook's CARTA viewer connection; not recorded
- **test**: a Rust unit-test fixture; not recorded
- **retired**: read by no code any more (kept so old receipts stay explained); not recorded

| Variable | Default | Kind | What it changes | Report | Read by |
| --- | --- | --- | --- | --- | --- |
| `RANG_FIELD_CACHE` | 1 (on) | speed | `0` turns off the calibrate chain's field cache (issue #78), which reads each calibrator field's columns once per run into a scratch file beside the MS; results are equal either way | `research/cal-io-fast.md` | `python/rang/core_fieldcache.py` |
| `RANG_CAL_CONCURRENT` | 1 (on) | speed | `0` runs the calibrate chain's secondary section serially, not in a child process beside the polarisation solves (issue #82); results are equal either way | `research/results/cal-concurrent/README.md` | `python/rang/cal_chain.py` |
| `RANG_FLAG_AHEAD` | 1 (on) | speed | `0` makes the calibrate chain's A steps read the corrected column back and flag their scans after the apply, not from the apply's chunks as they are written (issue #521); results are equal either way | `research/results/asec-521/README.md` | `python/rang/cal_chain.py` |
| `RANG_MALLOC` | 1 (on; Linux with glibc only) | speed | `0` keeps glibc's malloc defaults in the calibrate stage instead of serving large blocks from the heap and never trimming it (no mmap, no trim: fewer page faults, a higher resident peak; issue #523); results are equal either way | `research/results/malloc-523/README.md` | `python/rang/core_malloc.py` |
| `RANG_READ_SCATTER` | unset (off) | speed | `1` makes the MS reader, off Unix, read each run of a tile's wanted bytes straight into the output with positioned reads instead of reading the tile's span and copying them out (issue #462; Unix always scatters with one vectored read); `auto` or `auto:<share>` only for the tiles whose wanted bytes are at most that share of the span (default 0.5; issue #529); results are equal either way | `research/results/read-scatter-462/README.md` | `core/src/ms.rs` |
| `RANG_SOLVE_OPTIONS` | unset (the archived solver) | result | solver options `qp_weights`, `stop`, `anderson`, `freeze`; read by `core.solve_complex` when `options=` is None | `research/l5-solver-science.md` | `python/rang/core.py` |
| `RANG_SOLVE_TRACE` | unset (no trace) | output | file for the per-iteration solver trace; read by `core.solve_complex` when `trace=` is None | `research/l5-solver-science.md` | `python/rang/core.py` |
| `RANG_GRIDDER_DEVICE` | cpu | result | `gpu` runs the inversion on wgpu (cargo feature `gpu`) | `research/x2-wgpu.md` | `python/rang/core_grid.py` |
| `RANG_GRIDDER_GPU_PRECISION` | f64 | result | `f32` selects the GPU path toleranced to 1e-4 | `research/x2-wgpu.md` | `python/rang/core_grid.py` |
| `RANG_GPU_ADAPTER` | unset (the best adapter) | result | substring of the name of the GPU adapter to use | `research/x2-wgpu.md` | `core/src/gpu/context.rs` |
| `RANG_GPU_MEMORY_MB` | 256 | speed | device-memory budget per GPU inversion (batching only) | `research/x2-wgpu.md` | `core/src/gpu/invert.rs` |
| `RANG_GPU_LAYERS_PER_BATCH` | unset (as many as the budget allows) | speed | upper bound on the w-layers per GPU batch | `research/x2-wgpu.md` | `core/src/gpu/invert.rs` |
| `RANG_REQUIRE_GPU` | unset (GPU tests report a skip; `rang-core check` sets 1 on its GPU hosts) | process | `1` makes a GPU test without a usable adapter (or SHADER_F64) fail instead of skip (issue #368) | `research/x2-wgpu.md` | `core/src/gpu/tests.rs` |
| `RANG_DF1_LIB` | no longer read | retired | was a prebuilt w-gridder library loaded through ctypes (DF1); W4-3 removed the fallback | `research/w4-3-kernels.md` | `-` |
| `RANG_PREDICT_METHOD` | unset (recurrence) | speed | `direct` evaluates the component predict's phase with sin and cos at every channel (the africanus loop, bit for bit); the default recurrence agrees within 1e-9 of the summed component flux | `research/speed-research.md` | `core/src/predict.rs` |
| `RANG_LIGHTCURVE_METHOD` | unset (recurrence) | speed | `direct` evaluates the light-curve DFT's phase factor with sin and cos at every sample (the kernels before issue #482's recurrence, bit for bit); the default recurrence agrees within 1e-9 of the weighted mean visibility amplitude | `research/results/lc-phasor-482/README.md` | `core/src/lightcurve.rs` |
| `RANG_GEMCLEAN_SIMD` | unset (the best the CPU has) | speed | `scalar`, `avx2` or `avx512` caps gemclean's kernels; the gather sum agrees to rounding only | `research/gemclean.md` | `core/src/gemclean/kernels.rs` |
| `RANG_WGRIDDER_SIMD` | unset (AVX-512 where available) | speed | `avx2` or `baseline` caps the w-gridder's instruction set | `research/df2-wgridder-speed.md` | `core/src/wgridder.rs` |
| `RANG_WGRIDDER_PLANE_GROUP` | 1; 4 within 2 GiB of grids in gemclean | speed | w-planes gridded together; 1 takes the least memory | `research/gemclean.md` | `core/src/wgridder.rs` |
| `RANG_GEMCLEAN_PERTURB` | unset | result | SEED,A: every visibility gemclean reads times 1 + A u (u uniform in the complex unit square), for `rang-core stability`; unset, nothing changes | `research/clean-stability-383.md` | `core/src/gemclean/input.rs` |
| `RANG_GEMCLEAN_TRACE` | unset | output | one line on stderr as each gemclean and w-gridder stage starts (seconds, stage, threads, resident set), to locate a crash | `research/gemclean-57.md` | `core/src/gemclean/memory.rs` |
| `RANG_PROFILE` | unset (off) | output | `1` writes `profile/<stage>.json` in the run directory for every stage a run executes (wall, CPU of the process, its threads and its children, peak memory, bytes read and written, page faults; issue #443); `spy` also records the stage with py-spy when it is installed; results are equal either way | `research/profile-flag-image.md` | `python/rang/core_stage_profile.py` |
| `RANG_WGRIDDER_TIMING` | unset | output | phase timings of the w-gridder on stderr | `research/df2-wgridder-speed.md` | `core/src/wgridder.rs` |
| `RANG_C1_LIB` | no longer read | retired | was a prebuilt closure-score library loaded through ctypes (C1); W4-3 moved the kernel into the extension | `research/w4-3-kernels.md` | `-` |
| `RANG_P6` | unset (the frozen calls) | result | `1` runs the signal track's ported guard and influence functions | `research/p6-python-hotspots.md` | `python/rang/core_signal.py` |
| `RANG_SIM_BIN` | unset (the extension) | result | a pointing-simulation binary run instead of the extension | `research/p7-architecture.md` | `python/rang/__init__.py` |
| `RANG_FLAGGING_SUITE_IMAGE` | unset | result | the container image the trend run's configuration records | `research/flagging-parallel.md` | `python/rang/core_trend_run.py` |
| `RANG_STRATEGY_DIR` | unset (the CARACAL strategy inputs under outputs/) | input | directory of the Tricolour strategies the notebook flags with | `research/d2-notebook.md` | `python/rang/notebook/flags.py` |
| `RANG_FIXTURE` | unset (outputs/ska-pointing/outer_scans.zip) | input | the notebook's pointing fixture | `research/d2-notebook.md` | `python/rang/notebook/data.py` |
| `RANG_LUNO_SLICE` | unset (task G's fetch) | input | the notebook's LUNO slice directory | `research/d2-notebook.md` | `python/rang/notebook/data.py` |
| `RANG_LUNO_EXTRA` | unset (the solve inputs) | input | the notebook's LUNO extra-columns directory | `research/d2-notebook.md` | `python/rang/notebook/data.py` |
| `RANG_HOLOGRAPHY_PRODUCT` | unset (outputs/b1-20261030-05-holography) | input | the notebook's holography product | `research/d3-science-notebooks.md` | `python/rang/notebook/science.py` |
| `RANG_STRATEGY_CACHE` | unset (~/.cache/rang/strategies) | input | where a `caracal:<name>` strategy is fetched to once, checked by SHA-256 (issue #197) | `research/core-d-tricolour.md` | `python/rang/strategies.py` |
| `RANG_NOTEBOOK_CACHE` | unset (~/.cache/rang-notebook) | process | the notebook's download cache | `research/d2-notebook.md` | `python/rang/notebook/data.py` |
| `RANG_NOTEBOOK_LUNO` | unset (off) | process | `1` runs the notebook's LUNO section | `research/d2-notebook.md` | `python/rang/notebook/science.py` |
| `RANG_NOTEBOOK_SLOW` | unset (off) | process | `1` runs the notebook's slow JAX audits | `research/d3-science-notebooks.md` | `python/rang/notebook/science.py` |
| `RANG_NOTEBOOK_HOLOGRAPHY` | unset (off) | process | `1` draws the notebook's holography maps | `research/d3-science-notebooks.md` | `python/rang/notebook/science.py` |
| `RANG_NOTEBOOK_CARTA` | 0 | process | `1` opens the notebook's images in CARTA | `research/nb-carta.md` | `python/rang/notebook/carta.py` |
| `RANG_PIN_THREADS` | unset (caps on) | process | `0` turns off the CLI's BLAS and XLA thread caps (the thread variables themselves are recorded under `threads`) | `research/p9-cli.md` | `python/rang/core_cli.py` |
| `RANG_CHECKALL_LOCK` | unset (~/.rang-checkall-v2.lock) | process | the check's host lock file | `research/p10-tests.md` | `python/rang/check.py` |
| `RANG_CHECKALL_LOCKED` | unset | process | set by the check while it holds the lock | `research/p10-tests.md` | `python/rang/check.py` |
| `RANG_HEAVY_LOCK` | unset (`D:\rang\locks\heavy`; `/mnt/d/rang/locks/heavy` from WSL; `~/rang-data/locks/heavy` on other Linux and macOS hosts) | process | the shared-host lock directory of `tools/heavy_lock.py`; tests point it at a temporary directory | `research/speedup-tools.md` | `tools/heavy_lock.py` |
| `RANG_HEAVY_SLOTS` | 16 | process | threads the heavy lock shares out | `research/speedup-tools.md` | `tools/heavy_lock.py` |
| `RANG_HEAVY_MEM_GB` | 48 | process | GB the heavy lock shares out | `research/speedup-tools.md` | `tools/heavy_lock.py` |
| `RANG_HEAVY_NICE` | unset (no change of priority) | process | POSIX only: `heavy_lock.py run` starts its command under `nice -n N`, with `ionice -c3` at 19; for hosts shared with other people (nash) | `research/nash-host.md` | `tools/heavy_lock.py` |
| `RANG_HEAVY_LOCK_HELD` | unset | process | `<slots>:<mem GB>`, set by `heavy_lock.py run` for its command; a nested `run` or check inside it does not queue again | `research/speedup-tools.md` | `tools/heavy_lock.py` |
| `RANG_HEAVY_LOCK_PID` | unset | process | the hold's pid, set by `heavy_lock.py run` for its command and passed into WSL through `WSLENV`, so that `status` counts the hold's CPU inside WSL | `research/speedup-tools.md` | `tools/heavy_lock.py` |
| `RANG_HEAVY_THREADS_SET` | unset | process | `NAME=VALUE,...`: the thread variables (RAYON/OMP/MKL/OPENBLAS_NUM_THREADS) `heavy_lock.py run` exported at the hold's slots because the command's environment left them unset; rang's BLAS caps treat these values as a ceiling, not an explicit setting | `research/lock-threads.md` | `tools/heavy_lock.py` |
| `RANG_HEAVY_DRAIN_MIN` | 15 | process | minutes later tickets may backfill past a queue head that does not fit (a ticket's own `run --drain` wins); 0: strict first come, first served | `research/lock-backfill.md` | `tools/heavy_lock.py` |
| `RANG_HEAVY_LEND_MAX` | 0.25 | process | fraction of `RANG_HEAVY_SLOTS` by which shared tickets may overbook the lock on CPU the running holds booked but measurably leave idle (memory is never lent; `run --no-lend` opts a job out, `lend <pid>` turns a running hold's lending on late); 0: no lending | `research/lock-lend.md` | `tools/heavy_lock.py` |
| `RANG_ARCHIVE_OUTPUTS` | unset (`outputs/` of this checkout; a mangled UNC path is repaired) | input | directory holding the archived campaign outputs the full check's gain-hash gate reads | `research/speedup-tools.md` | `python/rang/check.py` |
| `RANG_CORE_BACKEND` | unset | refused | the removed ctypes backend; anything but `extension` is refused | `research/p7-architecture.md` | `python/rang/core.py` |
| `RANG_CORE_LIB` | unset | refused | the removed ctypes library; setting it is refused | `research/p7-architecture.md` | `python/rang/core.py` |
| `RANG_SIM_LIB` | unset | refused | the removed ctypes library; recorded by `rang-core environment` | `research/p7-architecture.md` | `python/rang/core_cli.py` |
| `RANG_CARTA_URL` | unset | viewer | the CARTA backend's URL | `research/nb-carta.md` | `python/rang/notebook/carta.py` |
| `RANG_CARTA_WEBDRIVER` | unset | viewer | the CARTA backend's webdriver | `research/nb-carta.md` | `python/rang/notebook/carta.py` |
| `RANG_CARTA_SESSION_ID` | unset | viewer | the CARTA session | `research/nb-carta.md` | `python/rang/notebook/carta.py` |
| `RANG_CARTA_DIR` | unset (`<RANG_NOTEBOOK_CACHE>/carta`) | viewer | where the images for CARTA are written | `research/nb-carta.md` | `python/rang/notebook/carta.py` |
| `RANG_CARTA_ROOT` | unset | viewer | that directory as the CARTA backend sees it | `research/nb-carta.md` | `python/rang/notebook/carta.py` |
| `RANG_MS_FIXTURE` | unset (the tests skip) | test | a real Measurement Set for the reader and writer unit tests | `research/core-e-ms-reader.md` | `core/src/ms.rs` |
