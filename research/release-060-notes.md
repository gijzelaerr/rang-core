# rang-core 0.6.0: release notes (for the tag)

Prepared 2026-12-09 on branch `release-060` from origin/main `b51bec72`. The owner approved the tag
on 2026-12-09. The GitHub release body is the `## 0.6.0` section of `CHANGELOG.md` (the `release`
job of `.github/workflows/wheels.yml` extracts it at the tag); this note holds only the tag
commands, the issue moves and what is deferred.

**rang-core 0.6.0 (2026-12-09)**: `pip install rang-core==0.6.0`

## 1. Tag and publish

The tag goes on the merged main commit (not on the branch head, unlike 0.5.0). Entries another
session added under `## Unreleased` on main before the merge either move into `## 0.6.0` or stay
for 0.7.0; `## 0.6.0` must have no `TODO` (`grep -n TODO CHANGELOG.md`).

```sh
git -C ~/Github/rang fetch origin
# in the main checkout: merge origin/release-060, full check (python tools/check_all.py), push main,
# wait for main's tests and wheels runs to be green, then
git -C ~/Github/rang tag -a v0.6.0 -m "rang-core 0.6.0: S band runs (not validated), faster multiscale imaging, Stokes V light curves, Dask executor, MSv2 <-> MSv4" <merged-main-commit>
git -C ~/Github/rang push origin v0.6.0   # builds, creates the GitHub release, publishes to PyPI
gh run watch -R gijzelaerr/rang-core       # the wheels run of the tag
```

Pushing the tag is the publish step: `wheels.yml` checks the tag against `pyproject.toml`, creates
the GitHub release with the CHANGELOG's 0.6.0 section and uploads to PyPI (environment `pypi`).
Afterwards: STATE.md's "What `main` is" line, and the issue moves below.

## 2. Issue moves (from `gh issue list --milestone v0.6.0 --state all`, 2026-12-09)

Closed already: #9, #48, #49, #59, #64, #66, #71, #74, #75, #76, #77. Open, with the roadmap's
done-when (`research/roadmap.md`, v0.6.0 table):

| # | Done-when | At the tag | Move |
| --- | --- | --- | --- |
| #7 | scatter within 1 % or a recorded limit | recorded limit (gate3c-attrib section 11) | close |
| #15 | met 2026-11-30 (DD16) | library only | close |
| #18 | S0, S1 and the CARACal S arm read | S0, S1 read (B); CARACal S arm not run (no script) | proposed: v0.7.0, for the CARACal arm and S2-S4 |
| #11 | (v0.5.0 item) | every row read, not met; gate 4 waits for H's CARACal arm | proposed: v0.7.0 |
| #57 | reproduced and fixed, or a recorded limit | not reproduced; waits for the reporter | proposed: close as a recorded limit, or v0.7.0 while the reporter's backtrace is awaited |
| #62 | frozen and read | step 2 (TRON IV) frozen, not read | proposed: v0.7.0 |
| #70 | (not in the roadmap) | recipe on main; reopened for pull request #72 | proposed: v0.7.0 with #72 |
| #61 | owner licence decision, then measured | measured PARTIAL; licence decision open | proposed: v0.8.0 (owner decision) |
| #1 | (F8 with #64) | F8 outcome F; #64 closed | proposed: v0.8.0 with the learned stages (#44-#46), or close |

"Proposed" rows are not in the roadmap; the coordinator decides them.

## 3. Deferred (Known limitations in the CHANGELOG)

- Full-size timings (promised in 0.5.0): not measured.
- #65: flux gap diagnosed (`flux-gap-65.md`: 0.4 % calibration, 2.2-2.7 % imager annulus, cause
  open, follow-up running); tier-1 timing waits for the selfcal speed-up.
- S band: CARACal S arm, S2-S4, a second block per sub-band. UHF: H's CARACal arm (gate 4).
- Gate 3c on E2-N: a limitation; the `-multiscale-max-scales 6` rerun is not justified.
- F8 and every learned stage: nothing ships.
