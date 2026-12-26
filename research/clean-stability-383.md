# A stability measure for CLEAN into noise (issue #383)

Status: **frozen 2026-12-15, before any code or run.** Sections 1-4 are not
edited after this commit; results go in section 5.

## 1. Question

`selfcal-sensitivity.md` (#68) showed that a deep clean is chaotic: a 7.6e-7
relative change of the visibilities moved dev-smoke's final MFS model flux by
up to 13 %, and an image with no source by 31 %. Byte-identity tests cannot
tell that sensitivity from a regression, and image gates use tolerances
guessed without it. #383 asks for a measured spread: rerun the same clean on
inputs perturbed far below the noise and report how much the products move.

## 2. Change (research tooling, nothing in a default path)

- **Perturbation in gemclean's reader:** with `RANG_GEMCLEAN_PERTURB=SEED,A`
  set, every visibility gemclean reads is multiplied by `1 + A u`, u uniform
  in the complex unit square, the `V` perturbation of #68's note. u comes from
  a hash of (SEED, row number in the MS, cell), so it does not depend on
  chunking, threads or `-j`. Unset (the default), the reader is unchanged and
  every product byte-identical. Each perturbed run prints one line on stderr
  saying so.
- **`rang-core stability K --out DIR -- <gemclean arguments>`:** runs the
  gemclean command once unperturbed and K times perturbed (seeds 1..K,
  `--amplitude`, default 7.6e-7), each with its own `-name` under DIR, and
  writes `DIR/stability.json` and `DIR/stability-std.fits`:
  - per run: the MFS model flux (sum of the MFS model image) and the MFS
    restored image's peak;
  - `model_flux`: base, mean, std and max |member − base| as fractions of the
    base;
  - `restored`: the per-pixel std over the K+1 restored MFS images
    (`stability-std.fits`), its maximum and its 99th percentile, both in units
    of the base residual's rms (1.4826 MAD);
  - `ratio`: the std map's maximum over the restored image's peak.
  The driver writes nothing else and changes nothing in any MS.

## 3. Check (rule frozen here)

`research/results/clean-stability-383/stab383.py`, cloud container, on two
simulated MSs made with `research/results/pb-alpha-167/sim167.py` seed 383
(L band, 64 antennas, 8 channels; with the 14 point sources, and a twin with
noise only). gemclean `-size 1024 1024 -scale 8asec -taper-gaussian 30asec
-weight briggs 0 -channels-out 8 -join-channels -niter 20000 -mgain 0.9
-auto-threshold 3`, with and without `-auto-mask 5 -multiscale`.

- **C0, control:** `A = 0` for K = 3 gives four byte-identical MFS restored
  and model images (std map all zero). With the variable unset, the image
  stage's output-hash gate and the full suite are unchanged.
- **C1, determinism:** one perturbed seed run twice, and at `-j 1` and `-j 4`,
  gives byte-identical images.
- **C2, sensitivity:** K = 8 at A = 7.6e-7 in each of the four cases (two
  MSs, two clean settings) gives a finite report. Its numbers are the result:
  they are reported, not gated, and no expectation is set here beyond #68's
  (noise-only spread larger than with sources, relative to the model flux).

C0 and C1 pass ships the hook and the driver as research tools.

## 4. Not claimed, not proposed here

Whether gates should read images "within 2 x the stability spread" changes
how releases are judged. It goes to the owner as a proposal with these
numbers, not into any gate on this branch. Real-field spreads (dev-smoke,
ESO 137-006) are host runs. Perturbations of the gains or the weights are not
covered.

## 5. Results (2026-12-15, cloud container, 4 cores)

**C0 and C1 pass. C2 ran in all four cases: on these simulated fields the
clean is not chaotic.** Details are in `results/clean-stability-383/result.json`.

- **C0:** with A = 0 and K = 3, the four MFS restored and model images are
  byte-identical (SHA-256), and the std map is all zero. Perturbed runs log
  the variable; the unperturbed one does not.
- **C1:** seed 1 at A = 7.6e-7 run twice, and at `-j 1` and `-j 4`, gives
  byte-identical restored and model images.
- **C2** (K = 8, A = 7.6e-7):

| case | components (base) | model flux (Jy) | flux std / base | max change | std max (σ) | std p99 (σ) |
| --- | --- | --- | --- | --- | --- | --- |
| sky, plain | 2,397 | 3.444 | 5.8e-6 | 1.3e-5 | 0.010 | 0.0016 |
| noise, plain | 1,543 | 0.0013 | 6.8e-6 | 1.7e-5 | 7e-6 | 1.5e-6 |
| sky, multiscale + mask | 837 | 3.429 | 8.6e-9 | 2.8e-8 | 0.0002 | 1.7e-5 |
| noise, multiscale + mask | 0 | 0 | n/a | n/a | 7e-6 | 1.3e-6 |

The model flux moves by about 1e-5 at most, against #68's 13 % on dev-smoke
and 31 % on an image with no source. The noise-only case is not more sensitive
than the sky case, so #68's expectation does not show here. With the 5σ mask,
the noise-only clean finds no component at all.

**What this says, and what it does not.** The tool works, and its controls
hold. These simulated fields, with Gaussian noise, point sources and a 3σ stop,
do not reach the regime #68 measured. That note's H4 put the chaos in cleaning
into structure that is not noise (artefacts, RFI) under a MAD threshold, and
none of that is in the simulation. So the size of the spread on real fields is
still to be measured, on dev-smoke's selfcal command and on ESO 137-006 (host
runs). The gate proposal in section 4 waits for those numbers.

**Ships:** `RANG_GEMCLEAN_PERTURB` (unset: byte-identical) and
`rang-core stability`, as research tools. No default changes and no batch-list
row.

## 6. Host runs (2026-12-16, nash; post hoc to section 5, nothing above edited)

Build: release wheel of 3aa92642 into a run-root venv (`host/build.sh`).
Run root `nash:~/rang-data/outputs/20261216-stability-383`, each driver
under one shared 8-slot `heavy_lock` hold, nice 19 / ionice -c3, K = 8,
A = 7.6e-7 (the default). Scripts, reports and log excerpts:
[results/clean-stability-383/host/](results/clean-stability-383/host/)
(`stability.json`, `analysis.json` from `analyse383.py`, `where.json` from
`where383.py`, per field). FITS products were not kept.

- **dev-smoke:** `tools/dev_bench.py dev-smoke --keep --threads 8` on the
  branch build, then `rang-core stability` on the selfcal final clean
  (`selfcal/summary.json` `fields[0].final_image.argv` less `-name`: 1536² at
  6″, 2 channels joined, multiscale, `-auto-mask 5 -auto-threshold 3`) on
  the bench's kept MS. **Control:** run 0's MFS model and restored images
  equal the bench's own final images (SHA-256, `smoke-control.sha256`).
- **ESO 137-006:** M0 of `results/dev-img-eso/fullsize.sh` (arm B's final
  clean: 4800² at 1.5″, 6 channels joined, `-fit-spectral-pol 3`,
  multiscale, `-auto-mask 4 -auto-threshold 1`, scans 9-11) on
  `dev-img-eso-src/eso137-lband-B.ms`, hard-linked into the run root and only
  read (no file of it newer than the start). **Control:** run 0 has 461,839
  components in 7 major cycles, dev-img-eso's recorded M0.

| field | components (base; seeds) | S (Jy) | \|S\|/A | S std / \|base\| | S max change | std max (σ) | std p99 (σ) | per-seed restored max \|diff\| (σ) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| dev-smoke | 26,266; 23,752-26,723 | −0.524 | 0.0085 | 15.2 % | 29.8 % | 0.51 | 0.093 | 1.09-1.28 |
| ESO 137-006 | 461,839; 442,105-461,112 | 66.19 | 0.80 | 0.12 % | 0.29 % | 17.8 | 0.31 | 15.6-38.9 |

σ is 1.4826 MAD of the base MFS residual: 6.25 mJy (dev-smoke), 17.8 µJy
(ESO). Wall: dev-smoke 387 s for the nine cleans; ESO 4 h 46 min (about
32 min a clean), 21.5 GiB peak RSS.

### 6.1 dev-smoke: #68's cause, reproduced

- The base restored image has **no pixel above 5σ** (peak 4.8σ). The model
  is +30.45 Jy and −30.98 Jy of two-sign structure at the 11 and 21 px
  scales; its net is 0.85 % of its absolute sum. The dirty image has 147
  pixels above +5σ and 96 below −5σ, against 0.68 expected each for Gaussian
  noise.
- The seeds differ already in cycle 1 (21,823-25,398 components against
  24,974).
- This is selfcal-sensitivity's finding (section 7; `dev-smoke-source.md`):
  the target holds no field source and the clean models artefacts and noise,
  so the net flux is a small difference of large sums and its relative spread
  (15 %, there 31 % sd for V and G) means nothing. The restored image moves
  by at most 1.3σ per seed (#68: 0.95σ). Nothing new to explain.

### 6.2 ESO 137-006: a real field, where the spread sits

- **Net flux** moves by 0.12 % sd (0.077 Jy). The summed restored flux of the
  source region (base restored above 5σ, grown by 3 px; 391,403 px) moves
  by 0.022 % sd.
- **Restored image:** the std map is small almost everywhere (median 0.055σ
  and p99 0.23σ on the 22.8 M pixels under 5σ), but **rises with the
  brightness**: median 1.1σ on pixels at 100-1000σ, 1.8σ above 1000σ, max
  17.8σ (0.32 mJy) at a pixel of 1,141σ, 280 px from the 0.241 Jy peak. The
  20 largest values all lie on extended emission at 1,000-8,600σ. 47 % of
  the std power is on the 0.2 % of pixels above 100σ; 34 % is outside the
  source region. std max over the peak: 1.3e-3.
- **Where the runs part:** cycles 1 and 2 are identical in every seed (869
  and 5,708 components, cycle-2 peak 1.0271e-2). The cycle-3 peak takes
  three values (2.1341, 2.1343, 2.1347e-3), so the branches are set in
  cycle 2's minor loop, at a threshold of 2.84e-4 Jy (16 final σ), on bright
  emission, not at the noise floor. The component counts spread most in
  cycle 6, the 1σ clean inside the mask (357,555-391,363).
- **Per scale** (`per-scale.txt`): flux trades between the large scales.
  52, 103 and 207 px move by 0.03-0.06 Jy sd each, partly anti-correlated;
  the 414 px scale (PSF peak 2e-4, scale gain 1,021) ranges from 0.003 to
  0.252 Jy, a factor of 90, while each scale up to 207 px stays within 1 %.
  Removing the 414 px flux lowers the net-flux sd from 0.077 to 0.066 Jy.
- The base residual has 132 pixels above +5σ and 48 below −5σ, against 6.6
  expected each (min −7.5σ, max 8.0σ).

**Root cause: not established. Leading hypotheses, in order:**

1. **A degenerate multiscale split of bright extended emission.** Many
   combinations of 13-414 px components fit the same emission within the
   noise. A sub-ulp change flips one pick in cycle 2, and the runs go on
   along different, equally good splits. The restored image differs where
   the split differs, because model ⊛ clean beam differs from the residual
   the PSF left. Evidence: the split happens at 16σ on bright emission, std
   rises with brightness, the scales trade flux with partial cancellation,
   and the region's summed flux holds to 0.02 %.
2. **An unconstrained largest scale.** At 414 px the PSF peak is 2e-4. The
   data barely constrain that scale, and its per-component gain of 1,021
   amplifies small residual changes; its flux changes 90-fold between
   seeds. This is part of 1, but it can be tested on its own.
3. **#68's H4 off source:** the 1σ stop inside the 4σ mask cleans into
   noise and residual artefacts (180 pixels beyond ±5σ against 13 expected),
   which gives the cycle-6 count spread, 34 % of the std power outside the
   source region, and 38-59 % of each seed's model |difference|.

Not tuned around. Tests that would decide between them (proposed, not run):
the first differing pick in cycle 2 (scale, position, the gap between the
two candidates; #68's `RANG_DIAG_PICKS` diagnostic diff), and the same
stability run with the scale list capped below 414 px, read only as a
diagnostic.

### 6.3 For section 4 (owner)

A gate that reads an image within 2× this spread would accept, on ESO
137-006, 0.6σ at p99 and about 36σ (0.6 mJy) at the worst bright pixel.
On dev-smoke it would accept any deconvolved model, because there is no
source. The spread depends strongly on the field and on brightness, so one
number per image cannot serve as a tolerance. A per-pixel band from
`stability-std.fits` is the form the data support. Whether to adopt it is
the owner's decision.

## 7. Post hoc diagnostic (2026-12-16, written before its runs)

Diagnosis only: no code change and no fix follow from it. It runs the two
tests 6.2 proposed, on ESO 137-006's M0 command, on nash. Results go in
7.3; 7.1 and 7.2 are not edited after this commit.

### 7.1 D1: the first decision where two seeds part

- **Build:** the branch's code with `results/clean-stability-383/diag/diag.diff`
  (not for main). With `RANG_DIAG_PICKS=FILE` set, the multiscale loop writes
  up to cycle `RANG_DIAG_MAXCYCLE` one line per sub-minor loop (`L`: scale,
  position count, threshold, every scale's biased value and active flag), per
  pick (`P`: scale, pixel, value, and the best other position and its value),
  per loop end (`E`: last value, threshold, components, closest approach to
  the threshold), per minor-loop exit (`X`) and per auto-mask stage end (`S`).
- **Runs:** full M0 (no `-nmiter` cap), `RANG_DIAG_MAXCYCLE=3`, seeds 0, 1
  and 5, one per cycle-3 branch of section 6 (cycle-3 peaks 2.1341, 2.1347,
  2.1343e-3), and seed 0 again at another thread count.
- **Controls:** each run's per-cycle component counts and total equal its
  section-6 log (run 0: 869, 5,708, 31,347 ... 461,839; run 1: ... 31,433 ...
  454,714; run 5: ... 31,280 ...). Seed 0's two diag files are byte-identical.
- **Read:** the first line where runs 0 and 1 (and 0 and 5) differ in any
  discrete field (scale chosen, position count, pixel picked, components in
  the loop, exit, stage outcome); there both runs' values, the margin
  between the two candidates (relative), and the inter-seed difference of
  the same quantity at the previous decision. Then the number of decisions
  in cycles 1-3 with a relative margin under 1e-5, by kind and by scale.
- **What each outcome means:**
  - Seed 0's files differ between thread counts: the clean is not
    deterministic, which contradicts C1; that is then the first thing to fix.
  - First difference a near tie (margin of the order of the inter-seed
    difference) at an argmax or a threshold: the trigger is an ordinary
    greedy decision flipped by a sub-noise change, not float order or
    threading. On the 414 px scale it points at H2 as the trigger; on a
    scale up to 207 px, H2 is not the trigger.
  - D1 locates the trigger only. One flipped pick is not a root cause: the
    cause is why runs that part there end 17.8σ apart on bright emission.
    D1 cannot reject H3 (the 1σ clean in cycles 6-7) as a contributor to
    the final spread, only as the origin.

### 7.2 D2: the seed set with the scales capped at 207 px

- **Runs:** M0 with `-multiscale-max-scales 6` (scales 0-207 px, the same
  kernels and biases; 414, 827 and 1,654 px dropped), seeds 0-8 at
  A = 7.6e-7, the release build without the diag variables, each clean as
  its own 8-slot job, the report from `rang.stability.summarise`, then
  `host/analyse383.py` and `host/where383.py`.
- **Confounds:** the minor-loop countdown is `max(8, 1.5 × scales)`, 13
  uncapped and 9 capped; the capped seeds are a new draw; an sd from nine
  runs is good to about ±25 %, and the std map's maximum is heavy-tailed.
- **Measures**, capped over uncapped, in the uncapped σ (17.8 µJy): net
  model flux sd (0.077 Jy), std p99 (0.31σ), and the std map's median on
  pixels at 100-1000σ (1.1σ) and above 1000σ (1.8σ).
- **Rule:** all four ratios ≤ 0.5: the 414 px scale drives the spread (H2
  supported). All four in [0.67, 1.5]: it does not (H2 rejected as the
  driver; H1 and H3 stay open). Otherwise inconclusive. The std maximum
  (17.8σ) and the residual tails are reported, not ruled on.
- **Expected before the run:** H2 rejected for the restored image. The 20
  largest std values sit in groups of a few pixels, and a 414 px component
  cannot make a feature a few pixels wide; removing the 414 px flux lowered
  the net-flux sd only from 0.077 to 0.066 Jy.

### 7.3 Results

Run root `nash:~/rang-data/outputs/20261216-diag-383` (`diag/run-diag.sh`),
one release wheel of 5adad1f3 with `diag.diff` (the D2 runs leave its
variables unset). Archive: [results/clean-stability-383/diag/](results/clean-stability-383/diag/).

**D1** (`d1/d1.json` from `picks383.py`, `d1/flip.txt` from `flip383.py`):

- **Controls pass.** Runs 0, 1 and 5 repeat their section-6 per-cycle
  counts and totals exactly (461,839, 454,714, 455,118). Seed 0 at `-j 8`
  and at `-j 4` writes byte-identical diag files (31,860 lines, 31,347
  picks in cycles 1-3) and byte-identical final MFS model and restored
  images (SHA-256, all 7 cycles), so threads and float order play no part.
  No file of the hard-linked MS is newer than the runs' start
  (`logs/ms-newer.txt` empty). Log excerpts: `d1/run-logs-excerpt.txt`.
- **The first decision where runs part** is the same for seeds 1 and 5:
  pick 2,464, in cycle 2's in-mask stage, sub-minor loop 100, on the 26 px
  scale, at 2.754e-3 Jy (about 155 final σ, on bright extended emission).
  Run 0 takes pixel (y, x) = (2584, 2228) and run 1 takes its neighbour
  (2583, 2228). The two candidates differ by 2.2e-8 of their value in run 0
  and 2.7e-8 in run 1, while every earlier matching pick already differed
  between seeds by up to 5.3e-7 (seed 1) and 6.0e-7 (seed 5). It is a near
  tie between two adjacent positions on smooth emission, flipped by the
  perturbation: an ordinary argmax decision, not a tie broken by order, not
  a scale choice, and not the 414 px scale.
- **What the flip does.** Both runs make the same picks in a different
  order (the same multiset again after 51 of the loop's 101 picks), and
  cycle 2 ends with 4,839 picks on the same set of pixels in both runs,
  though not in the same loops (loop 135 below). But a greedy
  pick takes the residual as it stands, so the order moves flux between the
  loop's 67 positions: up to 6.9 % of a pixel's model and 9.3e-4 of the
  loop's sum, against 5.6e-8 before the flip. The following loops then
  differ by 1e-6 to 1e-5 (10-100 times the perturbation), and that is
  enough to flip more decisions: loop 129 (26 px, 7.0e-4), loop 135 (0 px)
  ends one component early at the threshold (6.0e-3 of the loop, the first
  non-pick difference), loop 147 (13 px, 5.1e-2). Cycle 2's model differs
  by 1.7e-4 of its sum overall, and cycle 3's first sub-minor loop starts
  1.9e-4 higher in seed 1 (1.06755e-2 against 1.06735e-2, biased; the log's
  cycle-3 "peak", 2.1341 against 2.1347e-3, is a different quantity and
  moves by 2.8e-4). Seeds 1 and 5 make the same first flip and part from
  each other later (`d1/d1-1v5.json`): in cycle 3, sub-minor loop 174, scale 0,
  again a near tie of two picks (margins 6.2e-7 and 6.2e-8, against an
  inter-seed difference up to 2.4e-6 by then), this time 37 px apart.
- **Near ties in run 0, cycles 1-3** (picks whose best other position is
  within the given fraction): below 1e-6, 6 of 869 picks in cycle 1, 4 of
  4,839 in cycle 2, 84 of 25,639 in cycle 3; below 1e-7, 0, 2 and 10. No
  scale selection was within 1e-5 of its runner-up, and 2 of 252 loop ends
  came within 1e-5 of their threshold. The 414 px scale (index 6) took no
  component in cycles 1-3: run 0's picks by scale index 0-5 are 224, 113,
  143, 247, 113, 29 (cycle 1), 2,102, 978, 1,144, 490, 70, 55 (cycle 2) and
  18,518, 4,143, 2,136, 680, 137, 25 (cycle 3); its 1,579 come in cycles 4-7.
- **Reading (7.1):** the trigger is a sub-noise change flipping a near tie
  between neighbouring positions in a smooth emission region; H2 is not the
  trigger and H3 is not the origin. What makes the clean chaotic is that
  the greedy loop is order-dependent where neighbouring positions are nearly
  equal: a swap of two picks reallocates flux between neighbours by percents
  while the loop's sum moves by 1e-3, which is the degenerate split of H1 at the
  pixel level, not only between scales. D1 does not say how large the final
  spread becomes, or which scales carry it; D2 does that.

**D2** (`d2/rule.json` from `rule383.py`, `d2/stability.json`,
`d2/analysis.json`, `d2/where.json`, `d2/per-scale.txt`,
`d2/residual-rms.txt`): nine cleans at `-multiscale-max-scales 6`, all
7 major cycles, 373,240-470,425 components (base 442,622).

| measure (uncapped σ, 17.8 µJy) | uncapped | capped at 207 px | ratio |
| --- | ---: | ---: | ---: |
| net model flux sd (Jy) | 0.0765 | 0.0509 | 0.665 |
| std p99 (σ) | 0.306 | 0.313 | 1.02 |
| std median, pixels at 100-1000σ (σ) | 1.095 | 1.111 | 1.01 |
| std median, pixels above 1000σ (σ) | 1.826 | 1.800 | 0.99 |
| std max (σ), not ruled on | 17.8 | 16.0 | 0.90 |

- **Rule (7.2): inconclusive**, as frozen: the three image measures lie in
  [0.67, 1.5], the net-flux ratio (0.665) just below it. The flux ratio is
  what removing the 414 px flux predicted (section 6.2: 0.077 to 0.066 Jy)
  and lies within the ±25 % of a nine-run sd.
- Read beyond the rule (post hoc): **the restored image's spread does not
  depend on the 414 px scale.** Every image measure is within 2 % of the
  uncapped one; the largest std is at the same pixel (2224, 2618) at
  16.0σ; the per-seed restored max |diff| is 16.6-32.4σ (uncapped
  15.6-38.9σ); the summed restored flux of the source region holds to
  0.013 % (0.022 %); 32 % of the std power lies outside the source region
  (34 %). The 52-207 px scales still trade flux, 0.024-0.051 Jy sd each.
- **The seeds fit equally well.** Each seed's residual rms is 2.187-2.217e-5
  Jy in the source region (1.4 % range) and 1.781-1.784e-5 outside (0.15 %),
  while their restored images differ by up to 32σ.

**Where the final difference sits** (post hoc, after D2; `split.txt`
from the uncapped D1 runs, `uv.txt` from `uv383.py`, `uvpix.txt` from
`uvpix383.py`; seeds 1 and 5 against 0, which agree to a few per cent):

- At the worst pixel (2224, 2618) the restored image differs by −37.0σ
  (seed 1), of which −37.2σ is model ⊛ clean beam and +0.2σ residual. On
  pixels above 1000σ the rms difference is 4.2σ, all model ⊛ beam; the
  residuals differ by 0.6σ rms in the 5σ source region and 0.12σ outside.
- Around that pixel the models differ locally with little net flux:
  Σ|Δmodel| over |ΣΔmodel| is 11 in a 5 px box, 57 in 11 px, 360 in 21 px
  (seed 1), so the runs place the same flux at different nearby positions,
  not on different scales.
- In spatial frequency, the restored difference of the bright-region model
  (restored ≥ 100σ) has the same power as its residual difference
  (Σ|DG|² / Σ|DT|² = 0.98-1.00, D the model difference, G the clean beam, T
  the PSF), but 31 % of the restored power, against under 0.1 % of the
  residual power, lies where the PSF's response is below a tenth of the
  clean beam's (29 % of the uv cells). At the worst pixel that part gives
  −18.5σ of the −37.2σ (seed 5: −18.8σ of −35.6σ), and 2.3σ of the 4.2σ rms
  above 1000σ.

**Cause (D1, D2 and the split).** Established: the spread is
deterministic (thread count changes nothing, no defect found); it starts at
a near tie of neighbouring positions on bright smooth emission (2.2e-8
apart against a 5e-7 inter-seed difference); the greedy loop's order
dependence amplifies it (a swap of two picks moves up to 7 % of a pixel's
model); and the seeds end with models that fit the data equally well
(residual rms within 1.4 % in the source region) but place flux at
different nearby positions. The restored image shows those differences
through the clean beam, about half of them at spatial frequencies the data
barely sample, which the residual does not see. That is H1 in a narrower
form than written in 6.2: a degenerate placement of flux within bright
extended emission, between positions rather than between scales. H2 is
rejected as the trigger (no 414 px component before cycle 4) and, on the
image measures, as the driver (D2; the frozen rule reads inconclusive
because of the net-flux ratio). Not established: which cycles build the
final difference, the cycle-2 divergence or the 1σ clean in the mask in
cycles 6-7 (H3); the diag stopped at cycle 3. No change to the clean
follows from this note; the per-pixel band of 6.3 remains the form a
tolerance would need.

## 8. Which cycles build the final spread; H3 (2026-12-16, written before its runs)

Diagnosis only: no code change on main, no gate change. 8.1-8.3 are not
edited after this commit; results go in 8.4.

### 8.1 Test

- **Build:** the branch's code with `results/clean-stability-383/h3/diag-cycles.diff`
  (section 7's `diag.diff` plus one hook, not for main). With
  `RANG_DIAG_CYCLES=DIR` set, after every major cycle k the multiscale loop
  writes the channel-weighted (MFS) model and residual as f64 in gridder order
  (`cycle-k-model.f64`, `cycle-k-residual.f64`; the same weights as
  `integrate`) and the automatic masks (`cycle-k-mask.u8`, bit 0 scale 0,
  bit 1 any scale; zero before the masks are in use).
- **Runs** on nash, run root `~/rang-data/outputs/20261216-h3-383`, M0 of
  section 6 (arm B's final clean, `-auto-mask 4 -auto-threshold 1`) on the
  same hard-linked `eso137-lband-B.ms`, seeds 0, 1 and 5 at A = 7.6e-7
  (section 7's three branches), `-j 8`, each its own shared 8-slot hold.
  **H3 arm** (cheap, optional): the same three seeds with
  `-auto-threshold 3`, so the in-mask clean stops at 3σ instead of 1σ.
  In section 6's logs cycles 1-5 stop at 4.8σ or above (cycle 5 threshold
  8.57e-5 Jy, σ = 17.8 µJy) and cycles 6-7 are the 1σ clean in the mask
  (1.93e-5 and 1.79e-5 Jy), so the H3 arm should change nothing before
  cycle 6.
- **Restored image after cycle k:** R_k = M_k ⊛ G + r_k, with M_k and r_k
  the dumped MFS model and residual and G the run's MFS restoring beam (peak
  1) from the final MFS restored image's header (`cyc383.py`).
- **Controls** (`cyc383.py`, before any measure is read):
  (a) each 1σ run's per-cycle components and total equal its section-6/7
  log (461,839, 454,714, 455,118);
  (b) the last cycle's dumped model and residual equal the final MFS model
  and residual FITS (orientation found once, max |diff| under 1e-6 of the
  image's max |value|, FITS being f32), and R_7 equals the final MFS
  restored image within 0.01σ at every pixel; a failed control is reported
  and the measures that depend on it are not read;
  (c) reported, not a control: the first cycle whose H3-arm dumps differ
  from the 1σ run of the same seed. The auto-threshold enters only once
  phase 1 of the auto-mask has finished (`AutoState::begin`/`end_stage`:
  `final_threshold` is used from the cycle after phase 1 ends, or in the
  continuation of the cycle where it ends); the logs above point to cycle 6.
- **Cut c\*:** the last cycle before the 1σ threshold is used: the last
  cycle whose logged threshold (which shows a continuation's threshold) is
  at least 3σ in seed 0's 1σ log, and, when the H3 arm ran, the last cycle
  whose dumps are byte-identical between the arms for all three seeds (the
  latter wins if they disagree). Expected c\* = 5. Below, "5" stands for c\*.
- **Pre-check** (reads no measure): seed 0 with `-nmiter 2` and the hook,
  control (b) on its final images, before the six cleans.

### 8.2 Per-cycle quantities (k = 1-7, σ = 1.4826 MAD of seed 0's final MFS residual)

- Restored std over seeds {0, 1, 5} (ddof 0, as `rang.stability`): p99 over
  all pixels and over pixels under 5σ, and max, in σ.
- Restored difference Δ_k = R_k(s) − R_k(0), s = 1 and 5: rms on B (seed 0's
  final restored ≥ 100σ), on S (≥ 5σ grown by 3 px, section 6.2's source
  region) and on O (outside S); max |Δ_k|; Δ_k at the worst std pixel of
  section 6 (y, x) = (2224, 2618).
- Pattern: ρ_k, the correlation of Δ_k with Δ_7 on B and on O.
- Model difference ΔM_k = M_k(s) − M_k(0), Σ|ΔM_k| split into S ∩ mask,
  (mask \ S) (cleaned off source inside the mask) and outside the mask, the
  mask being seed 0's cycle-k union mask; the same split for the increment
  ΔM_7 − ΔM_5.
- The shares built before the 1σ cycles: f_X = 1 − ‖Δ_7 − Δ_5‖²_X / ‖Δ_7‖²_X
  on X = B and X = O (1: Δ_7 already present after cycle 5; 0 or below:
  cycles 6-7 build it, or replace it), and |Δ_5| / |Δ_7| at the worst pixel.
- H3 arm: the same std and Δ measures on its final images, against the 1σ
  arm's.

### 8.3 Decision rule (read per pair s = 1, 5; the pairs must agree)

Three readings on B, a pattern, an amplitude and a share: ρ = ρ_B at c\*,
a = rms_B(Δ_c\*) / rms_B(Δ_7), and f_B. A pure rescaling of the c\* pattern
by g in cycles 6-7 gives ρ = 1, a = 1/g and f_B = 1 − (g − 1)²/g², so f
alone cannot tell scaling from new structure; ρ decides the pattern.

- **(i) Near-tie / degeneracy explanation holds, set and sized by c\*:**
  ρ ≥ 0.7, a ≥ 0.5, and at the worst pixel Δ_c\* has the sign of Δ_7 and at
  least half its size. H3 is not a main contributor on bright emission.
- **(ii) Near-tie explanation holds, amplified in cycles 6-7:** ρ ≥ 0.7 and
  a < 0.5. The pattern (where the runs part, and which way) is set by c\*;
  the 1σ clean multiplies it by about 1/a. H3 is then a contributor to the
  size, not to the origin, and that is reported as such.
- **(iii) H3 a main contributor, new structure:** ρ < 0.4 and f_B < 0.25
  (most of the final bright-region difference is built in cycles 6-7 and is
  not the c\* pattern).
- **Otherwise** (any other combination, or the pairs disagree): not ruled;
  the per-cycle split is reported.
- **Off source**, read separately with ρ_O and f_O: ρ_O < 0.4 and
  f_O < 0.25 mean the off-source part of the spread (34 % of the std power
  in section 6) comes from cycles 6-7 (H3 for that part); ρ_O ≥ 0.7 and
  f_O ≥ 0.5 mean it too is set by c\*; otherwise not ruled.
- **H3 arm**, if run, read on rms_B and rms_O of Δ_final, 3σ arm over 1σ
  arm, mean of the two pairs: ≤ 0.5, the 1σ clean carries at least half of
  that part of the spread (H3 supported); in [0.67, 1.5], it does not; else
  inconclusive. Its final images keep 1-3σ of uncleaned residual, which the
  restored image carries, so this arm checks the f reading, it does not
  replace it.
- **Expected before the run:** (i) or (ii), f_B ≥ 0.5 (the D1 divergence by cycle 3 and
  the D2 result point to placement within bright emission, set early), and
  f_O lower than f_B. Three seeds give two pairs; the std over three seeds
  is noisier than section 6's nine, so std values are compared across
  cycles of the same runs, not with section 6's 17.8σ.
- **What follows:** only if the near-tie explanation holds ((i) or (ii)), a dated
  proposal for a per-pixel tolerance band from `stability-std.fits` goes
  into 8.5 for the coordinator; nothing is adopted here. If the rule finds
  H3, or something else, that is reported and no band is proposed.

### 8.4 Results (2026-12-16, nash; 8.1-8.3 unchanged)

Run root `~/rang-data/outputs/20261216-h3-383` (driver `h3/run-h3.sh`),
archive `research/results/clean-stability-383/h3/` (`cyc-all.json`, the
1σ-only `cyc-c1.json`, `smoke.json`, `logs/`). σ = 17.77 µJy (seed 0's final
MFS residual). Regions: B 53,051 px, S 391,403 px, O 22,648,597 px. Both
arms ran (H3 arm included).

**Controls.**

- Pre-check: seed 0 `-nmiter 2` passed control (b) (model 3.4e-8, residual
  4.5e-8 of max |value|).
- (a): the per-cycle counts and totals match the section-6/7 logs in every
  1σ run: 461,839, 454,714 and 455,118. Cycles 1-2 are 869 and 5,708 in
  every run.
- (b): passed in all six runs. The last-cycle dump equals the final MFS FITS
  to 2.7-4.1e-8 (model) and 3.2-4.7e-8 (residual) of max |value|, after the
  transpose found once (orientation `T`; every other orientation was off by
  the full model peak). R_7 equals the final MFS restored image to
  4.2e-4σ, with the beam's position angle taken with x sign −1 (+1 is off by
  2,095σ).
- (c): the 3σ arm's dumps are byte-identical to the 1σ arm's through cycle 5
  and first differ at cycle 6 in all three seeds. c\* = 5 from the log
  (thresholds 1.23e-3 ... 8.57e-5, then 1.93e-5 and 1.79e-5 Jy) and from
  the dumps: the two agree.
- No file in the hard-linked MS is newer than the run's start
  (`ms-newer.txt` empty).

**Per cycle, 1σ arm** (std over seeds 0, 1, 5 in σ; Δ for pairs 1 / 5).

| k | std p99 | p99 < 5σ | std max | rms_B(Δ) | rms_O(Δ) | Δ at worst px | ρ_B | ρ_O |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 0 | 0 | 0 | 0 / 0 | 0 / 0 | 0 / 0 | – | – |
| 2 | 0.004 | 0.003 | 0.85 | 0.08 / 0.08 | 0.002 / 0.002 | −0.2 / −0.2 | 0.01 / 0.01 | 0.00 / 0.00 |
| 3 | 0.249 | 0.196 | 15.9 | 3.70 / 3.58 | 0.107 / 0.104 | −15.1 / −16.1 | 0.28 / 0.30 | 0.08 / 0.08 |
| 4 | 0.269 | 0.201 | 16.0 | 3.69 / 3.67 | 0.101 / 0.100 | −33.3 / −34.7 | 0.59 / 0.60 | 0.18 / 0.19 |
| 5 = c\* | 0.225 | 0.171 | 16.3 | 3.35 / 3.33 | 0.088 / 0.089 | −35.3 / −33.8 | 0.72 / 0.72 | 0.35 / 0.34 |
| 6 | 0.265 | 0.206 | 17.1 | 3.36 / 3.34 | 0.110 / 0.112 | −36.8 / −35.5 | 0.92 / 0.91 | 0.88 / 0.88 |
| 7 | 0.291 | 0.234 | 17.1 | 3.38 / 3.37 | 0.123 / 0.128 | −37.0 / −35.4 | 1 | 1 |

The std maximum sits at section 6's worst pixel (2224, 2618) from cycle 4
on. In cycles 6-7 the 1σ arm adds 285,539 components (seed 0) and the 3σ
arm adds 87,184.

**Rule 8.3.**

- **Bright emission: (i) in both pairs.**
  - Pair 1: ρ_B = 0.719, a = 0.992, worst-pixel Δ_5/Δ_7 = 0.954 (same sign).
  - Pair 5: ρ_B = 0.724, a = 0.987, ratio 0.955.
  - Reading: the near-tie / degeneracy explanation holds, set and sized by
    cycle 5. H3 is not a main contributor on bright emission.
  - Margin: ρ_B clears 0.7 by 0.02. Both pairs use seed 0 as reference, so
    their agreement is weaker than two independent pairs would be.
- **Expectation missed:** f_B = 0.442 / 0.457, against the expected ≥ 0.5.
  With a ≈ 1 and ρ ≈ 0.72, ‖Δ_7 − Δ_5‖²_B is 0.56 / 0.54 of ‖Δ_7‖²_B.
  Post hoc reading, not ruled: cycles 6-7 rearrange about half of the
  bright-region difference power without changing its size. rms_B is
  3.6-3.7σ at cycle 3, 3.3σ at 5 and 3.4σ at 7, while ρ_B climbs 0.28,
  0.59, 0.72, 0.92.
- **Off source:** ρ_O = 0.346 / 0.343 and f_O = −0.018 / −0.005 (a_O =
  0.72 / 0.69). By the rule, the off-source part of the spread comes from
  cycles 6-7 (H3 for that part). The pattern after cycle 5 is not the final
  one, and that is also the expectation "f_O lower than f_B".
- **H3 arm (3σ over 1σ, Δ_final, mean of the two pairs):**
  - rms_B ratio 0.962 (0.958 / 0.966): in [0.67, 1.5], so the 1σ clean does
    not carry the bright-region spread. This agrees with (i).
  - rms_O ratio 0.710 (0.713 / 0.707): also in [0.67, 1.5] (0.04 above the
    edge). By the frozen check, the 1σ depth does not carry half of the
    off-source spread either.
  - Max |Δ| ratio 0.97-0.99.
- **Off source, the two readings differ:** ρ_O / f_O say cycles 6-7 build
  the off-source pattern, and the H3 arm says the depth of those cycles (to
  1σ rather than 3σ) adds about 29 % to its rms, not half or more. What the
  data support is narrower than "H3 off source": the off-source difference is
  rebuilt by whatever cleaning happens after cycle 5. The 3σ arm still
  rebuilds it: its own ρ_O at cycle 5 is 0.64 / 0.65 and f_O 0.28 / 0.32,
  reported, not ruled. Going to 1σ makes it larger by about a third. 8.3's
  caveat applies: the 3σ images keep 1-3σ of uncleaned residual in the mask,
  which the restored image carries.
- **3σ arm, for comparison** (not ruled):
  - final std p99 0.229σ (under 5σ: 0.173σ) and max 16.8σ, against the 1σ
    arm's 0.291σ, 0.234σ and 17.1σ;
  - rms_B(Δ_7) 3.23 / 3.26σ; ρ_B at cycle 5 0.88 / 0.89; f_B 0.74 / 0.77.
- **Model difference** Σ|ΔM| (pair 1, Jy, final): 2.26 in S ∩ mask, 0.10 in
  the mask off S, 3.09 outside the mask (1.12 of it inside S). Over cycles
  6-7 the increment is 0.72, 0.09 and 2.38. The dump is the rendered MFS
  model (`integrate` of the scale-convolved model images), so the flux of
  large-scale components centred in the mask lands outside it. The
  "outside the mask" split is therefore not cleaning outside the mask, and
  it is not read further here.

**Answer to 8's question.** On bright emission, the final spread is set
where the runs part (cycle 2's minor loop, section 7) and grows to its full
size by cycle 4. At the worst pixel it is −33σ of −37σ by cycle 4, and the
std p99 is within 0.07σ of its final value by cycle 3. The 1σ clean in the
mask (cycles 6-7) keeps the size and reshuffles part of the pattern. Off
source, the smaller part of the spread (about a third of the std power in
section 6) is rebuilt after cycle 5. Its size depends on the clean depth:
p99 under 5σ is 0.234σ at a 1σ stop and 0.173σ at 3σ. H3 is a minor,
depth-dependent contributor off source and is not the origin of the spread.

### 8.5 Proposal for the coordinator (2026-12-16; adopted 2026-12-26, below)

**Decision, Gijs, 2026-12-26 (dated; the proposal text below is
unchanged): the per-pixel limit is adopted** ([#383
comment](https://github.com/gijzelaerr/snelkat/issues/383#issuecomment-8085130939)).

- The limit is k = 2 × `stability-std.fits`, with K = 8 perturbed reruns
  beside the unperturbed one, measured on the gate's own field and command.
- It is measured only when a check needs it: about 5 h on nash per field,
  and again whenever the clean settings change.
- A change that should not alter images must still give byte-identical
  images. The limit is not a tolerance for such changes.
- An error smaller than the limit goes unnoticed.
- On ESO 137-006 it is about 0.6σ or less for 99 % of pixels, and about
  36σ (0.6 mJy, 3 % of the pixel's brightness) at the worst pixel, on
  bright extended emission.


8.3 permits this because (i) holds. It is the owner's decision, per
section 4 and 6.3.

- **Form:** an image gate that compares a restored MFS image with its
  reference reads it against a per-pixel band, |image − reference| ≤ k ×
  std, with std the `stability-std.fits` of `rang-core stability K` run on
  the gate's own field and command. Section 4's "2× the spread" gives k = 2.
  This does not replace a per-image number. The spread rises with
  brightness (section 6.2) and, on ESO 137-006, ranges from 0.17σ at p99
  off source to 17σ on bright emission.
- **What 8.4 adds:**
  - On bright emission the band is fixed by the early cycles and does not
    depend on the clean depth (3σ over 1σ: 0.96 in rms). It is a property
    of the field and the multiscale settings.
  - Off source it is built after cycle 5 and depends on the depth (0.71 in
    rms). A band measured at one `-auto-threshold` (or mask setting) does
    not transfer to another: it has to be remeasured when the gate's clean
    command changes.
- **Cost:** K + 1 cleans per gate field. On ESO 137-006 M0 that is about
  30 min each at `-j 8` on nash. Section 6 used K = 8. Three seeds, as
  here, are too few for a band.
- **Limits:**
  - One real field and three seeds, with two pairs that share a reference.
  - ρ_B passed by a 0.02 margin.
  - A regression smaller than the chaos spread passes such a band by
    construction. Byte-identity stays the test for changes that should not
    alter results.
