# gemclean-clean-peak-506 (issue #506): the joined polarisation run's images widened all at once

Engineering change (AGENTS.md, Claims): byte-identity and peak memory on a
cut. Branch `gemclean-clean-peak-506` from main `9a52261b` (#505 merged).
Host glacier (nash unreachable), cut timings. Scripts, logs and records in
`glacier/`.

## Decision rule (written after the probe, before the timed runs)

Probe: one `-memory-report` run per arm and mode (2026-12-12 06:10:59 to
06:13:06, one exclusive `heavy_lock.py run` hold, `glacier/probe-*`): every
FITS of the branch equals main's (51 IQUV `-no-reorder`, 51 IQUV `-reorder`,
15 joined Stokes I). IQUV `-no-reorder`: heap peak 2.191 GB ("group of 1:
clean") -> 1.989 GB ("residual: predict"); peak commit (`PeakPagefileUsage`)
2,164 -> 1,966 MB; peak working set unchanged (1,966 / 1,967 MB): the
widened images did not raise the resident peak, which the major cycle's
predict sets (peak rss 2.014 GB in both arms). Controls equal.

Adopt if every FITS of every timed run equals main-1's per mode and the
IQUV `-no-reorder` peak-commit ranges of the arms do not overlap (expected
about -198 MB). Peak working set is expected to overlap for every mode: a
null for peak RSS, recorded as such. The `-reorder` and joined Stokes I
controls are expected to overlap in both measures.
