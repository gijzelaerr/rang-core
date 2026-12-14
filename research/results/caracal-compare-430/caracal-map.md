# CARACal 1.2.2's continuum defaults, line by line, in rang (caracal-compare-430)

What `rang-r1.yaml`, `rang-r2.yaml` and `rang-selfcal-r*.yaml` do for each section of CARACal
1.2.2's `meerkat-continuum-defaults.yml` (tag `v1.2.2`, `3838e747`), read with its
`crosscal_worker.py` (`solve()`, `get_caltab_final()`), `selfcal_schema.yml`,
`transform_schema.yml` and `flag_schema.yml`. The hand translation stands in for #353
(`rang-core config from-caracal`) until that exists; #353's output should equal it.
**Every line marked "smoke" is to be checked on step 3's smoke before any row runs.**

| CARACal (shipped value) | rang | Note |
| --- | --- | --- |
| `obsconf.refant: '0'` | `calibrate.refant: 0` | CASA reads `'0'` as antenna index 0 |
| `obsconf` roles from intents | `fields:` named per row (rows.json) | named in K too (rows.json deviations), as the UHF gate did |
| `transform` (calibrators split, `col: data`) | none: rang works on the whole MS | a layout difference, no arithmetic |
| `prep.specweights: uniform` | `data.weights: uniform`, `data.write_weights: true` | CASA `initweights(wtmode='ones', dowtsp=True)` (calwt-48: bit-identical) |
| `flag` (autocorr, `flag_spw`, `flag_mask`, AOFlagger `firstpass_QUV.rfis`) | no flag stage; K's calibrator FLAG after crosscal copied in (`flagcopy.py`) | decision D2; R-F compares flaggers separately |
| `crosscal.uvrange: '>150'` | `calibrate.uvrange: ">150"` | |
| `crosscal.set_model.meerkat_skymodel: true` (L band, `pks1934-638.lsm`) | `model: {source: setjy, standard: Stevens-Reynolds 2016}` on R2 | **smoke:** rang cannot read CARACal's `.lsm`; the model difference shows in the calibrator rows |
| UHF: `meerkat_crystalball_skymodel` (`1934-collapsed-uhf-cat.txt`) | `model: {source: lsm, lsm: models/1934-collapsed-uhf-cat.txt}` on R1 | the same file, copied from the installed package by r.sh; **smoke:** that rang parses it (its 0407 catalogue did not, uhf-gate.md 3) |
| primary `order: KGBAKGB`, `solint [inf, inf, inf, -, 60s, 60s, inf]`, `combine [.., .., .., -, .., .., scan]`, `calmode [a, ap, ap, -, a, ap, ap]`, `b_fillgaps: 70` | K1, G1, B1, K2 (60s), G2 (60s, ap), B2 (inf, `combine: scan`), `fillgaps: 70` on B | each term pre-applies the latest table of every other type solved before it, linear (CARACal `solve()`: `get_last_gain`); K takes no `calmode` in rang (CASA ignores it for K) |
| primary `A` (CASA `flagdata` tfcrop on corrected data) | none | its flags are in K's copied calibrator flags (D2); rang's first pass solves on the final flags where CARACal's K1/G1/B1 solved before them |
| secondary `order: KGAKF`, `apply: B`, `solint inf` | Ks1, Gs1 (ap), Ks2, F (ap, `smodel [1,0,0,0]`), each pre-applying B2 and the latest other term | CARACal's F: gaincal on gcal appended to a copy of the primary's G, then `fluxscale`; rang's F is the same port (c2d-fluxscale.md); **smoke:** F's reference is G2 |
| secondary `A` | none | as primary A |
| `apply_cal.applyto: [gcal, bpcal]` | `apply.targets`: gcal and target get B2, Ks2, F (B2 from fcal, the others nearest); fcal gets K2, G2, B2 | `get_caltab_final()`: the latest table of every type but G (secondary, F last) or but F (primary) |
| `inspect` (plots) | none | K's cost includes it, as shipped |
| `transform__2` (target split, otfcal `1gc1`) | CASA `mstransform(field=target, datacolumn='corrected', keepflags=True)` in r.sh | the same CASA call on R's own CORRECTED_DATA |
| UHF deviation `chan_avg: 4` | `chanaverage=True, chanbin=4` in the same call | |
| `prep__2.specweights: uniform` | CASA `initweights(wtmode='ones', dowtsp=True)` on R's target MS | after the average, as CARACal's order |
| `flag__2` (`flag_spw`, AOFlagger on DATA) | K's target FLAG copied in (`flagcopy.py`, matched by field, time, baseline and channel) | decision of 2026-12-09 |
| `selfcal` (`cal_niter` 2, `gsols_timeslots [120]`, `Fslope`, `img_npix 4096`, `img_cell 1.3`) | `selfcal.rounds: 2`, `terms: [Sd 120, Sd 120]`, `image.size 4096`, `scale 1.3asec` (2asec on UHF) | as #65 and flux-gap-65-repeat's R+ |
| CubiCal madmax (`madmax_threshold [0, 10]`) | `selfcal.solver_flags: {mode: quartical, sigma: 10, global_sigma: 10}` | QuartiCal's mad_flags (selfcal-madflags.md: Jaccard 0.992) |
| WSClean `-padding 1.3` (CARACal's argv) | `image.extra_args: [-no-mf-weighting, -padding, "1.3"]` | flux-gap-2 |
| `ddcal`, `line`, `mask` | disabled in the shipped file | |
