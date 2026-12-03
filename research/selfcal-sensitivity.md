# Why dev-smoke's selfcal final model moves 13 % on a 7.6e-7 gain change (#68)

Branch `p10-default` from `origin/main` `e36af30e`, 2026-12-02, glacier (16
threads, 63 GB). **Status: measured (2026-12-02 to 03); sections 1 to 4 were frozen and pushed before
any arm (37bb9ed9). The outcome is in sections 7 and 8.1: not P10; strong on dev-smoke, small but present
in a deep clean of a real field.** Later
changes are dated and labelled post hoc. Nothing here changes a default or a stopping rule.

## 1. The question

[p10-fourier-minor.md](p10-fourier-minor.md) 5.4: with
`-multiscale-fourier-resync` the image stage's model changes by 3e-11, the round-1
Sp gains by at most 7.6e-7, and the selfcal **final** image's MFS model flux goes from
0.192 to 0.217 Jy (13 %, 0.025 Jy). On the same MS the option alone changes that image
by 4e-15. [run-speed.md](run-speed.md) 8.3 saw the same kind of change (-7.2 %) from P2
and P5, with other settings (no Df).

## 2. Hypotheses

- **H1, not P10.** Any change of this size in the data does it, with the option off.
- **H2, cancelling sum.** The model is mostly components of both signs in noise and
  artefacts, so its sum is small against the sum of absolute values; a fixed
  absolute scatter is a large relative one. Then the difference sits outside the
  sources and the sources' flux is stable.
- **H3, ties.** Rounding decides a structural tie of radler's sub-minor loop: the
  loop stops at `(1 - 0.2) x peak`, and one pick with the auto-mask's doubled gain
  (2 x 0.1) at scale 0 leaves exactly that (p10-fourier-minor.md 5.5). Flips there make
  the later picks differ. Prediction: scatter that does not fall with the size of the
  perturbation, a first differing loop whose value is within 1e-6 of its threshold, and
  less scatter with `-multiscale-gain` moved off 0.2.
- **H4, thresholds too deep.** The 3 sigma stop and 5 sigma mask use 1.4826 MAD of
  a residual whose peaks are not noise (artefacts, RFI), so the clean goes into
  structure that is not sky. Prediction: many peaks under -5 sigma in the dirty or
  residual image, against about 1 expected for Gaussian noise on 1,536² pixels.

H2 to H4 can hold together.

## 3. Data and settings

- **dev-smoke**, its own copy of the fixture, `tools/dev_bench.py dev-smoke --keep
  --threads 16` at this commit, arms off and on
  (`--set image.extra_args='["-multiscale-fourier-resync"]'`). Off must give
  0.191974661 Jy and 27,782 components as in 5.4, else this is reported first.
- **Per perturbed arm:** the off arm's kept MS, its `CORRECTED_DATA` perturbed, then
  the selfcal final GeMClean command (argv of `selfcal/summary.json`, `-j 16` as in 5.4),
  option **off**. Nothing else is rerun.
- **Perturbations** (complex64 data: one ulp is about 6e-8, so smaller ones are lost):
  - `G`: antenna phases, one per antenna and polarisation, uniform in +-a/2, so a
    visibility moves by at most `a` relative. `a = 7.6e-7`, seeds 1 to 8.
  - `V`: every visibility times `1 + a u`, u uniform in the complex unit square,
    `a = 7.6e-7`, seeds 1 to 4.
  - `L`, ladder of G: `a` = 1e-5, 1e-4, 1e-3, 1e-2, seeds 1 to 3 each.
  - `P`: the gains the on arm really had, i.e. the on arm's kept `CORRECTED_DATA`.
- **Controls:** the unperturbed data twice, and read and written back: the model must be
  byte-identical.
- **The image stage** with G (a = 7.6e-7, seeds 1 to 4) on its own input, to see whether
  the 8.6 Jy model scatters by the same Jy.
- **H3 arms:** G seeds 1 to 8 with `-multiscale-gain 0.19` (off the coincidence). A
  diagnostic build (a diff in the archive, not merged) prints per sub-minor loop the
  scale, positions, threshold, last value and components, so the first loop that differs
  between two seeds is found. A second diagnostic switch stops the loop on
  `value <= threshold (1 + 1e-9)`.
- **Deeper case:** the first 300 s of dev-img-3k's scan 4 (`dsize-cut.json`'s columns,
  hashes checked), 3,072² at 3″, 4 channels out, D's clean settings, 2 major cycles: the
  unperturbed arm and G seeds 1 to 4.

## 4. Measures and decision rule

Per arm, MFS model image: net flux `S`, `S+`, `S-`, `A = sum |m|`, split into the **source
region** (restored image of the unperturbed arm above 5 sigma_MAD, connected islands
grown by one beam) and the rest; per scale from the report; components, cycles,
restored max |diff| over sigma_MAD.

1. **H1 (answer to the issue):** let s be the standard deviation of `S` over G's eight
   seeds. *Generic* if the P arm's |S - S_off| is at most 3 s; *specific to P10* if above
   3 s and P lies outside the seeds' range. Anything else: undecided.
2. **H2 holds** if |S| < 0.2 A and at least 80 % of sum |m_seed - m_off| is outside the
   source region. The practical quantity is the source region's flux and the
   restored image: both are reported per arm.
3. **H3 holds** if the first differing loop between off and a seed is a tie to 1e-6 in at
   least half of the seeds, and either switch lowers s by a factor of 2 or more.
4. **H4** is reported: counts beyond +-5 sigma in the dirty and residual image, sigma_MAD
   against the RMS, the threshold the run used, against Gaussian expectation.
5. **Size:** s from a = 7.6e-7 to 1e-2. Flat: the result is set by which branch of
   ties or noise picks the clean takes. Proportional: smooth ill-conditioning.
6. **Deeper case:** insensitive if the seeds' S scatter is under 0.1 % (P10's criterion
   4.2 b) and the restored max |diff| under 1 sigma.

A cure (a tie rule, another threshold for smoke runs) is a proposal with these numbers
only; a stopping rule's default is a scientific claim and needs its own frozen note.

## 5. Amendments (post hoc, 2026-12-02, after the first results)

- **Implementation of G.** The phases are applied by GeMClean's
  `-apply-diagonal-gains` (float64 gains on the complex64 data as it is read), not
  written into the MS. Control: a sidecar of unit gains.
- **A selfcal round on the deeper cut** (written before it ran): the deeper-case arms of
  section 3 perturb one image; they do not show a chain with a solve. Added: one Sp round
  (`solint` 120, D's first term) on the 300 s cut with the option off and on,
  `tools/dev_bench.py dev-img-3k --stages selfcal`, 4 channels out, `-nmiter 2`
  (`arms6.sh`). Read by section 4's rule 6 on the final image.
- **Pick order** (written before it ran): the loops showed no structural tie (6.3), so the
  diagnostic build also writes every component's pixel and value (`RANG_DIAG_PICKS`), to find
  the first pick that differs and how close the two candidates were.

## 6. Results (2026-12-02, glacier, shared 16-slot holds, `-j 16`)

One extension for every arm (checkout 37bb9ed9, whose code is main e36af30e's).
Archive: [results/selfcal-sensitivity/](results/selfcal-sensitivity/): `arms.py` (arms),
`score*.json` (scores, `score.py`, `stat.py`), `loops*.json`, `picks.json`, `sources.txt`,
`diag.diff`, the drivers `arms*.sh`.

### 6.1 Baseline and controls

- Off 0.191975 Jy, 27,782 components; on 0.217451 Jy, 27,792: 5.4's figures.
- Byte-identical models (SHA-256): off twice, the column read and written back (`W`), a
  sidecar of unit gains, the diagnostic build, and the bench's own final image.
- `P` (the on arm's `CORRECTED_DATA`, option off) gives the on arm's 0.217451 Jy.

### 6.2 Rule 1: the answer to #68 is generic, not P10

Final image, option **off** in every arm; S is the net MFS model flux (Jy), 0.1920
unperturbed:

| perturbation | seeds | S, range | S, sd | restored max \|diff\| / sigma_MAD, median (largest) | components |
| --- | ---: | --- | ---: | --- | --- |
| G 7.6e-7 | 8 | 0.0956 to 0.2696 | 0.0595 | 0.35 (0.85) | 27,505 to 28,050 |
| V 7.6e-7 | 4 | 0.1073 to 0.2175 | 0.0481 | 0.06 (0.58) | 27,735 to 27,792 |
| G 1e-5 | 3 | 0.0635 to 0.2766 | 0.113 | 0.82 (0.85) | 27,459 to 27,794 |
| G 1e-4 | 3 | 0.1224 to 0.2975 | 0.089 | 0.88 (0.89) | 27,746 to 28,052 |
| G 1e-3 | 3 | -0.1807 to 0.1130 | 0.150 | 0.79 (0.88) | 27,537 to 27,753 |
| G 1e-2 | 3 | -0.0917 to 0.2422 | 0.177 | 0.81 (0.95) | 27,573 to 27,881 |
| **P (what P10 did)** | 1 | **0.2175** | | 0.12 | 27,792 |

P moves S by 0.0255 Jy, 0.43 s (bound 3 s = 0.18 Jy) and lies inside the seeds' range.
Seeds 2 and 4 of G and seed 2 of V land on the same model flux as P to 2e-6 Jy: a
few discrete outcomes, not a continuum. Two of eight G seeds and two of four V seeds
leave the components unchanged. **Generic by the frozen rule.** A 1e-5 to 1e-2
perturbation gives only 1.5 to 3 times the scatter of 7.6e-7, so the size of the change
hardly matters (rule 5).

### 6.3 Rules 2 and 3: where the difference sits, and what picks it

- **H2 holds for the final image.** S is 0.3 % of A = sum |m| = 66.2 Jy (S+ 33.20,
  S- -33.01). 92 % of the seeds' sum |m_seed - m_off| is outside the source region; the
  region's own flux (2.54 Jy) scatters by 0.3 %. The components are 21,995 at 10 px
  (+1.27 Jy) and 5,760 at 20 px (-1.09 Jy); 12 are at scale 0. P's 0.0255 Jy is 0.04 % of A.
- **H2 fails on the image stage's clause 2**: there 93 % of the difference is inside the
  "source region", because 7.7 % of the pixels are above 5 sigma and they are not
  sources (6.4).
- **H3 is refuted.** No sub-minor loop of any run ends on a structural tie (smallest
  |max / threshold - 1| after a pick: 2.8e-6 over every loop of ten runs, none within 1e-6). The
  diagnostic `RANG_DIAG_TIE=1e-9` gives the same models as without it in all ten arms.
  `-multiscale-gain 0.19` lowers s from 0.0595 to 0.0329 (1.8 times, bound 2) and the
  restored image still moves by up to 0.87 sigma. The issue's "likely cause" is wrong
  for this case; the tie of p10-fourier-minor.md 5.5 is the unit test's.
  (The image stage's off run has one loop within 3.7e-8 in 107; not followed up.)
- **What decides it: near-equal candidates in noise.** The first pick that differs from the
  off run is, in all nine arms (seeds 1 to 8, P), one between two pixels 260 to 1,150
  pixels apart whose convolved residuals agree to 2e-10 to 8e-8 relative; in six
  of the nine they have opposite signs. Two seeds only reorder their picks and end with
  the same model. The others make a swap that is not undone within 50 picks, at
  candidates closer than 4e-6, and the next loops' thresholds and pixel sets
  (14,485 against 14,484 positions in loop 9) follow from it.

### 6.4 Rule 4: the thresholds and the field

| | dev-smoke image stage | dev-smoke selfcal final | dev-img-3k, 300 s |
| --- | ---: | ---: | ---: |
| sigma_MAD of the dirty image (mJy) | 11.3 | 6.52 | 0.673 |
| RMS / sigma_MAD, dirty | 1.49 | 1.05 | 2.21 |
| pixels above +5 / below -5 sigma, dirty (Gaussian: 0.7 or 2.7 each) | 13,852 / 14,166 | 178 / 130 | 75,497 / 4,415 |
| largest / smallest pixel (sigma), dirty | 7.7 / -7.4 | 6.0 / -5.7 | 315 / -13 |
| first biased peak / 5 sigma mask threshold (mJy) | 104.7 / 56.4 | 73.5 / 32.6 | 283 / 3.4 |
| biased peak at the second cycle's start / the level the first cycle's loops reached (mJy) | 125.4 / 33.9 | 37.2 / 19.6 | 29.2 / 28.3 outside the mask |
| components | 315,684 | 27,782 | 7,157 |
| Q_final / Q_0 | 0.978 | 0.9989 | 0.256 |
| S / A | 0.8 % | 0.3 % | 77 % |

- **dev-smoke's target image has no source of the field in it.** At the 12 brightest
  peaks of the same field in dev-img-3k (43 to 212 mJy) the selfcal final restored image
  shows 0.2 to 1.7 sigma_MAD, the image stage's 0 to 3.7 except one position at 8.9 in an
  image whose own extremes are +16 and -16 sigma (`sources.txt`; the largest pixel within
  3 pixels of the position; the flux scales of the two data sets are not compared).
  The positive and negative peaks are alike in number and size, as artefacts
  and noise give and a sky does not.
- The clean starts from a biased peak 2 times the 5 sigma mask threshold (dev-img-3k: 84
  times) and continues in the mask to 3 sigma: it fits structure that is not sky.
  The image stage's second major cycle starts inside the mask at 125 mJy, above the
  first cycle's 105 and 3.7 times the level its loops had reached: there the
  minor loop's model raises the residual it should lower, and the clean is not converging. The same 5 and 3 sigma do
  not do this on dev-img-3k; they are too deep for this cut, which holds nothing to clean. The Sp solve then runs on that model
  (`converged_fraction` 0, 50 iterations).
- **Why the field is missing is not established here.** dev-smoke's target is applied
  without F by design ([run-speed.md](run-speed.md) 8.2), after a flag stage that leaves
  RFI. Not tested.

**Image stage, the same test** (option off, G 7.6e-7, 4 seeds): S 8.22 to 8.74 Jy (sd 0.26,
off 8.595), |diff| 138 to 315 Jy of A = 1,106, restored max |diff| **5.3 to 8.3 sigma_MAD**,
components -1.0 % to +0.4 %. The sensitivity is stronger there than in the selfcal final
image and has nothing to do with selfcal. run-speed 8.3's 7.1 sigma is the same thing.

### 6.5 Rule 6: the deeper case

The 300 s cut of dev-img-3k (`copy3k.sh` copied only the first rows' bytes of three tile files,
3.8 GB; every column equals `dsize-cut.json`). 3,072², 4 channels out, 2 major cycles, 4 G seeds of
7.6e-7, option off:

- 7,157 components, 2 cycles and 215 sub-minor loops in all five arms; S = 4.140298 Jy to 5e-9
  relative; sum |m_seed - m_off| 3 to 5e-7 Jy of A = 5.36;
- restored max |diff| 6.5e-5 sigma_MAD. **Insensitive by the frozen rule.**

**A selfcal round on the same cut** (amendment of section 5; `arms6.sh`; unit weights as D's
configuration sets them, DATA a copy of CORRECTED_DATA because `rang-core selfcal` asks for the
column; one Sp interval; converged in 10 iterations), off against on:

| | off | on |
| --- | ---: | ---: |
| round-1 Sp gains, max \|difference\| | | 2.5e-9 (dev-smoke: 7.6e-7) |
| final image: S (Jy), components, cycles, loops | 4.154127, 7,050, 2, 218 | 4.154127, 7,050, 2, 218 |
| final S, relative difference | | 2.3e-9 (bound 1e-3) |
| final restored max \|diff\| / sigma_MAD | | 6.6e-5 (bound 1) |
| selfcal stage (shared host, one run each, not a timing) | 334 s | 282 s |

The whole chain with P10's option on meets criterion 4.2 of p10-fourier-minor.md on a field with
sources.

**Failed attempts, for the record:** two runs of `arms6.sh` were refused before any work (no
DATA column; no CORRECTED_1GC); three arm sets of the first `arms.sh` and `arms3.sh`
(`--suffix -...`) failed on argument parsing and were rerun by `arms4.sh`.

## 7. Outcome

- **#68 is explained, and it is not P10.** dev-smoke's target images are artefacts and noise
  with no field source in them; the 5 and 3 sigma clean makes a model of both signs whose
  net is 0.3 % of its absolute sum, and near-equal noise pixels (2e-10 to 8e-8 apart)
  decide the picks. Any 1e-6 change to the data gives an sd of 31 % in the net flux, with the
  option off. P10's 13 % is 0.43 of that sd.
- **The net model flux is the wrong measure there.** In the final image the restored map stays
  within 0.95 sigma_MAD for every perturbation up to 1e-2; in the image stage it does not
  (8.3 sigma), and no tolerance on that image's deconvolved products is meaningful.
- **On a field with sources the effect is absent in the bright part of the clean** (dev-img-3k's
  300 s, `-nmiter 2`: one image with four perturbations, one selfcal round with P10) **and present,
  smaller, at 3 sigma.** *Corrected 2026-12-03 after section 8.1; this first read "the effect is
  absent".* To its own stop the same cut moves by 0.14 % (sd) in net flux and up to
  0.95 sigma_MAD in the restored image on a 7.6e-7 change.
- **For P10's default:** #68 is no reason against it. The same sensitivity exists for every
  rounding change (P2 and P5 showed it). The one thing that changes for users: a field cleaned
  into noise or artefacts gives another, equally arbitrary, model.

**Proposals, none implemented, no default changed:**

1. **No tie or stop rule.** The two candidates of H3 do not cure it (no change; 1.8 times).
   Candidate pixels of equal size in noise are a property of the data.
2. **Compare builds on dev-smoke before the deconvolution only** (tables, flags, dirty images),
   or with byte-identity; test image tolerances on dev-img-3k, to `-nmiter 2` or with
   the bounds of 8.1 in mind. A `dev-selfcal` fixture from
   the 300 s cut with one Sp round would take about 5 minutes per arm at 16 threads and
   had S reproduce to 2e-9 here.
3. **Find why dev-smoke's target shows no source** (F left out, RFI left in). Until then its
   selfcal stage tests the code path, not the science.
4. **A warning for a clean of nothing:** `|S| / A` is 0.003 and 0.008 in the two dev-smoke images and
   0.77 in dev-img-3k; a log line under, say, 0.05 would have flagged this. One field each; the number needs
   more.

**What this does not show.** One field, 300 s, 4 output channels, two major cycles: not D's whole
track, nor its 8 channels or later cycles, where a deep clean reaches weaker sources. Two-round
selfcal with an amplitude term was not run.

## 8. Amendment, 2026-12-03 (post hoc, written before its arms): the deeper case to its own stop

The arms of 6.5 stopped at `-nmiter 2`. In their log iteration 2 still cleans towards
the 5 sigma mask threshold and the "threshold reached" line is missing, so the 3 sigma clean inside
the mask, where dev-smoke's sensitivity lives, was never entered. Added: the same cut and settings without
`-nmiter` (`argv3k-full.json`), `-no-multiscale-fourier-resync` in the unperturbed arm and G
seeds 1 to 4 (7.6e-7), and one arm with the Fourier resync (the branch's default). Read by
section 4's rule 6. The extension is the p10-default branch's, whose switched-off path is
byte-identical to main's (p10-fourier-minor.md 9.1).

### 8.1 Result (2026-12-03, glacier, shared 16 slots, `-j 16`; `score-3kfull.json`)

Every arm reaches the mask threshold in iteration 3 and stops in iteration 4, 54,470 to 54,616
components. Against the unperturbed arm (option off, 54,507 components, 437 loops,
S = 4.561752 Jy, A = 10.54 Jy, sigma_MAD 0.146 mJy):

| arm | S, relative | source region's flux | restored max \|diff\| (sigma_MAD) | restored RMS diff | sum \|diff\| / A |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Fourier resync (the branch's default)** | +4.3e-8 | +1.0e-8 | **1.5e-4** | 5e-6 | 2.5e-7 |
| G 7.6e-7 seed 1, off | -0.28 % | -0.08 % | 0.95 | 0.048 | 2.3 % |
| seed 2 | -0.05 % | -0.06 % | 0.90 | 0.041 | 1.9 % |
| seed 3 | +0.01 % | -0.07 % | 0.91 | 0.041 | 2.0 % |
| seed 4 | +0.01 % | -0.09 % | 0.86 | 0.041 | 2.0 % |

- **Not insensitive by the frozen rule 6:** the sd of S over the four seeds is 0.14 % of S (bound
  0.1 %); the restored image stays under 1 sigma (bound met). So the sensitivity exists on a real
  field once the clean is inside the mask at 3 sigma, at 1/200 of dev-smoke's relative scatter of the net
  flux. 62 % of the model difference is outside the source region. The source region's own flux
  moves by 0.06 to 0.09 %.
- The fourth cycle starts at a biased peak of 1.62 mJy, above the third's 1.08: the same rise of the
  residual inside the mask as dev-smoke's image stage shows. Whether the clean should end earlier
  there is a stopping-rule question, with its own frozen note; not studied here.
- **The Fourier resync itself moves nothing here:** the same picks, 1.5e-4 sigma. Its change
  (1e-15 of the maps) is far under the 7.6e-7 of the seeds. What reaches the next stage is its model change
  through the gains (2.5e-9 on this cut, 6.5), under one ulp of the complex64 data.
- **What this means for tolerances:** a change of 1e-6 in the data of a deep clean cannot be held to 0.1 %
  in net model flux, whatever caused it; P2's 4.2 (b) is met by rounding-level changes to the
  minor loop only.
