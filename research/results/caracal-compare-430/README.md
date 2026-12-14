# caracal-compare-430: harness for the rang vs CARACal continuum comparison

Protocol: [research/caracal-compare-430.md](../../caracal-compare-430.md) (issue #430).
**Status: written, not run.** The unit tests (`tests/test_caracal_compare_430.py`) cover
`flagcopy.py` on small MSs written with python-casacore, `kconfig.py` and `bounds.py`;
the rang configurations pass `rang.core_config.validate`. Nothing here has touched
nash, CARACal, CubiCal or a real MS. Step 3's smoke (the note's section 6) is the first run.

## Files

| File | What it does |
| --- | --- |
| `rows.json` | the rows R0-R2: source MS, field roles, image size, and the CARACal deviations (key, value, reason) that apply to every arm. R2's MS is decision D6's; R3 is added by a dated amendment |
| `kconfig.py` | arm K's `run.yml`: CARACal 1.2.2's own shipped defaults (read from the installed package, GPL-2.0, not copied here) plus the row's deviations, and `run.yml.diff` |
| `k.sh` | arm K, CARACal as shipped, in four phases (to `flag`; crosscal and inspect; to `flag__2`, then `target-flagged.ms` is kept and B flagged; selfcal) |
| `q.sh` | arm Q: K's flagged target, B flagged, then WSClean 3.7 + QuartiCal 0.2.7 with mad_flags (#65's O-ws argv, field 0) |
| `r.sh` | arm R: K's calibrator flags copied into a raw copy, `rang-core run` (calibrate, apply), CASA `mstransform` + `initweights` (CARACal's own two calls), K's target flags copied in, B flagged, `rang-core selfcal` |
| `rang-r1.yaml`, `rang-r2.yaml` | R's 1GC, translated from the shipped crosscal section ([caracal-map.md](caracal-map.md)) |
| `rang-selfcal-r0.yaml` … `-r2.yaml` | R's selfcal, flux-gap-65-repeat's R+ settings, per row |
| `flagcopy.py` | copies FLAG between MSs matched by field name, time, baseline (antenna names, unordered) and channel frequency (equal, or DST finer by an integer factor); verifies by a SHA-256 read-back; refuses unmatched rows |
| `heldout.py` | #65's held-out channels B flagged in place (K's own target MS) |
| `sources.py` | the row's flux sources from K's PyBDSF catalogue alone, before R exists |
| `post.sh` | `kq` stage after K and Q (sources, Q1 of K and Q, the Q-K pair, `bounds.py freeze`); `r` stage after R (Q1 of R, R-K and R-Q pairs, `bounds.py read`) |
| `bounds.py` | each bound = the row's K-Q difference, at least the floor (D3); the reading against K and Q |
| `timed.sh` | one arm under #65's `measure.py`; tier 1 with `PIN` in an exclusive hold |
| `common.sh`, `row.py` | shared paths (nash), the `step` runner (skips steps that finished), a reader for rows.json |

## Order for one row (on nash, each inside `tools/heavy_lock.py`)

```bash
H=~/Worktrees/rang/<branch>/research/results/caracal-compare-430
ROOT=~/rang-data/outputs/<yyyymmdd>-caracal-compare-R1
$H/timed.sh R1 K $ROOT          # CLEARCAL=1 on UHF D if 1.2.2 still needs it (smoke)
$H/timed.sh R1 Q $ROOT
$H/post.sh R1 $ROOT kq          # writes post/bounds.json: commit it before R runs
RANG_VENV=... $H/timed.sh R1 R $ROOT
$H/post.sh R1 $ROOT r           # post/read-K.json, post/read-Q.json
```

R0 runs the same, with `FIXMS` set to the shaping script of native-oracles.md section 8
(on nash, from the CARACal smoke), and its `bounds.json` becomes `FLOOR` for R1-R3.

Cost is read from each arm's `out/*.time` for the arm's own steps; the staging copies,
`snapshot`, `heldout`, `shape` and `flags-*` steps are harness steps and not counted.

## To check on the smoke (step 3), before any row

- CARACal 1.2.2's crosscal on UHF D without `CLEARCAL` (it failed three times under 8f7bb363).
- `-sw`/`-ew` phase boundaries resume as expected; K's output MS names (`<id>-cal.ms`,
  `<id>-<target>-corr.ms`) and final image and gain paths (`continuum/image_N`,
  `g-delay-gains-2-*.parmdb`), which `post.sh` globs for.
- rang parses CARACal's UHF 1934-638 model; the L-band model difference (caracal-map.md).
- rang's F takes G2 as its reference, as CARACal's appended copy of the primary G.
- `flagcopy.py` on the real split (row counts, `verified: true`, flagged fraction equal to K's).
