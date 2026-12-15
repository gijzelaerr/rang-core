# Gate L-1 (#192): local oracle parity rows

Note: [../../l1-line-gate.md](../../l1-line-gate.md) (frozen rules, section 4; section 3 for L1/L2).
Branch `l1-oracle-192` from `main` `3e1a7a43` (every line step merged: #202, #206, #204, #171,
#214, #216, #208, #196, #212, #200, #218). Not in this pass: #194 (MVF cut), #198 (u=0 flagger),
#210 (3-D FITS masks).

## 1. Audit (2026-12-14, before any run)

### Oracles

| Oracle the note names | nash (`nash.ru.ac.za`, Ubuntu 24.04, 36 cores) | glacier WSL | Used here |
| --- | --- | --- | --- |
| CASA 6.7.6 | not installed: `/usr/bin/casa` is casalite (version not reported), `/opt` holds 6.6.5 and 5.6; CARACal's `stimela_casa_1.7.1.sif` is CASA 5.8 (arm C) | docker image `rang-o-casa:6.7.6.14` (`tools/oracles/casa/Dockerfile`) | **installed on nash** in the run root: `casatasks==6.7.6.14`, `casatools 6.7.6-14` (manylinux_2_28 wheel), from public PyPI by `tools/oracles/casa/requirements.lock` (the docker image's lock), Python 3.12; measures from Ubuntu's `casacore-data 20240216-160001-3` (the image has `20250826-160001-5`), `casasiteconfig.py` as the image (no auto-update) |
| WSClean 3.7 | `/usr/bin/wsclean` 3.7 (2026-02-16, the system build `research/nash-host.md` names) and `oracles/wsclean-native-nash/*_3.7.sif` | `rang-wsclean-native:3.7` | nash `/usr/bin/wsclean` 3.7 |
| SoFiA-2 2.7.1 | absent | absent | not installed (L9 not run in this pass, section 3) |
| contsub 1.0.5 | absent; not on PyPI (neither `contsub` nor `mowjsub`); CARACal 1.2.2 runs it from the Stimela image `stimela/contsub:1.0.5` | absent | **pulled** `docker://quay.io/stimela/contsub:1.0.5` into `~/rang-data/oracles/contsub-1.0.5/contsub_1.0.5.sif` on nash (contsub 1.0.5, NumPy 1.26.4, SciPy 1.16.1, Python 3.12) |
| casacore measures (L6 frame) | python-casacore 3.7.1 (PyPI wheel in the run root's venvs) | `rang-casacore-cpp:3.7.1` | python-casacore 3.7.1 in `venv-rang` |

### Inputs

| Input the note names | Found | Used |
| --- | --- | --- |
| first real-data MS: "E2-N or ESO 137-006, 4k channels" with CORRECTED_DATA and one selfcal MODEL_DATA | E2-N `outputs/e2n-20261116/e2n.ms` (1,024 x 836 kHz): DATA only, no calibration, no model. ESO 137-006 native 4k: only as MSv4 zarr (`e2-a/ESO137`), no calibrated or selfcal'd copy. `outputs/dev-img-eso-src/eso137-lband-B.ms` (the showcase's 8x channel-averaged copy, scans 9-11, 512 x 1.671875 MHz TOPO, 2019-05-09): DATA, CORRECTED_DATA, MODEL_DATA after continuum selfcal | **ESO137 showcase B**, cut (section 2). Not 4k channels: at 1.67 MHz a 100 m/s Doppler term is 3e-4 of a channel, so L6 nearest hardly tests pick boundaries on it (a limitation, not corrected by moving the grid) |
| MIGHTEE COSMOS 32k cut | absent on nash and D:\rang; needs #194 and a SARAO restage | **not run**: owner fetch |
| `dev-img-3k` (UHF, CORRECTED only) | present | not used (UHF, no MODEL_DATA) |

The section 5 rule asks for both MSs, so the gate verdict after this pass is **incomplete** whatever
the rows below give.

## 2. Run plan (committed before the first measurement)

Run root `~/rang-data/outputs/20261214-l1-oracle/` on nash: `src/` a fresh clone of origin/main at
`3e1a7a43`, `venv-rang` its release wheel (`maturin build --release --locked`) with python-casacore,
astropy, scipy, pyyaml; `venv-casa` as above. Every job: `nash.sh job` = `src/tools/heavy_lock.py run
--slots N --mem G` (lock `~/rang-data/locks/heavy`, shared with the other nash jobs) around `nice -n
19 ionice -c3 /usr/bin/time -v`; wall and peak RSS in `logs/runs.tsv`. Scripts: [nash.sh](nash.sh),
[casa_ops.py](casa_ops.py), [compare.py](compare.py), [contsub_seeded.py](contsub_seeded.py),
[run.sh](run.sh).

**Cut.** `in/cut.ms` = CASA `mstransform(spw='0:296~391', datacolumn='all', keepflags=True)` of
the showcase MS: both fields (0 J1939-6342, 1 ESO137-001), all rows, 96 channels 1351.606-1510.435
MHz TOPO, Galactic HI at cut channels 41-42 (1419.32-1422.66 MHz). Both arms of every row read the
same input file; each row's input is named below.

**Rows matched** by (TIME, ANTENNA1, ANTENNA2, FIELD_ID, DATA_DESC_ID), not by row order.

| Row | Input (both arms) | rang (R) | oracle (O) | Score (compare.py) |
| --- | --- | --- | --- | --- |
| L5 | `cut.ms` copy | `rang-core line subtract` | NumPy `CORRECTED - MODEL` (complex64) on `cut.ms` | bit-identical, every cell |
| L7 | `l5-rang.ms` (L5's output) | copy, `rang-core line uvcontsub --fitspw '0:0~36;46~95' --fitorder 1` | `uvcontsub(datacolumn='corrected', fitspec='0:0~36;46~95', fitorder=1)`, `fitmethod` default | per channel, cells unflagged in both: max \|R − O\| ≤ 1e-4 × rms of O's DATA; FLAG differences recorded |
| L6 frame | `l7-rang.ms` | `line_regrid.row_factors(ms, 'BARY')` | python-casacore `measures` TOPO→BARY at 1.4 GHz, per unique (TIME, FIELD), rang's array centre as position (casacore's `MeerKAT` observatory also recorded) | ≤ 100 m/s every row |
| L6 nearest | `l7-rang.ms` (CORRECTED_DATA) | `rang-core line regrid --outframe BARY --nchan 94 --start 1353.2783203125MHz --width 1.671875MHz --interpolation nearest --datacolumn corrected` | `mstransform(datacolumn='corrected', regridms=True, mode='frequency', nchan=94, start='1353.2783203125MHz', width='1.671875MHz', outframe='BARY', interpolation='nearest')` | CHAN_FREQ ≤ 1 Hz; each output cell's pick is the input channel equal to it bit for bit in all four correlations (unique), per arm; DATA, FLAG, WEIGHT_SPECTRUM exact where both pick the same; differing picks (one arm without a pick counted as differing) ≤ 5 % of cells where either picks |
| L6 linear | same | same, `--interpolation linear` | same, `interpolation='linear'` | CHAN_FREQ ≤ 1 Hz; per output channel, cells unflagged in both, max \|R − O\| ≤ 0.05 × rms of O's DATA; FLAG exact; WEIGHT_SPECTRUM recorded, not gated |
| L4 | `cut.ms` copy `l4.ms` | `rang-core line transfer-model --name M --field 1 --channels-out 4` (groups) → MODEL_DATA | `wsclean -predict -name M -channels-out 4 -model-column MODEL_WSCLEAN -field 1` with `-gridder wgridder -no-min-grid-resolution -wgridder-accuracy 1e-6 -pol I -size 2048 2048 -scale 1.5asec` (G6's flags) on the same copy | field 1 rows, every cell: ‖ΔV‖/‖V_W‖ ≤ 1e-5, max \|ΔV\| ≤ 1e-4 max \|V_W\| |
| L8 dirty, PSF | `l6n-rang.ms` (rang's nearest output) | `rang-core line image --batch 16 -- -size 2048 2048 -scale 1.5asec -weight briggs 0.5 -niter 0 -data-column DATA -field 1 -j 8` | `wsclean -channels-out 94 -niter 0 -make-psf` with G3's `run_w.sh` flags (`-gridder wgridder -no-min-grid-resolution -wgridder-accuracy 1e-6 -pol I -no-update-model-required`) and the same size, scale, weighting, field, column | per channel, dirty and PSF: max \|R − O\| / max \|O\| ≤ 3e-7 (G3 class B's formula); empty channels counted |
| L12 | rang's L8 dirty cube (`rang-core line cube --kind dirty --drop-stokes`) | `rang-core line imcontsub --order 3 --segments S --seed 0` (no mask) | contsub 1.0.5's own `ContSub.fitContinuum` and `FitBSpline` (splrep/splev) in the Stimela image, the whole cube as one block, its generator replaced by `numpy.random.default_rng(0)` ([contsub_seeded.py](contsub_seeded.py)) | max \|R − O\| ≤ 1e-3 × rms of O's line cube (voxels finite in both) |
| L1 (section 3 tolerance) | `cut.ms` copies | `line_flag.overlap_channels` on the cut's grid OR-ed into FLAG of field 0 (the library rule the flag stage calls; the stage itself needs a strategy) | `flagdata(mode='manual', field='J1939-6342', spw='0:1419.8~1421.3MHz')` | FLAG exact (section 3's L-0 tolerance applied to CASA; section 4 has no L1/L2 row) |

**L12 knots.** CARACal's 1000 km/s segments are under three channels of this grid (≈ 353 km/s per
channel): contsub's jitter half-width is then `(94 // 48) // 8 = 0` and its
`rng.integers(-0, 0)` is expected to raise; rang skips the jitter at 0. So L12 runs twice: S = 1000
(recorded: whether contsub runs at all; if it raises, not gated) and S = 4000 km/s (jitter half-width
1, gated). The rule's "seed fixed" is met by the generator swap above; rang draws all pixels'
jitters in one `integers(size=(P, k))` call, contsub one call per pixel in its loop order.

**Not run in this pass** (with reason): L2 protect parity (no CASA call reproduces "extend restricted
to the protected channels": CASA's `extend` counts the fraction over its own selection; a protocol
decision, not a run); L8 clean (class D needs the single-channel GeMClean-WSClean gap measured
first); L9 (SoFiA-2 2.7.1 not installed on either host; source build left to the full arms); T (20
injected sources, arm T); cost (R and O whole chains). The MIGHTEE COSMOS cut: every row.

## 3. Results

All on nash, 2026-12-14 16:45-18:26 (nash's clock), run root
`~/rang-data/outputs/20261214-l1-oracle/`, main 3e1a7a43, input `in/cut.ms` (ESO 137 showcase MS,
96 channels of 1.67 MHz around HI, both fields). Each row by its frozen rule; receipts in
[results/](results/), per-step wall and RSS in [runs.tsv](runs.tsv).

| Row | Rule | Measured | Verdict |
| --- | --- | --- | --- |
| L5 uv subtraction | bit-identical to NumPy | 0 of 402,283,776 cells differ | **pass** |
| L6 frame | TOPO→BARY within 100 m/s | max 5.25 m/s (554 time/field pairs) | **pass** |
| L7 uvcontsub | ≤ 1e-4 × channel rms | worst 1.78e-5 × rms | **pass**; FLAG not gated: rang flags 181.0 M cells, CASA 159.0 M (22.0 M differ) |
| L12 contsub (4,000 km/s) | ≤ 1e-3 × rms | 6.4e-6 × rms, no NaN mismatch | **pass** |
| L12 contsub (1,000 km/s) | same | contsub 1.0.5 exits 1 (knot jitter width 0 on this grid, foreseen in section 2); rang ran | **not read** |
| L1 Galactic HI flagdata | FLAG exact (section 3's L-0 rule on the CASA oracle) | rang flags channels 41 and 42 (both overlap 1419.8-1421.3 MHz: 42 spans 1420.99-1422.66), CASA's frequency selection only 41; 290,564 cells differ | **fail**: a semantic difference (overlap vs CASA's selection), recorded, not rerun |
| L4 model at native channels | rel L2 ≤ 1e-5, max ≤ 1e-4 max\|V\| | rel L2 3.7e-2, max 2.8e-2 × max\|V\|; rang writes 850,950 non-zero rows, WSClean 823,500 | **fail** |
| L6 nearest | CHAN_FREQ 1 Hz; same picks exact; differing ≤ 5 % | CHAN_FREQ equal, picks all equal (0 differ), DATA and FLAG exact; WEIGHT_SPECTRUM differs in 273.8 M values (counted per correlation, over 98.5 M row-channel cells) | **fail** on WEIGHT_SPECTRUM |
| L6 linear | DATA ≤ 0.05 × rms; FLAG exact | FLAG exact, CHAN_FREQ equal; DATA worst 0.35 × rms; WEIGHT_SPECTRUM (not gated) rang/CASA median 1.058 | **fail** |
| L8 dirty, PSF | within 3e-7 | `line image` refused: gemclean exits 2 on a batch whose output channel 8 has no weighted visibilities (channels 32-47 of the cut) | **not read** |
| L2, L8 clean, L9 (SoFiA-2), T, cost; all rows on MIGHTEE COSMOS | – | not run (section 2: no CASA analogue for L2; SoFiA-2 on neither host; COSMOS needs #194 and a restage) | **not run** |

Gate L-1 does not pass on this MS. Four rows pass (L5, L6 frame, L7, L12 at 4,000 km/s); four
fail (L1, L4, L6 nearest, L6 linear); L8 and L12 at 1,000 km/s were not read. Leads, not
diagnoses: L4's non-zero row counts differ, so rang predicts into rows WSClean leaves at zero
(flagged rows, or rows outside WSClean's selection) and that alone moves the relative L2; the L6
weight difference is the same in nearest and linear (rang ≈ 1.06 × CASA), so the regrid's
WEIGHT_SPECTRUM rule differs from mstransform's, and the linear DATA difference may follow from
the interpolation weights; L8 needs `line image` to write an empty plane (as WSClean does) instead
of refusing. Each goes to an issue for the code threads.

## 4. Rerun after the fixes (2026-12-14, nash, main 42439a86)

Rows L6, L8, L4 and L1 rerun after #204, #208 and #200 merged, under the rules of #192 comment
7709510890 (post hoc, recorded in the gate note): L6 compares field 1 only (CASA `mstransform
field='1'`, rang's field-1 rows, matched on TIME, ANTENNA1, ANTENNA2, DATA_DESC_ID), with
WEIGHT_SPECTRUM within 1e-6 relative (nearest) or 1e-4 (linear); the L1 CASA arm flags
`spw='0:41~42'`, rule FLAG exact. Driver [rerun.sh](rerun.sh) (fresh clone and build at 42439a86,
work in `work2/`), scorer changes in [compare.py](compare.py) and [casa_ops.py](casa_ops.py)
(the new `FIELD` argument; without it the first run's scoring is unchanged), receipts
`results/*-r2.json`, timings in [runs.tsv](runs.tsv) (`-r2` rows) and [rerun-drive.log](rerun-drive.log).
Run root `nash:~/rang-data/outputs/20261214-l1-oracle/` (kept).

| Row | Rule | Measured | Verdict |
| --- | --- | --- | --- |
| L6 nearest (field 1) | CHAN_FREQ 1 Hz; same picks DATA, FLAG exact, WEIGHT_SPECTRUM 1e-6 rel | CHAN_FREQ equal; 74.1 M same picks, 0 differing; DATA and FLAG exact; WEIGHT_SPECTRUM max rel 2.86e-5 | **fail** on WEIGHT_SPECTRUM |
| L6 linear (field 1) | DATA ≤ 0.05 × rms; FLAG exact; WEIGHT_SPECTRUM 1e-4 rel | DATA worst 1.75e-4 × rms (was 0.35); FLAG exact; WEIGHT_SPECTRUM max rel 1.37e-4, 9,304 cells over | **fail** on WEIGHT_SPECTRUM |
| L8 dirty, PSF | per channel ≤ 3e-7 × max | read now (1 empty channel skipped); dirty worst 4.5e-6, PSF worst 1.5e-6 | **fail** |
| L4 model at native channels | rel L2 ≤ 1e-5, max ≤ 1e-4 max\|V\| | rel L2 3.8e-7, max 8.4e-7; non-zero rows 823,500 in both | **pass** |
| L1 Galactic HI flagdata | FLAG exact | both arms flag channels 41 and 42; 0 of 402 M cells differ | **pass** |

Gate L-1 still does not pass. L4 and L1 now pass, and L6's DATA and FLAG agree. Leads, not
diagnoses: rang's L6 weights are CASA's times a near-constant 1.0000285 (p1-p99
1.0000283-1.0000288) in both interpolations, the size of the barycentric Doppler factor on this
date (v/c 2.85e-5, 8.6 km/s), so one arm scales WEIGHT_SPECTRUM by the frame change and the other
does not; L8's differences sit 5-15 × above 3e-7 in every channel, a float32 accumulation or
gridder-setting difference rather than a missing plane.

## 5. Second rerun of L6 and L8 (2026-12-14, nash, main 8b1ec134)

After #204b (004a5ec8: the weight's frame factor from each field's own first row) and with rang's
L8 arm at `-wgridder-accuracy 1e-6`, as WSClean's (#192 comment 7711797163; G3's class B rule was
measured with both at 1e-6). `TAG=r3 bash rerun.sh src 8b1ec134; build; l6; l8` (work in `work3/`),
receipts `results/*-r3.json`, log [rerun3-drive.log](rerun3-drive.log). Rules unchanged.

| Row | Rule | Measured | Verdict |
| --- | --- | --- | --- |
| L6 nearest (field 1) | same picks DATA, FLAG exact, WEIGHT_SPECTRUM 1e-6 rel | 74.1 M same picks, 0 differing; DATA, FLAG exact; WEIGHT_SPECTRUM max rel 1.28e-7 | **pass** |
| L6 linear (field 1) | DATA ≤ 0.05 × rms; FLAG exact; WEIGHT_SPECTRUM 1e-4 rel | DATA worst 1.75e-4 × rms; FLAG exact; WEIGHT_SPECTRUM rang/CASA median 1.0000001, p1-p99 0.9999999-1.0000004, max rel 1.09e-4 in 13 cells | **fail** (13 cells over 1e-4) |
| L8 dirty, PSF | per channel ≤ 3e-7 × max | dirty worst 2.4e-7, PSF worst 1.2e-7 (1 empty channel skipped) | **pass** |

With section 4: L1, L4, L5, L6 frame, L6 nearest, L7, L8 and L12 at 4,000 km/s pass. L6 linear
fails its frozen weight rule in 13 cells, at most 1.09e-4 against 1e-4. Lead, not a diagnosis:
the linear weight interpolates between two input channels at a position t that astropy (rang)
and casacore (CASA) compute differently in the last digits (the cloud's synthetic check saw up to
4.1e-5), so a cell where t sits near a channel edge moves most. L12 at 1,000 km/s stays unread.

## 6. L12 at 1,000 km/s: the crash and another way to read the row (2026-12-15, cloud)

**Why contsub crashes.** On this cube's grid (94 channels of about 353-375 km/s), 1,000 km/s
segments give `segments // dv` = 2 channels per segment, imax = 94 // 2 + 1 = 48, and a knot jitter
half-width of (94 // 48) // 8 = 0. contsub 1.0.5 draws each knot's jitter as `rng.integers(-h, h)`.
With h = 0 that is `integers(0, 0)`, an empty range, which NumPy refuses ("high <= low"). So
contsub exits 1 before any fit (section 3), as section 2 foresaw. This is contsub's behaviour on any
grid where a segment spans fewer than 8 channels (then (nchan // imax) // 8 = 0): **CARACal 1.2.2's
`imcontsub` at 1,000 km/s would fail on this cube too.** rang takes h = 0 as "no jitter"
(`rang.line_imcontsub.fit_spectra`), which is the only value the rule allows.

**Two arms that read the row** (frozen before the host run; same rule as section 2: max |R − O| ≤
1e-3 × rms of the arm's line cube, voxels finite in both):

- **O′, contsub with zero-width draws answered.** `contsub_seeded.py ... 3 1000 0 zero-width`: the
  seeded generator returns 0 for a draw over [0, 0) and passes every other draw through, so
  contsub's own knot placement, spline fit (`FitBSpline`, splrep/splev) and pixel loop run
  unchanged. The JSON records how many zero-width draws there were. A run with h > 0 is unaffected.
- **F, FITPACK directly** (`fitpack_l12.py`): SciPy's `splrep(x, y, w, t, k=3, task=-1)` and
  `splev` per pixel, with contsub's knot rule and no jitter. It shares no code with rang or contsub,
  only the knot rule, which section 2 already took from contsub's source.

The row passes if both arms meet the rule. Run: `bash run.sh l12z` on nash, after `l12`
(`rang-1000-line.fits` is kept there). Scores: `l12-1000-contsubz.json` and `l12-1000-fitpack.json`.

**Cloud check of arm F (not the gate).** `synth_l12.py` writes a 48² × 94 cube (descending
frequency, 375 km/s channels, power-law continua, a ripple, noise, a line and one NaN). rang
`line imcontsub --order 3 --segments 1000 --seed 0` against F: max |R − F| = 2.4e-7, 6.7e-6 × rms,
no NaN mismatch. That is float32 rounding, as at 4,000 km/s on the real cube (6.4e-6). Arm O′ needs
the Stimela image, which the cloud cannot reach.

**Measured (2026-12-15, nash, branch l12-zero-jitter-192 da95a4f4).** `bash run.sh l12z` in the
2026-12-14 run root, against the kept `rang-1000-line.fits` of section 3 (rang 3e1a7a43;
`python/rang/line_imcontsub.py` is identical at da95a4f4). `l12` was not rerun: its outputs exist
and the script refuses to overwrite them. The kept cube has 32 planes, not 94 (the first L8 run
stopped after 32 channels): dv 363.8 km/s, 2 channels per segment, imax 17, jitter half-width
(32 // 17) // 8 = 0, so the crash and section 6's reasoning hold on it unchanged.

| Arm | Rule | Measured | Verdict |
| --- | --- | --- | --- |
| O′ contsub 1.0.5, zero-width draws answered by 0 | max \|R − O\| ≤ 1e-3 × rms | 3.7e-9 against rms 1.72e-4: 2.2e-5 × rms; 0 NaN mismatches; 4,194,304 zero-width draws (one per pixel) | **pass** |
| F SciPy FITPACK, contsub's knots (15 interior), no jitter | same | 3.7e-9 against rms 1.72e-4: 2.2e-5 × rms; 0 NaN mismatches | **pass** |

L12 at 1,000 km/s passes on both arms. Receipts `results/l12-1000-contsubz.json` and
`results/l12-1000-fitpack.json`; timings in [runs.tsv](runs.tsv) (O′ 380 s, F 184 s, scores 10 s each).
