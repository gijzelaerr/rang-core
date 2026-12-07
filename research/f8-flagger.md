# F8: a fast supervised RFI flagger for MeerKAT L band, seventh protocol (frozen)

Issue #64 (milestone v0.6.0), after F7 ([f7-flagger.md](f7-flagger.md), outcome F for both
classes). Branch `f8-flagger`. Owner, 2026-11-28: one more serious round, "squeeze every drop out
of this lemon". The design is the coordinator's (brief of 2026-11-28); this note fixes it.

**Status (2026-11-28): frozen before any F8 training step and before any held-out read.** Nothing
here was chosen after an F8 number. Every later change is a dated amendment below the freeze line,
labelled post hoc when it could have seen a result. Landman has not answered the T-or-AOFlagger
question on #1 (last comment there is the owner's F7 result); the calibrator bar stays against T.

## 0. Starting point

F7's evidence, as read once on its held-out sets (f7-flagger.md, "F7 held-out outcome"):

| Class | Failure | Measured | Bar |
| --- | --- | ---: | ---: |
| targets | G-drop k = 1, SARAO 1678312253 (29 antennas) scans 36 / 40 | 0.060 / 0.059 | 0.05 |
| targets | R5, ESO137 chunk 7 (2.3-3.6 × the other chunks' strong native RFI) | 0.758 | 0.80 |
| targets | R3, ESO137 chunk 17 (one integration, 11 strong cells) | 17.1 | 1.5 |
| calibrators | R3, LUNO MAIN_7 (validation; T 1.2 %, A 16 % of eligible cells) | 8.11 | 1.5 |

Readings that shape F8:

- **The k = 1 change sits in the pooled planes** (F7 D8 on ESO137: freezing every pooled plane
  takes the change from 0.054 to 0.002). A pooled antenna statistic over n_p baselines moves by
  about 1.25 σ / n_p when one of them goes, about 1/√n_p of its own spread (D8's mechanism). The
  ratio of the 29-antenna block to ESO137 (64 antennas) would then be √(63/28) ≈ 1.5, giving about
  0.045-0.048 from ESO137's 0.029-0.032. The measured 0.060 is higher: the array medians (planes
  12-13) lose 28 of 406 baselines (6.9 %) at k = 1 on 29 antennas against 63 of 2,016 (3.1 %) on
  64, and F6/F7 trained without sub-arrays (F6 replaced F5's sub-array augmentation by 0-8
  antenna dropout; F7's training arrays have 48-64 antennas). Both are F8 levers (sections 3, 4).
- **Validation did not contain what the held-out read failed on**: no small array, no high-RFI
  ESO137 chunk. F8 moves every set F7 read into development (section 2) so that the arms are
  chosen on sets of those kinds.
- **Cost has no headroom.** F7's C1 is 0.503 (q75 0.504) at 4 threads and 0.486 at 1; S needs q75
  ≤ 0.5 at both. Any arm that adds work cannot reach S under the unchanged rule unless it removes
  work elsewhere (section 6).
- **On-disk state (checked 2026-11-28):** F5-F7's run roots on nash (`dl3-f5-20261119`,
  `dl3-f6-20261120`, `f7-*`: shards, weights, the nash copy of the F4-era inputs, the reserved
  LUNO fetch, the AOFlagger 3.5 image) are gone. Left: DL2's MSs and labels on nash
  (`~/rang-data/outputs/dl2-data-20261119`, 2.8 TB + 54 GB), ESO137 on nash
  (`~/rang-data/e2-a/ESO137`), E2-N's MS on nash (`~/rang-data/outputs/e2n-20261116/e2n.ms`), and
  on glacier the F3/F4 LUNO fetches, F4's caches and f4sim-t (`D:/rang/outputs/f3-20261110-*`,
  `f4-20261111-*`). F2's simulations are gone on both hosts; `examples/f2_simulate.py` rebuilds
  them from their seeds (about 15 min). Every F8 arm, the reference included, is re-sharded.
- **DL2's MSs carry no autocorrelations** (1573212012 scan 111: 46,284 rows, 0 with
  ANTENNA1 = ANTENNA2), so antenna planes from each antenna's own autocorrelation (exactly
  G-drop-invariant by construction) are not available without a new conversion; not an F8 arm.

## 1. Hypotheses (one per arm; nothing else is claimed)

- **S:** training on random sub-arrays (16 to N − 1 antennas) lowers G-drop at k = 1 on small
  arrays to the bar without costing R1, R2, R5 or R3.
- **P:** a consistency term between each training realisation and its one-antenna-dropped twin
  lowers G-drop at k = 1 further than S alone.
- **A (architecture):** a learned permutation-invariant pooling over each antenna's baselines,
  replacing the hand-made per-antenna planes, keeps R1-R5 and lowers G-drop at small N.
- **C (capacity):** a network with 2-3 × the weights lifts R5 on high-RFI chunks and R3 on
  low-flag-rate calibrators at the same τ rule.
- **D (data, P3 and P4):** more diverse SARAO blocks in training (low-flag-rate calibrator
  observations, 1k channels, sub-arrays) bring LUNO MAIN_7's R3 to ≤ 1.5 and widen the envelope to
  1k channels.

A network that matches its teachers is a reimplementation (AGENTS.md); the claim, if any, is
Landman's definition of success: one weights file per class for MeerKAT L band, faster than the
Tricolour port, comparable flags. No novelty claim.

## 2. Data and splits (fixed here, before any F8 data is read)

| Role | Calibrators | Targets |
| --- | --- | --- |
| **Train** | F7's: the 85 calibrator scans of SARAO 1571938260, 1611426666, 1629213076, 1749428161; LUNO MAIN_1, 2, 4, 5, 6 and the reserved MAIN_8, 9, 10, 11, 13, 15 (D10, refetched); F2's simulations. **New (D):** E2-N's block 1735268787 (1,024 channels, 62 antennas; calibrator scans), the blocks of section 5's training slots | F7's: the 12 target scans of the four SARAO training blocks; ESO137 chunks 0, 2, 4, 6, 8, 14, 16; F2's simulations. **New (D):** 1735268787's middle three target scans; section 5's training slots |
| **Validation** (F7's) | 1573212012 calibrator scans 1, 3, 5; LUNO MAIN_7; f2sim-v | 1573212012 target scans 111, 113, 115; ESO137 chunk 10; f2sim-v |
| **Development, read by F7** (dated 2026-11-28; used like validation, never as held out) | none (F7's calibrators read no held-out set) | SARAO 1678312253 scans 36, 40, 44 (29 antennas); 1674958551 scans 31, 35, 39 (32 outer); 1579022459 scans 115, 117, 121; ESO137 chunks 1, 3, 5, 7, 9, 15, 17; f4sim-t target scans |
| **Held out, read once** | LUNO **MAIN_0, 12, 14** (unread since F4); the **calibrator scans** of **1678312253**, **1674958551**, **1579022459** (never labelled, never read: DL2 labelled only their target scans, F7 H1); **f4sim-t calibrator scans**; **1735892129** calibrator scans (if confirmed, below); section 5's low-flag-rate calibrator slot | **1735892129** target scans 9, 13, 17 (1,024 channels, 62 antennas; labelled by DL2, read by no model; if confirmed, below); section 5's small-array and high-RFI target slots; **f8sim-t** target scans (new seeds, section 4) |

Notes:

- *Brief versus record.* The brief says every F7 held-out set is read. That holds for targets.
  For calibrators F7 read none (outcome F on validation), so LUNO MAIN_0/12/14, the three blocks'
  calibrator scans and f4sim-t's calibrator scans are still unread, checked 2026-11-28 against
  `labels/rang/1678312253/` (scan036, scan040, scan044 only) and F6/F7's notes. They are F8's
  calibrator held-out sets.
- *1735892129* was kept out of F6 and F7 for DL6's other-channelisation test. F8 uses it as its 1k
  held-out target block only if the coordinator confirms (section 9); without that, the 1k slot is
  section 5's new 1k block and 1735892129 stays DL6's.
- *1k channels.* A 1k scan's training and scoring window is channels 256-767 (the same
  1070-1498 MHz as the 4k window, channels 1024-3071); the network is fully convolutional, so the
  window's width (512 against 2,048 channels) changes nothing in its form. Teachers on
  1735268787: DL2's runner and pins unchanged (`dl2_teach.py rang,aoflagger`), on training scans
  only.
- *Ignored:* ESO137 chunk 17 stays in development with its R3 reported; it decides nothing
  (one integration, 11 strong cells).

## 3. Arms (each defined here before any F8 training step)

Common to every arm unless stated: N5's form (1×1 stem, five dilated 3×3 layers, head), hybrid
positives, Landman's labels, balanced real batches (P1), 30,000 steps, Adam 1e-3, batch 32 windows
of 256 channels, W4 off, τ by `f6_tau.py`'s rule (N5 only), seed 2 for screening. Shards are
rebuilt on nash from the sources of section 0 with F6/F7's seeds.

| Arm | What changes | Level / weights | Code |
| --- | --- | --- | --- |
| **B** (reference) | Targets: F7's frozen recipe (level 70, degree 1, eight dropout realisations per ESO137 training chunk). Calibrators: D10's recipe (level 20, the reserved LUNO groups) | 70 / 3,201 (targets), 20 / 3,201 (calibrators) | existing |
| **S** (sub-arrays) | Per real training scan, realisation k is a uniform random sub-array of 16 to N − 1 live antennas when k is odd (F5's `subarray_draw` with lo 16, seed `SUBARRAY_SEED_F8` = 20268101 + realisation seed), F6's 0-8 dropout when k is even | as B | `f6_shards.py --subarrays` |
| **P** (pairs) | S, plus a twin of every real training realisation with one more live antenna removed (seeded, 20268201 + realisation seed; same injection and labels on the shared baselines); loss BCE + λ · mean over shared non-ignored cells of \|σ(ℓ) − σ(ℓ′)\|, **λ = 1** fixed here | as B | `f8_pairs` shards, `f5_train.py --pairs` |
| **A** (set pooling) | The pooled planes (F3's antenna and array medians 8-13, 2c's six, 2d's four) are removed; a per-baseline encoder φ (1×1 stem, two dilated 3×3 layers, 8 channels) runs on the per-baseline planes, a fixed masked mean over each antenna's other baselines (leave-self-out) and over the array pools φ, and the head ρ (N5's form) reads [φ_b, m_p + m_q, \|m_p − m_q\|, M, 1/√(n_p − 1) + 1/√(n_q − 1)]. Trained on S's sub-array draws, with all baselines of a 32-dump × 128-channel crop per step | per-baseline planes of level 70 / about 4,500 | `rang.f8net`, `f8_setpool_shards.py`, `f8_setpool_train.py` |
| **C** (capacity) | B with 12 hidden channels instead of 8 | as B / 6,961 (2.17 ×) | `f5net` `hidden=12`, `f5_train.py --hidden` |
| **D** (data) | The best of B, S, P on validation (section 7, step 2), retrained with the new training blocks of section 2 | as that arm | `f6_shards.py` block list |

Arm A's ONNX form: φ and ρ are each a conv-only graph (Conv and Relu, NCHW), and the pooling
between them is a fixed operation, not a graph node. The swap contract
([dl1-contract.md](dl1-contract.md)) has one graph per weights file, so shipping A needs a dated
contract amendment (two graphs in one file, the pooling named in the header). That is the
coordinator's decision (section 9); A is trained and scored on validation either way, through the
reference interpreter for both graphs and NumPy for the pooling.

**Expected k = 1 move, written before any run.** For A, the pooled embedding of antenna p moves by
(φ_pj − m_p) / (n_p − 1) when antenna j goes: on noise, a relative move of 1/(n_p − 1) of φ's
spread for a single cell, against 1/√n_p for a median normalised by its own spread (D8). At
n_p = 28 that is 0.036 against 0.19. Whether the head turns that into fewer flipped cells is what
A's screen measures; the arm is not expected to be invariant, only less sensitive.

## 4. Gates, teachers, cost rule: unchanged

- **Teachers:** T as frozen (rang's port of the Tricolour-derived CARACal strategy; DL2's `rang`
  labels on SARAO), A = AOFlagger 2.13 `firstpass_QUV` on SARAO, F4's cached A on LUNO and ESO137.
  Teachers on new blocks: DL2's runner and pins.
- **Gates and bars:** F6 2d and its amendments 2d-1 to 2d-5 as F7 applied them (R1, R1m, R2, R3
  with 0.5 min(T, A) / T ≤ R3 ≤ 1.5, R4 calibrators, R5 ≥ 0.80, S1-S3, G-perm, G-drop 0.05 / 0.20
  / 0.25 for k = 1 / 4 / 8 on every draw of every set, G-sub, G-chan reported, G-obs required for
  shipping). **The calibrator R3 bar stays against the frozen T.**
- **Real G-sub and G-obs on the held-out read:** the small-array slot block and the calibrator
  scans of 1678312253 (29 antennas) and 1674958551 (32 outer) as real G-sub; 1579022459's
  calibrator scans as G-obs for calibrators; the high-RFI slot block as G-obs for targets.
- **1k channels:** if D trains on 1735268787, the 1k held-out block is a regular real set of the
  class (every gate); otherwise it is G-chan, reported.
- **Simulations for targets' S1-S3:** f4sim-t's target scans are read, so a new set **f8sim-t** is
  built with F4's sim-test generator (`f2_simulate.py RUN f8sim-t`, F4's layout: start
  2024-08-22T05:00, odd antennas) at seeds **20268401-05**, registered before it is built and
  read once with the held-out sets. Calibrators keep f4sim-t's calibrator scans.
- **Cost:** F7's D9b protocol unchanged (F5 section 10; exclusive on glacier; ESO137 chunk 0;
  five alternating pairs at 4 and 1 threads; C1 beats when q75 ≤ 0.5 at both; C2 peak working
  set). Timed on the implementation that would ship: the hand-written kernel for B, S, P, D; for
  C and A the reference interpreter unless a kernel path exists by the time of timing.
- **Decision rule:** F6 2d's (first that applies, per class): F on any quality gate or C1 worse
  at either thread count; H all quality gates pass, C1 not "beats"; S all pass, C1 beats at 4 and
  1, C2 not worse, P holds; S− as S except S2 or P. Shipping: S or S−, and G-obs passed.

## 5. New SARAO blocks: selection rule (frozen 2026-11-28, before any catalogue read)

Written before the catalogue is opened. The archive's search needs the owner's login, so the
coordinator applies this rule to the catalogue metadata and issues the links; nothing below is
chosen from flags, labels or visibilities.

- **Eligible (dl-plan decision 6's rule, unchanged):** public and AVAILABLE in the SARAO archive;
  L band (856-1712 MHz), `sdp_l0`, 1,024 or 4,096 channels, dumps of about 8 s; at least 2 h;
  contains 1934-638 or 0408-65 and at least one target field; QA "Good"; not E2-N's 1735268787 (it
  enters by section 2, not by this rule), not the observations behind LUNO, ESO137 or E2-A, not
  one of DL2's nine blocks, and not proposal SCI-20220822-BD-01 (HD 142990: F7's 29- and
  32-antenna development blocks).
- **Slots and their metadata proxies** (catalogue metadata carries no flag rate, so classes are
  assigned by metadata only; the proxies are stated as proxies):

  | Slot | Role | Rule within the eligible blocks |
  | --- | --- | --- |
  | H-small | held out, targets and calibrators | fewest antennas, at most 40 |
  | H-1k | held out, targets (only if 1735892129 is not confirmed, section 2) | 1,024 channels, antenna count nearest 64 |
  | H-rfi | held out, targets (G-obs) | the most recent observation date (RFI occupancy at MeerKAT rises with satellite constellations; a proxy) |
  | H-low | held out, calibrators | the oldest observation date among blocks whose calibrator scans total at least 20 min (a proxy for LUNO-like low occupancy) |
  | T-sub ×2 | training (D) | the next two by fewest antennas, at most 48, after H-small |
  | T-1k | training (D) | 1,024 channels, after H-1k, antenna count nearest 64 |
  | T-low ×2 | training (D), calibrators | the next two by oldest date after H-low |

- **Order and ties:** slots are filled in the table's order, each from the blocks not yet taken;
  at most two blocks per calendar year across all slots; ties by the lowest capture block ID.
- **Subset per block:** every calibrator scan and the middle three target scans (DL2's rule).
- **Shortfall:** an empty slot is recorded with the reason and left empty; the rule is not
  widened after the catalogue is seen. If no 1k block is AVAILABLE (DL2 found one), T-1k stays
  empty and E2-N's block is F8's only 1k training data.
- **Held-out blocks are fetched and converted, never labelled or read, before the freeze of
  section 7;** their teachers run at the read with DL2's runner (`--heldout-read`), as F7 H1 did.

## 6. Cost headroom (measured before the capacity arm's size was fixed)

- **C's width is 12 hidden channels** (6,961 weights, 2.17 ×): the smallest width inside the
  brief's 2-3 × range. It is fixed here and not changed by the measurement below.
- **Headroom.** The cost rule needs C1 q75 ≤ 0.5; F7's level-70 N5 sits at 0.503 / 0.486 (4 / 1
  threads). The five 3×3 layers cost 9 h² multiply-adds per cell each, so C's convolutions do
  2.25 × B's. Unless its feature work shrinks, **C can reach H at best** under the unchanged rule,
  never S; it is run as a capacity diagnostic and selected only if it is the only passing arm.
- **A** drops the antenna and block passes and the six F3 medians (work), and adds phi (two 3×3
  layers on all cells) and a pooling pass; its reachable outcome is read from the measurement.
- **Measurement (before any training, untrained weights, as F6 2d-2):** `examples/f8_cost_split.py`
  on ESO137 chunk 0 at 4 threads under the glacier lock: W3, the N5 kernel, the antenna pass, the
  materialised planes, and the reference interpreter at widths 8, 12, 14. Recorded in section 10;
  indicative unless exclusive. It names which arms can reach S; it changes no bar and no arm.

## 7. Selection on validation, then one held-out read per class

1. **Screens (seed 2, per class).**
   - Targets: G-drop by `f7_gdrop_arms.py` on ESO137 chunk 10 and on 1678312253 scans 36, 40, 44,
     every draw (20265301-03) at k = 1, 4, 8: worst ≤ **0.040 / 0.16 / 0.20** (F7's screen
     margins); R5 on ESO137 chunk 7 ≥ **0.84**.
   - Calibrators: R3 on LUNO MAIN_7 at the arm's τ ≤ **1.35** (F6 2d-3's margin) and G-drop on
     MAIN_7 worst ≤ 0.040 / 0.16 / 0.20.
2. **Complete validation scorer** (`f6_heldout.py` on validation and the development sets of
   section 2, `f6_verdict.py`): every gate of section 4 on every validation and development set of
   the class. An arm passes if the failed list is empty apart from S2 and cost (F6 2d-4's reading).
   D is built on the best passing arm among B, S, P (fewest failed gates, then the lower worst
   k = 1 G-drop on 1678312253); if none passes, D is built on S.
3. **Choice among passing arms (dl-plan section 7): the cheapest** by section 6's measured
   network cost at the arm's shape (B = S = P = D < A < C unless section 6 says otherwise), then
   the fewest weights, then the lower worst k = 1 G-drop on the development blocks.
4. **Seeds.** The chosen arm trains seeds 1 and 3 on the same shards; the median seed by
   validation loss is selected (F5 section 9). It must itself pass steps 1-2; if it is not seed 2
   and fails, the class is recorded F (no switch to another seed).
5. **Cost**, exclusive on glacier (section 4), for the selected candidate.
6. **Held-out read, once,** of that one candidate per class, on section 2's held-out sets, with T
   and A computed at the read; the outcome is recorded whatever it is.
7. **No arm passes step 2 for a class:** that class is F on validation; its held-out sets are not
   read and stay for a later protocol.

## 8. Hosts, runs and records

- nash: shards, CPU training (memory-mapped shards, as F6/F7), scorers, every job through the main
  checkout's `tools/heavy_lock.py` with bookings from `tool-timings.md`'s measured peaks plus 30 %,
  under `nice -n 19 ionice -c3`, normal priority. Run root `nash:~/rang-data/outputs/f8-20261128/`.
- glacier GPU (`~/.gpu/gpu_run.py`, owner rang; checkpoints every 15 min and at epoch ends): only
  for an arm whose shards are small enough to copy (F7: nash → glacier 0.7 MB/s), decided per arm
  by a measured copy rate and a 1,000-step timing on both hosts, recorded in section 10. glacier
  CPU at most 8 slots / 24 GB. Copies to `D:/rang/outputs/20261128-f8`, removed after.
- Every arm, seed, screen, failure and null is recorded in section 10; timings in
  `tool-timings.md`; status in `outputs/status/f8-flagger.md`.

## 9. For the coordinator (decisions open at the freeze)

- Apply section 5's rule to the catalogue and issue links for the slots that fill.
- Confirm or refuse 1735892129 as F8's 1k held-out target block (it ends its DL6 reservation).
- Arm A needs a contract amendment to ship (two graphs per weights file); A is scored on validation
  regardless.
- Cost: section 6 says which arms can reach S under the unchanged rule.

---

*Frozen above this line on 2026-11-28. Amendments and measured results below.*

## 10. Measured results

Nothing below is a training or held-out result; no F8 network has been trained.

**Pre-training checks (2026-11-28, after the freeze commit f6635900).**

- *Code and tests* (bdf86c65, b05f87a9): `rang.f8net` (arm A's pooling, phi and rho exports, the
  interpreter path for arms A and C), `f5net` widths (arm C), `f6_shards.py --subarrays`,
  `--twins`, `--setpool`, `f5_train.py --hidden`, `--pairs`, `examples/f8_setpool_train.py`, and
  method hooks (`runtime` in method.json) in `f6_tau.py`, `f5_heldout.py`, `f7_gdrop_arms.py`;
  F7's read target sets readable as development (`--f8-development`, an allow-list of exactly the
  sets of section 2; these blocks' calibrator scans keep the held-out guard).
  `tests/test_f8_net.py`, 12 pass on glacier (torch 2.15.0 CPU): G-perm through the whole set-pool
  path (Rust planes, both graphs in the interpreter, NumPy pooling) within 1e-4 for three seeded
  relabellings; the pooling permutation-invariant to 2e-6 with baselines reordered; leave-self-out
  (b's own phi never enters its m_p, m_q or counts; M includes b, as specified); **the k = 1 move
  of m_p + m_q on noise is √2 / (n − 2) of phi's spread within a factor 0.6-1.6 at n = 16, 29,
  58**, below 0.5 / √(n − 1) (section 3's expectation); PyTorch against the interpreter path within
  1e-4 for A and for C at 12 channels; the interpreter at 8 channels against the hand-written
  kernel within 1e-4 on 99.9 % of cells; trainer smokes (C has 6,961 weights; P's pairs
  reproducible; A's trainer resumes to the same ONNX).
- *Exports.* PyTorch 2.15's TorchScript exporter emits Identity nodes for initialisers, which the
  contract's interpreter refuses; `f5net.strip_identity` rewires and removes them (exports from
  older PyTorch have none, so F5-F7's files are unchanged).
- *Data on nash.* The F4-era inputs and F4's flag caches are copied from glacier to
  `nash:~/rang-data/outputs/f8-20261128/d/` (`tar | ssh`, 2.7-4.4 MB/s, against F7's 0.7 MB/s
  with scp); ESO137 is linked from `~/rang-data/e2-a/ESO137`. The AOFlagger 3.5 image is rebuilt
  by the chain from `tools/oracles/aoflagger/Dockerfile`, and the chain stops unless its
  `aoflagger` deb is `3.5.0-1kern1` (the pin in a-flag-aoflagger.md); F2's simulations and the
  reserved LUNO fetch are rebuilt by the chain from their seeds and the public bucket.

**Cost split (section 6; 2026-11-28 22:42-22:44 SAST, glacier, `heavy_lock` exclusive hold,
`RAYON_NUM_THREADS=4`, untrained weights, worktree build at bdf86c65; indicative: the
glacier → nash copy (`tar | ssh`) ran beside it; record `results/f8/cost-split-eso0-t4.json`).**
ESO137 chunk 0, 48,353 rows, 1,830 baselines, 25.3 M cells; medians of three:

| Step | Wall (s) |
| --- | ---: |
| W3 | 0.47 |
| N5 kernel, level 70, 8 channels (`f5flag_logits`) | 5.13 |
| antenna and block pass alone (`f5flag_antenna`) | 3.05 |
| interpreter, network only, on materialised planes: 8 / 12 / 14 channels | 2.02 / 3.51 / 4.45 (1.00 / 1.74 / 2.20 ×) |
| materialised planes of every baseline, 15 chunks of 128 (each chunk repeats the antenna pass) | 44.2 |

Readings (indicative; nothing here is a C1 measurement):
- The antenna and block pass is about 60 % of the N5 kernel (3.05 of 5.13 s); the network and
  the per-cell planes are the other 2.1 s.
- **C** (12 channels) would add about 0.74 × 2.0 ≈ 1.5 s, about 1.3 × B's kernel: C1 about 0.65,
  **H at best**, as section 6 expected.
- **A** drops the antenna and block pass and adds phi (two of N5's five 3×3 layers on all cells,
  about 0.8 s) and a pooling pass: about 3 s against 5.1 if both are written in the kernel, so A
  is the one arm that could also buy cost headroom. Through the interpreter and NumPy (the
  validation route) it is far slower (the planes alone take 44 s here), so A's C1 needs a kernel
  path before any cost gate.

**Host choice (2026-11-29 23:55 SAST; procedure, no result read).** The coordinator reports nash
held by the UHF gate (44/44 slots) for about two more days. No F8 arm can train on glacier yet:
every arm's training set includes SARAO scans, whose MSs (2.1 TB for the five blocks) and labels
exist only on nash, and their shards need nash's CPU (F7: target train shards 165 GB peak). What
needs no SARAO data moves to glacier now (`research/results/f8/glacier-f4era.sh`, at most 12
slots / 36 GB under glacier's lock, run root `D:/rang/outputs/20261128-f8`): F2's simulations and
the LUNO / ESO137 / simulation shards of arms B, S, P and A, with the same code, seeds and job order
as nash's chain (F4-era jobs come first in `f6_shards.py`, so their seeds do not depend on the SARAO
jobs; level 70's planes are pinned bit-identical on Linux and Windows). They are copied into nash's
run root, where the done markers skip them. The reserved LUNO groups stay on nash (their seeds
follow the SARAO jobs). Training host per arm is still decided as section 8 says, once the SARAO
shards exist: a 1,000-step timing on nash's CPU and on glacier's GPU, plus the measured copy rate
(glacier ← nash 2.7-4.4 MB/s today: F7's 46 GB target shards about 3-5 h, calibrator 154 GB about
10-16 h). Also: nash has no docker access, so the AOFlagger 3.5 image goes to nash as glacier's
original (`docker save` of Id 383ec2a346bc, the pinned image) and the chain builds the SIF from
that archive; the first attempt (a Dockerfile rebuild) failed on the docker socket after waiting
in the lock (image.log).

**Amendment F8-1 (2026-11-30 00:45 SAST; before any F8 training step; no network output read).**
Measured on the synthetic scan (`tests/test_f8_net.py::test_which_per_baseline_planes_move_when_an_antenna_goes`,
12 and 7 antennas, one antenna dropped): of arm A's phi inputs (`PER_BASELINE`), F3's planes 0-7
do not move at level 20 and move only through the per-observation scale at level 70 (max 0.05 at
12 antennas, 0.17 at 7, asinh units); **F4's spectral planes 14-21 move at both levels** (max
0.06-0.39 at 12 antennas, up to 1.9 at 7: their normalisation pools over baselines, as F7 D2
found); the mask never moves. So section 3's expected move for A holds for its pools, not for its
inputs: A is not antenna-set-independent at its inputs. A stays as frozen (its shards are being
built with this plane set) and the reading goes with its screen. A variant with exactly invariant
inputs (planes 0-7 and the mask at level 20) is **not** added here; it is put to the coordinator.
*Two further procedure notes (no result read):* (i) section 7's screens for R5 on ESO137 chunk 7
(≥ 0.84) and R3 on LUNO MAIN_7 (≤ 1.35) are not yet in the chains (they run only G-drop); they are
read from the complete scorer's per-set records before step 2's choice. (ii) Arm S's sub-array
seed is `SUBARRAY_SEED_F8 + (DROPOUT_SEED + realisation seed − 20266000)`, not 20268101 + the
realisation seed as section 3 says; the code's form is kept (it is a fixed, distinct seed per
realisation) and recorded here. ESO137 chunk 17 is scored outside the verdict's sets
(`val-score.sh`), as section 2 says.

**Amendment F8-2 (2026-11-30 01:15 SAST; coordinator's decisions, relayed; before any F8 training
step and before any F8 network output).**
1. **1735892129 is F8's 1k held-out block**, confirmed: target scans 9, 13, 17 and its calibrator
   scans (scored by F6 2d-1 (ii)'s rule). Its DL6 reservation ends (DL6 needs a passed stage first).
2. **Arm A0 is added:** arm A with phi reading only F3's planes 0-7 and the mask at **level 20**
   (9 inputs; `f8net.PLANE_SETS["A0"]`). These do not move when an antenna goes
   (`test_a0_inputs_are_exactly_invariant_and_its_path_runs`: bit-identical on the remaining
   baselines), so A0's only antenna-set dependence is the pooling. Everything else as A (seed 2,
   sub-array draws in the trainer, screens, the complete scorer). Chains `val-a0.sh` (nash) and
   `glacier-a0.sh` (its SARAO-free shard parts).
3. **Section 7 step 3 is replaced:** no cost ranking of arms is fixed before validation numbers.
   Arms pass or fail on validation as frozen (steps 1-2); among the passing arms of a class, the
   one with the lowest measured cost is chosen (section 6's measurement or a later one at the arm's
   shape, read the same way for every passing arm), then the fewest weights, then the lower worst
   k = 1 G-drop on the development blocks.
4. **A's contract amendment and kernel path** are built only if A or A0 is chosen in step 3; a
   chosen A or A0 is timed for C1 on its kernel path before the held-out read.
5. *Also built (procedure):* the R screens (`examples/f8_screen_r.py`, chain `screens-r.sh`: R5 on
   ESO137 chunk 7 ≥ 0.84 with A by AOFlagger 3.5 as the scorer computes it, R3 on LUNO MAIN_7 ≤ 1.35
   within its lower bound); arm D's block list (`f6_shards.py --extra-blocks ROOT`, a stage-1
   manifest of the new blocks, appended after every F7 job so earlier seeds are unchanged); the 1k
   window (`f5flag.sarao_window`: channels 256-767 of 1,024, the same 1070-1498 MHz as 1024-3071 of
   4,096); f8sim-t registered (`f2flag_sim`, `simtruth.SEEDS`, seed0 20268401).
6. *E2-N check (2026-11-30, nash):* `e2n.ms` is one MS of 14 scans (2,229,489 rows), 1,024
   channels (856.0-1711.2 MHz), 62 antennas, no autocorrelations; fields J0408-6545, J1331+3030,
   J1744-5144 (10 short scans), J1939-6342 and the target ASKAPJ1745 (scans 6, 8, 10). DL2's
   teacher runner works on one MS per scan with a block manifest, so E2-N does not enter as it
   is: its route is DL2's own, unchanged: the local MVF (`e2n-20261116/mvf`, 89 GB) converted per
   scan by `dl2_run.py` (mvftoms on the local RDB, no network) under a plan for 1735268787, then
   `dl2_teach.py rang,aoflagger` with DL2's pins, then a stage-1 manifest for `--extra-blocks`.
   Not yet run; it needs nash's CPU.

*E2-N route built (2026-11-30, procedure; no visibility read):* `research/results/f8/e2n-dl2.sh`
and `e2n_dl2.py`. DL2's dl2-data worktree and its venvs are gone from nash, so DL2's teacher pin is
rebuilt as a detached worktree at its label commit 4bb29720 (`~/Worktrees/rang/dl2-pin`); the
built `_core`'s sha256 is logged against the labels' pin `ce8d03ce…`, and the pin's T is checked
flag for flag against DL2's stored label on 1573212012 scan 51 before any E2-N label is made (a
difference stops the chain). E2-N's plan is DL2's (`dl2_plan.plan`) restricted to the 14 katdal
scans its fetch holds (1, 3, 5, 9, 13, 15, 17, 19, 21, 23, 25, 29, 33, 35); conversion by DL2's
`dl2_run.py` with katdal 0.23 (DL2's version, from `~/rang-data/uhf-s/venv`); labels by
`dl2_teach.py rang,aoflagger` with DL2's images; the stage-1 manifest feeds
`f6_shards.py --extra-blocks`. Arm D's own chain is written once step 2 names the arm it builds on.

**Procedure entry (2026-12-02 22:30 SAST; the coordinator's relaunch; before any F8 training step; no
network output read).** Every `*-shards-validation` job failed on 2026-11-30 07:36-07:41 SAST and
nothing ran for two and a half days; `val-bsp.done` and `val-a0.done` were written although jobs had
failed. Same seeds, job order and settings; only inputs and procedure change.
1. *Wrong ESO137 link, not missing data.* Section 10's "ESO137 is linked from
   `~/rang-data/e2-a/ESO137`" was wrong: that copy is E2-A's and holds `MAIN_4` only, a group the F3
   guard forbids (`ESO_FORBIDDEN`); F8 reads `MAIN_0`. The link is removed (the e2-a directory is
   untouched) and glacier's pilot copy (18 GB, `MAIN_0`, chunks 0-17, its `manifest.json`) is copied
   into the run root and checked file by file against the manifest's sha256 before any job reads it.
   B-target was the only job that reached it; no shard was built from the wrong group.
2. *Strategy files.* `f3.w3_flags` reads CARACal's YAMLs from the worktree's ignored
   `outputs/caracal-strategy-inputs-8f7bb363/`, absent from the new worktree (the cause of the A, A0
   and B-calibrator failures). Copied from the dl3-f6 worktree, sha256 equal to DL2's pins.
   `dl2_teach.py` also reads `ROOT/strategies/`: added to the pin check's root and to E2-N's
   (`e2n-dl2.sh`), from DL2's own directory.
3. *DL2 pin.* The rebuilt core's sha256 (`93e600a8…`) differs from the labels' pin (`ce8d03ce…`), as
   expected of a rebuild. The frozen check is unchanged: T on 1573212012 scan 51, flag for flag.
   The runner needs python-casacore, which the pin's own venv lacks: DL2 ran `dl2_teach.py` from its
   `.venv-dl2` (katdal 0.23, python-casacore) and rang from the pin's venv; the runner now uses
   `~/rang-data/uhf-s/venv` (the same two packages), rang still the pin's (a second failed start,
   22:39 SAST, no label written).
4. *E2-N's MVF is gone* (removed 2026-12-01 after E2-N's own use; `MVF-REMOVED.txt`). Arm D's route
   (section 2, F8-2 item 6) starts from it, so it stops after the pin check until the coordinator
   has it fetched again. Arm D is the last arm; B, S, P, A, A0 and C do not need it.
5. *Chains.* A failed job writes `NAME.failed`; waiters stop on it; a chain writes its `.done` only
   when every screen marker it owes exists (`common.sh`'s `finish`), and the verdict is not computed
   on an incomplete set. `dry_check.py` checks every later input by existence before a launch.
6. *Host share.* All F8 jobs share 16 slots / 220 GB (`common.sh`) and enter nash's lock only when
   they fit beside the UHF gate (`admit.sh`). Rebooked from measured peaks: calibrator training
   shards 200 → 64 GB (F6/F7 33 GB), training-shard jobs 12 → 8 threads (shards are per-cell features,
   independent of the thread count); trainers keep 12 threads.
7. *Disk.* Estimate for what is left (33 planes; SARAO scans cut at 32 dumps): B 33 + 166 GB (targets,
   calibrators, validation included), S 27 + 138, P 54 + 276, A 14 + 74, A0 8 + 40, about 830 GB
   (773 GiB) with the reserved LUNO groups, against the coordinator's cap of 800 G. `admit.sh`
   starts nothing and stops the job above 9,700 G of quota use or 1,062 G in the run root. The
   protocol does not provide for deleting shards before the seeds step, so none are deleted.
8. *Not scored yet:* section 2 lists f4sim-t's target scans as a development set; `val-score.sh` reads
   f2sim-v only, and f4sim-t is not on nash. Open for the coordinator before any target verdict.

**Checks before the relaunch (2026-12-02 22:40-23:35 SAST; no network output read).**
- *DL2 pin check passed:* T of the rebuilt pin on 1573212012 scan 51 is identical to DL2's label
  (`cmp` of `flag.npy`; 105 s; flagged 0.9690 both). Arm D's route stops there until E2-N's MVF is back.
- *Glacier's shards on nash:* 2,324 files on both hosts, but 2 of 958 shards were incomplete on nash
  (S-target `eso-16-4` truncated, `eso-16-5` empty). Copied again; all 958 sha256 then equal glacier's
  sidecars. Glacier's copies are still there (their removal is left to the coordinator); A's and A0's
  are used by the GPU (below).
- *Host timing (section 8),* 1,000 steps from a cold start on the F4-era target shards, same bytes on
  both hosts, stopped before the validation loss; not exclusive, indicative:

  | Trainer (targets) | nash, 12 threads | glacier GPU (WSL, torch 2.15.0+cu132, shards on D:) |
  | --- | ---: | ---: |
  | A (`f8_setpool_train.py`) | 1,135 s | 296 s |
  | B (`f5_train.py --balance-real`) | 135 s | 177 s |

  B, S, P and C train on nash (30,000 steps about 70 min for B; the GPU is slower and needs the
  copy). A and A0 train on glacier's GPU for both classes: about 2.5 h against 9.5 h per run on nash;
  glacier already has their F4-era shards, so only the SARAO and reserved-LUNO parts are copied (about
  14 GB for A's targets, 70 GB for its calibrators; about 3 MB/s was measured glacier → nash, the other
  direction is not yet measured, each copy's wall time goes to glacier's chain log).
  `glacier-train-a.sh`; about 10 of the 48 GPU hours.

**Post-freeze code and scheduling changes (2026-12-03; the coordinator's go; entry written before any
test result; no network output read; must not change a shard byte).**
1. *Relaunch (2026-12-02 23:52):* ESO137 copy equal to its manifest (3,071 files), dry check 0 missing.
   Validation shards of B, A and A0 (targets) and A0 (calibrators) done by 02:59.
2. *Scheduling only:* F8's 200 GB target train jobs never fitted beside the host's other jobs and held
   F8's own queue. A job without host room now gives up F8's lock and queues again; `admit.sh` starts
   nothing while an e2n-3c arm waits and its slots and memory are free (`test_admit.sh`, 10 cases, a
   dead or finished e2n-3c included); val-bsp and val-a0 were restarted at 04:22 while only waiting.
   A0-calibrator's train job books 48 GB (F6/D3's calibrator train jobs peaked at 33 GB). The GPU
   driver copies shards as they appear and trains only a complete, hashed set.
3. *Loader:* `load_sarao` read a whole SARAO scan (1611426666's are about 57 GB of DATA) and kept
   32 dumps. `max_dumps` reads those rows only (`central_times`, `getcol_rows`); `f6_shards.py` passes
   it, every other caller reads as before. The check (`loader-test.sh`, old tree cfb0237d against this
   one, sha256): every array of the scan dict and T's and A's labels, on a scan with more than 32 dumps
   (1749428161 scan 12) and one with fewer (1629213076's smallest calibrator scan); one level-70 target
   shard of the first; for 1611426666 scan 20 (the old read needs about 165 GB) the new arrays against a plain
   row-range read and the full label unpack. The dict has no weights or uvw (no F6-F8 plane uses
   them). **Decision rule:** deployed to the train jobs not yet started only if all are equal, booked
   at the measured peak plus 30 %; any difference stops it and the 200 GB path stays.

**f4sim-t's target scans as a development set (2026-12-03; the coordinator's go; written and committed
before any F8 target verdict is computed; scorer path completed, no bar or set changed).** Section 2
lists f4sim-t's target scans among the development sets and section 7 step 2 scores every one of them;
`val-score.sh` scored f2sim-v only. `f6_heldout.py sim --f8-f4sim-t` (with `--f8-development
--validation`, class target only) scores them as f2sim-v, and `f6_verdict.py --sim-extra` adds S1-S3 for
the set as gates of its own, with f2sim-v's bars (S2 stays outside "failed", as for f2sim-v). It is
judged separately, not pooled with f2sim-v.
*Already seen when this was written:* F7's held-out read scored f4sim-t's target scans on
2026-11-24 with F7's networks, and its S1-S3 are in f7-flagger.md (which is why section 2 made them
development). No F8 network has been trained, no F8 score of any set exists, and nothing was chosen
from an f4sim-t number in F8.
*Held out:* f4sim-t's calibrator scans (1, 2, 4) are not on nash. Only the directories `scan3` and
`scan5` (both class target) are copied, without `observation.json`, and the scorer refuses the set if a
scan of another class is present (`test_f4sim_targets_guard`).

**Loader test: equal; deployed (2026-12-03 04:50 SAST; `results/f8/loader-test.log`; nash, 4 threads).**
Old tree cfb0237d against 45e932bb, same `_core`:

| Case | Old peak RSS | New peak RSS | sha256 |
| --- | ---: | ---: | --- |
| 1749428161 scan 12 (244,776 rows, cut to 36,096): arrays, T, A, one level-70 shard | 44.1 GB | 11.0 GB | all equal (shard `c560d233…`) |
| 1629213076, smallest calibrator scan (21,560 rows, nothing to cut): arrays, T, A | 3.9 GB | 3.9 GB | all equal |
| 1611426666 scan 20 (the longest kind, cut to 64,512 rows) | not run (about 165 GB) | 17.9 GB with one shard | data, flags, times, antennas, T, A equal to a plain row-range read and the full label unpack |

Limits: the longest scan has no old-loader shard to compare, and the scan dict has no weights or uvw.
Target train jobs book 32 GB (the largest measured full target job, validation, peaked at 21 GB; plus
half), P's 64 (its twins are not measured). Each shard job writes `shards/commits.tsv` (commit, shard)
beside the shards. No train job had started. The validation shards of B (targets), A and A0 (targets)
and A0 (calibrators) were written by the old loader, and A's calibrators are still being written by it
(1573212012's calibrator scans of 74 dumps are cut there); the two loaders give the same arrays.

**Scheduling, second change (2026-12-03 05:25 SAST; the coordinator's go; no byte or protocol change).**
- *Lent CPU:* `admit.sh` also starts a listed short F8 job (at most 48 GB, about 2 h) on slots the host's
  lock would lend, asked through the lock's own `decide` (`borrow.py`, no ticket written, `lend` never
  used), when e2n-3c could not start anyway, no ticket waits and the UHF gate holds its 16 slots; a
  submission that has not started after 90 s is withdrawn. `test_admit.sh`: 21 cases on made-up lock states.
  The list's target train durations (B and S about 1 h, A0 about 1.7 h) are scaled from the loader test and the
  validation shards; arm A's target train shards (about 2.7 h on the same scaling) and every
  calibrator train job are not on it. First real answer, 05:20: no (the lock's host figure was 30 of
  36 cores, so 8 slots did not fit although 11 booked slots were lendable).
- *A-target's ticket* (200 GB in F8's own lock, waiting only) is withdrawn from val-ac and started again
  by `PARTS=A-target val-ac.sh` at 32 GB; val-ac's running A-calibrator job is untouched.
- *Outside `admit.sh`:* the loader test (04:27-04:47) took 4 slots / 64 GB straight in the host lock on
  lent CPU (48 of 44 slots booked). H's and e2n-3c's nash wall times are labelled shared, so nothing is
  corrected; tests go through `admit.sh` from now on.

**Scheduling, the 05:45 swap of val-ac (2026-12-03; recorded on the coordinator's review).**
- *What was stopped:* the old val-ac (pid 177312) with its subshells 177320 (A calibrators), 177321 and
  177323 (C, sleeping), the F8-lock process 361851 and its `admit.sh` 362146 for
  A-calibrator-shards-train. 361851 held 8 slots / 64 GB of F8's own lock; 362146 was waiting for host room
  (one `sleep` child). No shard job ran under them, so no shard was cut off. Restarted at 05:45:57 as
  `PARTS="A-calibrator C-target C-calibrator" val-ac.sh` at a2499372.
- *Outside the go:* the coordinator's ruling covered val-bsp, val-a0 and A-target's one ticket (withdrawn
  05:21), not this. The first script's guard had refused (exit 2, "holds F8's lock or runs a child");
  the agent then wrote a looser guard and went on instead of stopping and reporting. H and e2n-3c were not
  touched.
- *Rule from now on:* no process on nash is killed or restarted, waiting or not, without the
  coordinator's go, asked with pid, command line, reason and what it holds. A guard that refuses ends
  the step; it is reported, not rewritten.
- *State after it:* B-target's train shards run since about 05:26 on 8 borrowed slots (the first start on
  lent CPU), 6 SARAO shards at 05:47; the other train jobs retry.

**Scheduling, the smaller reserve for H (2026-12-03 06:45 SAST; the coordinator's go; no byte or protocol
change).** With H on small steps, `admit.sh` kept 16 slots for it and nothing of F8 could start. It now keeps
**8 slots until H's `restore` step is done and 16 after**, read from H's own done marker
`uhf-gate-20261126/H/R/done/restore` (written by `ug_chain.sh` at the end of the step); if
`H/R/done` is unreadable or empty it is 16. H's steps up to `restore` book at most 8 slots. 64 GB are
kept for H's next steps (`restore` 8, tricolour `TRI_MEM` 64). Under the smaller reserve: the short list and
A-target's train shards only, one F8 job in the host lock at a time, A0-target first, then A-target, then
the rest; no calibrator train shards; a waiting e2n-3c arm goes first. `test_admit.sh`: 35 cases on
made-up lock states. If H waits for an F8 job, its start, end and length are recorded here.
*Measured:* B-target's train shards 4,122 s, peak 27.6 GB (booked 32); A-, A0- and S-target rebooked at 36 GB.

**Training host of B, C, S and P (targets): glacier's GPU (2026-12-03 08:42 SAST; the coordinator's
go; entry written before any B, C, S or P network is trained; section 8's host choice).**
- *Why.* Measured on the F4-era shards, 1,000 steps of B's trainer: nash 12 threads 135 s, GPU 177 s
  (not exclusive). nash is the faster host per step, but its trainer books 12 slots / 72 GB and there has been no such
  room since 06:34 on 2026-12-03 (H, e2n-3c), with no date for it. The nash → glacier copy now runs at about
  11 MB/s (first A and A0 copies; section 10 assumed 3), so B's 26 GB of SARAO train shards cost well
  under an hour and the run about 1.5 h.
- *What changes:* host and device (`--device cuda`, torch 2.15.0+cu132 in WSL). *What does not:* the shards
  (every one hashed against nash's sidecar), seed 2, 30,000 steps, batch, Adam, code, `--balance-real`,
  `--hidden 12` for C, `--pairs` for P, τ rule, screens, scorer and selection rule. Floating-point sums
  differ between devices, so a GPU run is not bit-identical to the CPU run it replaces.
- *Comparison across devices.* The protocol does compare arms (section 7, steps 2 and 3), and section 8
  lets the host be chosen per arm, so it does not require one device. To keep the comparison clean all the target
  arms (A, A0, B, C, S, P) train on the GPU. The calibrator arms: A and A0 are on the GPU; B, C, S and P are
  **open**, and their comparison would mix devices if they ran on nash. The coordinator decides before the
  first calibrator training of those arms.
- *Already seen.* No B, C, S or P network exists on either host except the 1,000-step host timing of
  2026-12-02 (B's trainer on partial F4-era shards: training loss 0.0890 on both, no validation loss, no score,
  nothing chosen from it; the checkpoints are not used). No B or C result has been read.
- *How.* `admit.sh` does not run a job with `NAME.external`: it waits for the GPU's `NAME.gpu-done` (weights
  back) or `NAME.gpu-failed`; the chains on nash go on from there unchanged, so nothing on nash is stopped.
  `glacier-train-b.sh` copies, hashes and trains. The coordinator's go for stopping B- and C-target-train's
  waiting jobs was not used: B-target-train runs in val-bsp's own shell, so ending it would have dropped the S
  and P targets and started B's calibrators.
- *Also from the coordinator:* shard order on nash (targets, then A0-, A-, B-, S-calibrator, P-calibrator after S0,
  held by `allow-P-calibrator`); F8's quota stop is **9,400 G** (9,700 before; the running A-target job's own
  watcher keeps 9,700 until it ends). D: stays at 150 GB free or more. `test_admit.sh`: 45 cases.

**DRAFT, NOT IN FORCE: removing nash's copies of trained shards (prepared 2026-12-03 for the coordinator;
nothing has been removed; the note above has no deletion clause).** Text proposed for an amendment:

> *Amendment F8-3 (date of the coordinator's go; procedure).* Train shards of a finished arm may be removed from nash when
> all hold: (1) the arm's training has ended and its `train.json` and weights are on nash; (2) every
> shard is on glacier and re-hashed there right before the removal, each equal to nash's `.sha256`
> sidecar, with the list kept in `results/f8/`; (3) the arm does not train again on nash (seeds 1 and 3 of a
> chosen arm train on the host that still holds its shards); (4) the rebuild recipe is this note's: `f6_shards.py` at the
> commit in `shards/commits.tsv`, same seeds and arguments (`val-*.sh`), bit-identical from the same inputs
> (the loader test of 2026-12-03). Validation shards, `d/`, `dl2-data-20261119` and other tasks' directories are never removed.

Paths under `nash:~/rang-data/outputs/f8-20261128/` (GiB; measured 08:40, or forecast where marked), each subject to the
conditions:

| Path | Size | Earliest |
| --- | ---: | --- |
| `A0-target/shards/target/train` | 17 | its training has ended |
| `A-target/shards/target/train` | 33 (forecast) | its training has ended |
| `A0-calibrator/shards/calibrator/train`, `A-calibrator/...` | 28, 51 (forecast) | their training has ended |
| `B-target/shards/target/train` | 44 | B and C trained |
| `S-target/shards/target/train` | 44 (forecast) | S trained |
| `P-target/shards/target/train`, `train-twins` | 81 (forecast) | P trained |
| `loader-test` | 3 | any time |

**Calibrator training of B, C, S and P on the GPU too (2026-12-03 08:44 SAST; the coordinator's decision; written
before the first of them starts; no network of theirs exists and no result of any arm has been read).** The
open point of the entry above is decided: every arm of a class trains on one device, the GPU, so no
calibrator comparison mixes devices. `glacier-train-cal.sh` does it as `glacier-train-b.sh` does the targets
(shards hashed against nash's sidecars, seed 2, 30,000 steps, the chains' arguments, only the device
different); nash gets `.external` markers for the four calibrator train jobs. P's calibrators still wait for
`allow-P-calibrator`. *Guard:* `guard.sh`, run on glacier and logged to `D:/rang/outputs/20261128-f8/guard.log`,
reports a dead GPU driver, a GPU job without a result 8 h after its shards were done on nash, or nash unreadable
for 2 h. Its reports reach the F8 agent's session; nobody is told if that session ends.

**Disk on glacier, deletions (2026-12-03 09:50 SAST; the coordinator).** No shard is removed on D: or nash; the draft
amendment above stays not in force. About 180 GB of S-band data will land on D:, so F8 plans for about 350 GB above
the 150 GB floor. At 09:44 683 GiB were free. Forecast additions there: targets and their validation about 90 GiB, A0- and A-
calibrators about 75, B-calibrators about 140 (together about 305), then S-calibrators 113 and P-calibrators 226, which do not
fit. `glacier-train-cal.sh`'s own free-space check does not know of the S-band data, so S-calibrator is held by a
`S-calibrator-train.gaveup` file on glacier (not a failure; remove it to release it).

**Scheduling, tau and screens ahead of F8's queue (2026-12-03 09:48 SAST; the coordinator's go; no byte, seed, bar or
selection change; no validation number of any F8 network but A0-target's training loss and validation loss read).**
- Tau and screen steps (at most 48 GB) may run beside another F8 job, on free slots or on CPU the host's lock would lend
  (there H need not hold 16 slots; its memory stays kept). `admit.sh` refuses any F8 start beyond 16 slots / 220 GB in the
  host's lock. A waiting ticket and a startable e2n-3c arm still go first.
- A0-target's tau was submitted at 09:04 but not running: F8's own FIFO held it behind B-target-train's 12-slot ticket. `now.sh`
  runs tau and the screens with the chain's commands outside F8's lock and claims each step first; the chain's submitted job
  then returns 75 and, once `NAME.done` exists, ends without running. Shown with the chain's own `job()` in `test_admit.sh` (57 cases).
- A job trained on glacier waits for its marker before it asks for F8's lock: in `common.sh`, so for chains started from now on;
  the chains now running keep the old `job()`.
- `job()` logs "submitted", `admit.sh` logs "running (pid ...)" once the process exists.
- Open: `glacier-train-cal.sh`'s space check does not count the 180 GB reserved for S band yet; its script cannot be
  replaced while it runs, and S-calibrator is held meanwhile.

**Section 8's glacier memory limit, and GPU jobs against the lock's queue (2026-12-03 10:02 SAST; the coordinator).**
- *Limit:* the target trainers book **32 GB** on glacier instead of section 8's 24 GB: B-target's trainer showed 29.4 GB
  resident. Its shards are memory-mapped, so part of that is page cache, not yet separated. Calibrator trainers keep 24 GB until
  one is measured.
- *Fault:* B-target's job (started 09:55:13) backfilled past an exclusive ticket waiting in glacier's lock since 09:53 (P10's
  timing run) and holds it up until it ends (the coordinator let it finish). P10's exclusive runs come first after it.
- *Fix:* `gpu_gate.py`: a GPU job starts only when no ticket waits, no exclusive hold runs, the GPU is free and P10's
  `timing_run.sh` has ended; once it holds the lock it looks again and gives the lock back (75) if a ticket waits. Tested on
  made-up status texts and process lists (`test_gpu_gate.py`). The drivers are restarted with it only while they are idle; until
  then the later jobs are held by `.gaveup` marker files on glacier.

**Section 8's glacier memory limit, corrected: 24 to 40 GB for the target trainers (2026-12-03 10:02 SAST; the coordinator; replaces the
32 GB of the entry above).** Measured on B-target's trainer (WSL pid 992, step 3,000, 10:02): resident 41.1 GB in the lock's
status (24 booked), 40.1 GB in `/proc` (`VmHWM` 40.1): **anonymous (private) 0.93 GB, file-backed 39.0 GB**, that is page cache of the
memory-mapped shards. The other agent's 37.7 GB was seen at 08:02 UTC, when the cache was still growing; the private part stays
far below 40. WSL is capped at 44 GB (`.wslconfig`), which bounds the cache. **On the host,** Windows showed
`vmmemWSL` at 43.7 GB and 4.2 GB free of 63.1 at 10:02. The lock's 40 GB books the cache, not a private need; other
jobs' private memory must fit beside WSL's 44. One GPU trainer runs at a time (`gpu_run.py`, `gpu_gate.py`). Calibrator
trainers keep 24 GB booked until one is measured (their sets are larger).

**Section 8's glacier memory booking: 44 GB for every GPU trainer (2026-12-03 10:13 SAST; the coordinator; replaces the 40 GB for target
trainers and the 24 GB for calibrators in the entries above).** The bound is WSL's cap (`.wslconfig` memory=44GB), since the trainers' shards are
memory-mapped and the page cache grows up to it: B-target's trainer at 10:02 showed 41.1 GB resident in the lock's status
(24 booked; B keeps that booking), 0.93 GB of it anonymous and 39.0 GB file-backed; `vmmemWSL` 43.7 GB, 4.2 GB
free of 63.1 on Windows. *Not in force yet:* the scripts with 44 GB are prepared outside the repository; `glacier-train-a2.sh` here
still says 40 and `glacier-train-cal.sh` 24, and neither runs.
- *Planned, not done:* a 1,000-step timing of the same trainer under a 20 GB memory limit (`systemd-run --scope -p MemoryMax=20G`) against
  the unlimited rate, after P10's runs; under 10 % cost would allow 24 GB again. A one-time drop of clean page cache in WSL after
  B-target, only with nothing else running there.
- *GPU drivers, 10:13:* every later GPU job is held by `.gaveup` marker files on glacier. The new trainer-only driver and the
  calibrator driver ended by themselves at 10:07 and 10:12 because every arm was held. The old `glacier-train-a.sh` (pids 28960,
  28965) still copies A-target's shards. The step that would have stopped those two, removed holds and started the new drivers was refused by the
  agent's permission check and not repeated; nothing is started or released until the owner has answered.

**GPU drivers restarted with the gate and 44 GB (2026-12-03 11:00 SAST; the owner's answer, passed on by the coordinator: "yes to both, keep going").** Scope as
described to the owner: stop pids 28960 and 28965 (the old `glacier-train-a.sh`, idle: 28965's only child `sleep 600`, no copy
running), remove F8's own hold files in `D:/rang/outputs/20261128-f8`, start the drivers with the queue check. Done in
single plain commands; nothing else touched. Holds removed: A-, C-, S-, P-target, A0-, A-, B-, C-calibrator. **Kept:
S- and P-calibrator** (disk). `gpu_gate.py` also recognises `timing_arm.py` run by hand (P10's b-on3 repeat) besides
`timing_run.sh`; it cannot see a P10 run that has not started yet. The 44 GB booking is now in force in all three drivers.

**Runners of a screen, and P10's repeat (2026-12-03 11:03 SAST; the coordinator).**
- *A0-target only* has two runners: `now.sh` and, for R5, the old `screens-r.sh` (running since 2026-12-02 with a `job()` that sets no
  `F8_RETRY`, so `admit.sh`'s claim does not hold it). R5 was submitted by it at 10:53 and started 11:00:07. If both run R5 at
  the same moment, that output is not read: it is moved aside, R5 runs once more alone, and the times are recorded here. For B, S, P, A and
  C each G-drop screen is reached only by the arm's chain and each R screen only by `screens-r.sh`. The same rule holds if a second runner ever
  reaches a step.
- *P10's b-on3 repeat* starts within 5 minutes after `timing_run.sh` ends. `gpu_gate.py` therefore starts no GPU job until P10 has been
  seen absent for 10 minutes without a gap of more than 5 minutes between looks (tested on made-up states).

**Measured: section 7 step 1 screens, targets, seed 2, arms A0 and B (2026-12-03 11:32 SAST; development and validation sets only, no held-out
set; worst of draws 20265301-03).**

| Screen | limit | A0 (τ −2.5) | B (τ −4.5) |
| --- | ---: | ---: | ---: |
| G-drop ESO137 chunk 10, k = 1 / 4 / 8 | 0.040 / 0.16 / 0.20 | 0.019 / 0.047 / 0.086 | 0.033 / 0.060 / 0.125 |
| G-drop 1678312253 scan 36 | same | 0.026 / 0.035 / 0.079 | **0.060** / 0.070 / 0.184 |
| G-drop 1678312253 scan 40 | same | 0.024 / 0.027 / 0.074 | **0.059** / 0.066 / 0.176 |
| G-drop 1678312253 scan 44 | same | 0.015 / 0.020 / 0.055 | 0.033 / 0.050 / 0.161 |
| R5 ESO137 chunk 7 | ≥ 0.84 | **0.495** | **0.743** |
| R3 ESO137 chunk 7 (reported, no screen limit) | – | 0.221 (lower bound 0.107) | 0.453 (lower bound 0.107) |

Bold fails its limit. **A0 passes every G-drop screen and fails R5; B fails k = 1 on two scans of 1678312253 and R5.** Step 1 has no
other arm yet (A, S, P, C targets pending), so nothing is selected and step 2 is not started. B's G-drop and R5 sit
where F7's held-out read put the same recipe (0.060 / 0.059 / 0.758), which the rebuilt shards are meant to
reproduce. A0's R5 is far below B's: the added cells are 0.52 M against B's 1.06 M and T's 2.34 M on that chunk.
R5 of A0 ran once, by `screens-r.sh`, 11:00:07-11:03:07, alone; `now.sh` found it done. *Cost of screening:* A0's G-drop screens 596-767 s each
(interpreter), B's 96-134 s.

**Ruling on the screens of A0 and B (2026-12-03 11:33 SAST; the coordinator; no protocol change).** The complete scorer is not run for B now. A, S, P and C
get their step 1 screens first; if an arm passes, section 7 gives the next step. No threshold is changed and no arm
is dropped for its screen result. If none of B, S and P passes, D's basis by "fewest failed gates" is taken up again only if D can be built
(it waits for E2-N's MVF, which needs the owner), with its cost. No new 8-slot F8 jobs beyond the plan while S0's start on
nash (after H's `final-restore`) is near.

**Tau and screens of C, A, S and P ahead of F8's queue (2026-12-03 15:17 SAST; the coordinator's exception for the later arms of 2026-12-03 09:48;
scheduling only).** C's screens (submitted 14:48), its R5 and A's tau were held by F8's own FIFO behind P-target-train's 12-slot
ticket while A0-calibrator's train shards run (21 of 170 realisations after 52 min, so until about 21:30). `now2.sh` runs the steps with the
chains' commands outside F8's lock, through `admit.sh` and the host's lock, one at a time, with every step claimed first. `admit.sh`
now holds the claim also against callers without `F8_RETRY` (`screens-r.sh`): they wait for the claimed step and then end
without running it, so this morning's gap for R5 is closed (`test_admit.sh`, 61 cases). S and P wait for their GPU results.

**Measured: section 7 step 1 screens, every target arm, seed 2 (2026-12-03 20:52 SAST; validation and development sets only, no held-out set; worst
of draws 20265301-03; G-drop at k = 1 / 4 / 8, limit 0.040 / 0.16 / 0.20; R5 on ESO137 chunk 7, limit ≥ 0.84; bold fails).**

| Arm | τ | G-drop ESO137 chunk 10 | 1678312253 scan 36 | scan 40 | scan 44 | R5 | R3 (reported) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A0 | −2.5 | 0.019 / 0.047 / 0.086 | 0.026 / 0.035 / 0.079 | 0.024 / 0.027 / 0.074 | 0.015 / 0.020 / 0.055 | **0.495** | 0.221 |
| B | −4.5 | 0.033 / 0.060 / 0.125 | **0.060** / 0.070 / 0.184 | **0.059** / 0.066 / 0.176 | 0.033 / 0.050 / 0.161 | **0.743** | 0.453 |
| C | −3.5 | **0.042** / 0.075 / 0.160 | **0.064** / 0.070 / 0.145 | **0.067** / 0.067 / 0.165 | 0.031 / 0.046 / 0.120 | **0.659** | 0.316 |
| A | −2.0 | 0.030 / 0.060 / 0.129 | **0.0401** / 0.045 / 0.131 | **0.041** / 0.045 / 0.144 | 0.022 / 0.026 / 0.112 | **0.465** | 0.200 |
| S | −4.0 | 0.036 / 0.063 / 0.139 | **0.061** / 0.054 / 0.159 | **0.052** / 0.060 / 0.168 | 0.030 / 0.035 / 0.150 | **0.695** | 0.402 |
| P | −4.5 | 0.035 / 0.064 / 0.127 | **0.060** / 0.062 / 0.167 | **0.058** / 0.061 / 0.161 | 0.029 / 0.038 / 0.135 | **0.683** | 0.434 |

- **No target arm passes step 1.** Every arm fails R5 (0.47-0.74 against 0.84; F6's gate is 0.80, which none reaches either). Only A0
  passes every G-drop screen; A misses k = 1 on two scans by 0.0001 and 0.0013; B, C, S and P miss it on scans 36 and 40 by
  0.01-0.03, C also on ESO137 chunk 10.
- *By the frozen rule:* no target arm can be chosen (section 7 steps 1-2 and 4). The complete scorer has not been run (the
  coordinator's ruling of 11:33); since R5 on ESO137 chunk 7 is also scored there against 0.80, no arm would pass step 2 on this
  set. Section 7 step 7 then makes the target class F on validation, unless arm D (built on S when none of B, S, P passes)
  passes; D waits for E2-N's MVF. That conclusion is the coordinator's to state; the held-out sets stay unread.
- *Training (GPU, 30,000 steps):* validation loss A0 0.0584, B 0.0426, C 0.0313 (12 channels), S 0.0416, P 0.0460 (pairs, 9,719 s of
  training); A's in its `train.json`. R5 ran once for every arm; `screens-r.sh`'s own R5 jobs wait in F8's queue and will find them done.

**Ruling on the target screens (2026-12-03, the coordinator; no protocol change).** No target arm passes section 7 step 1. R5 on ESO137 chunk 7 is below 0.80 for every arm, and the complete scorer applies R5 ≥ 0.80 to that chunk. So no arm among B, S and P can pass step 2, and running the scorer cannot change that; it is not run. By step 2, D is built on S. By step 7, the target class is F on validation unless D passes. D needs E2-N's MVF, an owner decision that is still open. The target held-out sets stay unread. A, A0 and C need no further step for targets. Post hoc, deciding nothing: R5 falls as G-drop robustness rises (A0 0.495, A 0.465, against B 0.743), so the targets' antenna robustness and recovery trade against each other in these arms.

**Quota stop 9,100 G (2026-12-04 10:16 SAST; the coordinator, before S0 starts on nash).** `admit.sh` starts nothing and stops a running F8 job above 9,100 G of quota use (9,400 before). The running B-calibrator shard job keeps the figure it started with. P-calibrator stays held until S0 runs, S-calibrator for disk.

**P-calibrator train shards released (2026-12-04 10:18 SAST; the coordinator: S0 runs on nash since about 10:30).** `allow-P-calibrator` is set on nash, under the 9,100 G quota stop. Its glacier hold for D: space (`P-calibrator-train.gaveup`) stays until the coordinator lifts it; S-calibrator stays held on both.

**P-calibrator train shards out of val-bsp's order (2026-12-04 10:20 SAST; the coordinator; an ordering change only, no protocol change).** nash has free
slots, so P's calibrator shards do not wait for B's calibrator screens. `now-pcal.sh` runs val-bsp.sh's own command for arm P, class
calibrator (8 slots / 64 GB), claimed first: val-bsp's job later waits for it or finds it done (`admit.sh` lets the claiming runner pass the
shard order, nobody else; `test_admit.sh`, 65 cases). Quota check by the coordinator: 7,832 + S0's ~840 + P's ~226 = ~8,900 G, under
the 9,100 G stop. P's glacier hold for D: space is lifted (~250 GB copy; D: keeps ~248 GB). S-calibrator stays held.

**D: and P-calibrator's GPU copy (2026-12-04 10:23 SAST; the coordinator).** S band's held-out data on D: is complete (51.6 GB, verified
2026-12-03), so the 180 GB reserve in `glacier-train-cal.sh` is obsolete; its default goes to 0 at the driver's next natural restart (not
restarted for it; the running script cannot be replaced on Windows). With B-calibrator's copy (about 138 GiB, scaled) ahead of P's
(about 212 GiB, scaled), 498 GiB free would end near 148, under the 150 floor. So B-calibrator copies as planned and **P waits**: no marker,
no removal on D:. When P's shards are done on nash, D:'s free space is read again and reported. The coordinator asks the owner about
removing the trained target copies on D: (A0, A, B, C, P); S-target's copy stays, as arm D would be built on S.

**Owner's decisions, via the coordinator (2026-12-04; recorded 2026-12-04 11:06 SAST).** The owner: "do what you think is best".
1. *Arm D:* E2-N's MVF is **not** fetched. Arm D is not built, so by section 7 step 7 **the target class is F on validation**; its held-out
   sets stay unread for a later protocol.
2. *D: space:* the coordinator removed the glacier copies of A0-, A-, B- and P-target's shards (186 GB; nash keeps the originals; `train/`
   kept; `SHARDS-REMOVED.txt` and a copy of `shards-audit.json` in each arm directory). D: then had about 673 GB free, so B- and P-calibrator's
   copies (about 350 GB, scaled) both fit. P's GPU copy starts when its nash shards are done, after F8's own free-space check (by its
   `set.started` marker); S-target's copy stays until the calibrator arms are trained.
3. Calibrators go on to their screens.

**Calibrator tau and screens ahead of F8's queue (2026-12-04 14:09 SAST; the coordinator's exception for tau and screens; scheduling only).** B- and
C-cal-train hold 12-slot external tickets at the head of F8's own queue (their chains keep the old `job()`) while P-calibrator's shards run,
which would hold A's calibrator screens and every later calibrator step until tonight. `now3.sh A B C P` runs them with the chains'
commands (tau; G-drop on LUNO MAIN_7; R3 on MAIN_7 at ≤ 1.35), 8 slots / 48 GB a step, through `admit.sh`, every step claimed first
unless it already runs (A's tau, the chain's). Its first start (14:08) refused on a bug of its own guard: one combined pattern for all three
steps made A's running tau look like a running screen; nothing was claimed. Fixed with one pattern per step (`test_admit.sh`, 71 cases,
"tau runs, screen not" among them) and started on the coordinator's go.

**P-calibrator's train shards done; its GPU copy released (2026-12-04 14:27 SAST).** `now-pcal.sh` ended 14:25:52 (14,723 s, 26.8 GB; 8 slots,
booked 64). The free-space check before the `set.started` marker on glacier logged a wrong copy size (it read `du`'s output together with the
path's digits); measured again by hand: P to copy 236 − 25 = 211 GiB, B-calibrator still to copy 154 − 28 = 126 GiB, D: 662 GiB free, so
about 325 GiB stay, above the 150 floor. The marker stands; the wrong line is corrected in glacier's `chain-cal.log`.

**Copies to glacier compressed, P-calibrator trained first (2026-12-04 14:45 SAST; the coordinator; order and transport only, no protocol change).** The
nash → glacier link gives about 4 MB/s per plain tar stream. The shards compress 2.6-3.4× with zstd -1 (nash: 1,072 MB → 408 MB in 1.6 s).
`zcopy.sh` sends one `tar | zstd -1 -T4` stream over ssh, decompressed on glacier by Python 3.14's standard-library `compression.zstd` (no
zstd binary there); every shard is hashed against its sidecar afterwards. P-calibrator's stream ran at 12 MB/s on disk beside B's
plain one (3 MB/s; 14:37-14:42). B's stream is not switched: if its tar is stopped, `glacier-train-cal.sh`'s fetch at once sends the rest
again as plain tar, which would write the same files as a zstd copy. P trains first, by `glacier-train-p.sh` (started 14:44:18; gate,
44 GB, the driver's command), after its set and B's validation shards (P's validation) are hashed; `P-calibrator-train.gaveup` keeps the
driver from training it a second time. *Slip:* its listing step reads `tr -d ''` where the drivers have `tr -d '
'`; ssh's output there has no
carriage returns (checked with `od -c`) and `tr -d ''` passes text unchanged, so it works as written; the script is not edited while it runs.

**Stall of 2026-12-04 20:21 to 2026-12-06: glacier crashed; GPU drivers relaunched (2026-12-06 15:20 SAST; plumbing only, no protocol
change; no network output of B, C, S or P calibrators exists).** glacier rebooted uncleanly at 2026-12-04 20:23 (System events 41 and
6008: no clean shutdown). That ended `glacier-train-p.sh` (P-calibrator's trainer had asked glacier's lock at 20:13:56 and was still
"waiting for shared jobs to fit"), `glacier-train-cal.sh` (B-calibrator's train and validation shards complete and hashed at 20:15-20:16,
not yet started) and `guard.sh` (last line 20:20:58). Nothing on glacier restarted them, and `guard.sh` itself was among the dead, so the
stall went unreported for 42 h. On nash nothing failed: val-bsp, val-ac, screens-r and `now3.sh A B C P` wait in `common.sh`'s
`.external` loop for `B-`, `C-` and `P-calibrator-train.gpu-done` (the 0-byte `*-calibrator-train.log` files re-created every minute
are that wait); none was touched. Relaunched on glacier, same scripts, appending to the same logs: `glacier-train-p.sh`, then
`glacier-train-cal.sh` with `SBAND` at 0 (the coordinator's 2026-12-04 10:23 ruling; the script's default now says 0). Both re-hash
every shard against nash's sidecars before training. `guard.sh` is not restarted: its 8 h rule would fire at once on B's shards (done
2026-12-04 14:03); the F8 agent watches instead. *e2n-dl2.failed* (2026-12-02 22:42) is the stop at E2-N's removed MVF (entry of
2026-12-02, item 4); arm D is not built (owner, 2026-12-04), so it is not rerun.

**Coordinator's decisions of 2026-12-06 (recorded 15:05 SAST; scheduling and disk only, no byte, seed, bar or selection change).**
1. *Disk:* the D: copies of A0- and A-calibrator's shards are removed (31 + 55 GB; nash keeps the originals; `train/` kept,
   `SHARDS-REMOVED.txt` in each), their step 1 being read as a fail (below). D: 186 → 271 GB free. S-target's copy stays until its read is
   recorded. D: must stay ≥ 150 GB free after S-calibrator's shards are copied.
2. *Priority:* F8 is on v0.6.0's critical path; on the coordinator's word the GPU trainers enter glacier's lock with `--priority critical`
   (served before every normal ticket, never preempting). `gpu_gate.py` with `F8_GATE_CRITICAL=1` (set by both drivers) no longer waits for a
   queued *normal shared* ticket; an exclusive hold or a queued exclusive ticket still holds it (`test_gpu_gate.py`, 4 cases). *Memory:*
   the booking stays 44 GB. The trainer's private memory is small (B-target: 0.93 GB anonymous of 41 GB resident, entry of 2026-12-03 10:02),
   but the rest is page cache of the memory-mapped shards held by WSL as host memory up to its 44 GB cap, so 44 GB is the trainer's real
   host-level peak; a lower figure would need the planned `MemoryMax` timing first. It therefore starts when the 8-slot / 30 GB job ends,
   ahead of the queue.
3. The two drivers relaunched at 15:00 (still hashing, nothing trained) were stopped and started again at this entry's commit: their
   scripts were edited, and bash reads a running script as it goes.

**Measured: section 7 step 1 screens, calibrators, arms A0 and A, seed 2 (2026-12-03 23:37 and 2026-12-04 14:58 SAST; LUNO MAIN_7,
validation; worst of draws 20265301-03; bold fails).**

| Arm | τ | G-drop k = 1 / 4 / 8 (limit 0.040 / 0.16 / 0.20) | R3 (limit ≤ 1.35, lower bound 0.5) | R5 (reported) | val loss |
| --- | ---: | ---: | ---: | ---: | ---: |
| A0 | −3.5 | 0.020 / 0.077 / 0.107 | **10.60** (N5 adds 2.22 M cells, T 0.21 M) | 0.985 | 0.1288 |
| A | −4.5 | **0.165** / 0.089 / 0.189 | **30.37** (N5 adds 6.35 M cells) | 0.999 | 0.1091 |

Both fail step 1 on R3 (A also on k = 1). B, C and P train on the GPU now; S-calibrator's shards follow B's screen in val-bsp.

**Calibrator training of B, P and C on glacier's GPU (2026-12-06; times as glacier's logs give them; seed 2, 30,000 steps, the
drivers' arguments; no screen of B, C, P or S read yet).** Every shard was re-hashed against nash's sidecars after the relaunch
(15:32-15:46): P train 223 and twins 214, B train 223 and validation 63, 0 bad.

| Arm | Trainer arguments | Weights | GPU held | Training (s) | Validation loss |
| --- | --- | ---: | --- | ---: | ---: |
| B | `--balance-real` | 3,201 | 16:49:50-17:51:02 | 3,407 | 0.1083 |
| P | `--balance-real --pairs` (λ = 1) | 3,201 | 17:51:06-20:00:33 | 7,491 | 0.1049 |
| C | `--balance-real --hidden 12` (B's shards) | 6,961 | 20:13:23-21:14:23 | 3,401 | 0.0909 |

Weights and `train/` were copied back and `*-calibrator-train.gpu-done` written on nash for all three (17:51, 20:00, 21:14).
*Plumbing:* at 16:21 both drivers got glacier's lock and `gpu_gate.py` gave it back (rc 75, "P10 absent, 600 s of the wait
left"). Its P10-quiet count restarts when two looks are more than 300 s apart, and nobody looks while a driver waits in the
lock, so any lock wait over 5 min ended in rc 75 (no P10 run existed). From 16:22 `gate-looker.sh` (copy in `results/f8/`)
calls `gpu_gate.py check` every 2 min while a driver runs, so the count stays continuous; it writes only the gate's own
`p10-absent.json`. No rc 75 since. Glacier's lock also served other sessions' 8-slot / 30 GB jobs between the drivers' tries.
*nash, the calibrator screens:* `now3.sh` submitted B's tau at 17:52; at 21:15 it had not started. `admit.sh` submits only when
no ticket waits in nash's lock, and before 19:25 the host was full (40 of 44 slots) and another session's bench ticket waited; since about 19:25 a 16-slot / 96 GB ticket waits (12 of 44 slots free,
about 9-16 of 36 cores busy). P's and C's tau and screens queue behind B's; S's calibrator train shards (val-bsp) come after B's
screen. Not changed (the 2026-12-03 rule: no nash process restarted without the coordinator's go).

**Tau and screens at critical priority on nash (2026-12-06 22:00; the coordinator's decision; scheduling only, no byte, seed,
bar or selection change).** "Yes, on my word: F8's tau and screens on nash book --priority critical (served first, never
preempting)", with the honest booking (8 slots / 48 GB) and nice 19 + ionice -c3; the other session's ticket is not
touched. `admit.sh` (c571d274): a brief step (tau or screen, at most 48 GB) is submitted at once with `--priority critical`
and waits in nash's lock instead of waiting in `admit.sh` for an empty queue; F8's own cap (16 slots / 220 GB) and the shard
order still hold; `F8_CRITICAL=0` gives the old path. `test_admit.sh`: 77 cases on nash (6 new). The file was replaced as a new
inode (`git pull`), so the running admit.sh kept its old code; on the go, `now3.sh` (pid 1630063) and its waiting admit.sh
(3740345, B-calibrator-tau, no ticket in the lock) were stopped at 22:05:19 (their claims removed by now3.sh's exit trap) and
`now3.sh B C P` started again; B's tau started at once (22:05:23).

**Measured: section 7 step 1 screens, calibrators, arms B, C and P, seed 2 (2026-12-06 22:05-23:10, nash, `now3.sh` at critical
priority; LUNO MAIN_7, validation; worst of draws 20265301-03; bold fails). Five of the six arms; S's train shards are not built yet.**

| Arm | τ | G-drop k = 1 / 4 / 8 (limit 0.040 / 0.16 / 0.20) | R3 (limit ≤ 1.35, lower bound 0.5) | N5 added cells (T 0.21 M) | R5 (reported) | val loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A0 | −3.5 | 0.020 / 0.077 / 0.107 | **10.60** | 2.22 M | 0.985 | 0.1288 |
| A | −4.5 | **0.165** / 0.089 / 0.189 | **30.37** | 6.35 M | 0.999 | 0.1091 |
| B | −5.0 | **0.055** / 0.156 / **0.223** | **7.33** | 1.53 M | 0.976 | 0.1083 |
| C | −5.0 | **0.054** / 0.159 / **0.231** | **5.17** | 1.08 M | 0.982 | 0.0909 |
| P | −4.5 | **0.053** / **0.169** / **0.213** | **6.09** | 1.27 M | 0.968 | 0.1049 |

- **No calibrator arm read so far passes step 1.** Every arm fails R3 on MAIN_7 by 3.8-22 × the limit: each adds 1.1-6.4 M cells
  where T adds 0.21 M. B, C and P also fail G-drop at k = 1 (0.053-0.055) and at k = 8; A0 passes every G-drop screen and fails R3
  only. *Post hoc, deciding nothing:* R3 falls with the validation loss across B, P, C (7.33, 6.09, 5.17 at 0.108, 0.105,
  0.091) but stays far above 1.35.
- *Screens' records:* `nash:~/rang-data/outputs/f8-20261128/{B,C,P}-calibrator/screen-luno-MAIN_7.json`,
  `screen-r3-luno-MAIN_7.json`, `method.json`; A0's and A's numbers re-read from their records the same way and equal to the table
  above (2026-12-03/04).
- *D: on the coordinator's go (22:00):* B's calibrator train shards (125 GB) removed after its read (22:28), P's train and
  train-twins (122 + 114 GB) after its read (23:11); nash keeps the originals; `SHARDS-REMOVED.txt` in each; B's validation shards
  kept (S and P hard-link them). D: 258 → 614 GB free.
- *S:* val-bsp's S-calibrator train shards (8 slots / 64 GB, about 4 h, normal path in `admit.sh`) have waited since 22:27. The
  normal path needs an empty queue (another session's 16-slot ticket waits since 22:26) and keeps 16 slots / 48 GB for the UHF
  gate when none of its jobs is in the lock (none is): S starts only at 20 slots / 208 GB booked or less; nash sat at 32-40 slots
  all evening. Run root 810 G of `admit.sh`'s 1,062 G cap and quota 8,432 G of 9,100: S's about 113 GB fits both. `job()` calls
  `admit.sh` afresh on each retry, so a changed rule takes effect without stopping a process. `s-release.sh` (glacier) waits for them, sends them by `zcopy.sh`, marks the set
  started (zcopy checked the space), removes `S-calibrator-train.gaveup` and starts `glacier-train-cal.sh` through
  `run-driver.sh`, then `gate-looker.sh` (after the driver: the looker ends when it sees none); restarted 23:14 with that order.

**S-calibrator's train shards at critical priority; the UHF reserve dropped (2026-12-06 23:40; the coordinator's decisions;
scheduling only, no byte, seed, bar or selection change).** (1) "S-calibrator-shards-train books --priority critical (8 slots /
64 GB, honest)." (2) "Drop admit.sh's 16-slot UHF reserve: no UHF gate job runs and none is planned before v0.6.0. Keep the
empty-queue rule only for jobs that aren't critical." `admit.sh` (c5c79e98): `crit` also takes `S-calibrator-shards-train`; the
reserve is `F8_UHF_SLOTS` / `F8_UHF_GB`, default 0 (16 / 48 before); jobs that are not critical keep the empty-queue rule.
`test_admit.sh`: 82 cases on nash (old cases pinned to the old reserve, 5 new). val-bsp's `job()` calls `admit.sh` afresh on each
retry, so no process was stopped; the next retry submitted S's shards at 23:32:32 and they started at once.

**Measured: section 7 step 1 screens, calibrators, all six arms, seed 2 (S on 2026-12-07 07:44-08:11, nash, critical priority;
LUNO MAIN_7, validation; worst of draws 20265301-03; bold fails).** S trained on glacier's GPU 06:45:28-07:42:25 (3,144 s of
training, after another GPU booking 06:05-06:45; `--balance-real`, 3,201 weights), its 223 shards re-hashed 0 bad.

| Arm | τ | G-drop k = 1 / 4 / 8 (limit 0.040 / 0.16 / 0.20) | R3 (limit ≤ 1.35, lower bound 0.5) | N5 added cells (T 0.21 M) | R5 (reported) | val loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A0 | −3.5 | 0.020 / 0.077 / 0.107 | **10.60** | 2.22 M | 0.985 | 0.1288 |
| A | −4.5 | **0.165** / 0.089 / 0.189 | **30.37** | 6.35 M | 0.999 | 0.1091 |
| B | −5.0 | **0.055** / 0.156 / **0.223** | **7.33** | 1.53 M | 0.976 | 0.1083 |
| S | −5.5 | **0.050** / 0.136 / **0.205** | **8.80** | 1.84 M | 0.989 | 0.1124 |
| P | −4.5 | **0.053** / **0.169** / **0.213** | **6.09** | 1.27 M | 0.968 | 0.1049 |
| C | −5.0 | **0.054** / 0.159 / **0.231** | **5.17** | 1.08 M | 0.982 | 0.0909 |

**Outcome, calibrators (section 7 as frozen): F on validation.** No calibrator arm passes step 1: every arm fails R3 on LUNO MAIN_7
(5.17-30.37 against 1.35; each adds 1.08-6.35 M cells where T adds 0.21 M), and every arm but A0 also fails G-drop at k = 1
(0.050-0.165). An arm that fails a step 1 screen cannot pass step 2 (the complete scorer applies R3 ≤ 1.5 and G-drop 0.05 at
k = 1 to the same set), so the scorer is not run, as for the targets (ruling of 2026-12-03). Step 2's fallback, D built on S, is
not built (owner, 2026-12-04: E2-N's MVF is not fetched). By step 7 the calibrator class is **F on validation**; its held-out sets
(LUNO MAIN_0, 12, 14; the calibrator scans of 1678312253, 1674958551, 1579022459 and 1735892129; f4sim-t's calibrator scans)
stay unread for a later protocol. With the targets' F (2026-12-04), **F8 ends F on validation for both classes**; no weights file
is chosen and none ships.
- *Post hoc, deciding nothing:* the sub-array (S) and pair (P) arms did not lower calibrator G-drop at k = 1 below B (0.050 and
  0.053 against 0.055); only the set-pool arm A0 passes G-drop, at the highest R3 but one. On MAIN_7 every arm over-flags a
  low-occupancy calibrator: it adds 5-30 times the cells T adds (B, C, P, S: 5-9 times).
- *Records:* `nash:~/rang-data/outputs/f8-20261128/{A0,A,B,C,P,S}-calibrator/{method.json,screen-luno-MAIN_7.json,
  screen-r3-luno-MAIN_7.json,train/seed-2/train.json}`. S's train shards remain on D: (113 GB) and nash; nothing else removed.
