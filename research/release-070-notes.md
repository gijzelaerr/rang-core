# snelkat 0.7.0: release notes (for the tag)

Prepared 2026-12-21 on branch `release-070` from `merge-batch43` (`d2e6c617`). **The owner approved publishing on
2026-12-21, once the timings, the full check and CI are done and green.** The GitHub release body is the `## 0.7.0` section of `CHANGELOG.md` (the `release` job of
`.github/workflows/publish-pypi.yml` extracts it at the tag); this note holds the gate's status, the tag commands, the issue
moves and what is deferred.

**snelkat 0.7.0 (2026-12-21)**: `pip install snelkat==0.7.0`

## 1. Before the tag

1. **#407**: done. The table is in the CHANGELOG (nash, three pairs, `--set cuts`).
2. **Date**: 2026-12-21. If the tag slips, change it in `CHANGELOG.md` (the `## 0.7.0` heading), `docs/installation.md` ("The
   current release is") and the line above.
3. **Gate** (section 3): decided. The owner chose "Release as partial" on 2026-12-21 (relayed by the coordinator); this does
   not approve the tag.
   `fairness-430`, which holds the correction the README, docs and CHANGELOG link to, must be on main before the tag.
4. **PyPI** (owner, on pypi.org): the pending trusted publisher for the new project `snelkat`: owner `gijzelaerr`, repository
   `snelkat`, workflow `publish-pypi.yml`, environment `pypi`. On 2026-12-21 `pypi.org/pypi/snelkat/json` answered 404, so the
   first upload creates the project; the GitHub environment `pypi` exists after the rename and has no protection rules. The
   pending publisher itself cannot be checked from the repository.
5. Merge to main, one full check (`python tools/check_all.py`), and green `tests`, `docs` and `wheels` runs on that commit.

## 2. Tag and publish

The tag goes on the merged main commit. Entries another branch adds under `## Unreleased` before the merge move into
`## 0.7.0` or stay for 0.8.0.

```sh
git -C ~/Github/rang fetch origin
git -C ~/Github/rang tag -a v0.7.0 -m "snelkat 0.7.0: renamed from rang-core, spectral line, split and ingest, CARACal configurations" <merged-main-commit>
git -C ~/Github/rang push origin v0.7.0   # builds, creates the GitHub release, publishes to PyPI
gh run watch -R gijzelaerr/snelkat
```

Pushing the tag is the publish step: the workflow wants five wheels and one sdist whose version equals the tag's and
`pyproject.toml`'s, creates the GitHub release with the CHANGELOG section, then uploads to PyPI. An upload cannot be taken back.

Afterwards, each on the owner's word:

- `pip install snelkat==0.7.0` in a new environment, and the PyPI page's rendering;
- the last `rang-core` 0.7.0, a notice only: run `.github/workflows/publish-rang-core-notice.yml` by hand from main. It refuses
  until snelkat 0.7.0 is on PyPI and needs a trusted publisher on the existing PyPI project `rang-core`;
- STATE.md's "What `main` is" line, and the issue moves of section 4.

## 3. The v0.7.0 gate, as read

The roadmap's done-when ([roadmap.md](roadmap.md)), item by item. **Decision
(owner, 2026-12-21, relayed by the coordinator): v0.7.0 ships with #430 stated as a partial comparison, with no claim that
snelkat replaces CARACal; the missing rows move to v0.8.0, [#605](https://github.com/gijzelaerr/snelkat/issues/605).**
[caracal-compare-430.md](caracal-compare-430.md) gives no overall verdict.

| Done-when | Status |
| --- | --- |
| A CARACal configuration runs through snelkat against CARACal as shipped (K) and the QuartiCal stand-in (Q), frozen tolerances | **in part.** R0s (UHF selfcal and imaging cut, development): comparable with K and Q with the opt-in `single`, not with the default `dual`. R1 (full UHF chain): **not run**. R2 (full L band): ungated, 20 of 62 antennas. R3 (held-out L band): comparable with Q; arm K **dropped**, no claim about CARACal |
| Cost claim on R0 and R1 (decision D5) | R0s only, and **provisional**: Q ran a portable WSClean without AVX2 or FMA against snelkat's AVX2 build, and the Q and R rounds shared one Measurement Set ([correction](caracal-compare-430.md#correction-host-and-builds-of-the-timed-arms-2026-12-21-read-only-check-on-nash)). K's own time is unaffected; a K/R ratio uses the old R time. A fair rerun of Q and R is queued on nash (amendment 14). *Done after the release, 2026-12-21: Q/R 1.07 in wall, two quality bounds missed against the tuned Q ([result](caracal-compare-430.md#result-of-amendment-14-fair-cost-rerun-of-r0s-2026-12-21-nash-measured))* |
| Flagging compared separately (R-F) | **not run** |
| Calibrator rows against K | **not read** on any row |
| Planted-source test | failed in `dual` (B 1.0284, limit 0.02); not rerun in `single` |
| Spectral-line gate L-1 (#192) | read; closed by the owner 2026-12-16. Every row run on the ESO 137-006 cut passes, after post hoc changes to the L1 and L6 rules (section 4's additions; L6 linear last, 1e-4 to 1e-3). **Not run**: the second MS (MIGHTEE COSMOS), which the note's rule asks for, SoFiA-2 parity, injected sources, cost |
| UHF (#11), S band (#18), gate 3c (#408, #409) fixed or attributed | #408 attributed; #11 and #18 closed as accepted, rows without a cause in #530; #409 accepted, on v0.8.0 |
| The improvement backlog's first wave merged | all 24 issues of the roadmap's list and #408 are closed; #79 and #421 closed as null |
| #65 read at tier 1 | not under #65 (moved to v0.8.0); #430's R0s has tier-1 selfcal times |

### Resuming a 0.6.0 run (checked 2026-12-21)

rang-core 0.6.0 from PyPI against this branch, stage by stage on the same inputs (A1 small, glacier; one Sp round, one with
`selfcal.average_time`, two Sd rounds): flag, calibrate and apply identical on these Stokes I configurations; image identical in
pixels, ten new header cards; selfcal at most 9e-8 Jy with averaging, and up to 8e-3 Jy of 0.51 with Sd (madmax). The other changes
behind `BEHAVIOUR_CHANGES["0.7.0"]` (calibrate, apply, image, selfcal) need settings or data these runs lack and were read from the
code. Two faults kept a real 0.6.0 run from being rerun, both fixed: 0.6.0 recorded no version, so the table never applied, and
`flag.pre: []` was in the flag stage's hash, so the run was refused. A run made by `main` between #201 and this fix is refused once at
flag for the second reason (`--force flag`). Resuming two finished 0.6.0 runs now keeps flag and reruns the other four.

## 4. Issue moves (from `gh issue list`, 2026-12-21)

| # | At the tag | Move |
| --- | --- | --- |
| #600 | fixed in `merge-batch43` | close at the merge |
| #407 | harness merged; the cuts run on nash | close when the table is in; the full-size run goes to v0.8.0 |
| #430 | section 3 | shipped as partial (owner, 2026-12-21); the missing rows are #605 on v0.8.0; close or keep open for the fair cost rerun: coordinator |

## 5. Deferred (Known limitations in the CHANGELOG)

- #430's missing rows (#605); the fair cost rerun of R0s (done after the release, 2026-12-21); `single` as the default (#596); a threaded CARACal arm (branch `caracal-430-k-threaded`, inferred about
  9,400 s against 13,354 s, not run).
- Full-size timings, and the reruns on nash of G7 (GeMClean against WSClean) and L5c (CASA `gaincal`). Until then the README and
  the docs name the Windows and WSL host and do not list them under "Shown".
- Spectral line: #194, #198, #210, #539. Real-archive checks: #395, #394, #97.
- UHF and S band stay not validated. No learned stage ships.
