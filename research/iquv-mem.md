# GeMClean joined-IQUV memory: gridder plans parked between major cycles (#32)

Branch `iquv-mem` from origin/main `850df5c7`, 2026-12-04, host glacier. Engineering change
under AGENTS.md "Claims": no frozen note; the gate is byte-identical FITS to main on
fixtures and a cut, plus peak memory and wall time on a small cut, labelled as such.
Earlier phases: [gemclean-memory.md](gemclean-memory.md), [gemclean-memory2.md](gemclean-memory2.md),
[gemclean-memory3.md](gemclean-memory3.md), [gemclean-mem-32.md](gemclean-mem-32.md),
[gemclean-mem-32b.md](gemclean-mem-32b.md).

## 1. Where the memory was

Phase 4's trace of case Q (E2-N, joined IQUV, 2048², 8 channels) put the minor-cycle peak at
10.6 GB: beams 4.3 (exteriors and resync spectra), images 2.6, and about 3.2 GB of gridder plans,
sorted weights and uvw. The minor cycles never grid; the plans are read once per entry per major
cycle (3 on Q), not per resync (352 on Q), which is what made phase 4's arm A (spectra in a file)
too slow.

## 2. The change

With `-reorder` (the default with `-join-polarizations`), each compacted measurement parks, in
`-reorder`'s temporary file, its plan's sorted visibility index, visibility-order permutation and
row coordinates, and its sorted weights:

- written once, when the entry is built (a later polarisation of the channel that may share the
  plan reads the earlier one back for the comparison, then both are parked again);
- read back, raw bytes, at the start of every residual, and freed again after it
  (`Measurement::release`), so one entry's plan is held at a time during a major cycle;
- the measurement's own uvw copy is freed once its channel's last polarisation is in (only the
  build's plan-sharing comparison reads it).

The values come back with the bits they were written with, so the arithmetic is the same. Paths
without `-reorder` (and the Stokes I paths) are unchanged: nothing has a file, `release` does
nothing. Code: `core/src/gemclean/scratch.rs` (`Plain`, `Home`, `Parked`, raw append/read),
`core/src/wgridder.rs` (`Prepared::park`/`restore`, its arrays behind one `RwLock`),
`core/src/gemclean/measure.rs` (`park`, `unpark`, `release`, weights behind a `RwLock`),
`core/src/gemclean/joined.rs` (release after each residual), `core/src/gemclean/cli.rs`
(`PolBuild::add`). Beams in the major cycle were not parked: after this change the peak is the
minor cycle (beams plus images), so parking beams during the major cycle would not lower it.

## 3. Small cut

Own copy of gate3c-averaging's `p3.ms` (907,200 rows, 64 channels, XX XY YX YY, simulated), with
the cross hands' WEIGHT_SPECTRUM scaled by a per-row factor in [0.5, 1.5] and 5 % of cross-hand and
3 % of parallel-hand cells flagged ([make_cut.py](results/iquv-mem/make_cut.py), seed 20261204), so
each output channel has two beams (16 beams), as E2-B's runs have. Arm A5's options at 2048², 2″,
Briggs 0, `-pol IQUV -join-polarizations -channels-out 8 -join-channels -auto-mask 5
-auto-threshold 3 -mgain 0.9 -niter 1e6 -j 4` ([cut.sh](results/iquv-mem/cut.sh)). Three major
cycles. This cut is not shaped like case Q: 907k rows × 8 channels per entry against Q's 140k ×
128, so row-sized buffers (uvw, coordinates) weigh about 6× more and visibility-sized ones about
0.4× as much.

RESULTS

## For the coordinator

HANDBACK
