# Expanding cached Stokes I in selfcal (#637)

Engineering proposal and frozen nash rule, 2026-12-26, before implementation.
Code baseline `f0d0b3ca`. The cost estimates come from the RF arms of
`~/rang-data/outputs/20261226-r3m/{uhf,l/arms}` at `9a7c0288`.

## Hypothesis and scope

`ModelRows._load` caches one complex64 Stokes I per row and channel.
Even a cache hit pays for two serial, strided NumPy assignments into a
zeroed four-correlation array. A single pass copying I to both parallel
hands and writing positive complex zero to both cross hands could save
enough wall time to matter on L band. Gaps between predictions include
other work. The estimate of 3 s per full block falling to 1.2 s, or
1.84% UHF and 3.49% L whole-command wall saved, is a forecast.

Use complete channels, distinct valid hands and consecutive source and
destination rows only. Split once on a row boundary, serial in a one-thread
pool or forked child. Keep the zeroed destination, the other layouts'
assignments, block sizes, cache budget, visit order and imaging loops.
No extra block or change to the solve.

## Identity before timing

The oracle is the two assignments on the same zeroed output. Compare every
real and imaginary bit, including signed zeros, NaN payloads and subnormals.
Exercise hand permutations, short tails, missing rows, masks, repeated and
reordered indices, partial channels, single I, and warm replay with exact
and one-byte-short budgets at 1 and 16 threads. Require byte equality for
cells, gains, delays, flags, corrected data, FITS and masks where produced
on C5 and the output-hash fixtures. Any mismatch kills the change.

On glacier (Windows), time just expansion of a cached synthetic
131,072 × 1,024 block including allocation and first touch of the 4 GiB
output, at 1 and 16 threads. This indicative cut cannot decide the rule.

## For the coordinator

On nash, pin A (then-current main) and B (A plus only this change) and
both builds. Use identical wheel flags, pristine staged inputs and RF
`selfcal.yaml` from the runs above. Follow [R0s amendment 1](fast-subminor-674.md)
and [R3 amendment 3](fast-subminor-r3.md) for the respective RF settings.

| Band | Field | Observation | Memory |
| --- | --- | --- | --- |
| UHF, R0s | ILTJ153010 | 1752418159 | 48 GiB |
| L, R3 | ACJ0343M3917 | 1752217944 | 110 GiB |

Two Sd solves, three joined 4096² images, three bands, single major mode,
`-fast-subminor`, UHF `-auto-mask-nmiter 12`. Keep the same sampler,
tracing, input and executable prereads, and CPU and memory binding to
node 1 (16 cores) under exclusive lock. Run three pairs per band in order
AB, BA, AB. Retain every attempt. Replace a pair only for mean neighbour
load above four cores or infrastructure loss.

Kill on any candidate failure, changed stop or work, memory limit violation,
unequal product set or unequal bytes against A. Compare gains and MS columns
as arrays and FITS and masks as files. With fewer than three valid pairs in
either band the timing decision stays open.

For each band compute median paired B/A for whole-command wall, CPU and
peak RSS from `result.json`, excluding staging. Require **≤0.970** on
wall or CPU in at least one band, **≤1.000** on all four wall and CPU
medians and **≤1.01** on both RSS medians. Report ranges and per-block
times. Otherwise kill. **Not decided** pending measurement.

## Result on the glacier cut (2026-12-26, post hoc), and the stop

The coordinator's stop rule for this item was set on 2026-12-26 before the cut: if the cut shows that less than half of the expansion's cost can go, stop, record the null and take the profile's top item instead.

On glacier (Windows), one 131,072-row × 1,024-channel block, median wall per block over six paired measurements, in two runs:

| Threads | NumPy (today) | Rust | Saved |
|---|---:|---:|---:|
| 1 | 0.808, 0.798 s | 0.615, 0.585 s | 24 %, 27 % |
| 16 | 0.811, 0.882 s | 0.419, 0.392 s | 48 %, 56 % |

The outputs are byte-identical: full-block hashes, 442 fixture items, four model arrays and 48 FITS and mask files.

**Verdict: null, stopped before any nash run.** The run is split on the rule: one run saved 48 % and the other 56 %. Either way, the expansion itself is far smaller than the plan assumed. The plan priced it at about 3 s per full block, from the gaps between prediction calls on nash. The cut gives 0.8 s. At 16 threads the saving is about 0.4 s per block, so about 26 s over L's 65 full blocks (0.8 % of wall) and about 4 s on UHF. That is well below the 3 % bar. The rest of those 3 s gaps is something else, which the parent profile (`20261227-lprof`) should name.

The code stays on this branch, unmerged.
