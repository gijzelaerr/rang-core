# df-core: Df's gauge averages in the core (#80), `skip_filled_b` (#92)

Measured 2026-12-09 on nash: `tools/dev_bench.py dev-cal`, 8 threads, each run
in its own shared 8-slot hold, nice 19, ionice -c3, nash shared with other
jobs (cut timings on a small fixture, not full-size). Arms:

- base: main 7c2ce4df (the branch's base), `venv-base`.
- branch: e8656a05, `venv-branch`.
- on: the branch with `skip_filled_b: true` on Xf and Df (D's polcal terms
  otherwise unchanged; `--set` in `measure.sh`).

Driver: [measure.sh](measure.sh), per-term walls from k-parallel's
`profile_terms.py` (the segment that ends with the term's table). Receipts:
`runs/*.bench.json`. Run directories on nash were removed after this note.

## #80: Df's gauge sums in the core

| Run | calibrate (s) | Df segment (s) | peak RSS (GB) |
| --- | ---: | ---: | ---: |
| base-1 | 1,474.2 | 287.0 | 5.47 |
| base-2 | 1,463.2 | 300.2 | 5.47 |
| branch-1 | 1,275.9 | 112.5 | 5.47 |
| branch-2 | 1,268.9 | 108.4 | 5.47 |

- Df 287-300 s -> 108-113 s (0.37-0.39 x); calibrate 1,463-1,474 s ->
  1,269-1,276 s (0.86-0.87 x). The other terms move by a few seconds
  (run-to-run spread).
- Identity: `dev_bench.compare` gives `differences: []` for branch-1 against
  base-1 and branch-2 against base-2 (every table and report of the stage, and
  the MS after it), and also base-2 against base-1 and branch-2 against
  branch-1.
- Unit tests (`tests/test_run_speed_average.py`): bit for bit NumPy's for
  finite models. A NaN or infinite model under a flag gives NaN in the same
  cells; only the NaN's sign bit may differ (the tolerance in the CHANGELOG).

## #92: `skip_filled_b` on dev-cal

[compare_92.py](compare_92.py) on branch-1 (off) against on-1 (on), output
[compare_92.json](compare_92.json); [dfdiff.py](dfdiff.py) for Df outside
the mask.

- B (1,024 channels, 252 receptors with a solution) is interpolated in **230
  channels** with the any-antenna rule: 0-64, 712-802, 905-922, 933-937,
  973-1023. 181 of them are interpolated for every receptor. Per channel,
  2 to 252 receptors are bridged. B's `fillgaps` is 0 in D's configuration,
  so all of these are channels that the apply bridges in frequency.
- K, G, B, Gsec, F, F.append, Gpol, Kcross: byte-identical (FLAG, values,
  PARAMERR, SNR, times, antennas).
- Xf: every one of the 230 channels is flagged in the on run. 106 of them
  change (6,678 parameters newly flagged); the other 124 were already flagged.
  No value changes, and nothing changes outside the 230 channels.
- Df: every one of the 230 channels is flagged in the on run (5,872 parameters
  newly flagged; 200 channels changed in all). No flag changes outside them.
  **Outside them, 146 channels (803-904, 923-932, 938-971) change in value by
  at most 1.7e-8 in |D|** (median of the non-zero changes 4.7e-10; 7,064 of
  99,918 cells unflagged in both). These are float32 rounding changes,
  not solution changes. The likely cause (inferred, not traced): Df pre-applies
  Xf with linear frequency interpolation, whose unwrapped phase now runs over
  newly flagged channels. Refant 21 in both runs; gauge fixed in both.
- The receipt's step `skip_filled_b` lists the 230 channels for Xf and Df.
- On run calibrate 1,250 s (one run).

So the solutions that change are the ones in B's interpolated channels.
The one exception is the Df rounding described above.

## Open

- Off by default as the issue proposed. Whether to turn it on in D's
  configuration, and whether the any-antenna rule (230 channels) or an
  all-antennas rule (181) is the right one, is for the coordinator. The
  UHF 3b Xf comparison against CASA on the unflagged channels (the issue's
  validation when on) is not run here.
- KCROSS's fit is not covered.
