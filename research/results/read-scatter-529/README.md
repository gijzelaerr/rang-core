# read-scatter-529: timing the per-tile choice `RANG_READ_SCATTER=auto`

Issue #529, the follow-up to #462 (`research/results/read-scatter-462/`).
Main 570230e3 holds `auto` and `auto:<share>`, off by default. An
engineering change that must not alter results: a timing on a cut
(dev-smoke) on glacier, no claim.

## Rule (written 2026-12-15, before the run)

From #529 ("turn `auto` on by default only if `range` and `rows` stay within
noise of `off` and `rows_slice` keeps its gain"), with "noise" read as in
the #462 README: two arms differ when their warm min-max wall ranges do not
overlap. `auto` earns the default only if, for plain `auto` (share 0.5):
- `range` and `rows`: its range overlaps `off`'s;
- `rows_slice`: its range lies wholly below `off`'s (#462 measured x0.70
  with `1`);
- every run of every arm hashes the same per pattern (`identical: true`).

`auto:0.25` and `auto:0.75` only inform the choice of share. The `1` arm is
the control: it should repeat #462 (`range` about 2.35x slower). A near miss
is reported as a ratio, not passed. The #462 rule also asked for a stage
pair (`tools/dev_bench.py`) with equal hashes; this run has read patterns
only, so a pass here still owes that stage pair before the flip.

## Run (glacier, 2026-12-15)

A timing on a cut (dev-smoke), not a full-size timing. Host glacier
(Windows 11, Ryzen 7 7700X, 16 threads), one exclusive hold
(`tools/heavy_lock.py run` without `--slots`; it waited for the full check
to finish): 05:07:10-05:14:17.

- MS: the dev-smoke copy from `C:\Users\gijsm\Build\tmp\20261210-weights-par\dev-smoke.ms`
  (3,761,984,045 bytes, the manifest's total), copied to
  `D:\rang\outputs\20261215-scatter-auto-529\dev-smoke.ms` and deleted after
  the run.
- Build: worktree `scatter-auto-time-529` at main 570230e3
  (`v0.6.0-933-g570230e3`), `uv venv`, `maturin develop --release --locked`
  (317 s in a shared 8-slot / 8 GB hold).
- Command (`read_run.ps1`): `read-scatter-462/read_bench.py <ms>
  read_bench_glacier.json 3 3 off,1,auto:0.25,auto,auto:0.75`; table from
  `read-scatter-462/summarize.py`.
- Receipt: `read_bench_glacier.json` here.

### Read patterns (3 pairs x 3 warm repeats, 9 warm runs per arm, s)

| pattern | arm | wall median (min-max) | x off | user | sys |
| --- | --- | ---: | ---: | ---: | ---: |
| range | off | 1.242 (1.192-1.512) | 1 | 0.797 | 0.469 |
| range | 1 | 2.947 (2.879-5.082) | 2.37 | 1.172 | 1.938 |
| range | auto:0.25 | 1.239 (1.204-1.906) | 1.00 | 0.781 | 0.500 |
| range | auto | 1.235 (1.200-1.248) | 0.99 | 0.781 | 0.453 |
| range | auto:0.75 | 1.226 (1.192-1.324) | 0.99 | 0.734 | 0.453 |
| rows | off | 1.488 (1.463-1.715) | 1 | 0.438 | 1.078 |
| rows | 1 | 2.206 (2.158-2.848) | 1.48 | 0.297 | 1.906 |
| rows | auto:0.25 | 1.509 (1.490-1.540) | 1.01 | 0.422 | 1.109 |
| rows | auto | 1.838 (1.817-1.875) | 1.24 | 0.344 | 1.531 |
| rows | auto:0.75 | 1.922 (1.883-2.048) | 1.29 | 0.266 | 1.672 |
| rows_slice | off | 0.294 (0.286-0.304) | 1 | 0.141 | 0.156 |
| rows_slice | 1 | 0.211 (0.209-0.235) | 0.72 | 0.109 | 0.109 |
| rows_slice | auto:0.25 | 0.259 (0.258-0.279) | 0.88 | 0.141 | 0.125 |
| rows_slice | auto | 0.223 (0.221-0.235) | 0.76 | 0.078 | 0.141 |
| rows_slice | auto:0.75 | 0.220 (0.216-0.236) | 0.75 | 0.094 | 0.141 |

- Hashes: `identical: true`; every run, cold and warm, of all five arms
  gives the same SHA-256 per pattern.
- Control: `1` repeats #462 (`range` x2.37 here, x2.35 then).
- Pair 0 ran warmer-up than pairs 1-2 for several arms (`off` `range`
  1.49-1.51 s, `1` `range` 3.76-5.08 s, `auto:0.25` `range` 1.80-1.91 s);
  those runs make the upper ends of the ranges above.
- User and system seconds count in 15.6 ms ticks on Windows.

### Verdict

**Plain `auto` (share 0.5) does not earn the default.** Under the rule
written above:
- `range`: overlaps `off` (x0.99). Pass.
- `rows`: 1.817-1.875 s against `off`'s 1.463-1.715 s, no overlap, x1.24
  slower. Fail. At share 0.5 the `rows` tiles go to the direct path, as
  with `1` (x1.48), only fewer of them.
- `rows_slice`: wholly below `off` (x0.76). Pass.
- Hashes equal. Pass.

`auto:0.75` fails the same way (`rows` x1.29). `auto:0.25` meets every
condition on the numbers: `range` x1.00 and `rows` x1.01 overlap `off`,
`rows_slice` 0.258-0.279 s lies wholly below `off`'s 0.286-0.304 s, but its
gain is smaller (x0.88 against x0.72-0.76). The rule was frozen on plain
`auto`, so this is not a pass for the default; it says a share at or below
0.25 keeps `rows` off the direct path while keeping part of the slice gain.
A flip to `auto` with share 0.25 is a decision for a code thread, and
would still owe the stage pair (`tools/dev_bench.py dev-smoke`, unset and
`auto:0.25`, equal hashes) that the #462 rule asked for. No code or
default changed here.
