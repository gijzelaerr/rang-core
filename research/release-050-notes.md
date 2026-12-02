# rang-core 0.5.0: release notes (draft for the GitHub release)

Drafted 2026-11-30 on branch `release-050` from origin/main `e5bda4e3`. The GitHub release body is
the `## 0.5.0` section of `CHANGELOG.md` (the `release` job of `.github/workflows/wheels.yml`
extracts it at the tag), so this note holds only what the tag needs and the CHANGELOG does not:
the UHF wording, the places its rows go, the issue moves and the tag commands. The owner confirms
the tag and the PyPI upload (2026-11-26). Owner, 2026-11-30: it ships on Thursday with the UHF gate read in part (#11).

**rang-core 0.5.0 (2026-12-02)**: `pip install rang-core==0.5.0`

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

## 2. The UHF wording (owner decision, 2026-11-30)

Update 2026-12-02: the row list is in (`uhf-gate` eddddbd6) and no marker is left. The gate is not met as
frozen: four 3b rows miss on H, so the open rows cannot change the outcome. Gate 1 on H is also not met
as scored (two receipts after one resume). No fix amendment (owner, 2026-12-01).

0.5.0 ships on Wednesday 2 December (owner, "lets tag it") with the UHF gate read in part. The wording is **"UHF not yet
validated"**, followed by the rows read on D and H with their values, met or missed. The rows of H
still open go under Known limitations; they are finished after the release and reported on #11
(not a v0.6.0 item). The uhf-gate session hands over the frozen row list by Wednesday 2 December
18:00 SAST; until then the marker `UHF-PENDING` holds each place. `grep -rn UHF-PENDING CHANGELOG.md
docs/` lists them; none may remain at the tag:

| File | Place | Fill with |
| --- | --- | --- |
| `CHANGELOG.md` | 0.5.0 intro paragraph | drop the parenthesis with the marker |
| `CHANGELOG.md` | Known limitations, first bullet | one line per row read, `row (block): value against tolerance, met or missed`, D then H; then the names of H's open rows |
| `CHANGELOG.md` | Issues table, row #11 | drop the marker |
| `docs/limits.md` | Scope, first bullet | "N of M gated rows read on H, K met; D: ..." in one sentence |

Section 9 of [uhf-gate.md](uhf-gate.md) still decides the gate: met only if every gated row on H is
met; "not checked" is never met. A row is listed as met or missed only once its value is committed
on `uhf-gate`.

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

- **#11**: stays open on v0.5.0 at the tag (owner, 2026-11-30): H's open rows are finished after the
  release and reported there. Close it when every row is read; do not move it to v0.6.0.
- **#3** (chunk tasks): close as done (identity exact, 1.65 × / 1.38 × at 8 processes); criterion 6
  was a wording miss the coordinator accepted at the merge. Or move to v0.7.0 with #4.
- **#7** (native data, gate 3c): move to v0.6.0; roadmap's v0.6.0 table already lists it.
- **#48** (weights): close as recorded (the `clipped` statistic ships off by default; null for a
  default), or move to v0.6.0 if a default is still wanted.
- Elsewhere: **#59** (v0.6.0) has its done-when, "shipped, off by default", met by `flag.known_rfi:
  meerkat_l`: close. **#67** (v0.7.0) is merged (`lock-threads`): close.

## 4. Tag and publish (after the owner's yes)

Changed 2026-12-02 (owner: release `release-050` as it stands, without the speed work merged to main
since 1 December): the tag goes on the head of `release-050`, not on a merge commit of main. The branch
is merged into main after the publish.

```sh
git -C ~/Github/rang fetch origin
# in ~/Worktrees/rang/release-050: full check on the head, CI green, then
git -C ~/Github/rang tag -a v0.5.0 -m "rang-core 0.5.0: faster runs, MSv4 stores, UHF end to end (not validated)" origin/release-050
git -C ~/Github/rang push origin v0.5.0   # builds, creates the GitHub release, publishes to PyPI
gh run watch -R gijzelaerr/rang-core       # the wheels run of the tag
# afterwards, in the main checkout: merge origin/release-050, full check, push main
```

Pushing the tag is the publish step: `wheels.yml` checks the tag against `pyproject.toml`, creates
the GitHub release with the CHANGELOG's 0.5.0 section and uploads to PyPI (environment `pypi`).
