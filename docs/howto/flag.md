# Flag: the Tricolour port

`snel flag` runs a port of Tricolour 0.2.1's strategies in Rust and
writes FLAG. On four archived controls it reproduced Tricolour flag for flag,
including every intermediate step ({gh}`research/core-d-tricolour.md`); on A1
it differs from Tricolour on 530 cells, accepted ({doc}`../limits`).

## Configure

```yaml
flag:
  strategy: caracal:calibrator_firstpass   # required: a name, or a path relative to config.yaml
  fields: [all]          # or roles (fcal, gcal, ...) or FIELD names or ids
  column: DATA
  static_masks: tricolour  # the two masks shipped with Tricolour 0.2.1; or none
  write: replace           # FLAG becomes the strategy's flags; or: OR with the flags present
```

The strategy is a Tricolour YAML: a list of tasks (`flag_nans_zeros`,
`apply_static_mask`, `sum_threshold`, `flag_autos`, `combine_with_input_flags`,
and the rest of Tricolour's set) with their `kwargs`. For MeerKAT calibrators
use CARACal's first pass, `mk_rfi_flagging_calibrator_fields_firstpass.yaml`.

`sum_threshold` takes one kwarg Tricolour does not have: `input_flags: missing`
leaves already-flagged samples out of the SumThreshold windows (AOFlagger's
masked kernel), so flagged cells, which enter as zero, are not detected again
and grown. The default `values` is Tricolour's rule. Experimental: it is
measured on simulation only (`research/input-flags-missing-181.md`, issue #181).

`uvcontsub_flagger` takes `transform_precision`. The default `float64` fits
the smooth spectrum with an exact DFT. `complex64` repeats Tricolour's NumPy
`fft`/`ifft` round trip bit for bit (a double forward transform rounded to
complex64, a float32 backward one), for runs that must give Tricolour's
cells exactly. It needs a channel count whose prime factors are 2, 3 and 5.
Checked on synthetic windows only (`research/tricolour-exact-185.md`, issue
#185). In `complex64` the residual modulus is NumPy's complex64 `abs` as it
runs on a CPU with FMA (AVX2/FMA3, the MeerKAT hosts): `L * sqrt(fma(r, r, 1))`
in float32, `L = max(|re|, |im|)`, `r = min / L` (issue #548,
`research/complex64-modulus-548.md`). snelkat computes it with an explicit fused
multiply-add, so its flags do not depend on the CPU. Tricolour's do: on a CPU
without FMA, NumPy takes `L * sqrt(1 + r*r)`, and Tricolour can flag other cells.
`float64` keeps libm `hypotf`.

Instead of a path, `flag.strategy` (and an `A` term's `strategy`) takes a name
(issue #197):

| Name | File |
| --- | --- |
| `tricolour:default` | Tricolour 0.2.1's `conf/default.yaml`, shipped with snelkat (BSD-3-Clause) |
| `caracal:calibrator_firstpass` | CARACal's `mk_rfi_flagging_calibrator_fields_firstpass.yaml` |
| `caracal:calibrator_secondpass` | CARACal's `mk_rfi_flagging_calibrator_fields_secondpass.yaml` |
| `caracal:target_firstpass` | CARACal's `mk_rfi_flagging_target_fields_firstpass.yaml` |

CARACal's files are GPL-2.0, so snelkat does not ship them: the first run (or
`config check`) downloads the file from CARACal at commit `8f7bb363` into
`~/.cache/snel/strategies` (`SNEL_STRATEGY_CACHE`) and refuses it unless its
SHA-256 is the recorded one. Without network, download the file yourself and
give its path; the flags are byte-identical either way. Neither name is
tuned for UHF or S band.
{gh}`examples/ms-to-image/strategy.yaml` is written for A1 small's 64 wide
channels and is not a recommendation for real data.

To flag calibrators and target with different strategies in one run, as
CARACal does, give `flag.strategy` a map (issue #199):

```yaml
flag:
  strategy:
    calibrators: mk_rfi_flagging_calibrator_fields_firstpass.yaml
    target: mk_rfi_flagging_target_fields_firstpass.yaml
```

A key is a role (`fcal`, `bpcal`, `gcal`, `xcal`, `target`), `calibrators`
(every calibrator role), `all`, or a FIELD name or id. A FIELD key wins over a
role, a role over `calibrators`, and that over `all`; a flagged field no key
covers, or one that two keys of the same rank give different strategies, is
refused before anything is written. Each field is flagged exactly as a run
with its strategy alone would flag it, and the stage summary records the
strategy of every group. Measurement Sets only: an MSv4 store takes one
strategy. An `A` term then needs its own `strategy`.

A strategy is also what calibrate's `A` term runs on the corrected
calibrators (`strategy` on the term; {doc}`calibrate`).

## Flag before averaging

A strategy's frequency windows (`windows_freq`, `spike_width_freq` and the
rest) count channels, not MHz. The named strategies above are written for
MeerKAT 4k L-band channels (208.984 kHz). On 8x averaged channels each window
spans 8x more MHz, and on the ESO 137-006 showcase that flagged 96-97 % of the
averaged calibrators (54 % going in) and lost 15 of 61 antennas in the target
solutions (research/cal-avg-flag.md). Flag at the native resolution, then
average (issues #203, #399):

```console
$ snel run config-flag.yaml raw.ms          # run: {stages: [flag]}
$ snel split raw.ms avg.ms --chanbin 8
$ snel run config.yaml avg.ms              # calibrate, apply, image
```

`split` flags an averaged cell when every native cell in it is flagged, so the
averaged flags are the native flags expanded to the averaged grid.

One `snel run` does the same with an `average` section
(research/flag-then-average-399.md):

```yaml
run: {stages: [flag, calibrate, apply, image]}
average: {chanbin: 8}        # timebin: seconds; out: the averaged MS
```

`run` flags `raw.ms`, writes `raw-avg8.ms` beside it (from DATA, with the
flags), and runs calibrate, apply and image on `raw-avg8.ms`, each MS in its
own run directory. A later `run` reuses `raw-avg8.ms` while `raw.ms` is as the
flag stage left it; when a rerun of flag changes it, `raw-avg8.ms` is written
again and its old run directory and flag versions are kept, renamed
`.replaced-<time>`. An `out` that snelkat did not write, or one averaged from an
MS changed outside snelkat, is refused; `--force average` writes it again.
`config from-caracal` writes `average` from a CARACal `transform` that
averages before the first `flag` worker.

`config check` and `run` warn when the MS's channels are more than twice as
wide as the ones the strategy was written for. snelkat knows this for the names
above and for byte-identical copies of their files (by SHA-256); any other
file, an edited copy included, is not checked. Narrower channels (UHF 4k, 32k)
are not warned about: nothing measured shows harm there.

## Before the strategy: `flag.pre`

CARACal's flag worker runs autocorrelation, shadow, band and manual flags
before its Tricolour pass. `flag.pre` does the same in the flag stage (issue
#201): a list of `snel flagdata` calls, with CASA's keywords, run in
order before the known-RFI preset and the strategy, in the stage's one
write-back session and flag version:

```yaml
flag:
  strategy: mk_rfi_flagging_calibrator_fields_firstpass.yaml
  pre:
    - {mode: manual, autocorr: true}
    - {mode: shadow}
    - {mode: quack, quackinterval: 8}
    - {mode: elevation, lowerlimit: 15}
    - {mode: manual, spw: '0:1300~1420MHz'}
```

FLAG and FLAG_ROW come out byte-identical to running the same
`snel flagdata` commands and then `snel flag`. Each call takes its
own selection (`field`, `spw`, `antenna`, ...), not `flag.fields` or
`data.scans`. Every call is checked before anything is written; `summary`,
calibration tables and `flagbackup` are refused. The stage summary records
each call's counts under `pre`. Measurement Sets only.

## Known RFI: MeerKAT L band

```yaml
flag:
  known_rfi: meerkat_l   # default none
```

- **Where it runs:** before the strategy, and again after it, OR-ed into FLAG on the stage's fields.
- **All baselines:** 850-900 MHz, 1658-1800 MHz and the Galactic HI line (1419.8-1421.3 MHz).
- **Baselines shorter than 600 m:** 15 satellite and transmitter bands (GSM, GPS, GLONASS, Galileo,
  Iridium, Inmarsat and others).
- **Source of the lists:** oxkat, from SARAO's MeerKAT Cookbook ({gh}`python/snel/meerkat.py`).
- **Channel selection:** as CASA `flagdata` selects `spw='*:<range>'`.
- **Refusals:** the stage refuses data that is not MeerKAT or not L band (issue #59,
  {gh}`research/solver-flags.md`).

:::{note}
The preset adds 6.1 % of E2-N's cells. Do not pair it with a cut of CARACal's first pass. On A1, that
cut's first three steps alone flagged 53 % of cells, against 29 % for the full strategy
({gh}`research/solver-flags.md`).
:::

## Known RFI: MeerKAT UHF band

```yaml
flag:
  known_rfi: meerkat_uhf   # default none
```

- **Where it runs:** as `meerkat_l`, before the strategy and again after it.
- **All baselines:** the site lines of the two shipped Tricolour static masks: GSM-900 (915.8-960 MHz),
  the aviation transponder bands (1029.7-1030.5 and 1085.7-1088.4 MHz) and the DME lines near 1040.5 and
  1051.6 MHz. There is no short-baseline list.
- **Channel selection:** a channel is flagged when a masked frequency falls inside it, as the strategy's
  `apply_static_mask` selects channels.
- **Why:** CARACal's strategy masks these lines below 700 m only. On channel-averaged UHF data the long
  baselines keep GSM-900, and the secondary's gain solve fails. With the mask on every baseline,
  dev-smoke's target went from 98.5 % to 22.1 % flagged ({gh}`research/gsec-scan3.md`). Full-resolution
  UHF data does not need it.
- **Refusals:** the stage refuses data that is not MeerKAT or not UHF band (issue #182).

## Known RFI: MeerKAT S band

```yaml
flag:
  known_rfi: meerkat_s   # default none
```

- **Where it runs:** as `meerkat_l`, before the strategy and again after it.
- **All baselines:** the Globalstar satellite downlink, 2483.5-2495.0 MHz. It is the one source that
  SARAO's "S-band capability and status" page names. It falls in sub-bands S0 to S3. S4
  (2625-3500 MHz) holds none of it, and there the preset flags nothing.
- **Why every baseline:** SARAO says the band affects "mainly the short baselines" but gives no length,
  and none has been measured on snelkat's S-band blocks yet. So the preset flags it everywhere, as
  `meerkat_uhf` does. That costs about 1.3 % of a sub-band on the long baselines
  ({gh}`research/sband-known-rfi-183.md`).
- **Refusals:** the stage refuses data that is not MeerKAT or not S band (issue #183).

## Line-safe flagging (spectral line)

```yaml
flag:
  line_safe:
    protect: ['1419.8~1421.3MHz']   # default []: CASA-style channel ranges
    growfreq: 50                    # default 50 (per cent)
    galactic_hi: calibrators        # default none
```

- **`protect`:** the strategy may not add or remove a flag in these channels. After it, a row and
  correlation with more than `growfreq` per cent of the other channels flagged is flagged across them,
  as CASA `flagdata(mode='extend', growfreq=...)` does. Line surveys flag on the line-free channels and
  extend; they never let SumThreshold judge channels with line emission.
- **`galactic_hi: calibrators`:** before the strategy, every channel overlapping 1419.8-1421.3 MHz is
  flagged on the calibrator fields (`fcal`, `bpcal`, `gcal`, `xcal`), so that the bandpass does not
  absorb Galactic HI. The target keeps its channels.
- **Record:** the stage's `summary.json` has `line_safe` with the cells restored and extended and the
  Galactic HI cells added.
- **Status:** off by default and unmeasured at full size (issue #196,
  {gh}`research/l1-line-gate.md`). `known_rfi: meerkat_l` flags the HI band on every field, so do not
  combine it with line work.

## Flags at the gain solve

```yaml
calibrate:
  solver_flags:
    mode: quartical   # off (default) | quartical | snelkat
    terms: [G, B]
    rounds: 2
    guard: 0.8
```

**Experimental; measured null.** It reproduces QuartiCal 0.2.7's `mad_flags` cell for cell. On
E2-N, after the preset and a mild raw strategy, it lowered J1744-5144's flux by 1.0 % and raised the
calibrators' noise ({gh}`research/solver-flags.md`). A G solve with the bandpass not yet applied
(the primary G) flags on a residual that still holds the band's shape.
A follow-up with the preset as the only raw flagging on the calibrators and flags at B and Gsec
(`terms: [B, Gsec]`) cut the calibrators' noise 3-9x against the preset alone, but left it 4-7 % above
CARACal's harsh strategy and lowered J1744-5144's flux by 0.5 %: also null
({gh}`research/solver-flags-2.md`).

After each G (G, Gsec) or B solve, the residual of the unaveraged cells is flagged per solution
interval:

- **`quartical`:** QuartiCal 0.2.7's `mad_flags` rule;
- **`snelkat`:** the antenna-factorised rule of `flag.residual`.

The new flags are written to FLAG and the term is solved again. A baseline is never pushed past
`guard` flagged within an interval. The stage fails if a re-solve flags more of the term's solutions
than `tripwire` allows. It needs `data.processes: 1`.

`terms` takes a type, `G` (every G term) or `B`, or the name of a G or B term: `terms: [B, Gsec]`
flags the bandpass and the secondary's G, and leaves the primary G alone.

What was measured, and against what, is in {gh}`research/solver-flags.md`.

## The corrected target, after apply

CARACal flags the target again once it is calibrated, on the corrected
data, where the strong calibration errors no longer hide RFI (issue #184).
`apply.target_flag` runs a Tricolour strategy on `apply.column` of
`apply.target_flag.fields` (default `[target]`) after the tables are
applied, and before `apply.reweight`, so the weights are estimated without
what it flags:

```yaml
apply:
  target_flag:
    strategy: tricolour:default   # a name or a path, as flag.strategy
    fields: [target]
    subtract_model: false         # true: flag CORRECTED_DATA - MODEL_DATA
```

The flags are OR'd into FLAG in apply's own write-back session, so apply's
flag version restores them with the rest of the stage. The pass is part of
apply's stage hash; with no `strategy` (the default) apply is unchanged. The
apply summary records the strategy, fields and the cells added under
`target_flag`. Its gain on real data is not yet measured, so it stays off by
default; Measurement Sets only (an MSv4 store refuses it).

## Flag versions and restore

Before the first write ever made to an MS, snelkat saves FLAG as the CASA
flag version `snel_original`, then `snel_<stage>_<UTC time>` before each
writing stage, in `<ms>.flagversions/`, as CASA's `flagmanager` writes them.
`snel run --force flag` restores the flags saved before the earlier
attempt first. To list, save, restore or delete versions by hand:

```sh
snel flagversions my.ms list
snel flagversions my.ms save before-manual --comment "before my edits"
snel flagversions my.ms restore snel_original
snel flagversions my.ms delete before-manual
```

`restore` first saves the flags it replaces as `snel_restore_<UTC time>`, so it
can be undone (`--no-backup`: not). It does not change the run directory:
rerun a stage with `--force` to redo it from the restored flags. The same in
Python is `snel.formats.flagversions` (`versions`, `save`, `restore`,
`delete`), and in CASA
`flagmanager(vis="my.ms", mode="restore", versionname="snel_original")`.

`save` and `restore`, and `snel weightversions my.ms restore`, hold the lock of
the run directory `<ms>.snel-run`, so they are refused while a stage runs and no
stage starts meanwhile. Two cases are not covered: without that directory there
is nothing to lock, so a first run can start during a restore; and a run kept
elsewhere with `--run-dir` is not seen. Do not restore while either runs.

## An MSv4 store

`snel flag CONFIG STORE` (and `snel run` with `run.stages: [flag]`)
flags an MSv4 processing set (xradio schema 4, Zarr; the `[msv4]` extra) in
place, writing only the values of each partition's flag variable
({gh}`research/msv4-cli.md`, {gh}`research/msv4-flag-write.md`). The flags
equal those the MSv2 command writes, converted by xradio 1.3.1 or
xarray-ms 0.5.14. Its differences from an MS:

- `flag.column` is `DATA`, `CORRECTED_DATA` or `MODEL_DATA` (the data groups
  `base`, `corrected`, `model`); `flag.fields` takes MSv2 field names
  (`J1939-6342`), not ids or roles. xradio 1.3.1 stores a field as
  `<name>_<FIELD_ID>` (`J1939-6342_0`); that stored name also works, and
  `flag/summary.json` reports each group's MSv2 `field`, its `field_id` and
  the `store_field`. xarray-ms keeps the MSv2 name and no id (`field_id`
  null). `data.scans` matches the scan names;
- the run directory is `<store>.snel-run`, as for an MS;
- flag versions go to `<store>.flagversions/`, named as for an MS
  (`snel_original`, `snel_flag_<UTC time>`), each a byte copy of every
  partition's flag variable. CASA's `flagmanager` cannot read them;
  `snel flagversions my.ps.zarr list | save | restore | delete` can,
  as can Python:

```python
from snel import msv4_flags

print(msv4_flags.versions("my.ps.zarr"))         # [(name, comment), ...]
msv4_flags.restore_flags("my.ps.zarr", "snel_original")
```

- after a write that was killed, the next run from another run directory
  is refused until you restore (the message names the call); a rerun from
  the same run directory restores its own version first, as for an MS;
- only the flag stage: calibrate, apply, image and selfcal refuse a store
  until the weight each data group takes is settled
  ({gh}`research/msv4-interop.md`, M5). `FLAG_ROW`: snelkat's converter
  (`snel.msv4_convert`) keeps it as `MSV2_FLAG_ROW`, which the stages read
  as `FLAG_ROW` (issue #193); xradio's and xarray-ms's converters drop it,
  so with them OR it into `FLAG` before converting.

## What is not there

- No learned flagger: F1 to F5 stopped or failed as frozen, and none ships
  ({gh}`research/f3-flagger.md`, {gh}`research/f5-flagger.md`,
  {doc}`../research/index`, section 7). `flag.learned` accepts a weights file
  of your own under the contract of {doc}`../learned`.
- No AOFlagger strategy runner. The SumThreshold kernel agrees with
  AOFlagger's at kernel level and differs at stage level
  ({gh}`research/a-flag-aoflagger.md`).
- Gain-TV-guided flagging is closed as null
  ({gh}`research/flagging-verdict.md`).
