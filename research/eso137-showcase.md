# ESO 137-006 showcase images (2026-12-05)

A showcase, not a science claim: no proposal note, no frozen tolerance, no oracle. The
aim is the best-looking honest image of ESO 137-006 (the radio galaxy whose collimated
synchrotron threads between the lobes Ramatsoku et al. 2020 found with MeerKAT) made
entirely with rang-core (calibration, self-calibration) and GeMClean. It follows the
owner's verdict on DD7's 20″, 26 MHz deep cut (`D:/rang/outputs/dd7-20261125/deep-real/`).
Host glacier (16 threads, 63 GB), CPU only, every heavy job under `tools/heavy_lock.py`.
Scratch: `D:/rang/outputs/20261205-eso137-showcase/`. Renders and the render script:
`outputs/figures/eso137_showcase_*` (main checkout, ignored). Helper script:
`examples/eso137_showcase.py` (`expand`, `build-avg`).

## 1. Data

- **Pilot (scan 2):** `cal2.ms` of [gemclean-heldout.md](gemclean-heldout.md) (1 h, 256 ×
  0.418 MHz, 989.85-1096.44 MHz, DATA corrected by the publisher's QuartiCal DI gains),
  copied, with gemclean-heldout's 145 bad baselines flagged (`rang-core flagdata
  mode=manual`), then rewritten with four correlations (`expand`, XY = YX = 0) because
  selfcal solves take four.
- **Full band (scan 10):** the only ESO137 target scan on glacier is `ms1_target.zarr`
  MAIN_4 (scan 10, 1 h; complete against `D:/rang/data/e2-a/manifest.json`, 4,652 files,
  the empty `.part` is a leftover), with the J1939-6342 scans 9 and 11 (`ms1_primary.zarr`
  MAIN_4, MAIN_5). Not the 7 h track. `build-avg` writes them as one MS with every 8
  channels averaged (512 × 1.67 MHz, 856-1712 MHz), the weighted mean of unflagged cells.
  Scans 2 and 10 are independent data, about 30 min apart.

## 2. Runs

**P, pilot** (`sc1/`): `rang-core selfcal sc1/config.yaml pilot4.ms`, input DATA, 3 rounds
Sp 60 s, Sp 60 s, Sa 60 s (selfcal-defaults' best cells were P2A/P3A at 60 s), every image
gemclean 5760² × 1.5″ (2.4°), Briggs −0.5, multiscale, 4 channels out joined, 2-term
spectral fit, mgain 0.8, auto-mask 6/5/4/4 σ, clean to 3/2/1.5/1 σ. 4,415 s on 12 shared
slots; each image about 857 s, 32 GB.

**L, full band** (`lband/`): `build-avg` (1,308 s), then `rang-core run config-di.yaml`
(E2-A's DI chain, `e2a-rerun.yaml`: KGBAKGB on J1939-6342, applied to the target) and
`rang-core selfcal config.yaml` (as P, 4800² × 1.5″, 6 channels out, 3-term fit).
Changes from E2-A, each forced by the averaged data:
- B `fillgaps` 70 → 9 channels;
- the Tricolour strategy's channel widths divided by 8 (`lband/firstpass-avg8.yaml`:
  `windows_freq` [32, 48, 64, 128] → [4, 6, 8, 16], `spike_width_freq` 10 → 1.25 and
  64 → 8, `freq_extend` 3 → 1). With the original widths Tricolour left the target 79 %
  flagged (E2-A at full resolution: 56 %); with them 64 % (calibrators 96-97 %, E2-A 89 %);
- `flag.known_rfi: meerkat_l`.

**Failed attempts (kept in `lband/failed-attempt1/`):** the first build averaged the
archive's cross hands to flagged, because their WEIGHT_SPECTRUM is 0 (not flagged); K0
was 98 % flagged and G0 wrote no solutions. Fixed in `build-avg` (cross hands averaged
with equal weights, flagged only where every input cell is) and rebuilt. A second DI run
with the original Tricolour widths was stopped after flagging (79 %, above).

## 3. Results

(filled in as they finish)
