# gemclean-psf-mem-498 (issue #498): the 2n PSF pass holds two plane grids, not four

Engineering change (AGENTS.md, Claims): byte-identity and memory on dev-smoke
and the memory test. Branch `gemclean-psf-mem-498` from origin/main
`88b2b688` (local main's unpushed #489 merge is not in the base; it changes
only the read phase). Host nash, shared 8 slots (`heavy_lock.py run --slots 8
--mem 16`), nice 19, ionice -c3. Cut timings on a shared host. Scripts and
logs in `nash/`: `memrep0.sh` (main's memory report), `group.sh` (plane group
1 vs 4), `run.sh` (the measurement), `memrep2.sh` (the chosen arm's memory
report and the final unit tests).

## 1. What holds the PSF and beam phase's peak

`-memory-report` on main, dev-smoke field 3, 1536² at 6", 2 joined channels,
`-j 8`, Stokes I `-no-reorder` (`nash/memrep-blocks.log`). Peak heap 1.794 GB
in "channel 1: psf and beam"; the blocks of 1 MiB or more then:

| Blocks | Buffer | MB |
| --- | --- | ---: |
| 4 × 170,755,200 | the 2n PSF pass's grids, 4620² complex f32, one per plane of the binary's plane group (4) | 683 |
| 2 × 129,661,624 | that pass's sorted index and stored values (8 B × 16.2 M active) | 259 |
| 3 × 18,898,952, 37,748,736 | the pass's 1537² tables and screen; the 3072² f32 PSF | 95 |
| 149,836,800, 74,918,400 | channel 1's dense visibilities and f32 weights | 225 |
| 2 × 135,918,752, 67,959,376 | channel 0 compacted: visibilities, plan index, weights | 340 |
| 75,546,624, 37,724,164 | channel 0's beam: spectrum, f32 exterior | 113 |

The PSF pass's own work space is about 1.04 GB; with `-reorder` IQUV it is
nearly the whole 1.40 GB peak. The major cycle ("residual: grid") peaks at
1.72 GB (Stokes I) and 1.23 GB (IQUV).

## 2. The plane group is not the lever: it changes bits

Main with `RANG_WGRIDDER_PLANE_GROUP=1` for the whole run (`nash/group.log`):
every FITS file differs from group 4's, the PSF included (Stokes I and IQUV).
A visibility's plane sums are formed per task, and the tasks split
`CHUNK = 2048` visibilities over all the blocks the group touches, so a
smaller group adds a plane's visibilities in other partial sums. (Group 1 does
lower peak RSS, 1.78 -> 1.51 GB and 1.43 -> 1.08 GB, at a different image.)

## 3. Change

`core/src/wgridder.rs`: `vis2dirty_multi_held` grids a plane group a few
planes at a time (`held`), in the group's own tiles and tasks; a task's runs
on none of the gridded planes are skipped. Each plane's grid gets the same
task sums in the same order as when the group is gridded whole, so every bit
is the same; the cost is the u and v taps once per held block instead of once
per group. `vis2dirty_multi` is `held = 0` (the group), and the prepared
residual passes are unchanged. `core/src/gemclean/measure.rs`: the 2n PSF
(`psf_image_with`, both the Stokes I and the polarisation paths) uses
`PSF_GRIDS_HELD = 2`.

New unit test `held_planes_keep_the_bits_of_the_group`: held 1, 2, 3, 7
against the whole group (groups 4 and 3), f32 and f64, PSF, dirty and both,
bit-equal, on a case where plane groups 1 and 4 do give different PSF bits
(so the test separates). A lock keeps it and the existing plane-group test
from setting the forced group at once. Its first two versions failed on test
faults (an accuracy with no f32 kernel; a case that did not separate), fixed
in `d5af7b61` and `26799cd3`; the final one passes (`nash/memrep2.log`,
`wgridder::tests` 12 of 12; glacier, release).

## 4. dev-smoke field 3: bytes, peak RSS, time

Main against held 1 (`branch` in the logs) and held 2 (`held2`, the chosen
value), interleaved, two runs each (`nash/run.log`, hashes in
`nash/img/fits.sha256.all`). PSF = the "psf and beams" seconds.

| Run | FITS vs main-1 | peak RSS (kB) | PSF (s) | wall (s) |
| --- | --- | ---: | ---: | ---: |
| Stokes I `-no-reorder`, main | 15 equal | 1,776,744 / 1,781,348 | 12.38 / 12.32 | 27.72 / 27.76 |
| held 1 | 15 equal | 1,684,784 / 1,681,372 | 12.82 / 13.07 | 28.54 / 28.59 |
| **held 2** | 15 equal | **1,677,268 / 1,683,356** | 12.50 / 12.61 | 28.09 / 28.18 |
| IQUV joined `-reorder`, main | 51 equal | 1,426,348 / 1,423,200 | 29.06 / 28.84 | 94.05 / 94.34 |
| held 1 | 51 equal | 1,217,816 / 1,217,576 | 29.99 / 30.24 | 96.01 / 96.19 |
| **held 2** | 51 equal | **1,217,772 / 1,216,764** | 29.27 / 28.64 | 94.81 / 94.26 |

Peak heap by `-memory-report` (2 runs each, `nash/run.log`, `nash/memrep2.log`):

| Arm | Stokes I PSF phase | Stokes I run peak | IQUV PSF phase | IQUV run peak |
| --- | ---: | --- | ---: | --- |
| main | 1.791-1.792 GB | the PSF phase | 1.399-1.400 GB | the PSF phase |
| held 1 | 1.270 GB | residual: grid, 1.727-1.729 GB | 0.863-0.864 GB | residual: grid, 1.226-1.229 GB |
| held 2 | 1.438 GB | residual: grid, 1.728 GB | 1.041 GB | residual: grid, 1.226-1.230 GB |

- Every FITS file of every run equals main-1's.
- Peak RSS: Stokes I -99 MB (-5.6 %), IQUV -208 MB (-14.6 %). The PSF phase
  no longer sets the peak; the major cycle does, so held 1 saves no more RSS
  than held 2.
- Time: held 2 adds 0.2 s to Stokes I's PSF phase (+1.7 %, wall +0.4 s) and
  nothing beyond noise to IQUV's (29.27 / 28.64 against 29.06 / 28.84); held 1
  adds about 0.6 s and 1.2 s. Hence held 2 (coordinator's choice, on round 2).

## 5. Memory test

`cargo test --release --test gemclean_memory -- --nocapture --test-threads 1`,
3 interleaved runs per arm (held 1 build), 5 of 5 pass on every run. Peak heap
without `-reorder` 353,966,892-354,203,440 (main) and 353,966,918-354,203,466
(branch); with `-reorder` 50,975,067-50,975,323 and 50,969,469-50,975,101.
Unchanged: the test's case is small enough that the read, not the PSF pass,
sets its peak (the two-value spread is #495's scheduling effect).

## 6. Checks

- `python tools/check_all.py --quick` on glacier (d1028629, the Rust of this branch): **PASS** in 1,806 s (lock
  wait excluded, Linux leg 144 s): core tests 428 passed, pytest 2,537 passed / 152 skipped, gain-hash gate PASS,
  output-hash gate PASS (win32-amd64, reference `079b840a`), Linux leg clippy and 167 tests pass.
- Oracle and archive gates: not run (no result change; left to the
  coordinator's merge check).

## 7. For the coordinator

- Ready to merge on byte-identity: 15 + 51 FITS x 2 runs per arm equal,
  output-hash gate in the quick check.
- Next memory target on dev-smoke: the major cycle (1.73 GB heap, Stokes I),
  where the prepared residual and predict passes also hold four plane grids
  (about 171 MB at 1536²). `held` gives the gridding half with the same bits,
  at a time cost on every major cycle, so it is a trade to measure, not waste;
  the predict half would need the same per-visibility order argument checked.
