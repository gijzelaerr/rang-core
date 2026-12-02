# Why dev-smoke's selfcal final model moves 13 % on a 7.6e-7 gain change (#68)

Branch `p10-default` from `origin/main` `e36af30e`, 2026-12-02, glacier (16
threads, 63 GB). **Status: frozen before any arm.** Later changes are dated and
labelled post hoc. Nothing here changes a default or a stopping rule.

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
