<!-- SPDX-License-Identifier: MIT -->
# Xf with `calwt` by default? (issue #458)

Status: **read 2026-12-15, outcome 3** (the window is rough in every
solution; default stays off). Proposal frozen 2026-12-15 before the
smoothness read of section 3. No pipeline code changes on this branch: `calibrate.xf_calwt`
exists since task xf-gap (default false, off byte-identical). Results go
under "Measured result"; nothing above it changes except by a dated,
labelled amendment.

## 1. What is known

- **xf-gap (2026-11-17, simulated, noiseless 3C 286).** `xf_calwt` brings
  rang's Xf to CASA's (0.054° → 0.012° held out). Against the simulated truth
  it is slightly worse (fit residual 0.102° → 0.108°, held4 0.114° → 0.119°),
  so the owner kept the default off: "the default should follow the truth,
  not the oracle" (`research/xf-gap.md` section 9).
- **#458 (2026-12-15, real data, held-out UHF run H).** The 873-877 MHz Xf
  step of H against CASA is the weighting: with `xf_calwt` the step against
  CASA's polcal on the same tables goes from 24.9° to 0.91° (max), the
  853-913 MHz channels over 2° from 153 to 0, and on CASA's tables rang
  reproduces the stored CASA Xf to 0.005° median. `average_time` and the
  model move nothing (`results/xf-h-458/README.md`, "4b measured";
  `rscore.json`).
- **Shape.** `rang-calwt − stored rang` is +2 to +4° up to 875 MHz, then
  −2.6, −4.5, −10.4, −10.9, **−25.2** (876.30 MHz), −10.4, −5.7° and back to
  ≈ −1° by 878 MHz (`rsigned.json`). A one-channel 25° feature is not a feed
  property; it reads as a few noisy cells (interference, or a dish with a low
  gain there) that the unweighted solve counts as much as good ones.
- **Why the simulation could not see it.** xf-gap's data were noiseless with
  near-unit gains, so the weights only moved the bias from model errors.
  `calwt` is the noise weighting of the corrected data (weight × |G|²·⟨|B|²⟩
  per antenna and hand); its benefit appears only with noise that differs
  between antennas, which real data has and the simulation did not.

## 2. The question

Should `calibrate.xf_calwt` become the default? The truth on real data is
not known, but Xf is smooth in frequency (feed cross-hand phase plus a
residual delay), so a narrow excursion in one arm's Xf alone is an error
of that arm. Section 3 reads which arm has it.

## 3. Rule (frozen before the read)

Script `results/xf-calwt-458/smooth458.py GATE_R RUN MS` on H's stored tables and the
xf-h-458 arms (`rarms/<arm>/Xf`, still in the nash run root). For each Xf
table, first unflagged row: the adjacent-channel phase step |arg(x[j+1] /
x[j])| over pairs of kept channels (score458's kept set). R = the maximum
step in 873-877 MHz divided by the 99th percentile of the steps in
580-853 MHz (the same table's own channel-to-channel scatter).

- **S1:** `rang-calwt` R ≤ 2 (no feature in the window with calwt).
- **S2:** `rang-gate` R > 2 (the feature is in the off arm's own Xf, not
  in CASA's).
- **S3:** stored CASA R ≤ 2.

Outcomes:
1. S1, S2, S3: the off arm carries the feature. Propose the default flip
   to the owner, with the xf-gap truth cost (0.006° residual on noiseless
   simulation) stated next to it.
2. S1 and S3 but not S2: the feature is in CASA's Xf and rang-calwt alike or
   in neither; no evidence on smoothness either way. Keep the default off;
   the option waits on the batch list.
3. Otherwise (S1 or S3 fails): both weightings leave a feature; open a
   follow-up on the 876 MHz cells before any default change.

The 2 is chosen before any read: a channel step twice the band's own 99th
percentile is a feature; this is not tuned on data.

## 4. Batch list

The option gets a row in `batch-list.yaml` (`xf-calwt`, stage calibrate),
so the next batch run carries it. The batch scorers read images, not Xf,
so the batch run checks "not worse" on the images; the Xf claim itself is
read by section 3 on H.

## Measured result

2026-12-15, nash, `smooth.json` (pushed by the host session at 266d8098).
Adjacent-channel phase steps of each table's own Xf; window 873-877 MHz
(n 30 pairs), reference 580-853 MHz (n 2,055).

| Xf | window median / p95 / max | reference median / p99 | R |
| --- | --- | --- | ---: |
| rang-gate | 13.5 / 72.4 / 106.9° | 0.45 / 4.00° | 26.7 |
| rang-calwt | 12.4 / 89.3 / 120.3° | 0.45 / 3.86° | 31.2 |
| rang-noavg_calwt | 12.5 / 89.3 / 120.2° | 0.45 / 3.88° | 31.0 |
| casa-gate | 13.4 / 70.7 / 105.4° | 0.45 / 4.04° | 26.1 |
| casa-calwt | 12.5 / 86.4 / 117.2° | 0.45 / 3.82° | 30.7 |
| stored-rang | 13.5 / 72.4 / 106.9° | 0.45 / 4.00° | 26.7 |
| stored-casa | 12.5 / 86.0 / 117.0° | 0.44 / 3.83° | 30.5 |

**Reading (frozen rule): outcome 3.** S2 holds (R 26.7 for the off arm),
but S1 and S3 fail: every table, CASA's stored Xf (R 30.5) and rang with
`xf_calwt` (R 31.2) included, has steps of 100-120° between adjacent
channels in the window, against a p99 of about 4° elsewhere. The window is
rough in every solution, so smoothness cannot tell which weighting is right
there, and the default stays off. What the #458 run did show stands: with
`xf_calwt` rang's solver equals CASA's on the same inputs (step against
CASA 0.91° max); the two weightings differ by up to 25° in this window
because the data there are poor, not because of a smooth feed feature.

Next (the rule's outcome 3): look at H's calibrator cells at 873-877 MHz
before any default change: flags, per-baseline amplitude and the solver's
SNR per channel (`results/xf-calwt-458/cells458.py MS FIELD`: flagged
fraction, median |V| and robust spread per correlation at 866-884 MHz on
the calibrator's rows). A window this rough is a candidate for flagging (it may be
interference; not established here), after which the weighting question
may not arise. That read needs H's data on nash.

**Cells read (2026-12-15, nash, `cells.json`, cb83f65f; data only).** H's
J1331+3030 rows at 866-884 MHz, DATA: no raised amplitude, spread or
flagged fraction at 873-877 MHz in any correlation (XX ≈ 10.0, XY/YX ≈ 0.45
to 0.49, spread 0.13-0.15 parallel and 0.76-0.79 cross hands, flat across
the window). Deviation: the read used the MS's current FLAG (3.7 %), not the
flag version the Xf solve saw (62.4 %), so it rules out interference in the
data but not a sparse window at solve time. The 100-120° steps of the
smoothness read are therefore not explained by the data; one candidate is
the scorer's "first unflagged row" switching between rows across channels
of a table whose rows differ there. Not checked (needs the tables on nash).

## 5. The case for `xf_calwt: true` by default (for the owner)

Written 2026-12-15 at the coordinator's request; the decision is the
owner's, and main's default is unchanged.

**For.**
- **CASA equality on real data.** On H, `xf_calwt` brings rang's Xf to
  CASA's polcal on the same tables: the 873-877 MHz step against CASA goes
  from 24.9° to 0.91° (max), the kept channels over 2° from 153 to 0, and on
  CASA's tables rang reproduces the stored CASA Xf to a median of 0.005°
  (p95 0.033°). With it off, rang carries a 25° disagreement with CASA
  that no other setting removes (`average_time` and the model move
  nothing; `rscore.json`, issue comment 7719388452).
- **CASA equality on simulation.** xf-gap: held-out gap 0.054° → 0.012°.
- **It is the noise weighting of corrected data.** The Xf solve runs on
  data corrected by K, G, B, Gpol and Kcross; `calwt` scales each cell's
  weight by |G|²·⟨|B|²⟩ per antenna and hand, which is how the corrected
  data's noise scales. Off, an antenna with a low gain counts as much as a
  good one. The noiseless simulation could not show this (section 1).
- **The CARACal replacement goal.** CARACal runs CASA's polcal, which
  always applies `calwt`; v0.7.0 users comparing against CARACal see the
  same Xf.

**Against.**
- **Truth on noiseless simulation.** xf-gap: slightly further from the
  simulated truth (fit residual 0.102° → 0.108°, held4 0.114° → 0.119°,
  dev 0.098° → 0.117°). This was the owner's reason to keep it off ("the
  default should follow the truth, not the oracle").
- **No truth on real data.** Section 3 could not say which weighting is
  right at 873-877 MHz: every Xf, CASA's included, is rough there, and the
  cells read found no cause in the data.
- **Cost.** On H the Xf solve took 211 s with `xf_calwt` against 146 s
  without (+45 %, rang's tables; `noavg` 672 s against 420 s).
- **Hashes.** Every configuration with an Xf term changes its output; the
  output-hash references need an `--update` where they include Xf.

**Recommendation.** Turn it on by default. The truth cost is 0.006° on a
noiseless simulation where weights cannot matter, against a 25°
disagreement with CASA on real data and a weighting that matches the noise
of the data being solved. Keep `xf_calwt: false` as the documented way back
to the old numbers. If the owner agrees, the flip is one line in
`core_config` (default and `HASH_DEFAULTS`), a CHANGELOG entry, the batch-list
row removed and the hash references updated; it goes on its own branch.

## 6. Decision (owner, 2026-12-15)

Gijs answered "Do what you think is best" to the coordinator's list, whose first item recommended
turning `xf_calwt` on (section 5). Done on branch `xf-calwt-default-458`:

- `calibrate.xf_calwt` defaults to `true` (`core_config`, and `cal_chain.run`'s own default, so the
  library and the pipeline agree); at the new default the key leaves the stage hash
  (`HASH_DEFAULTS`), and `BEHAVIOUR_CHANGES` gains `0.7.0: calibrate`, so a calibrate stage made by
  0.6.x is stale under 0.7.0 and runs again.
- `xf_calwt: false` is the way back to the 0.6 numbers; it now enters the stage hash.
- The batch-list row `xf-calwt` is removed with a log line (no batch run read it).
- Configurations without an Xf term are unchanged. The output-hash gate's references change only
  where they include an Xf solve (the gate's default chain has none; the pol overlay of the
  determinism matrix does): the merge check runs `tools/output_hash_gate.py --update` if it
  reports a difference.
