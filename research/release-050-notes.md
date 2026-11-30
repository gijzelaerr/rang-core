# rang-core 0.5.0: release notes (draft for the GitHub release)

Drafted 2026-11-30 on branch `release-050` from origin/main `e5bda4e3`. The GitHub release body is
the `## 0.5.0` section of `CHANGELOG.md` (the `release` job of `.github/workflows/wheels.yml`
extracts it at the tag), so this note holds only what the tag needs and the CHANGELOG does not:
the two UHF wordings, the places they go, the issue moves and the tag commands. The owner confirms
the tag and the PyPI upload (2026-11-26); the release waits for the UHF gate's reading on H (#11).

**rang-core 0.5.0 (2026-12-03, planned)**: `pip install rang-core==0.5.0`

## 1. What is new, in one paragraph

MeerKAT UHF through `rang-core run` on two public tracks under a frozen gate
([uhf-gate.md](uhf-gate.md)); `flag`, `calibrate` (complex terms), `apply` and `image` on MSv4
stores, bit-identical to the MSv2 stages ([msv4-calibrate.md](msv4-calibrate.md),
[msv4-apply.md](msv4-apply.md), [msv4-image.md](msv4-image.md)); self-calibration within 8 GB and
GeMClean's memory limit ([gemclean-memlimit.md](gemclean-memlimit.md)); light-curve parity with
WSClean and an exact DFT ([ts-p1.md](ts-p1.md) section 16); Slurm and PBS spool workers
([multinode-2.md](multinode-2.md)); DD facet calibration in the library, at oracle level on a real
field ([dd16-real.md](dd16-real.md)); and the first speed-ups of a full run, each byte-identical
(parallel predict, [predict-par.md](predict-par.md); selfcal I/O, [selfcal-io.md](selfcal-io.md);
duplicate-image reuse and the multiscale cache, [run-speed.md](run-speed.md)). Measured and not
shipped: F7 ([f7-flagger.md](f7-flagger.md)), flags at the gain solve
([solver-flags.md](solver-flags.md), [solver-flags-2.md](solver-flags-2.md)), gate 3c on native data
([gate3c-averaging.md](gate3c-averaging.md)).

## 2. The UHF wording (fill in when H's rows are read)

The marker `UHF-PENDING` stands where the outcome goes. `grep -rn UHF-PENDING CHANGELOG.md docs/`
lists every place; none may remain at the tag. On 2026-11-30 they are:

| File | Place |
| --- | --- |
| `CHANGELOG.md` | 0.5.0 intro paragraph (bold sentence) |
| `CHANGELOG.md` | Highlights, the MeerKAT UHF bullet (last sentence) |
| `CHANGELOG.md` | Known limitations, first bullet |
| `CHANGELOG.md` | Issues table, row #11 |
| `docs/limits.md` | Scope, first bullet |
| `docs/installation.md` | the release summary sentence |

Section 9 of [uhf-gate.md](uhf-gate.md): the gate is met only if every gated row on H is met; D's
rows are read and reported; "not checked" is never met.

### Outcome A: every gated row on H met

- CHANGELOG intro: "**UHF validated**: every gated row of the UHF gate is met on the held-out block
  H (`research/uhf-gate.md` section 5); D's rows are reported there too."
- Highlights bullet: "UHF validated on H; D's rows: <met count> of <rows> (any D miss and its
  amendment named)."
- Known limitations, first bullet: replace with the reported-not-gated rows that matter to users:
  "3C 286's p and χ at UHF are reported, not a transfer (one scan per block, no ionospheric RM
  correction); PKS 0408−65's flux against either model is reported, not gated (the models are
  unvalidated below 843 MHz and differ by up to 2.6 %)."
- Issues row #11: "closed <date>: UHF validated on H".
- `docs/limits.md`: "**MeerKAT L band and UHF.** UHF is validated by the UHF gate on block H
  ({gh}`research/uhf-gate.md`)."
- `docs/installation.md`: "0.5.0 adds MeerKAT UHF, validated against CASA and CARACal, and ..."

### Outcome B: one or more gated rows on H missed

- CHANGELOG intro: "**UHF runs, not validated**: on the held-out block H, <n> of <m> gated rows are
  met; the misses are listed under Known limitations."
- Highlights bullet: "UHF gate on H: <n> of <m> rows met (misses under Known limitations)."
- Known limitations, first bullet: "**UHF gate on H, not met as frozen**" followed by one line per
  missed row, from the template below: row, measure, value, tolerance, and the cause where known.
- Issues row #11: "progressed: <n> of <m> rows on H; misses to v0.6.0" (or kept open on v0.5.0 if
  the owner holds the release for a fix; a fix found on H is tested on H's reserve or labelled
  "seen", section 9).
- `docs/limits.md`: "**MeerKAT L band; UHF runs but is not validated**: on block H the UHF gate
  misses <rows> ({gh}`research/uhf-gate.md`)."
- `docs/installation.md`: "0.5.0 adds MeerKAT UHF runs (not validated: <n> of <m> gate rows on H)
  and ..."

### Row template (gated rows of uhf-gate.md section 5; D and H unless marked)

| Row | Measure | Tolerance | D | H |
| --- | --- | --- | --- | --- |
| 1 | `rang-core run` exit 0, every stage in the receipt, no hand step | as A0 | rc 0, 182,501 s | |
| 2a | FLAG and FLAG_ROW restored from `rang_original` equal the post-conversion hashes | equal | | |
| 2b | casacore, CASA `listobs`/`flagmanager`/`applycal`, WSClean `-niter 0`, dask-ms | exit 0; applycal class C | | |
| 2c | astropy WCS on every FITS | valid | | |
| 3a | Tricolour 0.2.1 `firstpass_UHF.yaml` against the port | 0 cells or A0's chunk-edge rule | | |
| 3b | CASA 6.7.6.14: K, KCROSS, Xf, Df, Gpol; K G B composites | K median ≤ 0.01 ns, p95 ≤ 0.03; KCROSS ≤ 0.02 ns; Xf median ≤ 0.5°, p95 ≤ 2°; Df median ≤ 1e-3, p95 ≤ 5e-3; Gpol median ≤ 0.1°; class B | | |
| 3c | WSClean 3.7 against GeMClean on CORRECTED_1GC, unaveraged | dirty L∞ ≤ 1e-6 of the peak; compact median 0.5 %, scatter ≤ 1 % | | |
| Secondary | J1424-4913 (D), J1150-0023 (H): I, p, χ against CASA per 100 MHz bin | I 1 %, Δp 0.1 point, Δχ 1° | | |
| 3C 286 parity | p, χ per bin, rang against CASA | Δp 0.1 point, Δχ 0.5° | | |
| Target compact | ≥ 10σ sources inside 1.0°, against CASA + WSClean | median 1 %, scatter ≤ 1.5 % | | |
| Target noise and DR | off-source rms, peak/rms | rms ≤ 1.2 ×; peak/rms ≥ 0.8 × | | |
| Self-calibration | rms after/before; gains against QuartiCal 0.2.7 | ≤ 1.02 ×; class B | | |
| Model | 1934-638 MODEL_DATA against the float64 direct sum | ≤ 1e-5 of the peak | | |
| J0408-6545 leakage (H only) | Q, U, V peak over I, inner 0.5° | each ≤ 0.5 %; rang ≤ 1.2 × CASA | – | |
| J0408-6545 flux transfer (H only) | corrected I per bin, rang against CASA | 1 % per bin | – | |

## 3. Issues at the tag (for the coordinator; nothing moved yet)

Open on the v0.5.0 milestone on 2026-11-30: #3, #7, #11, #48. Proposed:

- **#11**: close if outcome A; else as outcome B says.
- **#3** (chunk tasks): close as done (identity exact, 1.65 × / 1.38 × at 8 processes); criterion 6
  was a wording miss the coordinator accepted at the merge. Or move to v0.7.0 with #4.
- **#7** (native data, gate 3c): move to v0.6.0; roadmap's v0.6.0 table already lists it.
- **#48** (weights): close as recorded (the `clipped` statistic ships off by default; null for a
  default), or move to v0.6.0 if a default is still wanted.
- Elsewhere: **#59** (v0.6.0) has its done-when, "shipped, off by default", met by `flag.known_rfi:
  meerkat_l`: close. **#67** (v0.7.0) is merged (`lock-threads`): close.

## 4. Tag and publish (after the owner's yes)

```sh
git -C ~/Github/rang fetch origin
git -C ~/Github/rang merge --no-ff origin/release-050 -m "Merge release-050: CHANGELOG and release notes for 0.5.0"
python tools/check_all.py            # full check, under tools/heavy_lock.py as usual
git -C ~/Github/rang push origin main
git -C ~/Github/rang tag -a v0.5.0 -m "rang-core 0.5.0: MeerKAT UHF" <merge commit>
git -C ~/Github/rang push origin v0.5.0   # builds, creates the GitHub release, publishes to PyPI
gh run watch -R gijzelaerr/rang-core       # the wheels run of the tag
```

Pushing the tag is the publish step: `wheels.yml` checks the tag against `pyproject.toml`, creates
the GitHub release with the CHANGELOG's 0.5.0 section and uploads to PyPI (environment `pypi`).
