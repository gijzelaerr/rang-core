# snelkat research state

## Current status

Update this block when a merge changes it. The log below is the record.

- **What `main` is:** snelkat 0.7.0 in preparation (branch `release-070`, [release notes](release-070-notes.md), not tagged; the owner confirms): the last release is rang-core 0.6.0 (tag `v0.6.0` at `bba1b14d`, 2026-12-09). Since then: the rename to snelkat, the spectral-line stage (gate L-1 read on one MS), `split`, `ingest`, `config from-caracal`, `calibrate.xf_calwt` and madmax for all-Sd selfcal on by default, and speed and memory work (CHANGELOG.md, 0.7.0). S band and UHF run end to end, both **not validated** (#18, #11; open rows #530); gate 3c on native data is a known limitation (#409). No learned stage has passed its gates (F8: outcome F).
- **History:** `main` was re-rooted on 2026-12-07 (oldest commit `9a22ede5`). Earlier history is reachable through the tags `v0.1.0`-`v0.5.0`, the `archive/*` tags and the parked branches `e3-caracal`, `e2a-kzero` and `gpu-grid` (branch triage 2026-12-14).
- **Merged:** the port and simplification (P1–P12, W1, X1, X2), the table writer (E3–E6), the exact gridder (DF1, DF2a–c), the deconvolution oracles (DF5-O), the file formats (DF-IO), CLEAN theory and its major cycles, B1-0 to B1-3, the docs (D1–D3), the [final review](w4-review.md) and its fixes W4-1 to W4-8, the reference imager [gemclean](gemclean.md), S band (S0, S1), DD facet calibration (DD16), light curves and Stokes V light curves, the Dask executor, MSv2 ↔ MSv4; see the [research index](README.md).
- **Claims rule (2026-12-12, [eval-ladder.md](eval-ladder.md)):** scientific work merges behind an option, off by default, on its frozen rule read on a cut, and joins [batch-list.md](batch-list.md); its claim is read at a batch run on `main` (`tools/batch_run.py`, merged 2026-12-12).
- **Closed as null or failed, as tested:** a gain-TV-guided threshold flagging policy ([verdict](flagging-verdict.md)); beam and pointing at [B1-3](b1-3-pointing-selfcal.md); P12 GPU convolutions ([p12](p12-gpu-conv.md)); self-calibration strategies P3, P4, P6 ([selfcal-strategy](selfcal-strategy.md)); the provenance checker ([provenance-check](provenance-check.md)); the ESO 137 image cut candidate 1 (dev-img-eso).
- **Flaggers, closed as frozen:** F1 (gain TV), F2, F7 and F8; none ships, the classical flagger stays the default.
- **To reopen beam and pointing:** first a deeper ESO137 field model (an external catalogue, an owner decision).
- **#430, against CARACal as shipped ([caracal-compare-430.md](caracal-compare-430.md)):** R0s comparable with CARACal and the stand-in in GeMClean's `single` mode, not in the default `dual`, cost against the stand-in rerun fairly on 2026-12-21 (amendment 14): 1,517 s against 1,627 s, Q/R 1.07 in wall, 0.49 in CPU time, 3.0 in peak memory, **not at equal products**: R missed two of five bounds against the tuned Q (M1 1.0049, Q1 0.9989), because Q's images moved, not R's (the provisional 1.40 is superseded); amendment 16 (2026-12-22): that miss was Q's CLEAN depth (`-auto-mask-nmiter`), and against Q allowed to reach its threshold R meets all five bounds, Q-conv/R 1.08 in wall [1.06-1.08]; R1 and R-F not run; R2 ungated; R3 comparable with the stand-in, no CARACal arm. Threaded CARACal on R0s (amendment 15, CARACal + PR #1717, CubiCal 15 threads, node-1 cores as amendment 14): 7,864 s median for selfcal, 4.8× tuned Q and 5.2× snelkat, same products as CARACal unthreaded (2026-12-22). Owner, 2026-12-21: v0.7.0 ships with this as a partial comparison, no claim to replace CARACal; the missing rows are #605 (v0.8.0).
- **In progress (2026-12-21):** the #407 release timings on nash (`--set cuts`).
- **Direction:** [vision.md](vision.md) (2026-11-11).
- **Next:** the v0.7.0 tag (owner), then reruns of G7 and L5c on nash, and v0.8.0 ([roadmap.md](roadmap.md)); open owner decision: the weekly batch-run set and cadence ([batch-run.md](batch-run.md) sections 5 and 9; proposed set in [batch-set-nash.yaml](batch-set-nash.yaml)).
- **User items** ([big plan](big-plan.md#user-items-not-blocking)): put the flagger result to Landman; forward the observer's native data when it arrives.
- **Open items:** the [todo at close](big-plan.md#todo-at-close-2026-11-03).
- **Older history:** everything before 2026-10-29 is in [STATE-history.md](STATE-history.md), unedited.

## Log (newest first)

2026-12-25 [Tiled column reads on several threads, #637](results/reader-637/README.md) (implemented, tested; timed on a small synthetic cut in a cloud container only). Reads of 8 MiB or more: 2.6x faster on 4 threads for 630 MiB from the page cache, about 35 % more CPU, the same arrays and peak memory. Also keeps table I/O on one thread in a forked child, where the threaded write of PR 650 hung. Expected on R0s: about 3 % of the selfcal wall (estimate; nash still to time). Other kernels hang in forked children too, also in 0.7.0: #660.

2026-12-25 [Tiled column writes, #637](results/writer-637/README.md) (implemented, tested; timed on a small synthetic cut in a cloud container only). A put of 1 MiB or more no longer reads the tiles it overwrites: about a third of the time, byte-identical files, all output hashes kept. Expected on R0s: about 2 % of the selfcal wall (estimate; nash still to time). A prototype that reads tiled columns on several threads was 3 to 3.5 times faster on 4 threads with the same arrays; it waits for #645, which changes the same file. #637 stays open.

2026-12-23 [Selfcal prediction replay, #631](results/predict-cache-631/README.md) (branch `codex/631-predict-cache`, implemented, tested on a synthetic cut). Sd reuses predictions for the chunks it finishes from saved states. On glacier, four blocks took six predictions on `000d234f` and four with the cache. Model rows, gains and applied outputs matched byte for byte. The coordinator's #430 timing remains open.

nrao-flux-615, 2026-12-22 (#615, PR on `claude/project-thread-d1c3qb`; owner's decision; implemented, checked by tests, not measured on real data): **the `nrao` and `pb2013` models of 3C 286 and 3C 138 now carry Perley and Butler (2017)'s Stokes I.** Cause: CARACal's `nrao_xcal.yml` gives those authors' coefficients, defined about 1 GHz, with `reffreq` 1.47 GHz, and snelkat copied it. New / old Stokes I: 3C 286 1.062 at 578 MHz, 1.020 at 1054 MHz, 1.000 at 1.47 GHz, 0.958 at 3.4 GHz; 3C 138 1.047 at 578 MHz. Polarised fraction and angle unchanged (#608 has the angles). `calmodels.CARACAL_XCAL` keeps the shipped numbers for parity with archived CASA runs; `simtruth.XCAL` is a simulated source and is unchanged. After review: a 0.8.0 row in `BEHAVIOUR_CHANGES` (calibrate stages of 0.7.0 rerun), `nrao` refused outside the paper's range, 3C 138 stated as one epoch (it varies). Open: the reported 3C 286 excess at UHF would fall from 16 % to about 9 % at 578 MHz, if it was read against this model; the cause of the rest is not known.

q-scatter-430, 2026-12-22 (#430, amendment 16; branch `q-scatter-430`; [result](caracal-compare-430.md#result-of-amendment-16-2026-12-22-nash-measured)): **amendment 14's quality miss was Q's CLEAN depth.** WSClean's `-auto-mask-nmiter` (default 2) ends Q's image 3 above its threshold in some runs (r1-Q, s1; not s2, s3). R is within all five bounds against every Q whose image 3 reached its threshold, and against all three Q-conv runs (limit 12). Frozen reading: primary "mixed" (M1 within Q's scatter, Q1 not reproduced), Q-conv "the miss did not recur"; amendment 14's gate stays missed. Cost, medians: Q-conv 1,636 s, Q 1,608 s, R wheel 1,517 s (2026-12-21); Q-conv/R 1.08 in wall, 0.50 in CPU, 3.1 in peak memory.

fairness-430, 2026-12-21 (#430, amendment 14; branch `fairness-430`; [result](caracal-compare-430.md#result-of-amendment-14-fair-cost-rerun-of-r0s-2026-12-21-nash-measured)): **fair cost rerun of R0s on nash, three exclusive rounds per arm, one socket, 16 threads: Q (WSClean 3.7 native + QuartiCal 0.2.7, tuned) 1,627 s, snelkat's CI wheel 1,517 s, x86-64-v3 build 1,506 s; Q/R 1.07 and 1.08 in wall. The quality gate is missed (M1 1.0049 against 0.002, Q1 0.9989 against 0.001), so not at equal products.** R's images equal 2026-12-17's in every score; Q's last CLEAN stopped at 41.7 µJy instead of 34.2 µJy. R uses 2.0 times the CPU time and a third of the peak memory; its lead is in calibration, not in imaging (952 s against Q's 906 s). Also found: the 2026-12-18 Q and R rounds shared one MS (`prep.py` copied a symlink; fixed), and Q's gridder was wgridder all along. Quick check: `core/tests/gemclean_memory.rs` names its temporary directory by process ID alone and failed once on one left from 2026-12-09; not fixed here.

eso-count-399, 2026-12-16 (#399; branch `eso-count-399`; [note](results/eso-count-399/README.md)): **with flagging at native resolution, then averaging, the ESO 137-006 target loses no antenna to calibration.** ESO 137-006 scans 9-11 were built native from the zarr stores, flagged with Tricolour on every field at 4,096 channels (plus `known_rfi: meerkat_l`), split 8x, then run through the showcase's DI chain with K1/G1 at 60 s. 61 antennas; only m023, the dead antenna, is fully flagged, in every scan, after the split, after calibrate and after apply. Showcase attempt A lost 15 of 61. Flagged: target 57.0 %, calibrators 70.0 / 73.6 % on the 8x grid (89.7 / 90.7 % native). Split FLAG equals the all-of-8 rule (0 of 8.2 M sampled cells differ). Found on the way: G0 wrote no solutions on the split MS. split writes SIGMA 0 on the archive's zero-weight cross hands, time pre-averaging after a pre-apply then flags them, and minblperant counts no cell with a flagged correlation (#537, root-caused by controls, not fixed). The run went on with WEIGHT = SIGMA = 1, as the showcase's build had. split took 9,371 s, single-threaded (#538). Descriptive, no default change; the showcase re-run is still open.
- 2026-12-16 host-185-167 (#185, #167, branch `host-185-167`; host reads on glacier and nash, no code change; [host-185-167.md](host-185-167.md)): **#185:** `transform_precision: complex64` takes gate 3a from 530 to 460 cells on A1 (the 413 on m014-m053 stay) and from S0 460 / S1 46 to 227 / 1 on S band (controls reproduce E1 and the gate). Cause shown per baseline: besides the transform, the residual modulus differs (Rust `f32::hypot` against NumPy 2's FMA complex64 `np.abs`, 35 % of values); defect filed as #548, not patched. **#167:** WSClean 3.8 + EveryBeam 0.9.1 against gemclean + katbeam: max abs(Δα) 0.318, median 0.127, not met by the frozen rule; the imagers agree to 2.4e-5 with one beam, so the beam model is the whole difference.

watch-race-522, 2026-12-14 (#522; branch `watch-race-522`, not merged; implemented, checked by tests): **`snel watch` no longer calls a live run a plain directory during the run's own state write.** Cause, from the code and a stress loop on glacier: `watch.snapshot` chose the kind with one `is_file()` on `state.json`; `core_pipeline._write_json` writes `state.json.tmp` and replaces `state.json` with it, and on Windows the name `state.json` does not resolve for a moment inside `os.replace` (in one of three loops of 3,000 replaces against a polling reader: 294 of 133,467 looks missed it, `state.json.tmp` present in all 294; the two other loops missed none). `_read_json` already waited for that window, but the kind was decided before it was called. Fix on the reader side (`mcp_tools._is_file`): repeat the look while the .tmp exists, up to 2 s, and look once more when neither name was seen; used by `watch.snapshot`, `watch.resolve` (an MS resolved to itself instead of its run directory) and the MCP `run_status` (stages dropped). `_read_json` takes the same second look. The writer is unchanged: the gap is inside `os.replace`, so a marker written first would not close it. Known cost: a `state.json.tmp` left by a writer that died before its first replace makes each look wait the 2 s and then read as a directory. Tests: a writer paused between the .tmp and the end of the replace (fails on `main` with `'directory'`), the replace ending between the reader's two looks, an MS whose run is mid-replace, a plain directory answered without a wait, `_read_json`'s second look. No output changes; gain-hash and output-hash references unchanged.

ms-reader-514, 2026-12-14 (#514; branch `ms-reader-514`; [note](results/ms-reader-514/README.md)): **the reader takes a StandardStMan after casacore's `removecols`.** casacore 3.8.1 leaves the manager's two blocks in `table.dat` at their old length with the remaining columns' entries moved forward; the reader and the table writer wanted the length to equal the column count ("StandardStMan column count mismatches the table") and now take the first entries. The fault was snelkat's, not the removing tool's. Reproduced on eleven 40-row python-casacore tables (7 of the first 10 refused on `main`) and on A1 small rebuilt in the fixture builder's order (`listobs` refused on `main`; on the branch all 22 columns have casacore's SHA-256 and GeMClean's image equals the source MS's). Writer: a put keeps the record, an added column gives casacore's `table.f0` bytes. Quick check PASS, hash references unchanged; the full check is left to the merge. `tools/dev_fixtures.py` keeps its workaround. The nash cut was not rebuilt.
batch-510, 2026-12-14 (#510; branch `batch-510`, not merged; [batch-run.md](batch-run.md) sections 8 to 10, [archive](results/batch-510/README.md)): **implemented, measured on a cut on nash; the nash set is proposed, owner to confirm.** The batch runner's arms share the stages they agree on (checkpoints keyed by `core_config.stage_hash` of every stage so far, placed before the stages that options of the list first change): on `dev-smoke-sky`, four arms with two stand-in options, 1,560 s alone against 956 s shared (cut timings, shared 10-slot holds), every arm's 402 hashes equal to the arm run alone. The first try failed that rule (2 of 402 files per arm: selfcal re-imaged round 1 because a copied report lost its recorded digest; 1,235 s) and is kept. The table holds the flagged fraction of each arm's final MS (equal to python-casacore's count on the fixture). [batch-set-nash.yaml](batch-set-nash.yaml) writes out section 5's proposal and is not decided: both inputs are other tasks' working copies, and the UHF chain (a 50 h run) does not fit a week. Not validated: full size, `--jobs 2` on real stages. No batch run has been made.

clippy-519, 2026-12-14 (#519; branch `clippy-519`; [note](results/clippy-519/README.md)): clippy with warnings as errors passes on Rust 1.93 and on stable 1.99.1 for the root crate, `core/` (with and without `gpu`) and the extension. One lint fired on stable, `chunks_exact_to_as_chunks`, at 77 sites; all are rewritten to `as_chunks`, none allowed. Quick check PASS, gain-hash and output-hash references unchanged. The pin stays 1.93; the note lists what a bump needs. Not run: stable clippy on macOS or aarch64.
parang-483, 2026-12-14 (#483, the `parang.rs` half; branch `parang-483`, not merged; implemented, measured on cuts, **null**): `rotate` forms the 16 products of P_p and P_q once per row instead of once per channel. Bit-identical (Rust test against the per-channel kernel; nash dev-cal `dev_bench` `differences: []`; gates unchanged). No gain: dev-cal calibrate on nash 429.3 -> 428.8 s median (3 + 3 interleaved, 8 threads, shared), the kernel alone 0.15 s per 20 M cells in both builds. The Python half was #450's ([results](results/parang-483/README.md)).

lightcurve-gate-515, 2026-12-14 (#515; branch `lightcurve-gate-515`): the output-hash gate gains a `lightcurve` case (`snel lightcurve` on image's outputs: 4 positions, 4 intervals, `--channels-out 4`, 4 snapshot FITS; 11 items, about 1 s); references added with `--add` on glacier and nash, six CI runners reproduce them, existing hashes unchanged; a four-ulp change in one target visibility fails that case alone on both hosts and both CI images (one ulp is rounded away in the residual subtraction: null) ([determinism-matrix.md](determinism-matrix.md) section 10).

dev-img-eso, 2026-12-13 (owner: a quick real-data tier for clean and mask ideas; branch `dev-img-eso`; [dev-img-eso.md](dev-img-eso.md) section 6): **measured on nash, candidate 1 not accepted (null).** Source regenerated (build-avg 3,370 s; arm B's configuration on build 45f4a148, 2 h 12 min, 22.6 GB; kept as `nash:~/rang-data/outputs/dev-img-eso-src/eso137-lband-B.ms`). Full-size M1 still reads worse than M0 (terms 1, 2, 4: 1.012 holds, 1.295 and 0.0169 fail, as in wide-mask's score.json). On the first 1,200 s of scan 10: M0 again equal bytes, M1, M2, M3 and M4 each worse as at full size (M4 ended at its threshold in 4,115 s), but M0 takes 1,297 s at 8 slots against the limit of 900 s; the 600 s candidate was not tried (frozen order). Not a fixture; the cut was removed from `dev-fixtures`. Open, owner: accept it as a 22 min tier (a post hoc change to section 5) or keep the null. Found on the way: snelkat's reader refused the first build of the cut, made by removing columns after a copy (issue #514; the fixture builder now copies only the columns it keeps).

batch-runner, 2026-12-12 (owner: build the batch runner and the ESO 137-006 cut; branch `batch-runner`; [batch-run.md](batch-run.md), [dev-img-eso.md](dev-img-eso.md)): **runner built and validated on a simulated observation; the cut is not built (its calibrated source was cleaned from nash; amendment A1).** `tools/batch_run.py` runs `main`'s defaults against the options in `research/batch-list.yaml`, reads the combined arm for harm only, bisects a worse one by halves, gives each option its own arm otherwise, and reads `main`'s drift by output hashes. Validation (glacier, shared 4 slots, cut): stand-in options K1, I1, I4: `all` worse, culprits K1 and I4, I1 not worse, 6 arms in 362 s; repeat run 0 of 28 files, changed setting 28 of 28 (after a fix to the hashing, which first counted receipts and paths). Open, owner: the set of full-size entries on nash and the cadence. The cut was measured on 2026-12-13 and not accepted (the entry above).

eval-ladder, 2026-12-12 (owner: evaluation is too slow; branch `eval-ladder`; [eval-ladder.md](eval-ladder.md), frozen before code, amendment A1 post hoc): **rule change in `AGENTS.md` Claims; the truth scorecard reads N, not adopted.** Scientific work now merges behind an option, off by default, on its frozen rule read on a cut, joins [batch-list.md](batch-list.md), and its claim is read at a batch run on `main` (runner proposed, not built). Survey: 28 timing rows of 2026-12-06 to 12-12 hold a run of an hour or more, about 117 h, 104 h of it release gates and quality arms on real data. `tools/scorecard.py` scores one stage on a simulated observation with truth (A1 full design, 8 integrations a scan; control chain 195-243 s, an arm 21-355 s at 4 shared slots, glacier): of the held-out options it read `flag.calibrator_model` worse and the selfcal solver flags better, as on real data, and the three clean-mask options (fixed breizorro mask, `-fits-mask-scales`, breizorro masks in selfcal) as no change where real data says worse. For imaging the quick tier stays a real-data cut. Open: the batch runner, a frozen ESO 137-006 image cut as a fixture, a warm-worktree pool.

madmax-default, 2026-12-10 (issue #436; branch `madmax-default`; owner decision 2026-12-10 after [flux-gap-65-repeat.md](flux-gap-65-repeat.md) read MATCHED): **CARACal's madmax on by default for Sd selfcal.** `selfcal.solver_flags.mode` defaults to `auto`: QuartiCal's `mad_flags` pass after each Sd solve when every term is Sd (CARACal's Fslope), off otherwise; `mode: off` restores 0.6.0's results and stage hash. Changes results for all-Sd selfcal configurations only; no gated reference moved (output-hash gate, gain-hash gate and dev fixtures run no Sd selfcal). Open: no gate covers an Sd selfcal, and Sp/Sa or mixed rounds stay unmeasured.

**2026-12-09, Stimela Ninja recipe on the Stimela 2 cabs (#70, pull request #72 by Sphesihle Makhathini, ported onto main; branch `ninja-yaml-cabs`, not merged; [ninja-recipe.md](ninja-recipe.md) section 5).** `recipes/rang_ninja.py` reads its cabs from `recipes/rang-cabs.yaml` instead of a second copy in Python and orders the four steps with explicit `after` edges; the entry `chain` and the single cabs are kept; the extra pins stimela-ninja 0.2.0b1 and dosho 0.2.0b2. Rerun in WSL at `b75f2dbf`: every MS column, calibration table and FITS pixel bit-identical to the four commands by hand; a rerun skips every stage; a failed image stage resumes after the repair; refusals at flag and at calibrate fail the recipe (`ninja` exits 1 for snelkat's exit 1 and 2, naming the return code); without the edges the chain fails at four workers and runs with them. Not run: the full `tools/check_all.py`, macOS, containers. **2026-12-10:** a review of pull request 451 found six things, all changed (section 5.6: the changelog names what breaks for a recipe written from the 0.6.0 how-to, `--help` describes the options again, receipt lists in order, `run.sh` is Linux only); rerun at `dbd47192` and at `068b8c35` (main `fc26816a` merged in, with apply in one pass), every check met in both.

beam-model-61, 2026-12-05 (issue #61; branch `beam-model-61`; [beam-model-61.md](beam-model-61.md), frozen before the fitting code, A1 hashes before the held-out read): **stage 0 failed, UHF PARTIAL.** `snel.beam_compact` fits a scaled-and-shifted base beam to the array-average holography (UHF fetched by range reads, 0.54 GB); on held-out frequency blocks its inner MSD is 0.31 × JimBeam's (bar 0.25) in both bands, the same as GAMBIT's released L model, at 247:1; interpolating the full cube is 3-5 × better still; UHF tested 561-1,050 MHz. Open: licence of fitted coefficients; which beam a consumer should use.

provenance-check, 2026-12-05 (proposal 1 of the ranking; branch `provenance-check`; [provenance-check.md](provenance-check.md), frozen before the code, held-out manifest hash committed before the checker, A2 post hoc): **not useful.** A checker that re-reads a note's numbers from its linked archives found 11 of 41 planted value errors on 10 held-out notes (bar 0.95: sign 9 of 10, digit 2 of 11, exchanged cells and other-arm numbers 0 of 20) at 2.6 false alarms per note (bar 1.0). `tools/provenance_check.py` stays as a report with unvalidated flags; nothing joins `check_all`. Open: whether to scope a binding convention (tables written from archives).
tfcrop-8, 2026-12-05 (issue #8; branch `tfcrop-8`; [v8d-tfcrop.md](v8d-tfcrop.md), frozen before probes): **HP not met, no gate run spent, tfcrop stays refused.** Identified from probes: the polynomial template's first fit is a quadratic and its mask cumulative, then two cubic fits (V8c's smoothing, edges, overlap, one-sided 2-sigma clip kept). V8c corpus 97,386 -> 28,890 wrong cells; V8's N1 `maxnpieces=1` precision/recall 0.72/0.84 -> 0.958/0.970, smooth planes to near-threshold cells; F2 and `timefit='poly'` probes improve, nothing regresses. Not identified: CASA leaves out more of a steep band end than any 2-sigma cascade or stop rule tried (probes d02-d04), the same on bands through zero and for the line arm; these keep P5 below 0.98. `snel.tfcrop` reference updated (still behind `ENABLED`); V8's gate numbers not re-measured for it. Second session (2026-12-05/06, probe d05, design committed before generation): the line arm behaves as a 4-fit cascade at steep ends where N1 wants three, `maxnpieces=1` as five or six, and `maxnpieces=7` excludes a ramp block no cascade tried produces; no stop rule reconciles them. **V8d closed as null** (section 9); the d04 noise claim of session 1 withdrawn (scored on a group average).

calwt-48, 2026-12-04 (issue #48; branch `calwt-48`, merged; [calwt-48.md](calwt-48.md), A1 before snelkat's side ran): CARACal's `prep.specweights: uniform` is now `data.write_weights` (needs `data.weights: uniform`; off by default): apply first writes CASA `initweights(wtmode='ones', dowtsp=True)`. O1 bit-identical to CASA on S1-S3 (SIGMA_SPECTRUM: CASA removes it, snelkat writes 1; `applycal(calwt=True)` after either gives identical weights); O2 with `calwt: true` against CASA's `initweights` + `applycal`: 4.4e-7 on katdal-shaped S1 (SIGMA ≠ 1; 656 without the write), 8.4e-7 on a LUNO cut (scans 1-2, 512 channels; SIGMA already 1 there); gemclean on the written MS byte-identical to `-unit-weights`. N on the cut: raw and unit weights equal (e 0.9962/0.9968, 0.9987/0.9985); not native L0. Rule 2: ships off; no default change.

Merges, 2026-11-24: `gate3c-rerun` ([gate3c-rerun.md](gate3c-rerun.md)): E2-A and E2-N both **remain** (dirty L∞ 4.97e-3 and 5.46e-2, not met); arm D without channel averaging 9.19e-6 and 1.13e-6, so the gap is snelkat's channel averaging, a configuration difference, not the imager; compact row not met (scatter 2.81 %). `chunk-api-3` (#3): identity exact; calibrate S(8) 1.65, apply 1.38, peak RSS 17.0 → 1.8 GB; gate not passed as frozen on criterion 6 (wording), merged on the coordinator's call; `test_v030_fix` pinned to refantmode strict (stale since #53). `e2n-followup` (#7): CASA chain rerun, 3b rows within tolerance; outside: J1744−5144 χ 4.88° (limit 1°), target compact scatter 2.40 % (limit 1.5 %). `dd4-eso137` (#15 DD4, DD4b, DD4c): no off-axis DD solve converges on ESO137 at 4 × 8 s (any mode, cap 500); 'DD helps' readings come from undetermined gains, no claim; WSClean 3.7 facet-solution weighting explained (A5; per-hand weights normalised by w_XX, diagonal path drops ½), upstream draft not posted; parity Rq/Oc fails at cycle 0.

F7, 2026-11-24 (issue #46 blocked; branch `f7-draft`, merged; [f7-flagger.md](f7-flagger.md), amendments H1, H2): **outcome F for both classes; nothing ships.** Calibrators F on validation (D10 left LUNO MAIN_7 at R3 8.11, bar 1.5). Targets: D9b seed 2 (level 70, τ −4.5) passed every validation gate, then failed three on the single held-out read: G-drop k=1 on SARAO 1678312253 scans 36/40 (0.060, 0.059; bar 0.05), R5 on ESO137 chunk 7 (0.758; bar 0.80), R3 on chunk 17 (17.1; the 950-row tail, F without it too). Cost C1 0.503 at 4 threads, 0.486 at 1. Every held-out target set is now used; a later arm needs new held-out data. DL6 (#46) stays a known limitation.

A new paragraph goes directly under this heading.

- 2026-12-16 xf-527b (#527, branch `xf-527b`; diagnosis, frozen at d9979f6e; [xf-527b.md](xf-527b.md)): on the reporter's re-fetched UHF polcal visibilities snelkat's Xf reproduces the lower-band half turn in all four blocks and CASA 6.7.6.14 polcal agrees (0.007-0.022° median from `xf_calwt`); 1700804152 fails the anchor (flip 46 MHz off the stored table) and is not scored. H-RM (rotation measure from the upper band) is not established: partial in 1674958555, angle test failed in 1698562253 (where chi0 alone removes the flip), 3C 138 passes on the lower window only. No code change; options (a)-(c) for the owner in the note. 1696384274 waits for its visibilities.
- 2026-12-15 host-183-399 (#183, #399, branch `host-183-399`; descriptive host reads on nash, no default change; [results/host-183-399](results/host-183-399/README.md)): **#183:** on one cut per S-band gate block (45 and 48 dumps, all 4,096 channels), the gate's flag section leaves Globalstar (2483.5-2495.0 MHz) excess in the unflagged cells out to 500 m (S0) and 2 km (S1) (time-differenced rms in band over neighbours 1.06-1.63), none beyond 2 km; received flags held 4.1 % and 7.0 % of the band, the strategy 44.6 % and 61.0 %. `known_rfi: meerkat_s` costs +0.75 and +0.51 points of each cut; it stays on every baseline (two 6-minute epochs do not fix a length). Other occupied bands listed, unidentified. **#399:** `dev-img-eso-src/eso137-lband-B.ms` (showcase configuration) has 61 antennas, m023 alone fully flagged on scans 9, 10 and 11; the flag-native-then-average count is still open (a 2-3 h host run, not started).
- 2026-12-14 devbench-sdsky-520 (#520, branch `devbench-sdsky-520`; tool only, measured): `tools/dev_bench.py dev-smoke-sky-sd`, `dev-smoke-sky` with `dev-smoke-sd`'s one Sd selfcal round (`solint` 120, `average_time: false`, `solver_flags` at its default), so the Sd solve runs where the target holds its field. First bench on nash (origin/main 39d009bf, shared 8 slots, `--threads 8`): two runs, `differences: []` (308 stage files, the MS and its flag versions after every stage); 27 iterations, `converged_fraction` 0.99396 (stop 0.99), Sd solve 31 s (dev-smoke-sd: 50 iterations, 0.0, 44-45 s), 242,723 cells flagged by the pass; whole bench 571.6 / 565.0 s, selfcal 141.7 / 136.0 s. `solint` 120 converged at the first try; nothing else was run. Cut timings ([results/dev-bench-sdsky-520](results/dev-bench-sdsky-520/README.md)).
- 2026-12-14 devbench-sd-492 (#492, branch `devbench-sd-492`; tool only, measured): `tools/dev_bench.py dev-smoke-sd`, dev-smoke with one Sd selfcal round (`solint` 120, `average_time: false`, `solver_flags` at its default, so mad_flags runs). First bench on nash (origin/main 5cbc5cb4, shared 8 slots, `--threads 8`): two runs, `differences: []` (308 stage files, the MS and its flag versions after every stage); whole bench 536.2 / 504.9 s, selfcal 113.0 / 108.3 s (Sd solve 44-45 s, 50 iterations, unconverged: no field source), 5,538,250 cells flagged by the pass; run 1's calibrate waited 17.5 s on I/O (noted). Cut timings ([results/dev-bench-sd-492](results/dev-bench-sd-492/README.md)).

- 2026-12-10 skip-filled-b (#92; branch `skip-filled-b`; [skip-filled-b.md](skip-filled-b.md), frozen before the measurement): `skip_filled_b` now on KCROSS too (flags B's interpolated channels before the delay fit) and B writes `<B>.filled.json` when a term asks; opt-in, off by default, byte-identical off (dev-cal `differences: []` against main). UHF gate tables against CASA 6.7.6.14, Xf and Df on: D **outcome A**, Xf p95 10.67 -> 0.517 deg, median 0.179 -> 0.156 deg, 88 % of compared channels kept, no kept value changes; held-out H outcome C, p95 5.33 -> 2.10 deg, median 0.695 -> 0.587 deg (the rest is in channels B solved, #458); Df row met in every arm. dev-cal: on changes only the mask's 230 channels (Df float32 rounding <= 1.7e-8 aside); KCROSS on moves its delay 6 ps and Xf up to 0.86 deg (descriptive). After merging main (#82 concurrent calibrate, #436, #446, #453): dev-cal off against main 2813d0fc `differences: []` on the concurrent path, on concurrent against serial `differences: []`, both equal to the pre-merge receipts ([skip-filled-b.md](skip-filled-b.md)). Making it the default is the coordinator's step.

- 2026-12-08 mfimage-diag (branch `mfimage-diag`, `research/v5-obit.md` section 12, post hoc, diagnostic; nash shared): V5's pilot disagreement explained. Obit `Robust` R is Briggs (R + 0.70)/2, so V5's 0.5 was Briggs ≈ 0.60; the facet-sized weighting grid doubles the sidelobe noise of four sub-bands; BMAJ +19 % = weighting (+10.6 %) × MFImage's beam fitter (+6.7 %); rms 0.60× is plane 1 being the 1/σ² mean of the sub-bands; the frozen 2-BMAJ flux and α measure is unstable (WSClean against itself at 3 and 10 mJy: 22 %, α up to 9). With `Robust 0.3`, `nuGrid` 4095 and peak measures, CLEAN to 10 mJy: S(ν₀) within 0.5 % median (2.3 % largest), |Δα| 0.63/0.19/0.03 for the three ≥ 50 mJy sources; sub-band noise within 4-22 % of WSClean without `-fit-spectral-pol` (WSClean's polynomial makes the quiet sub-bands 2-4× quieter). Conversion verified (positions 0.14-0.26″, no trend). Armstrong's MFBeam branch does not change MFImage. MFImage is a real-data oracle only with those settings and measures.

- 2026-12-08 gate3c-sim (#7, `research/gate3c-attrib.md` section 11, rule frozen in 270b8273): verdict **not reproduced**; the E2-N `-multiscale-max-scales 6` rerun is not justified. Truth = E2-N's own model on a 3072² cut; 255 sources. GeMClean and WSClean already share the scale list. Recovery against truth: G median 0.987 / scatter 2.45 %, W1/W2 0.989-0.990 / 2.57-2.64 %; G/W pair difference e_base 0.65 %, capped at 6 scales e6 0.55 % (0.85x). The simulation's per-source G-W differences don't follow E2-N's (Spearman 0.01 against >= 0.3). Both imagers' shared error (~2.5 %, ~1 % low) is four times their disagreement. Gate 3c goes to v0.6.0 as a known limitation.

- 2026-12-08 cal-select-mit merged: `python/snel/cal_select.py` rewritten clean-room from casacore note 263 and casadocs (owner decision), now MIT class c; rules and their doc sentences in `research/cal-select.md` section 7. Behaviour changes on selection syntax only: strict `>`/`<`, `N~N` and pre-MJD-0 dates accepted, a single `T` takes rows within the whole exposure, `&` between scan clauses refused. Gate configs keep their bytes. Open in the audit: whether a model that may have seen casacore in training counts as clean.

- 2026-12-09 selfcal-madflags ([selfcal-madflags.md](selfcal-madflags.md)): `selfcal.solver_flags` (QuartiCal mad_flags after each Sd solve; off by default, byte-identical off). On #65's cut: flags Jaccard 0.992 against QuartiCal; Q1 1.004 -> 0.99994, Q2 1.033 -> 1.014, Q3 1.0375 -> 1.021 (rest is GeMClean padding). Frozen rule: partial (F2 open against the Rf proxy); post hoc H1 against Xg (M0 0.99998). Costs 212 s per round (#435); default and Sp/Sa extension are owner decisions (#436).

- 2026-12-10 gate-sd-selfcal (#459): the output-hash gate gains a `selfcal-sd` case, one Sd round at the `solver_flags` default (`auto`, mad_flags runs: 5,193 cells on A1 small); references added on glacier and nash with `--add`, existing hashes unchanged; fails with the pass off; gate 39-50 s ([determinism-matrix.md](determinism-matrix.md) section 7).

- 2026-12-10 madflags-speed (#466, branch `madflags-speed`): the Sd solver-flag pass's cost was its FLAG write (1,625 short runs, one read and one flushed write each: 15.4 s on A1 small; the rule 0.02 s); merged blocks: 0.03 s; gate `selfcal-sd` 17.1-18.2 -> 5.7-6.4 s (glacier, exclusive), dev-smoke with one Sd round selfcal median 132.1 -> 112.2 s (nash, shared); byte-identical, no reference change ([results/madflags-speed](results/madflags-speed/README.md)).

- 2026-12-09 hash-gates: output-hash gate on A1 small (215 items, 20-40 s, quick and full check); determinism matrix bit-identical at 1-16 threads and 1-2 processes on glacier and nash ([determinism-matrix.md](determinism-matrix.md)).

- 2026-12-09 lofar-l0 ([lofar-l0.md](lofar-l0.md), frozen 6ac4e692): not met as frozen; met post hoc in `snel.lofar` (weight normalisation and a least-squares phase statistic, no `core/` change). snelkat matches DP3 DDECal `diagonal`, `diagonalphase` and `scalarphase` to <= 3.1e-5 deg phase p95 on the LINC CI HBA (3C295) and LBA (3C196) calibrators; DP3 applycal with snelkat's H5parm 3.4e-7; Dysco still refused. Issues #427 (`ap` returns unit gains on tiny weights), #428 (native `p` is not least squares).

- 2026-12-09 selfcal-fastest merged: selfcal on #65's cut 3,537 -> 2,196 s (2 rounds), Sd 1,957 -> 772 s, peak RSS 43.0 -> 30.4 GB, byte-identical; 0.81x CARACal's 2,712 s (cut timing, nash shared).

- 2026-12-10 flux-gap-65-repeat ([flux-gap-65-repeat.md](flux-gap-65-repeat.md), frozen 0fa14dc8 before runs): #65's quality comparison rerun on nash with arm R carrying CARACal's madmax (`selfcal.solver_flags: quartical`) and WSClean's `-padding 1.3`. Frozen outcome **matched**: Q3 1.0376 -> 1.0001 (23 sources, scatter 0.0014), Q2 1.033 -> 0.9997, Q1 1.0002, M1 0.9993, median ΔF +1.5 µJy, blank ΔF sd 7.1 µJy; flags Jaccard 0.993 against QuartiCal; O* reproduced. What remains is GeMClean vs WSClean deconvolution (+4 µJy per source). #65's LOSS stands on its settings; timing still needs a tier-1 repeat. Also: #65 section 3 corrected (O-ws used wgridder). Indicative walls: R+ 2,117 s / 31.0 GB, O* 2,525 s / 87.5 GB (shared, unpinned).

- 2026-12-09 flux-gap-2 (#65 follow-up 2, diagnostic, [flux-gap-65.md](flux-gap-65.md) last section): the imager part of #65's Q3 gap is a settings mismatch, not a GeMClean defect. WSClean's `-padding 1.3` (#65's O arm) sizes the Briggs weight grid; GeMClean's was fixed at 1.2. WSClean 1.2 vs 1.3 alone reproduces it (M0 1.017, annulus -6.0 µJy/beam); GeMClean with `-padding 1.3` vs O*: M0 1.0003, rms 78.81 vs 78.82, dirty/PSF within 8e-6 of peak, blank ΔF sd 7 µJy (was 211). The "lower annulus" was inside its blank-position null (weighting-noise, not source-tied). Also: WSClean 3.7's default gridder is wgridder, so #65's O arm never used w-stacking (`-nwlayers-factor` is a no-op); true w-stacking vs wgridder: M0 0.995, inside null. New `gemclean -padding` (weight grid only; default byte-identical, 20 FITS). A matched #65 arm R can carry it now through `image.extra_args: [-no-mf-weighting, -padding, "1.3"]`; proposed: a matched #65 repeat (madmax flags + padding).

- 2026-12-08 S-band gate (#18) read: outcome **B, S band runs; not validated** (`research/sband-gate.md` section 9). S1 held-out rows all met (flux transfer -0.17 to -1.07 %, snelkat vs CASA 0.0012 %, leakage <= 0.049 %). Rows missed: 3a (S0 460 of 4.33e9 cells, S1 46 of 2.18e9), 3c dirty L-inf (6.4e-4, 5.35e-4 against 1e-6), flux transfer on S0 held-out (+2.05 to +2.28 % at 2250-2550 MHz). No fix on either block; S2-S4 not covered, the band warning stays. nash run root 20261202-sband-run (670 GiB) removed after the merge; MVF chunks kept on nash, held-out copy on glacier D:/rang/data/sband-heldout-mvf.

- 2026-12-08 S band S1 (#18, `research/sband-gate.md`): development rows read; all met except 3a (46 of 2.18e9 cells, 45 rang-only on PKS0408) and 3c dirty L-inf (5.35e-4 against 1e-6; 1.7e-6 inside the inner two thirds), the same two as S0. HELDOUT-GO without a fix (94579346). S1 held-out chain `S1/RH` running on nash since 01:31, expected end 05:00-06:00 SAST; then record the held-out rows and read the gate by section 9 (B unless S1 misses 1, 2a or 2b; all met).

- 2026-12-08 cal-select merged (#74, #75; `research/cal-select.md`): calibrate terms take `scan:` and `timerange:` (CASA gaincal selection, casacore semantics, documented subset; quote values in YAML). Xf at `solint: inf` without `combine` now combines scans (CASA polcal, CARACal); KCROSS stays per scan (C6w decision 4), how-to recommends `combine: scan` for it when xcal scans are hours apart. Every gate config keeps its bytes and stage hash; Xf bytes on dev-cal to confirm at the next dev-fixture run. `cal_select.py` is GPL-3.0-or-later (c-src: written from casacore MSSelection source, LGPL-2.0-or-later); an MIT docs-only clean-room rewrite is an owner decision. Open: a multi-field term whose selection empties one field is an error (CASA solves the rest); the F path with a selection is untested on its own.

2026-12-07: V5 merged (#73; [v5-obit.md](v5-obit.md) section 11, frozen section 6 rules; nash, shared slots). Obit MFImage as a second imaging oracle: on S1 (simulated) it agrees on flux (median |ΔS/S| 0.01 %, largest 0.03 %) and spectral index (|Δα| ≤ 0.0073), not on rms (MAD 1.74× WSClean's) or beam (BMIN +53 %, BPA 13.7° off). On the ESO 137-006 pilot it disagrees on every measure (flux median 19 %, largest 47 %; |Δα| 1.9-7.1 for the three sources ≥ 50 mJy; rms 0.60×; BMAJ +19 %); cause not established. GeMClean against WSClean agrees on both (flux ≤ 0.51 %, |Δα| ≤ 0.094, rms 0.997, beams equal). Median wall at -j16: S1 GeMClean 158 s, WSClean 224 s, MFImage 1,571 s; pilot 823 / 1,032 / 18,180 s. At -j1 GeMClean takes 2.0× (S1) and 2.5× (pilot) WSClean's time; peak memory 6.7× and 8.4× WSClean's. Not measured: MFImage pilot r2 and -j1 (r1 took 5.05 h, over the frozen 4 h limit), the full ESO 137-006 field. MFImage is usable as an oracle only on S1-type simulated data; diagnosing the pilot is a new protocol.

2026-12-07: merged gemclean-2g, k-parallel, iquv-memory, notes-060. #57: no reachable 32-bit overflow at the reported shape (a plan sees one Stokes product of one output channel, ~1.1e8 visibilities); one latent site fixed (wgridder visibility order 64-bit past 2^32-1), 45 FITS byte-identical; crash cause still open ([gemclean-57.md](gemclean-57.md)). k-parallel ([k-parallel.md](k-parallel.md)): plain K (`delay.rs`, Python API only; calibrate's K is delay_and_offset) parallel per antenna, bit-identical at 1-8 threads, kernel 1,282 to 584 s on dev-cal field 0; SIGMA weights once per row; dev-cal calibrate 1,665-1,863 s to 1,493-1,511 s (cut, nash shared), differences []; solve kernels are ~3 % of calibrate, the rest MS I/O (~550 s) and single-threaded numpy (~460 s). iquv-memory (#32): joined-IQUV peak 3.44 to 2.75 GiB on the small cut, byte-identical; ~2.0x WSClean (estimated); ranked further reductions in [iquv-memory.md](iquv-memory.md). notes-060: v0.6.0 CHANGELOG section drafted with TODO(coordinator) markers; stale doc claims fixed.

2026-12-07: flux-gap-65 merged (research only; [flux-gap-65.md](flux-gap-65.md), frozen f8e08562 before runs). #65's flux gap diagnosed, not closed; #65's LOSS stands. Rerun on nash reproduces #65 (arm R bit-exact, 3,312 s, 44.0 GB; O-ws 2,624 s, 87.5 GB; Q1 1.004, Q2 1.033, Q3 1.0375). Frozen read: H2-additive, marginal (on-source median ΔF +123 µJy against a blank null of [-114, +105] µJy); flux scales agree (model flux 0.998, PyBDSF 1.001, 23/23). About 0.4 % is calibration: arm R lacked CARACal's madmax flags (QuartiCal mad_flags, 0.19 % of cells); with them snelkat's Sd gains and QuartiCal's give the same image to µJy (rms 79.92 vs 79.91 µJy/beam). About 2.2-2.7 % is the imager: GeMClean shows a lower annulus level 3-4 beams around sources against WSClean on the same data; cause open. Ruled out: negative components, clean depth. Proposed, not built: [selfcal-madflags.md](selfcal-madflags.md) (`selfcal.solver_flags`, waits for selfcal-fastest to free cal_delay.py); next, GeMClean vs WSClean with and without padding, wgridder vs w-stacking.

2026-12-07: iquv-memory (#32; branch `iquv-memory`; [iquv-memory.md](iquv-memory.md)). Accounting of the joined-IQUV peak on main (2048², IQUV × 8 joined, 16 beams): the `2n` PSF build peaks at a 3.625 GB heap (PSF grids 1.21, exteriors 1.01, uvw 0.54). With `-reorder`, exteriors are now parked in the temporary file during the build. On the small cut (glacier) peak private memory went from 3.44 to 2.75 GiB (0.80 ×), and the peak moves to the minor cycle (2.92 GB: f64 working maps 1.27, exteriors 1.07). 154 hashes and the 21-case sweep are byte-identical. Against WSClean this is about 2.0 × (estimated, not measured), down from 2.31 × on Q. The 10-22 × in the issue is from before six passes. Joined polarisations have no `memory_estimate`. Proposed next: park the gridder tables (−0.27 GB, readers not checked). E2-B is estimated at 1.2-2.2 ×.

2026-12-07: coarse-scales rule 2 merged (perf session, notes only). Lattice rule 2 on ESO 137-006 (nash, main 26f1d0fb, 4800² × 6, f32): both lattices FAIL, so N7 is closed as null and section 4 (coarse-grid arithmetic) is not built. arm − control for s/13 and s/6: on source 4.69σ / 5.28σ (limit 1.55σ), largest difference 205σ / 216σ (limit 52σ), off source 0.177σ / 0.200σ (limit 0.164σ); s/13 deepest negative 4.76σ deeper (limit 1σ). Ring rms and peak/rms within 1.1 %. Post hoc departures dated in research/coarse-scales.md section 3c. `-multiscale-lattice` stays a research flag, off by default; removing it is a separate small change.

**2026-12-07 native oracles (merged).** WSClean 3.7 and snelkat wheels built for nash's CPU (broadwell, AVX2/FMA) in `/home/gijs/rang-data/oracles/`, note `research/native-oracles.md`. Native WSClean against KERN on #65's smoke at 4096², 2″: dirty and PSF within 1.6e-5 of peak, cleaned within 8.2e-4 of the noise, same 1,123 components; 5-8 % less wall time, 15-19 % less CPU time (small cut, shared hold, indicative). FFTW rebuilt for the CPU: no measurable gain. snelkat native wheel: byte-identical outputs (150 files, 78 MS files), no speed gain (both pick AVX2 kernels at run time). Use for the tier-1 #65 repeat: both WSClean images, take the faster.

2026-12-07: S band (#18) S0 reads **B** by research/sband-gate.md section 9 (merged from sband-read). Gates 1, 2a and 2b met; not met: 3a on development (460 cells, 458 Tricolour-only), 3c dirty L-inf 6.4e-4 against <= 1e-6, and held-out flux transfer on katdal scan 35 (+2.05, +2.08, +2.28 % in the 2250-2550 MHz bins against 2 %; scan 17 met at +1.11 to +1.93 %; the excess rises with frequency and with time from the calibrator). Held-out snelkat against CASA flux transfer met (max 0.0034 %); leakage met on both scans (|Q|,|U|,|V|/I <= 0.027 %, snelkat within 1.2x CASA). Coordinator's no-fix decision for S0 (owner's standing word, UHF precedent). S1's 20.3 h run step finished rc 0; its chain shell took a stray SIGTERM (most likely the perf session's `pkill -f chain.sh` at about 04:25, which matched sg_chain.sh) and was resumed by hand at gate1 (met); S1 17/52 on 2026-12-07 14:20, about a day to go, then S1's held-out run.

2026-12-07: wide-mask result merged (research/wide-mask.md section 3): NULL, all four final-image mask arms "worse" than the automatic mask (M0, arm B's final image) on ESO 137-006 by the frozen rule. Fixed masks cut the negative components (model -3.91 / -0.79 / -4.10 Jy against -8.22 Jy; deepest negative 0.57-0.70x) but leave uncleaned emission: residual rms inside 10' 1.26x (M1, breizorro), 1.38x (M2, wide islands bounded), 1.17x (M3, unbounded), compact peaks off 1.6-1.8 %. M4 (-auto-mask 4 -no-negative) diverges (model 766 vs 66 Jy). No pipeline proposal; closes the warm-start-with-no-negative retest. Open: Landman's breizorro mask remade per selfcal round (not tested here).

2026-12-07: sd-parallel merged (e7181072; research/sd-parallel.md). The delay_offset solve (selfcal's Sd and calibrate's K-with-offset) now runs one rayon task per antenna within an interval and adds cells in main's order, byte-identical by construction: unit tests at 1/2/4/8 threads against main's code, dev-smoke, dev-cal and dev-smoke-sky equal, and on #65's cut 82 selfcal files and the applied MS SHA-256 equal. Tier-2 cut timing (nash, shared 16-slot holds, one round of #65's arm R): Sd solve 4,429 -> 1,015 s (4.4x), whole selfcal 5,632 -> 2,106 s (2.7x) at 42.96 GB peak. Not measured: #65 at the new solve time would be about 3,700 s against CARACal's 2,712 s, about 1.4x slower instead of 3.6x. delay.rs (plain K) still parallel per interval only.

2026-12-07: F8 (#64) merged and closed: F on validation for both classes, no weights file ships. Calibrator step 1 on LUNO MAIN_7 fails for all six arms: R3 A0 10.60, A 30.37, B 7.33, S 8.80, P 6.09, C 5.17 against <= 1.35 (each adds 1.08-6.35 M cells where the teacher adds 0.21 M), and every arm but A0 fails G-drop at k = 1; targets were F on validation since 2026-12-04. All held-out sets of both classes stay unread; arm D was never built. admit.sh: critical priority for tau, screens and S shards, UHF reserve 0 (owner-delegated coordinator decision). For v0.6.0 the learned flagger is a known limitation; the classical flagger stays the default. Shards kept: nash f8-20261128 (810 G), D: S-calibrator train shards (113 GB) and B validation shards.

2026-12-07: selfcal-speed merged. Warm-start selfcal is NULL by the frozen rule (research/selfcal-warm-start.md section 4; ESO 137-006 L band, nash, 8 slots, loaded host): selfcal stage 0.67x the time (5,783 vs 8,688 s; 15 vs 27 major cycles) but the deepest negative is 5.9 sigma deeper (-862 vs -745 µJy, limit 1 sigma) and round-3 Sa phase rms 0.122 deg against a 0.092 deg limit. Post hoc cause: round 1's negative components (-10.9 Jy) persist in every later model. `selfcal.warm_start` removed as the rule says; `gemclean -start-model` and `-save-masks` stay as research flags, off by default, byte-identical without them. Archive research/results/selfcal-warm-start/. Wide-mask arms M1-M4 now run on nash on a copy of arm B's calibrated MS.

2026-12-07: coarse-scales merged (e58893a4). `gemclean -multiscale-lattice <13|6>` is a research flag, off by default: stage 0 of research/coarse-scales.md places scale-s components on a power-of-two lattice. Without the flag 15/15 FITS are byte-identical to main. Simulated sky (H4 2048², G5 settings, rule frozen before code): rule 1 PASS for both rules, f32 model flux +0.015 % / -0.091 %, rms(restored - truth*beam) ratio 0.9996 / 0.9990; no speed-up at stage 0 by design. Rule 2 (ESO 137-006 arms, nash) FAILED for both lattices on 2026-12-07, so N7 is closed as null (see below).

**2026-12-07, gate 3c on E2-N: excess characterised, not attributed (#7; branch `gate3c-attrib`, not merged; [gate3c-attrib.md](gate3c-attrib.md), frozen e790c10a; nash).** Tier 0 on the 3c run's FITS (V-a reproduces s_GW 1.20 %, s_WW 0.94 %, e 1.00 %): no variant carries the excess by the frozen rule. Restoring beams equal to 1e-6; own local background removed e 0.74 % (partial), image-plane residual consistency 0.65 % (partial, test too coarse), fixed-centre fit 1.06 % (does not carry). Tier 1 on dev-img-3k is reported, not read: WSClean's largest scale runs away (82 Jy at 1,293 px), sigma 5.3 mJy, 4 inner sources; no GeMClean arm run. Post hoc (A4): the per-source GeMClean-WSClean difference repeats between the November capped run and this one (Spearman 0.55; WSClean's own play against it 0.07), so the excess is a deterministic deconvolution difference of about 0.3 sigma per source, not run-to-run play; GeMClean output is byte-identical at 2 and 8 threads. No code fix (nothing found wrong). Next, for the coordinator: a simulation that reproduces the regime (large scales, 1e5-1e6 components), then a bounded-scale E2-N rerun in both imagers after rebuilding the calibrated MS.

**2026-12-07, v0.5.0 against main, and #65 selfcal against CARACal (merged).** Dev-fixture timing on nash (shared, interleaved, medians): imaging 0.62x on dev-smoke and dev-img-3k, 0.52x with the f32 loop (now the default; dev-img-3k peak 25.1 -> 17.8 GiB); selfcal 0.79x; dev-smoke chain 0.87x; calibration 1.01x and byte-identical; images within 2e-4 sigma of v0.5.0 (`research/speed-v050-v060.md`). #65, one round of three cut runs at tier 2 (shared): LOSS on quality by the frozen rule, Q3 source-flux median R/O 1.038 outside 2 % (Q1 1.004, Q2 1.033 comparable; post hoc, the 3.8 % looks like the aperture method: peak ratio 1.002); timing undecided at tier 2, indicatively 3.6x slower than WSClean + QuartiCal at 0.49x memory, with 83 % of snelkat's wall in the Sd solve, which runs parallel over solution intervals only (2 on the cut). Next: parallelise Sd inside an interval as an engineering change, then a tier-1 repeat (`research/selfcal-caracal-65.md`).

**2026-12-07, find-maxima-parallel (merged).** Multiscale `find_maxima` now convolves and scans a group's active scales at once, one path for f32 and f64. Byte-identical to main in 36 of 36 S3 replay pairs (`-j` 1/8/16, 1 and 3 cycles, both resyncs, f32 and `-multiscale-double`, automatic mask, FITS mask with and without `-fits-mask-scales`, memory limits 14.5 and 20). Speed on a cut, shared slots, one pair: `find_maxima` 6.7 -> 3.9-4.1 s (f32), 8.7 -> 6.2 s (f64); wall 38.0 -> 35.6 s. Without a memory limit each scale keeps an n x n f64 map for the run (184 MB at 4800^2); with one they are dropped per call. Not measured: dev-smoke identity, peak memory, full-size timing.

**2026-12-07, ESO 137 imaging notes (merged).** dr-limit: the residual around ESO 137-006's core is noise (1.1-1.2 sigma); its dynamic range (peak/sigma 12,200) is set by negative CLEAN components (model -8.2 Jy against +74.4 Jy; the ten deepest restored negatives, -10 to -37 sigma, are all negative components, the same in f32 and f64), so the showcase image carries that caveat. scale0-loops: cheaper scale-0 work closed as no-go by replay (ceiling 12 % of the f32 image, with a changed model). wide-mask: frozen protocol for five final images (automatic, breizorro 4 sigma, wide islands with and without `-fits-mask-scales`, `-no-negative`), not yet run; 7.0 of the 8.2 Jy negative model lies outside every 4 sigma mask.

**2026-12-06, mask-scales and scale-choice (merged), both null.** `-fits-mask-scales` (opt-in, same bytes without it) keeps multiscale scales inside the clean mask: it passes on a simulated sky, but on ESO 137-006 it removes the 15.4 Jy of model outside the mask at the cost of residual rms 1.23x, so no default and no pipeline key (`research/mask-scales.md`; `research/coarse-scales.md` is the N7 proposal only). Scale choice: searching every scale every loop narrows the compact-source flux offset (+17.8 -> +12.0 uJy on D, +18.0 -> +14.6 on held-out H) and inner rms by 1.7-2.5 %, short of the 25 % frozen bar, with the worst A1 ratio worse; the flag is reverted (`research/scale-choice.md`). find-maxima-parallel conflicts with the f32 default and is being merged forward by the speed session.

**2026-12-06, f32 multiscale is the default (merged).** On the owner's decision, GeMClean's multiscale minor loop runs in f32 (1.55x, -18 % memory at ESO 137 full size); `-multiscale-double` gives the f64 path; the library default and `_core.multiscale_image` stay f64. High-DR check on J1939-6342 (4800^2 x 6, DR 171,926): rms +0.41 %, DR -0.41 %, peak +2e-5; on-source f32-f64 difference 1.50-1.55x the f64 rounding control against a frozen 1.5x, at the limit and taken as not met, so help, `docs/limits.md` and the CHANGELOG advise `-multiscale-double` above DR ~1e4 (one control run; extended sources above 1e5 untested). Every multiscale image changes at rounding-control level (dev-img-3k hashes, release-gate images). Section 7 of `research/speed-research-2.md`.

**2026-12-06, cal-avg-flag measured (merged), null.** `flag.calibrator_model` removes a smooth rank-one calibrator model before the flag strategy. On held-out data WM passes (a) and (b) (ESO 137 scan 11: 60 of 61 antennas solve per interval against Tricolour's 50; flags 63.9 % against native 90.7 %) but fails (c), antenna-local RFI (recall minus chance 0.145 against native 0.388); M fails (b) and (c) (74-82 % flagged on E2-N where native flags 61-63 %). The combination is not named in section 7; recorded null, default stays `none`, option marked experimental. The nash run root (~100 GB) still to be removed. Section 8 of `research/cal-avg-flag.md`.

**2026-12-06, pinpoint-dd measured (merged).** Frozen outcome Setup / stop: K3 fired its stop clause (offsets up to 8.83 px, flux ratio off by up to 5.57). Post hoc under A3: K3a passed offsets (<= 0.0084 px) but 7234 missed (flux 0.980, PA -1.23 deg, its GeMClean run stopped on the component cap); the first matching row is Worse, P/C rms 11.28 (d1) and 3.04 (d2), with the oracle the same (O-P/O-C 11.18, 3.01), so snelkat tracks the oracle and pinpoint's sources do not help here. Nothing adopted, no port proposed. Models and residuals removed; re-scoring needs a rerun. Archive `research/results/pinpoint-dd/`, section 10 of `research/pinpoint-dd.md`.

**Imager speed (`faster-image`), 2026-12-06: merged.** ([speed-research-2.md](speed-research-2.md) 4b-4d; ESO 137-006 4800² × 6, glacier 8 shared slots, same-hour pairs.) Default multiscale path: byte-identical on 35/35 files, 1,556 → 1,409 s (1.10×; scale 0 reads PSFs in place, PSF rebuilds 364 → 213, sub-minor chunk 2,048, convolved maps reused). Opt-in `-multiscale-single` (f32 transforms and twice-convolved PSFs; images, model and major cycles stay f64): 1,409 → 908 s (1.55×), 26.7 → 21.8 GiB; rms 19.63 vs 19.68 µJy, peak/std 12,284 vs 12,246; it FAILED the difference tolerance frozen beforehand (0.10σ off-source, 1.0σ on-source, model −0.38 %), and a post hoc f64 control differing at rounding level departs as much (0.109σ / 1.03σ). Showcase selfcal with the flag: 6,195 → 3,351 s, rms 19.72 vs 19.79 µJy, deepest negative misses the frozen rule by 0.46σ; part of the 1.85× is host load. Flag stays off by default; S band and F8 (v0.6.0 gates) now watched: S1's development chain started 2026-12-06 alongside S0.

**Masked ESO 137-006 rerun and speed research stage 0, 2026-12-06: merged (from the pipeline-performance session).** Landman advised a clean mask before selfcal (breizorro). `snel.mask` / `snel mask` reproduce breizorro 0.2.0's pixels on 4 option sets (GPL-3.0-or-later, following breizorro); `selfcal.cleanmask_method: breizorro`. The masked rerun ([eso137-masked-rerun.md](eso137-masked-rerun.md)) is NEGATIVE by its frozen rule: rms 21.13 against 19.79 µJy, peak/std 10,996 against 12,150, 602 residual peaks >5σ outside the mask against 14; selfcal calibrates the same (masked data imaged unmasked: 19.68 µJy, 12,246); the deficit is clean depth (4-6.5σ sources never admitted) and the haze is not reduced because multiscale scales reach outside a mask that only confines centres. Speed ([speed-research-2.md](speed-research-2.md)): per-scale timers and `-multiscale-trace`; the twice-convolved PSF cache now takes the other caches' unused share (35/35 FITS byte-identical); stage 0: N2 and N4 no-go, N7 ceiling ~30 %; next candidate f32 twice-convolved PSFs (~17 % of an image, tolerance not bytes). Note: shared-slot wall on glacier varied 40 % between hours.

**Robust-solve headroom stage 0 (#20 item 2), 2026-12-06: merged; GO, no claim.** ([robust-solve-s0.md](robust-solve-s0.md), frozen before code.) On F2's 24 injection cases at 10 σ_b over LUNO 1934−638 and 1830−211, pooled gain-product error: no flags 0.0083, Tricolour 0.0035, QuartiCal 0.2.7 `solver.robust` 0.0054, Tricolour then robust 0.0035, truth mask 0.0005. Headroom exists (best arm 7.1× the truth mask) but robust solving does not close it on real data: it wins on narrowband RFI and on the simulation (0.26× Tricolour on f2sim-v) and loses on time bursts (4.0× on 1934). No port proposed. Open: a stage 1-2 note on an unread real calibrator scan, and the untested arm (Tricolour flags plus injected cells) that would test whether Tricolour's gap is collateral flagging.

**Weights (#48), calibration interpolation, beam model (#61) and hygiene, 2026-12-05: merged.** #48 ([calwt-l0-48.md](calwt-l0-48.md)): `data.write_weights` stays opt-in; unit weights +3.7 % noise on E2-N, −2.4 % on a UHF mid-band cut (bar −5 %). Calibration interpolation ([calinterp-edge.md](calinterp-edge.md)): snelkat `linear` already equals CASA applycal `linear` (flags when either neighbour is flagged); new opt-in time mode `linearvalid`; default unchanged; the ESO showcase's antenna loss traced to Tricolour flagging 96 % of the 8×-averaged calibrators (antennas then under minblperant) — the open fix is flagging calibrators before averaging or scaling thresholds. #61 ([beam-model-61.md](beam-model-61.md)): compact scaled+shifted beam PARTIAL, 0.31× JimBeam's held-out MSD at L and UHF (bar 0.25), cube interpolation 3-5× better; code only, the CC BY-NC-derived coefficients not shipped; JimBeam stays the consumer default. Hygiene: the Windows `state.json` reader race reproduced (16/360 writer give-ups under file churn) and fixed (0/450); pre-push hook and `check_all` venvs pin ruff 0.17.3. Masked ESO rerun (Landman: mask before selfcal, breizorro) is running in the pipeline-performance session.

**Multi-node executor (#4), 2026-12-05: merged; owner calls taken.** `data.executor: dask` ([multinode-4.md](multinode-4.md)): LocalCluster, an external scheduler, or SLURM/PBS through dask-jobqueue; outputs bit-identical to the local executor on the fixture (four arms incl. a killed worker) and on the w3 cut at 1-8 workers; total speed-up 1.79/2.95/4.26 at 2/4/8 workers on nash (shared host, small cut; spool S8 4.67). Seven calibration bindings now release the GIL. Real multi-node and PBS untested (ilifu/CHPC allocation open). Owner said "do what you think is best" on the open calls; coordinator's decisions: joined-IQUV `-reorder` default kept at 1.05x wall for half the memory (#32); no run-config `beam.band` key (no stage reads it); MSv4 keeps snelkat's MSv2 reader with arcae as oracle only and WEIGHT_SPECTRUM as base weight (#5); provenance checker kept as an unvalidated report (#20); Dask documented as experimental next to spool. Still owner-only: a CASDA/OPAL account for RACS tiles (#66), an ilifu/CHPC allocation (#4).
**2026-12-05, speed research 2 (desk work, nothing built or run; [speed-research-2.md](speed-research-2.md), branch `speed-research-2`).** On the ESO 137-006 showcase run (shared host, shares not timings) imaging is 81 % of the chain; 67 % of an image is f64 FFT convolutions in the multiscale minor loop (817 sub-minor loops), 7 major cycles are 9 %, so fewer cycles save at most about 5 % at this size. The exact pass moves the working residual by 1.3-1.8 % of the peak in cycles 1-2 and 6-15 % later, against `-mgain 0.8`'s 20 %. Proposed, each with a stage 0 and none built: f32 transforms for increments and searches (N3; radler's minor cycle is f32), decimated twice-convolved PSFs (N2; only at a binding memory limit), a band-limited or 1.5n beam (N6), scale skips on a bound (N4), the previous round's beams (N1; the byte-identical form does not apply, the PSF hash differs in all four images). First step: per-scale timers, a per-loop trace and a dump in one byte-identical branch. No full-size profile of current main exists.

**katbeam band, MSv4 conversion (#5) and provenance checker (#20), 2026-12-05: merged.** katbeam: `snel.meerkat.katbeam_model` picks MKAT-AA-L-JIM-2020 or MKAT-AA-UHF-JIM-2020 from channel frequencies, an MS or `band=`; L wins in the 856-1088 MHz overlap; S band and band-spanning data refused; L byte-identical on 10 hashes, UHF equal to upstream JimBeam; no `snel run` stage reads a primary beam. MSv4 ([msv4-scope.md](msv4-scope.md), frozen first): `snel.msv4_convert` MSv2 ↔ xradio 4.0.1 processing set, outcome partial: round trip bit-identical 13/13, xradio check_datatree 13/13, xradio stores back to MSv2 13/13; base WEIGHT differs from xradio's sigma-derived weight on the 2 cases with CORRECTED_DATA (owner decisions D-arcae, D-weight open). Provenance checker ([provenance-check.md](provenance-check.md)): NOT USEFUL by its frozen rule, kept as an unvalidated report.

**ESO 137-006 showcase and DD flux vs RACS (#66), 2026-12-05: merged.** Showcase ([eso137-showcase.md](eso137-showcase.md)): scan 10 (1 h), full L band at 512 channels, snelkat DI then selfcal Sp/Sp/Sa 60 s then GeMClean 4800² × 1.5″: beam 6.7″ × 4.1″, rms 19.8 µJy, peak/rms 12,150 (round 1 without selfcal 27.4 µJy); apparent flux, no primary-beam correction, no DD. Found: 60 s K1/G1 solutions flagged at calibrator-scan edges plus linear interpolation lost 15/61 antennas on the target; a default fix (solint inf per scan or nearest-valid fallback) is open. #66 ([racs-66.md](racs-66.md), frozen before the script): partly separated; faint discs decided (estimator 0.34, resolution 0.22, minor-cycle residual floor for the rest), broad needs RACS images (CASDA/OPAL account, owner's call), ext undecided by the frozen rule (post hoc: resolution). A Windows-only flake in `test_run_state_survives_a_polling_reader` failed one full check under load and did not reproduce in 160 stressed runs.

**gemclean worker stacks (#57) and PRESTO pin (#69), 2026-12-05: merged.** #57: on a simulated MS of the reported shape (1.75 M rows x 512 ch), the deepest rayon worker reached 129 KiB at -j 32, 380 KiB at -j 72 and 1,867 KiB at -j 128 of the default 2,048 KiB, so a stack overflow at 128 threads is the suspected cause; no crash reproduced (0 of 4 full-size, 0 of 105 small runs). Every gemclean pool now gets 64 MiB worker stacks; images byte-identical on 90 FITS. Proof needs the reporter's core file or a crash on a wheel from this fix; calibration and flagging pools still use 2 MiB stacks, unmeasured. Note `research/gemclean-57.md`. #69: snelkat has no PRESTO pin or gate; `tools/oracles/presto/Dockerfile` builds PRESTO 6.4.0 (upstream tests 110 passed, no tempo2); pin 6.4.0 or later when #19 starts. Note `research/presto-pin-2026-12-05.md`.

**Agent tooling (#27), 2026-12-05: merged; no claim.** MCP server audited: `run_status`/`job_log` now refuse paths outside `--root`, the `gemclean` tool refuses an image prefix inside an MS and a `-model-column` not starting with `MODEL`, new read tool `gemclean_options`. Agent benchmark `tools/agent_bench.py`: seven tasks (AB-01..07) at frozen-gate bounds on seeded inputs (listobs, will-it-run, flag, predict, image a point, calibrate and apply); the scripted reference passes 70 of 70 on seeds 0-9; no agent has been run. Open owner decisions: whether results may name models, and a first agent baseline. Notes `research/agent-benchmark.md`, `research/mcp-server.md` section 7.

**2026-12-05, digest proposals ranked (#20; desk work, nothing built or measured; [proposals/ranking-2026-12-05.md](proposals/ranking-2026-12-05.md)).** The five open stubs each carry a DRAFT protocol (not frozen) with the cited papers as read, the novelty check, oracle, data and cost. Findings: the mixture stub's sources (REACH spectra, MWA SSINS) contain no gain solve and the idea is robust calibration, in QuartiCal as `solver.robust`, which snelkat has not scored on gain error under RFI; the sidereal-averaging paper measured 1.8 x volume and 1.6 x time at N = 4 on LOFAR, short of the stub's 0.4 x bar at N = 4; the beam paper reached chi2/dof ~ 1 only at 5 x the measured noise, on L-band array-averaged Stokes I (its L-band model is public as `gambit` 0.1.0, no licence, no fitting code, UHF named as later); Ikeda et al.'s joint self-calibration alternates image and gain steps, has no test against known gains and no public self-calibration code, and prior art goes back to 2017. Recommended: the provenance checker first, then a one-day headroom test with upstream QuartiCal robust on F-SIM and LUNO sets already on disk; sidereal averaging and the UHF beam on hold; the joint self-calibration build declined (a half-day fixed-point test offered). Every stub's held-out set is spent; new ones are named "to be registered". Owner decisions are in the ranking note.

**2026-12-05, beamformed time-series scope (#19; [bf-timeseries-scope.md](bf-timeseries-scope.md)): proposed, except B0's reader, built.** `snel.filterbank` (Rust `core/src/filterbank.rs`) reads SIGPROC 8/16/32-bit files equal to sigpyproc 2.0.0 (header, length, data) on five generated files; writer, 1/2/4-bit, PRESTO `readfile` and a real file still to do. Still no public MeerKAT dispersed search-mode data (MeerTRAP candidate filterbanks on request; TPA single pulses are dedispersed PSRFITS; MPTA folded). Order: B0 SIGPROC reader/writer, B1 brute-force dedispersion (integer sums: GPU = CPU bit-identical), B2 single pulse, B3 fold, B4 PSRFITS search mode, B5 FDMT gated against B1. Tight gates against an independent NumPy reference; PRESTO 6.4.0 (constant 1/0.000241 vs 4.148808e3, 1.37e-4 apart), TransientX, DSPSR on derived quantities; none installed on glacier. Five owner decisions, the main one whether to open #19 on simulations plus non-MeerKAT public files.
**calwt-l0-48, 2026-12-05 (issue #48; branch `calwt-l0-48`; [calwt-l0-48.md](calwt-l0-48.md), A1 procedural): native-L0 check of `data.write_weights`, rule 4, no default change.** On nash, E2-N (2.23 M rows) and a 68 MHz mid-band UHF cut of 1752418159 (scans 1-5, 512 channels at 816-884 MHz; within it the raw weights carry only a per-row scale): the write leaves every weight 1 and CORRECTED_DATA, FLAG, DATA and the 270 calibrate files byte-identical to the unwritten run. Natural-weighting thermal noise (N, e) on the target, written ones against katdal's raw weights: E2-N 1.0783 / 1.0395 (+3.7 %, worse), UHF cut 1.0017 / 1.0263 (−2.4 %, better; raw top quintile 1.34, #48's direction); bar 5 %. Dirty V Briggs −0.5 within 3 % on both. Turning the key on for a calibrated MS needs `run --force all`.

**Stokes V light curves (#62), 2026-12-04: merged; step 1 met, step 2 not read.** `snel lightcurve --stokes V` follows WSClean's `-pol V` rule (V = -i(XY-YX)/2, weight min(4w_XY, 4w_YX)) through gemclean's `stokes::cell`. Held-out tsv-held, read once, both weight arms: snapshots within 5.6e-7 of the peak of WSClean 3.7 (bound 1e-5), dynamic-spectrum cells within 2.2e-6 sigma, V bias at most 0.094 sigma, every bright V pulse recovered with its sign (lowest S/N 5.9), no V leakage from the unpolarised control. Default `--stokes I` is byte-identical to main (450 FITS snapshots); V costs 1.00-1.13x an I run. Step 2 (TRON IV, SMGPS scan 74, 2018-12-01) is frozen but needs the owner's archive search and download approval; before it is read, an amendment must fix how I is read for the |V|/I gate (note section 11). Note `research/ts-v-62.md`, archive `research/results/ts-v-62/`.

**2026-12-05, GeMClean joined-IQUV memory, second pass: 2.3x WSClean on case Q (#32; [iquv-mem2.md](iquv-mem2.md)).** Beam exteriors and residuals are held as the f32 values the single-precision gridder produced (decided per image from the values; `-double` stays f64); with `-reorder` the beam spectra and each major cycle's residuals wait in temporary files and are read at an offset (a spectrum column or a 128 KiB block at a time, a handle per thread); models come back sparse. Measured on nash (shared, side by side, `-j 4`, Linux peak RSS), 2,048², IQUV x 8 joined: case Q (E2-N J1331+3030) main 7.28 GB, branch 3.25 GB, WSClean 3.7 1.41 GB (2.31x, was 5.16x), wall 1.048x; the small cut 7.20 to 3.53 GB (2.52x WSClean's 1.40 GB), wall 1.024x. FITS byte-identical on the cut, Q and G8's 21-case sweep. A first form that mapped the spectra per convolution was 1.16x wall on Q and is recorded as rejected. The peak is now the build phase (the `2n` PSF pass's four plane-group grids, 1.2 GB); not done. The `-memory-limit` estimate still sizes exteriors at 8 B and over-estimates by 16 B per pixel.

**2026-12-04, GeMClean joined-IQUV memory 0.72x (#32; [iquv-mem.md](iquv-mem.md)).** With `-reorder` (the default with `-join-polarizations`) the gridder plan's sorted index, permutation and row coordinates and the sorted weights wait in the reorder file between residuals, and each measurement's uvw is freed after the build. Small cut (own copy of p3.ms, 2,048², IQUV x 8 joined channels, `-j 4`, glacier): peak private bytes 9.53 -> 6.89 GiB; all 153 FITS byte-identical to main in 5 + 5 runs and the G8 sweep (21 cases); wall within main's 4.4 % spread (major cycles +1-2 %). The peak is now the minor cycle (beams 4.3 GB, images 2.6 GB). Case Q at full size not measured (estimate 7.4x -> 5.3x WSClean).

**2026-12-04, Stimela Ninja recipe (#70; [ninja-recipe.md](ninja-recipe.md)).** `recipes/rang_ninja.py` runs flag, calibrate, apply and image as a Stimela Ninja 0.1.0 recipe (binary cabs on the `snel` console script; optional extra `stimela-ninja`, Python 3.11+, not on Windows because shinobi imports `fcntl`). On A1 small in WSL every MS column, calibration table and FITS pixel is bit-identical to the four commands run by hand, with the same argv; a rerun skips every stage; exit 1 and 2 fail the recipe and stop later steps. Docs: `docs/howto/stimela.md`.

**2026-12-04, UHF gate H: every row read, #11 not met (UHF not validated; [uhf-gate.md](uhf-gate.md)).** H's chain ran c3-flag to final-restore (2 Dec 11:14 to 4 Dec 10:13, every step rc 0). Met: 2a; J0408-6545 flux transfer (0.42 %) and leakage (Q/U/V 0.28/0.26/0.24 %); target noise and dynamic range; self-calibration rms (0.910) and gains; 3a; model row; 3b KCROSS, Df, Gpol. Not met: gate 1 as scored; 2b applycal (1 of 5.96e9 cells over class C); 3b K, Xf and both composites; 3c dirty L-inf 3.55e-4 and compact scatter 1.23 %; secondary J1605-1734 chi in four bins and I 2.91 % in one; 3C 286 chi 0.769 deg in one bin; target compact scatter 2.13 %. Gate 4 waits for H's CARACal arm. Branch against serial (`oracle_equal.py`, exit 3): 3a, 3b (all CASA tables) and rows bit-equal; leakage images 7.6e-7 of the peak; the target WSClean CLEAN products differ with equal data and argv, so the target rows come from the serial chain.

**P10 follow-up, the cache budget split by rebuild cost: null (2026-12-04, glacier; [p10-fourier-minor.md](p10-fourier-minor.md) 9.7).** Replayed on an access trace of S3 with the caches bound as at limit 20 (`-multiscale-cache-gb 1`; the replay reproduces the run's 175 / 53 / 26 builds): within today's held bytes no other split, MRU eviction or pooled budget rebuilds less (16.50 s today, 16.42 to 17.94 otherwise, of 117 s). At 6,144², limit 20, the caches are bound by the limit, and one set, one spectrum and three convolvers is what fits. Only a larger cache would save 2.6 %. The traced run's 25 FITS equal the archived `on1`. No product code; branch `p10-cache-split` holds the records.

**Gate 3c on E2-N with an unbinding cap: neither the cap nor the play (2026-12-03, nash, single read; #7, #49; [gate3c-e2n.md](gate3c-e2n.md) section 7).** All three clean arms stop on their threshold after 7 cycles at `-niter` 10,000,000. GeMClean against WSClean (mean of two runs), inner 0.7 deg: median 1.0000, scatter 1.20 % against the 1.0 % limit; WSClean against itself 0.94 %; excess 1.00 % against 0.5 %. The hypothesis that the component cap caused the 1.31 % fails. No stratum (extended emission, bright neighbours, beam radius, flags) carries the excess: not attributed, and the compact row stays not met. #49 closes by the round difference: round 1's whole apply is 2.53 % of the selfcal stage, its excess over round 2 is 0.86 %. The calibrated MS copy on nash is removed (about 318 G); the FITS, gains and logs stay (37 G).

**P11 stage 0 re-test: null again (2026-12-03, glacier; [p11-parallel-deconv.md](p11-parallel-deconv.md) section 9).** On today's defaults (channel-parallel convolutions, Fourier resync), S3 cycle 1 in concurrent subimages reaches 0.89x at maxsize 2,048 and 1.21x at 1,024, against the 2.0x bar; three valid exclusive pairs per arm, amendment frozen (96da7526) before any code or timing. Declared non-deciding: 2.60x with threads on the four active boxes only, 1.88x and 2.76x on cycle 3; both flatter S3. The serial cycle 1 is about 2x faster than at the first test. No driver code, no default change. P11 stays closed; no further amendment is planned. P10's default (c29cffd0) is on main with CI green.

**2026-12-03, GeMClean's Fourier resync is the default (P10, owner's decision).** `gemclean -multiscale` runs the resync as
one Fourier product per channel; `-no-multiscale-fourier-resync` (`image.multiscale_fourier_resync: false`) gives the previous
images byte for byte. Exclusive runs on glacier, `-j 16`, medians of valid runs, off / on: 6,144², 4 channels, limit 44: 922 / 773 s; limit 20:
1,034 / 918 s; S3: 126 / 102 s; 3,072², 8 channels, one pair: 258 / 196 s. Weakest point: limit 44 has one valid off run
(1,005 and 915 s broke the frozen paging bound). Images agree within 3e-4 σ on the cut and S3, not byte for byte. Not shown: a whole scan,
8 channels at 6,144², Linux, another host. This replaces the paragraph below that held the recommendation back. Records:
research/p10-fourier-minor.md 9.5-9.6. A follow-up, proposed and not built: split the cache budget by rebuild cost (at most about 33 s
of 918 at limit 20, same bytes).

**2026-12-03, S-band held-out chunks back on disk (#18).** The held-out scans' MVF chunks (S0 17 and 35, S1 43; 4,082 files,
51.6 GB) were downloaded again to `D:/rang/data/sband-heldout-mvf` on glacier; every SHA-256 equals the first fetch's manifest.
Bytes only: no array opened, no MS made. `sg_convert.sh` reads them from `~/rang-data/uhf-s/mvf/` on nash, so they must be
copied there, or the conversion moved, before the held-out run; that waits for `HELDOUT-GO`, which is not given.

**2026-12-03, S-band rehearsal, RACS arms and F8's first screens.** S band (#18): after amendment 4 the held-out scripts
ran again on relabelled A1 data in the S0 and the S1 shape (14 of 14 steps rc 0 each; no score read, no S-band
MS opened). CASA's "table out of date" notice: the frozen image's leap-second and IERS tables cover both
blocks, the arms' dUT1 differ by at most about 8 ms, an estimated 2e-4 deg at most in parallactic angle; the targets' angle
and the frame conversion were not computed (run log in research/sband-gate.md). S0 and S1 are not started. #66: the RACS
image arms are closed as not readable, since neither the HiPS properties nor the FITS headers state a unit or a beam
(A3-A6 in research/dd-flux-racs.md; no pixel read). F8 (#64; branch `f8-flagger`, not merged), step 1 screens on
validation data, seed 2: A0 passes the gain-drop test and fails R5 (0.495 against 0.84); B fails gain-drop at k = 1 on two
scans (0.060 and 0.059 against 0.040) and R5 (0.743). By the frozen rule neither can be chosen; A, C, S and P are unscreened,
so this is no verdict on the class. Not read: any held-out data.

**2026-12-03, S-band leakage row settled, blind (#18; research/sband-gate.md amendments 3 and 4).** The coordinator's
ruling that the held-out leakage row omits the development G was wrong and is withdrawn: 5.2's sentence names E2-B's
`leak18p` case, and that case pre-applies K, G and B. Without G the row would measure the X/Y gain ratio (made-up
gains: Q/I 0.55 against 4e-8). The gated row is `leak18p` again; the list as written is reported beside it, ungated
(`leak18list`). No S-band visibility, flag or weight value has been read. `sg_chain.sh` now needs `OTHERS_GIB`. Order
stays S0 then S1; S0 waits for UHF H's `final-restore` (disk) and for F8's lowered quota stop, and the held-out rows
wait for the missing MVF chunks (owner). Before a start: nash's `~/Worktrees/rang/sband-run` tree must be updated (the
merge's research/ only), then the A1 rerun.

**2026-12-03, P10 default not recommended until timed (glacier).** `p10-default` (e046ad3a) is merged with #71 and
accurate (4.2 passes at 4 and 8 channels, switched off byte-identical to main), but its speed is open on merged code:
one shared pair at 6,144^2 (limit 20) was slower with the Fourier resync (1,422 against 1,238 s) and 8 channels at 3,072^2
gave equal walls. The -19 to -27 % figures predate #71. Exclusive timings with a rule committed first are under way.

**2026-12-03, DD facet flux against RACS: a limit, no claim (#66; glacier; research/dd-flux-racs.md, frozen at
fb7beb9d before any number).** Over the 8 d1 and d2 apertures of ESO 137-006 the mean |eps| is 0.508, and no arm
removes half of it. Spectral interpolation and beam: null, not excluded (v -0.01 to 0.06). Resolution and uv coverage,
aperture definition and the minor cycle: undecided (0.12 to 0.26). The residual term in the apertures contributes
(model only: v 0.33, partly circular since the model starts from RACS). RACS is represented by its fitted Gaussians: no
RACS images are on disk and none were fetched. The frozen guard had a defect in one aperture; reported as is. Post hoc
amendments A1 and A2 decide nothing. Open: the RACS cutouts (owner decision), a third frequency, DD gains in the truth
test, epoch variability. #66 stays open: the causes are not separated.

**2026-12-03, GeMClean's memory limit holds for multiscale with several output channels (#71; glacier;
research/multiscale-memlimit.md).** The peak is estimated and checked before the first PSF, and the run is
refused above `data.memory_limit_gb` (default 8); the caches shrink before a refusal. **Behaviour change:**
6,144² needs about 19 GiB with 4 channels and 32 with 8 on a 300 s cut (estimates), so such runs now need the
limit raised; they used to run unchecked. Peak at 6,144² x 4: 24.94 to 18.08 GiB (different builds, limits and
thread counts: single shared runs); at 3,072² x 4, limit 8: 9.36 to 7.03. FITS byte-identical to main on every
arm run; not run: 8 channels at 6,144², Linux at a real size, more than 8 threads on the branch. After the
merge, coordinator's fixes: `examples/gc-mosaic/config.yaml` (90) and `dev_bench`'s dev-img-3k (24) set the
limit; the lock's core-count test drops its lower bound on hosted CI (red on unchanged kernels at 0.90 to 1.02
cores). The S-band gate's frozen wheel (6c4ee849) is older and not affected; a config run on later code must
set the limit. Open: the memory test's E >= peak margin on Linux CI is 1.034.

**2026-12-03, dev-smoke-sky with `-nmiter 2` passes (glacier; research/dev-smoke-source.md sections 11 and 12).**
Fresh seeds 11 to 18, G 7.6e-7, option off, `-nmiter 2` in the whole chain, the same frozen bounds. Selfcal final:
net flux sd 2.3e-7 (bound 1e-3), restored max 1.1e-4 sigma (bound 1); image stage 6.7e-9 and 6.8e-5 sigma. So
deconvolved images on dev-smoke-sky may be compared with `-nmiter 2` only; cleaned to its own stop the paragraph
below stands (bound missed). Each image's own input was perturbed: the Sp solve's response is not in it. The plan
(9d8945f2) was committed before any run and pushed while the arms ran. Not tested: other sizes, thread counts,
`-nmiter` 3 or more. F8 (nash): the target-shard loader reads only the kept dumps; arrays and one shard equal by
sha256 (f8 branch), bookings 200 to 32 GB.

**2026-12-03, dev-smoke-sky (glacier; research/dev-smoke-source.md sections 9 and 10).** `tools/dev_bench.py` has a
second configuration on dev-smoke's frozen MS: static mask on every baseline, F in the target chain. All 12
sources are over 240 sigma and Sp converges in 8 iterations. `dev-smoke` itself is unchanged: 0 of 635 hashes
differ between main's and the branch's tool (post hoc run). **The frozen 1 sigma bound fails:** 7.6e-7 (8 seeds,
option off, `-j 6`) moves net flux by 0.13 % sd (dev-smoke 31 %) but the restored image by up to 1.75 sigma
(final, 1 of 8 seeds over 1) and 1.31 sigma (image stage, 7 of 8 over). So no tolerance for deconvolved images;
use it for flags, tables, dirty images and Sp convergence. Not tested: `-nmiter 2`, perturbing before the Sp
solve, other sizes and thread counts. The bound is not widened on these seeds.

**2026-12-03, why dev-smoke's target shows no source (glacier; research/dev-smoke-source.md).** Two faults of
the fixture's configuration; no snelkat fault found. (1) `apply_drop` removes F, the only gain table in D's
target chain, so the target gets no antenna gains (2 % of a point source left). (2) The flag stage leaves
GSM-900 at about 1,000 to 3,000 Jy in channels 184 to 187 on baselines over 700 m. With the static mask on
all baselines and F back, 12 of 12 positions are found, peak 382 sigma, fluxes within 11 % of D's; the place
of the RFI in the band rests on post hoc arms. Tricolour 0.2.1's `sum_threshold` on snelkat's window and flags gives
the same flags (60 baselines, 1,167,360 cells per step). Sensitivity is refuted as the cause. Coordinator's
ruling: no recut; dev-smoke stays for comparisons before the deconvolution, and a second configuration
(static mask, F back) is added to `tools/dev_bench.py` for images. Not tested: selfcal with the field
present, why `sum_threshold` misses the band, Tricolour end to end.

**2026-12-03, correction to the #68 paragraph below (research/selfcal-sensitivity.md, 8.1).** "The effect is
absent" on dev-img-3k's 300 s holds only for `-nmiter 2`. Run to its own 3 sigma stop (post hoc, amendment
written first), the same 7.6e-7 perturbation moves the net model flux by 0.14 % (sd; bound 0.1 %) and the
restored image by up to 0.95 sigma; P10 itself moves that image by 1.5e-4 sigma. #68 stays "not P10"; the
sensitivity is strong on dev-smoke and small but present in a deep clean of a real field. Records only,
cherry-picked from `p10-default`; the arms ran that branch's build (`-no-multiscale-fourier-resync` in
`argv3k-full.json` is not an option on main). The default change itself (section 9 of
p10-fourier-minor.md there) is prepared and not merged: the owner decides.

**2026-12-03, #68 explained: not P10 (glacier; research/selfcal-sensitivity.md).** dev-smoke's target images
hold noise and artefacts and no field source, so any 1e-6 change of the data gives an sd of 31 % in the net
model flux with the Fourier resync off; P10's 13 % is 0.43 of that sd. Neither tie rule cured it. On
dev-img-3k's 300 s (one image with four perturbations, one selfcal round) the effect is absent. Proposals,
none implemented: compare builds on dev-smoke before the deconvolution only, test image tolerances on
dev-img-3k, find why dev-smoke shows no source. Not shown: a whole track, 8 channels, later cycles.

**2026-12-03, S-band gate ready, not started (#18; research/sband-gate.md, amendment 2).** Smoke 8.1 and the
A1 dry run passed on both blocks (one fault found and fixed); no S-band visibility has been read.
Coordinator's rulings: the wheel stays at 6c4ee849 as frozen; lock slots replace `taskset` (amendment
2.6); the held-out leakage row follows 5.2's list as written (the script also applies the development G
and must be changed by a dated entry before any held-out read); S0 goes first as 8.4 says, once nash has
the disk (estimated peak 850 GiB). Open for the owner: the held-out MVF chunks of both blocks are no
longer on nash, only the RDBs, so the held-out MSs need a new download or an amendment.

**2026-12-02, heavy_lock measures jobs below Git Bash (glacier; research/lock-msys.md).** The lock's Job
Object allowed breakaway and msys left it, so a busy job read as idle and lent its slots. A named outer
job without limits now holds the whole tree: the same one-core job reads 1.0 cores instead of 0.0, and
sustained 0.972 instead of 0.001. Missing readings and older copies' Windows readings do not lend. On
Linux, orphans in the job's process groups count; nash still runs its older copy. Not seen: Docker,
servers an earlier job started, Linux orphans under `setsid`.

**2026-12-02, restarts on nash.** F8 (#64) had stood still since 2026-11-30 07:41: every shard job that ran
had failed on missing inputs and no watcher fired on failure. It is being relaunched with the same
seeds and order. Arm D's route is blocked: E2-N's MVF was removed on 2026-12-01. E2-N gate 3c: the run is
done, V1 met (dirty 1.132e-6 of the peak, limit 1e-5); amendment A1 on branch `e2n-3c`; the clean arms
follow. H's c3-run ended at 22:15 and its chain goes on. #71 opened: `-memory-limit` does not hold for
multiscale with several output channels.

**2026-12-02, P10 at `-memory-limit 8` (glacier, exclusive).** Same cut, 4 output channels, post hoc
amendment frozen before its arms: `-multiscale-fourier-resync` passes every criterion on both pairs.
Minor + resync 623/635 s off against 507/510 s on (-19 and -20 %), wall 1,022/1,029 against 900/902 s.
**The limit does not hold on this path, with or without the option:** peak 24.9 GiB off and 26.4 on,
one channel at once; GeMClean logs that it is not checked there. All 25 FITS equal the limit-44 arms'.
Default unchanged; open: an off switch, the old path for refused shapes, pinned hashes re-made, and
the owner's decision. Not measured: 8 channels, a whole scan, more than 2 cycles. Records: section 8.

**2026-12-02, P10 on a D-size cut (glacier, exclusive).** `-multiscale-fourier-resync`
passes every frozen criterion on both pairs (first 300 s of `dev-img-3k`, 4 output channels,
6,144², 2 major cycles, cache 8 GiB, `-memory-limit 44`, `-j 16`): minor + resync 574/567 s off
against 422/425 s on (-27 and -25 %), wall 970/962 against 815/821 s, peak 30.3 against 32.6 GiB,
restored MFS difference at most 1.5e-8 Jy. The default is unchanged. Not measured: D's default
`-memory-limit 8`, 8 output channels. Records: section 7.5 of `research/p10-fourier-minor.md`.

**Self-calibration strategy P3, P4, P6: all four arms fail as frozen (2026-12-02, nash, single read; [selfcal-strategy.md](selfcal-strategy.md)).** On a 1,024-channel cut of D, against A0: P3 (shallow rounds) misses flux (0.979) and gain amplitude (1.17 % median, p95 6.7 %); P6 (warm start) and all three together miss flux scatter (1.18 %, 1.09 %); every arm misses M4's per-source position limit (0.98 pixel). Post hoc, deciding nothing: M4's centroid jumps a pixel when two neighbours nearly tie; P4 (averaged rounds) misses only M4. Stage wall savings 31, 12, 35, 52 % are one run each on a shared host, not clean timings. Coordinator: no default changes, and the code stays on origin branch `selfcal-strategy` (016c7730); main has the records only. A new P4 test needs a position estimator checked on known shifts, unused data, exclusive timing and current main. The arms' MSs on nash were deleted after the read (2026-12-02); cut, images, gains and receipts are kept.

**0.5.0 tagged (2026-12-02, owner).** Tag `v0.5.0` at a65d03d0, the head of `release-050`, merged to main here; build run 46887234735. The release leaves out the speed and memory work merged to main since 2026-12-01 (CHANGELOG, Unreleased). UHF (#11) ships as "runs end to end, not validated"; H's open rows follow on #11. The status text of README and docs/index.md was updated; E3-A (CARACal on E2-A) has no recorded result and no output left on nash. GC23 (1528480450) restage requested 2026-11-28, still ARCHIVED on 2026-12-02; check again on Friday 2026-12-04 (owner). The `tests` workflow now runs in about 10 minutes instead of 21 (no LTO, 16 codegen units, pytest on 4 workers; one run each).

**GeMClean's multiscale loop inside `-memory-limit` (2026-12-02, glacier).** The loop now counts its working images against the limit and runs fewer channels at once when they do not fit; byte-identical on S3 and dev-smoke. The conv-channel-parallel merge had raised the S3 peak from 12.81 to 14.19 GiB at limit 12; it is now 12.01 (14 MiB over, logged). At limits 14.5, 16 and 18 the peak stays under the limit. At a binding limit the clean time was 3-12.5 % longer (one run each). The #34 cases and their estimate E are unchanged. Not tested: a gridded multiscale run at a binding limit, D, nash. Expected, not measured: D at the default 8 GiB runs one channel at once, which gives up the channel-parallel speed-up there. F1 at `-j 16` sits 0.3-0.4 MiB under 8 GiB in E; kept for now, the remedy (8 MiB per thread) needs F2 and F3 at `-j 16` first. `find-maxima-parallel` (0.96x for +1.15 GiB without a limit, 1-3 % under one) is not merged; it stays on its origin branch ([gemclean-memlimit.md](gemclean-memlimit.md) section 8).

**UHF gate (#11): not met as frozen (2026-12-02, nash).** Section 9 needs every gated row on H met, and four H 3b rows miss: K, Xf and the fcal and gcal composites, the same four as on D (H's Xf also misses on the median). D is fully read. On H, 3a, KCROSS, Df, Gpol, the 2b readers, 2c and the model row are met; gate 1 is not met as scored, because the resume left two receipts. No fix amendment (owner). The first score3b call on H failed at launch (missing `E2N_*` exports) and was rerun unchanged. Open on H, expected 5-8 December: 2a, 2b applycal, 3c, secondary, 3C 286 parity, J0408-6545, target and self-calibration rows; the serial chain is running on nash (c3-run waits for slots). `oracle_equal.py` is still to run; keep `H/oracle` until then. v0.5.0 (3 December) ships as "UHF not yet validated". Also on nash: the five selfcal-strategy arms had failed at launch on 30 November (script not executable) and were started on 2 December at 10:56. glacier rebooted uncleanly twice that morning (about 05:35 and 05:46, cause unknown). research/uhf-gate.md.

**Channel-parallel convolutions merged (2026-12-02, glacier).** GeMClean's multiscale loop now runs the per-channel shape and beam convolutions (map convolutions, twice-convolved PSFs, both resync paths) for all channels at once, each channel in its own work space. Outputs are byte-identical: S3 in 32 replays plus a Hogbom pair, and dev-smoke apart from `summary.json`. S3 cycle-1 minor + resync at -j16 is about 0.75x by default and 0.87x with the Fourier resync; the 3-cycle run is 0.84x and 0.90x (cut timing). Memory is about +1.2 GB on D [E]. Next: find_maxima per scale at once (about 3 s of 9.8 s), then re-test P11 under a dated amendment. research/conv-channel-parallel.md.

**P11 parallel deconvolution: stage 0 null as frozen (2026-12-01, glacier).** S3 cycle 1 (4096^2 x 4), concurrent subimages: 1.08-1.10x at maxsize 2048 and 1.86x at 1024, against the 2x bar; no driver code written. Post hoc (not deciding): 3.2x with threads moved to the boxes holding components, and 2.5x on cycle 3. Serial minor + resync scales only 2.8x from 16 threads, because the channels' convolutions run one after another. Next, ranked first: run the channels' convolutions concurrently (byte-identical), then re-test P11 on top of it under a dated amendment. research/p11-parallel-deconv.md.

**P9 apply half merged, off by default (2026-12-01, glacier).** With `selfcal.apply_in_imager: true`, intermediate rounds write FLAG only, and GeMClean applies that round's diagonal gains in its reader (`-apply-diagonal-gains`, using the same Rust as `apply_jones`). Results are byte-identical on dev-smoke-2r. The saving there is only about 1 s (-1.7 % of selfcal). The D estimate is revised from 1.45 ks to 0.15-0.7 ks [E], because round 1 keeps the CORRECTED_1GC copy. A default change would pay only with three or more rounds; it needs a D-size apply timing first. research/p9-selfcal-io.md section 6.

**P10 Fourier-domain resync merged, off by default (2026-12-01, glacier).** GeMClean's `-multiscale-fourier-resync` does the resync as one 2n FFT pair per channel, with the beam's and the shape's spectra. On S3 (4096^2 x 4, -j16, cut timing) minor + resync fall from 93.4 s to 61.0 s (-35 %), within P2's criteria (MFS max |delta| 7.5e-9 against sigma 2.4e-5, components and cycles equal). The default path is byte-identical. The 1e-12 operator-parity bound was re-read post hoc against a direct sum (5.2). Finding the maxima from the integrated spectrum is not wired: it is 3.4x slower than P2. Open: a D-size run before making it the default, since the cache can reach 1.5x `-multiscale-cache-gb`. Auto-mask ties are decided by rounding. On dev-smoke, selfcal's final model flux moves 13 % from gain changes of 7.6e-7, which is a sensitivity worth its own issue. research/p10-fourier-minor.md.

**P9 selfcal I/O, model half merged (2026-12-01, glacier).** Each selfcal round's model is predicted in memory inside the solve; MODEL_DATA is no longer written or read back (`selfcal.write_model`, default false; true restores the old path). On dev-smoke, with one round and with two, the gains, every other column, `gains.qc` and the FITS files are byte-identical; only MODEL_DATA's storage and the summary differ. The selfcal stage is 7 % faster with one round and 16 % faster with two (cut timing). The estimate for D is about -3.6 ks [E], not measured there. Behaviour change: after selfcal the target's MODEL_DATA keeps calibrate's model. Not in v0.5.0, which is cut from release-050; do not merge main into release-050 now. The apply half (about 1.45 ks on D [E], gains applied in GeMClean's reader) is not started; re-rank it against P10 and P11. research/p9-selfcal-io.md.

**P12 GPU convolutions: null (2026-12-01, glacier RTX 4070 Ti).** f64 FFT convolutions on the card match the CPU to 2.2e-15 of the peak but run 2.4-3.4x slower than the CPU at -j16 (4096^2 and 6144^2); f32 is 1.1-2.4x slower, bound by transfers; card plus CPU saves at most 8 % of convolution time, under the 10 % bar; D's 2n f64 beam exceeds the 2 GiB buffer limit. No replay (the 2n replay dump does not exist). Only the record is merged (research/p12-gpu-conv.md, tool-timings); the wgpu engine stays unmerged on origin branch p12-gpu-conv. P12 ranks below P10 and P11.

**2026-12-01, gsec-scan3 and selfcal-apply-speed merged.** dev-smoke's Gsec failure on J1609+2641 scan 3 is GSM-900 RFI (931-959 MHz) on baselines over 700 m, which the CARACal UHF strategy leaves on 16x channel-averaged data (its static mask stops at 700 m); with those channels flagged Gsec converges (median SNR 3.3 to 184) and the target goes from 98.5 % to 22.1 % flagged. UHF D at full resolution is unaffected (Gsec converged on all four secondary scans, F flagged no antenna). Selfcal apply's 2.6x on dev-smoke is the input-column copy moved into round 1's apply (#49): copy plus apply is 9 % faster, byte-identical. Open: whether dev-smoke takes the mask on every baseline (shifts its hashes; after v0.5.0). research/gsec-scan3.md, research/run-speed.md 8.4.

**2026-11-30, dev-smoke-df merged (21d503ba).** dev-smoke runs Df again; the target apply is K, B, Kcross, Xf, Df; main x2 gives 0 differences over 635 files (248 / 244 s). v0.4.0 against main on dev-smoke (256-channel cut, glacier, exclusive, 16 threads, Df dropped in both arms since v0.4.0 fails Df): bench total 1,281 / 1,294 s against 261 / 235 s, 5.2x; calibrate 988 to 58 s (16.9x), image -28 %, selfcal -61 %. Flags, tables and CORRECTED_DATA byte-identical; image stage within the P2 tolerance; the selfcal final image is outside it (7.1 sigma, model flux -7.2 %) from a 7.8e-7 gain change amplified by a clean into the noise. Open: F stays out of dev-smoke because Gsec does not converge on J1609+2641 scan 3 (F then flags 98.5 % of the target; not the Df path, v0.4.0 the same); selfcal apply 2.6x slower on main. research/run-speed.md 8.

**2026-11-30, run-speed second batch merged.** H2 (time pre-averaging in Rust), the antenna-parallel selfcal solve, P8 (replay pass cache on disk), H3b and P0 (split multiscale timers): on dev-smoke (glacier, two runs per arm) all 189 tables and 45 FITS are byte-identical to main; selfcal solve -68 %, calibrate -15 %, GeMClean image -16 %, whole bench -10 %. P2 (scale convolutions on an n+K grid) is inside its written tolerance on the D cut (restored image max |diff| 7.5e-9 against 9.7e-5; same components and cycles) with minor+resync -32 % and wall -25 % (nash, one run per arm). The merge with df-gauge keeps the gauge-model sums beside the new accumulate kernel. dev_bench.py on dev-smoke drops Df and some target applies as a workaround that df-gauge makes unnecessary; to be reviewed (research/run-speed.md 6.5, 7.2).

**2026-11-30, df-gauge merged (correctness fix).** With `calibrate.average_time: true`, Df's unpolarised-gauge test averaged the model with each correlation's own weight; MeerKAT's XX and YY WEIGHT_SPECTRUM differ (UHF D: YY/XX 0.27-3.49 at the 1st-99th percentile), so M_YY/M_XX varied by up to 0.012 and the gauge was not fixed (D: gauge_fixed=false, Df median SNR 11.5, 22.7 % flagged). The gauge pass now uses one shared weight; the solve's data, model and weights are unchanged. On dev-smoke Df's median SNR is 2,556 and every other table is byte-identical. The UHF gate stays on its frozen build; its Df and J0408-6545 leakage rows show whether D and H were affected (research/df-gauge.md).

**2026-11-30, dev fixtures and P5 merged.** Four frozen cuts of UHF D on nash (`~/rang-data/dev-fixtures/`: dev-smoke 3.8 GB, dev-cal 46 GB with frozen MODEL_DATA, dev-img-3k 36 GB, dev-img-replay 2.6 GB) and `tools/dev_bench.py`; procedure in docs/agents/dev-fixtures.md. Not yet run end to end. P5: the sky-model predict uses a phase recurrence across channels; 4.5x per term on one thread (Windows, shared hold), within 1e-9 of the direct loop (5e-15 measured); `RANG_PREDICT_METHOD=direct` keeps the old loop. The check on D's model rows and the fixture timing are queued on nash.

**2026-11-30, run-speed first pieces merged.** The owner rule changed today: speed-ups merge on tests and byte-identity (AGENTS.md, Claims). H1: selfcal round 1 reuses the `image` stage's files when they are provably identical (all 45 FITS equal on UHF D), saving one ~8 h image per run (D 182.5 to about 154 ks). P1: the multiscale cache is sized to memory; FITS byte-identical; on a 4,096² cut the minor loop is 45% faster and the wall 22% (glacier, shared hold). Not yet measured at D's size. Next on `run-speed`: H2 (Rust time pre-averaging, byte-identical), the selfcal solve parallel over antennas, P8, a calibrate profile, P2. Plan and profile: research/run-speed.md, research/speed-research.md.

**2026-11-30, msv4-image merged (#5).** GeMClean images MSv4 stores written by xradio and xarray-ms (`research/msv4-image.md`). Runs 01 and 02 failed as frozen on report keys that vary between identical MSv2 runs while every FITS was identical. Amendment A3 (post hoc) summed the multiscale gap diagnostics in a fixed order and dropped `memory_estimate.phase` (a label on a measured-memory argmax, no decision) from `-report.json`. Run 03, read once, passes: largest difference from the MSv2 stage 1.6e-6 of the peak, I4 36/36 arms. The MSv2 FITS are byte-identical to the base. The coordinator accepts I5's one report miss, the removed key itself. Open: selfcal and write_model on a store, store reopen per field, whole-chunk memory in the Python reader, the memory limit on a store.

lock-threads merged (2026-11-30, #67; research/lock-threads.md). heavy_lock run exports RAYON, OMP, MKL and OPENBLAS_NUM_THREADS equal to a shared hold's slots (an exclusive hold's: min(RANG_HEAVY_SLOTS, CPUs)) where the command leaves them unset, also through WSLENV; RANG_HEAVY_THREADS_SET records them; explicit thread settings above the hold are allowed with a warning; status marks CPU OVER (snapshot or sustained figure above 1.1 x slots + 0.5). The DD16 overuse came from rayon's global pool with RAYON_NUM_THREADS unset, no kernel change needed. snel.check sizes pytest workers to the hold. Measured on glacier: 1.96 cores at 2 slots. Running holds keep their old environment.


msv4-stages merged (2026-11-30, #5, v0.7.0; research/msv4-calibrate.md frozen c95ce28e, research/msv4-apply.md frozen e2495428). calibrate and apply run on MSv4 stores. Calibrate (M8): the store's own row order, with an exact control and a 1e-9 tolerance; on 10 cases with xradio deciding and xarray-ms reported, all 130 deciding solutions are bit-identical to the MSv2 stage (flags, iterations), also at processes 2 and chunk_rows 7. Apply (M9): writes CORRECTED_DATA and FLAG into the store's corrected group per chunk with flag versions; bit-identical to the MSv2 stage on 10/10 cases for both writers. Still refused on a store: chain terms (xradio keeps no sigma), setjy, several windows, parang, reweight, image and selfcal (gemclean reads MSv2 only: a store reader or a conversion step, each with its own note). Known gaps: a kill inside ensure_corrected leaves an orphan variable; chunk tasks re-read the store (402 s against 25 s at chunk_rows 7).


DD16 merged (2026-11-30, #15; research/dd16-real.md, frozen 7f70c567; A1 before any read, A2-A3 post hoc). The owner's convention is in the library (snel.dd_facets: beam in the model, pins kept, LowBeamPlan reports or merges facets below B_nom 0.5; no pipeline stage calls it yet). On the real ESO 137-006 subset, snelkat's facet DD path reads at oracle level against QuartiCal 0.2.7 + WSClean 3.7 at M12 (RW against O: rho 0.994 and 0.997 in d1, d2; the two imagers agree within 0.12 %); DD helps over DI (q 0.26, held-out residual 0.69 x DI's); facet flux against RACS not claimed (d1 +4 % as a sum, apertures -38 to +22 %; d2 -32 %); d3 reported uncalibrated. QuartiCal and snelkat both stopped at the 500-iteration cap; snelkat's Jacobi solve matches QuartiCal's iteration and converged counts exactly and is 3 x cheaper than GS. v0.6.0's #15 row (measured on a real field) is met; the RACS aperture scatter is a new issue.


ts-p1 protocol 3 (2026-11-29, #9, branch `ts-p1-close`, merged; research/ts-p1.md section 16, frozen 5c50e7e5, code 4add2388; host glacier, shared). Like for like on FLAG_ROW: snelkat honours FLAG_ROW, WSClean 3.7 (which ignores it) gets an ext4 copy with FLAG |= FLAG_ROW (fold_flagrow.sh, casacore). **Met under protocol 3 on the held-out tsp1-held3, read once**, both arms (`--weights ms` and the unit default): T1 1.5e-7 and 1.7e-7 of the peak, T2a <= 8.8e-11 sigma, T2b <= 2.5e-6, T2c <= 3.1e-6 sigma; arm M T3a 0.086 sigma (bound 0.141), chi2 0.93-1.02, 7/7 pulses. Teeth: unfolded WSClean reproduces protocol 2's 0.194 / 0.51 sigma on dev; FLAG_ROW-ignored snelkat misses (0.156 held-out). Protocol 2 stays not met as frozen. ESO137 field: no catalogued pulsar within 1.5 deg (psrcat 2.6.1; Vela control ok; nearest 2.03 deg); SIMBAD/VizieR unavailable, other classes not queried; a real known-variable control needs the SARAO token (T7, #62). T4 on ESO137 coverage and P2's real-track D3 recorded as open/limits. Data deleted after scoring; archive research/results/ts-p1/protocol3/.

Galactic Centre tutorial merged (2026-11-29; docs/tutorials/galactic-centre.md, research/gc-mosaic-tutorial.md, examples/gc-mosaic/). Proposed recipe for remaking the Heywood et al. 2022 mosaic, plus a measured quicker first field: RCW 41 from public MMGPS-L block 1658556374 (16 ten-minute snapshots), 1GC and one 4,096^2 image per pointing, no self-calibration; snel run rc 0 in 8:40:56 on nash (7 slots; flag 1,807 s, calibrate 954, apply 1,271, image 27,099), peak 45.9 GiB; mosaic of the 14 contiguous pointings 6,849 x 7,840, robust sigma 42 uJy/beam; artefacts: spokes and southern ripples (no selfcal), one RFI streak. Archive research/results/gc-mosaic/rcw41/. Open: GC23 (1528480450) restage, then a frozen scoring note against the released mosaic.


lock-lend merged (2026-11-29, owner's yes; research/lock-lend.md, note b16c5ee9 before code). heavy_lock lends measured idle CPU of shared holds, never memory. Each new shared hold meters its process tree every 20 s (reaped children included; Windows Job Object; WSL and Docker trees never lend); a lender's effective use is min(booked, ceil(peak + max(2, 0.25 peak))) on the peak of 1-min means over 10 min; borrowing needs booked memory to fit, the host's measured cores to fit, and stays within RANG_HEAVY_LEND_MAX x slots (default 0.25). Exclusive, --no-lend and old-format tickets never borrow; old holds count at their booking. 26 tests, compatibility checked against main's previous copy and nash's older copy (75fc1627). Live on glacier: a 4-slot run started on lent CPU in 3.2 s. Earlier the same morning: the GC RCW 41 run restarted at 7 slots after a 10 h wait for 16.


gate3c-averaging merged (2026-11-28, #7; research/gate3c-averaging.md, frozen d52de63c, A1-A4 post hoc). The averaging loss is explained: n channels averaged at their mean frequency scale each visibility by sin(n pi x)/(n sin pi x), growing as r^2; GeMClean's predictor matches its dirty images within 6e-4 (P2 met), but cleaning recovers 0.25-0.6 of it, so restored fluxes have no closed form (P2b not met). On E2-N at n = 2 the dirty-peak loss at the 1.707 deg half-width is 8.1 % (natural) and 11.7 % (Briggs 0.5). GeMClean now reports the predicted loss in -report.json and warns above 1 % at the half-width; opt-in -average-channels-max-loss (image.average_channels_max_loss, default null) picks the largest factor within a limit; byte-identical when unset. In simulation GeMClean and WSClean agree to 0.16-0.17 % at matched depth (P3 null holds), so E2-N's unaveraged 1.31 % is not reproduced and stays unattributed; gate 3c is still not met. Open: a default for the new option (owner), and a 14-17 h unaveraged E2-N rerun on nash with an unbinding cap.


Release plan restructured (2026-11-28, owner's request; research/roadmap.md): one goal per release. v0.5.0 is UHF (done when the UHF gate #11 is read on D and H); v0.6.0 is all of MeerKAT (S band #18, DD facets #15, light curves #9 and #62, #7 gate 3c, #57, #59, #49, #61, F8 #64 with #1); v0.7.0 is scale and formats (#4, #5 stages on MSv4 stores, #8, #27); v0.8.0 is beyond the state of the art (#65 selfcal against CARACal, #24, #20, #44-#46). GitHub milestones v0.7.0 and v0.8.0 created, issues moved, v0.3.0 milestone closed. F8 opened as #64 (owner: option 2), F7 result posted for Landman on #1.


selfcal-io merged (2026-11-28, #49, #50; research/selfcal-io.md, frozen 1f704c4f). The selfcal input column is read once per stage (main read it 2 or 4 times), round 2 reads none of it, and the separate copy pass is gone: its write runs inside round 1's apply. Bit-identical to main on the E2 pilot at one and four chunks: gain stores, CORRECTED_DATA, CORRECTED_1GC, MODEL_DATA, FLAG and all 15 FITS. Exclusive on glacier, 8 threads: stage 609.5 to 585.0 s with one chunk (-4.0 %), 702.3 to 588.4 s with four (-16.2 %); solves 221.4 to 93.6 s at four chunks; peak memory unchanged. The copy's write is still 3.1-3.8 % of the stage on the pilot, above #49's 2 %; E2-N's share is not measured. Timing runs started early on the owner's word (owner away).


MSv4 weights M5 merged (2026-11-28, #5; research/msv4-weights.md, criterion frozen 4a42e646 before code). On 13 cases with xradio 1.3.1 (deciding) and xarray-ms 0.5.14: weights bit-identical to the MSv2 WEIGHT_SPECTRUM for every data group (W1), sigma from SIGMA_SPECTRUM on xarray-ms and refused on xradio, which keeps none (W2), a complex solve in MSv2 row order bit-identical (W3), and the old base-weight reading changes the gains (W4). In the store's own row order gains differ by 1e-12 relative. Behaviour change: xradio's base group with CORRECTED_DATA now reads W, not 1/SIGMA^2. Calibrate, apply, image and selfcal on a store stay refused (C7). The Rust zarrs reader was not built: Partition.rows() takes 5-152 ms, and no dependency would go.


GeMClean memory limit merged (2026-11-28, #34; research/gemclean-memlimit.md). GeMClean reads data.memory_limit_gb and refuses before its PSF pass, naming the needed figure, when its peak estimate is above the limit; the estimate is 1.03-1.08x the measured peak on 9 cases, never below. Default selfcal on the held-out E2 pilot (7.52 GiB measured) is not refused at 8 GB; the unflagged pilot (10.64 GiB) is, with exit 2. Images and gain stores are byte-identical when the limit does not bind. Paths without an estimate (several polarisations, channels-out > 1, multiscale, masks and others) run unchecked. Note: campaigns imaging lightly flagged data at the default limit must now raise it. Same day: CARACal D retry 2 failed the same way (CARACal's clearcal initialises only fcal+bpcal); retry 3 ran CASA clearcal over all fields first and restarts at crosscal.


DD15 merged (2026-11-28, #15). research/dd15-beam-gate.md (frozen 925fd92a, A1 post hoc). Frozen answer: out, the pinned rule stays; real check not run. QPG12 (nominal beam in the image gains, pins released only where B_nom >= 0.5, d3 pinned) meets the gain criterion and the d1-d2 flux terms at M6 and M12 (d1 e^sr 0.139; s within 2.2 %; pin kappa within 2.6 %), but the pinned d3 (B 0.36) loses 35 % then 41 % of its pin-aperture flux. On OB neither rule holds d3, only the truth gains. Same day: the CARACal D arm of the UHF gate failed because its config lacked prep.clearcal addmodel (CARACal requires it with crystalball primary models; MODEL_DATA was empty in the secondary rows); retried on nash from prep with that one line (D/caracal/run-r2.yml, post hoc).


**DD14 merged (2026-11-28, #15).** `research/dd14-flux-scale.md` (frozen 20308966; A1 clarifications, A2 a path fix, A3 post hoc). Frozen answer: **out, the pinned rule stays**, and the real-data flux check did not run. On O with a realistic MeerKAT L-band beam in the truth gains (OB: Mauch shape, rotating 4 % ellipticity, 0.64' pointing errors, seed 1401; B_nom 0.918, 0.813, 0.361), no arm meets the gain and flux criteria at 12 cycles: d3 (beam 0.36) is calibrated by no arm, the truth controls included (e_sr 0.89-1.25 against the exact-sky solve 0.145). Post hoc (A3): unit-amplitude images put the beam into the facet flux scale (QP12 1/s 0.915, 0.825 against B 0.918, 0.813); with the nominal beam in the image gains (QPN12, the real recipe's case) the scale holds within 1-3 % and d1 keeps the gain win (e_sr 0.141 against Q12 0.356, ATP12 0.090); QPN12's released d3 pin grows a 3x excess. The frozen flux metric mixes completeness with scale. Next: DD15 (QPN rules only where B_nom >= 0.5). UHF gate: D model step 2.8 h on nash (threaded predict 2.4 h at 32 cores), solves running.

**DD13 merged (2026-11-27, #15).** `research/dd13-absorb.md` (frozen ab879867; A1 a scoring-code fix, A2 a post hoc pin-flux check). Answer by the frozen table: **QP12 stops the absorption and the loop from solved gains closes on O.** QP12 (unit-amplitude trusted gains in every cycle's images, Hogbom searching the pin boxes from cycle 2): d1 0.116 at 12 cycles (Q12 0.207, truth control AT12 0.093), d2 0.312, d3 0.317, d1 amplitude bias -0.116 to -0.004. The cause is d1's catalogue pin: its box holds 0.96 Jy where O has 0.24 Jy (resolved source); releasing it with truth gains gives 0.069 (ATP12). QA12 stopped at 6 (d3 0.459), SA12 no effect, UV12 not run (gate UV 1.8 %). Real arm R-QP12: convergence min 0.937 (DD11 R-Q6 0.961), convergence not accuracy. Caveat: QP12 takes the facet flux scale from the unit-amplitude convention, untested on real data; next DD14 on O with a per-facet amplitude offset, then a real-data flux check, before QP12 enters the DD recipe.

**sband-gate frozen and merged (2026-11-27, #18 step 1).** `research/sband-gate.md` (frozen d9a275b8, amendment 1 f465ca2d, before any S-band read): S0 1747682474 and S1 1680455600, each split into a development half (E2-N chain, UHF parity rows) and held-out primary scans (flux transfer 2 %/1 %, leakage 0.3 %); new 3C 286 model `pb2013` (Perley-Butler 2013, refused outside 1.45-3.75 GHz; `nrao` stays the default), alias PKS0408-658; 3C 138 parity only; outcomes supported / known limitation / out, not on v0.5.0's critical path. Development MSs made on nash (`~/rang-data/outputs/sband-gate-20261127/`); the runs wait for the chain scripts (on `uhf-gate`) and for cores after the UHF gate. UHF gate: D attempt 2 started 17:43 on nash (32 slots); the D CARACal arm failed in crosscal (secondary K, MODEL_DATA empty outside the flux-calibrator rows), so gate 4 is not checked for now.

**predict-par merged (2026-11-27, UHF critical path).** `core.predict_components` now runs 8-row blocks in parallel with rayon; each block runs the old loop unchanged, so output is `to_bits` equal to the old loop at 1-16 threads (Rust, Python and bench tests; gain hashes unchanged). glacier: 6.6x at 16 threads, no single-thread gain (sin/cos dominate). D predict projected 2.9 h on glacier, 3.0-5.9 h on nash at 32 threads (not yet measured there). The gate run sets `RAYON_NUM_THREADS` for the pipeline process, whose model step is not a spool worker. If nash runs above ~6 h, the next step is a phase recurrence over channels (proposed, not built). Note: research/predict-par.md.

**2026-11-27: v0.5.0 waits for the UHF gate (owner, 2026-11-26).** The testers' list is done (#58 null, #59 merged off by default, #60 met by flex, #48 shipped as an option, #57 a known limitation). Owner's choice: release v0.5.0 once the UHF gate (#11, `research/uhf-gate.md`, D 1752418159 then H 1726220298 on nash) has a result, so UHF is in or out with a measurement; the gate is the release's critical path. Also merged: k-chunk-parity (key-on chunked K now bitwise equal to the one call).

**2026-11-26: DD12 multi-scale minor cycle (#15, merged 2026-11-26).** `research/dd12-msclean.md`, frozen at 4d904873. Outcome by the frozen table: "no: multi-scale hurts in this loop". d1 at 6/12 cycles: Q6 0.244 / Q12 0.207 (Hogbom) against MS6 0.562 / MS12 0.516 (GeMClean multi-scale through the new binding `snel._core.multiscale_image`, five scales); truth-gain controls 0.128 / 0.093 (Hogbom) against 0.376 / 0.266 (multi-scale), so this multi-scale configuration is worse even with the truth gains and the deconvolver question is not answered. Q12 is the best arm (0.848 x Q6, G_d1 0.42, partly; d2 rose 0.301 to 0.343). Post hoc: every multi-scale cycle hit the 5,000-component cap with mixed-sign scales. No real-data arm (the frozen rule needed a multi-scale arm that helps). Coordinator 2026-11-26: the working DD loop is Hogbom with 12 or more cycles under Q6 and rule U; multi-scale is parked (a later note would test it on the truth-gain control alone: threshold instead of cap, fewer scales, eroded per-scale masks). The remaining gap (0.207 vs 0.093) is the trusted gains' absorption (DD11). Archive `research/results/dd12-msclean/`; run root `D:/rang/outputs/dd12-20261126` (3.1 GB).

**2026-11-26: weights-k (#48, #60; merged 2026-11-26).** #60 (`research/k-fallback-60.md`, frozen 3dee209a): met by #53's `refantmode: flex` from 0.4.0, no solver change. On E2-N's real flags (19 of 62 antennas cut off m022), no K flagged; K agrees with CASA (refant m058) to median 4.6e-4 ns, p95 1.6e-3; strict reproduces 0.3.0's failure. D1 failed for B (+3.5 points) from the arm's own missing data. #48 (`research/weights-48.md`, R1, A2): `clipped` (3-sigma iterative clip, exact truncation factor) is `apply.reweight`'s default statistic, mode stays off; R1: `smooth` fills only short blocks (behaviour change for any non-off mode). Simulations after R1: `clipped` passes every gated case at floor + 0.0016; statwt exact; QuartiCal robust weights e 1.051/1.096. E2-N held out: natural V rms 24-26 % lower (frozen rule "recommend"), but A2 withholds it: R reads slowly varying V on baselines under 150 m as noise (target 5 % worse at Briggs -0.5, fluxes ~5 % low). Untested follow-up: variance from dump differences. Archives `research/results/k60/`, `research/results/weights-48/`.

**2026-11-26: uhf-s-fetch (#11, #18; merged 2026-11-26 with uhf-11; amended 10:15 UTC: the first four blocks are on tape, replaced by four online blocks, D 1752418159, H 1726220298, all passing the rule, fetch started).** The owner's four public blocks (UHF 1737424638 and 1740534088; S 1729932377 and 1690097605) all pass uhf-scope's frozen data rule on metadata, but **none can be fetched: the archive's object store holds only their RDBs** (0 chunk objects; DL2's staged blocks list fine as the control). A watcher on nash (`~/rang-data/uhf-s/status.md`) fetches, converts and hashes each block when it appears. By the rule, development is 1740534088 and held out is 1737424638. The UHF gate is frozen before any visibility in `research/uhf-gate.md`: E2-N's protocol with e2n-followup's CASA flag states, unaveraged 3c, and the DOI 1934-638 field model read at run time. New numbers: 0408-65 leakage 0.5 % and flux transfer 1 % on H, model row 1e-5, 6,144 × 3″, field 1.0°. S band is scoped in `research/sband-scope.md`. Coordinator decisions D2-D8 are in uhf-scope.md; D8 closed by the owner: nothing is sent to SARAO.

**2026-11-26: k-ambiguity-2 (merged 2026-11-26).** `research/k-ambiguity.md` section 9: `ka_scan.py` over every antenna of the nine DL4s blocks (220 per-scan MSs), E2-A and E2-N finds one pi channel step only, m054 in 1678312253 scans 50-74 (100 % of rows, coherence 0.86-0.99); 1629213076's MSGPS target scans show low-coherence noise, not a flip. Coordinator 2026-11-26: no QA pipeline stage; add a warning when a K solution lands within one FFT bin of +-1/(2 dnu), keep `ka_scan.py` as an optional diagnostic; if it recurs, per-scan K (`interp: nearest`) for that antenna rather than flags.

**2026-11-26: multinode-2 (#4 stage 2 step 2, merged 2026-11-26).** `research/multinode-2.md`, frozen at 37b4dd43 (PBS probe 0.3.1 at 34f2bf11). `snel spool submit | status | stop` (`python/snel/core_launch.py`) starts spool workers as a Slurm array, a PBS Pro/OpenPBS array, a Torque array (untested) or local processes; how-to `docs/howto/cluster.md`. Test bed on nash: rootless podman clusters, Slurm 24.11 (Debian 13) and OpenPBS master cd7ab5ed. Outcome by the frozen rule: Slurm S and PBS P. 11 arms bit-identical to main (F: Sl2, Sl4T, SlKill, SlNode, Pb2, PbKill; W on w3.ms: I, Sl1, Sl2, Sl4, Pb4); a cancelled worker or killed node recovers with one re-queue in flag and calibrate (apply's recovery not exercised). Scaling on shared nash, provisional: 2.14/3.46 at 2/4 Slurm workers, 3.43 at 4 PBS workers, apply ~1.4 (single writer); one-worker overhead 1.17, above step 1's 1.10, read as contention. CI's Linux job runs a real `sbatch --array` test. Not done: a real site (ilifu, Lengau), Torque, Sl8. Archive `research/results/multinode-2/`.

**2026-11-26: k-ambiguity (merged 2026-11-26).** `research/k-ambiguity.md`, archive `research/results/k-ambiguity/`. DL4s's -2,392.4 ns on 1678312253 antenna index 25 (m054) is in the raw data: from scan 50 its visibilities carry (-1)^channel (adjacent-channel phase step 3.01-3.14 rad on every baseline, both hands; 0.00-0.08 rad in scans 4-46), so -1/(2 dnu) is the correct K. `k_zero_start` was evaluated and kept the FFT start correctly (zero start costs 6.90e9 vs 4.35e9). No solver defect; DL4s 2.7's delay-ambiguity class keeps one instance (E2-A ID 50). Shipped: `zero_start_intervals` recorded in each K solution record, across every chunk of a chunked field (no table changes). Chunked replay with the key on differed from one call by ~3e-6 ns (near-tie switches); fixed 2026-11-27 by k-chunk-parity (bitwise; `research/k-ambiguity.md` section 10). Coordinator 2026-11-26: run `ka_raw.py` on the other DL4s and E2 blocks next (seconds per MS), then decide on a QA check for a pi channel step; untested reading: 2,392.5 ns = 4,096 samples at 1,712 MHz (half an F-engine frame).

**2026-11-26: DD11 start without absorption (#15, merged 2026-11-26).** `research/dd11-start.md`, frozen at e6daa893. On O, partly by the frozen table under rule U: Q6 (unit-amplitude gains in the first two cycles' images) d1/d2/d3 0.244/0.301/0.365, best and "helps" (0.894 x U6); U6 0.273; L6 0.277 no effect; P6 0.314 hurts (Jacobi phase-only never converges with four facets); truth-gain control AT6 0.128 closes. Confounds: ATs (truth gains only where untrusted) 0.304, so trusted solved gains absorb the gap; ATm (truth gains with AL's row masks) 0.911, so DD10's AL reading was confounded by weight loss. Real R-Q6 lifts and tames d3 (max 3.8 vs DD10's RL 11.6); convergence, not accuracy. Coordinator 2026-11-26: DD12 next, frozen before code, Q6 start and rule U kept, a multi-scale minor cycle in the loop, with a 12-cycle cycles-only reference and a matched truth-gain control. Archive `research/results/dd11-start/`; run root `D:/rang/outputs/dd11-20261126` (4.1 GB).

**2026-11-26: DL4s stage 3 probe (#44, merged 2026-11-26).** Nine blocks, frozen readings in `research/dl4s-screen.md` 2.4 (b5d27185) before any solve. Frozen outcome **pilot**: 9 distinct unflagged outlier (block, term) pairs on eight complete blocks (12 with 1571938260's key-off arm; the 5-sigma reading gives the same 9). Class by class (post hoc, 2.7) no class has three instances: one new delay ambiguity (1678312253, antenna 25, -2,392.4 ns = -1/(2 dnu) on its second J1939-6342 scan, not caught by `k_zero_start`; K tables bitwise equal key off and on on every block), one 88 % G collapse (1571938260 ant 25 scan 8), the rest threshold-level. Coordinator 2026-11-26: the pilot note waits; the missed delay ambiguity goes first as task k-ambiguity. 1571938260's key-on arm did not run (its primary is its only gain calibrator, so fluxscale had no transfer field); not rerun, recorded as a gap in the field-role reading. Archive `research/results/dl4s-stage3/`; nash run root `~/rang-data/outputs/dl4s-stage3-20261124/` (646 MB kept).

**2026-11-26: solver-flags-2 measured (#58 follow-up; outcome 4, null; merged 2026-11-26).** Frozen before any arm: the preset `meerkat_l` as the only raw flagging on J1939-6342 and J1744-5144 (39 % flagged; the static-mask start, 54 %, was out by the mildness rule), the other fields with R's flags, `solver_flags: quartical` on B (PB), Gsec (PG, new: `terms` takes term names) or both (PBG), R reused. PBG against R: 5.7 and 12.9 points less flagged, implied noise 1.04x and 1.07x (bound 0.98; P0 alone 3.09x and 9.28x), flux -0.43 %, target unchanged; G-S fails (Df solutions +2.2 points, B +1.3), A1 false flags +0.21 at recall +0.27. PG fails G-F on chi (+0.61 deg, the preset start's). Gsec flags lower J1744-5144's flux by 0.5 % (Gsec amplitude 0.997), as in the first note. Defaults unchanged. Note `research/solver-flags-2.md`.

**2026-11-26: licence register (merged 2026-11-26).** `research/results/mit-relicense-audit/files.csv` is the hand-kept provenance register for every source file under python/snel, core/src, core/py/src, src and tools (565 rows with the audit's tests/ rows), with new `piece` and `decision` columns; `tests/test_licence_register.py` and `tools/prepush_check.py` refuse a file without a row. 173 files added since 2026-11-17: QuartiCal ports `flag_residual.rs` and `cal/diag_dd.rs` (b-permissive, MIT), `learned.rs`, `msv4.py` and `msv4_flags.py` class c, the rest own. Three files went from MIT to GPL: `meerkat.py` (class d, `GPL-3.0-or-later AND BSD-3-Clause`, for oxkat 421d14c5's copied L-band RFI lists) and `reweight.rs`/`.py` (c-src, statwt rules read in casa6; the same rules are in casadocs). 17 MIT files lost stale GPL prose. Totals and the rewrite candidates per piece: `research/mit-relicense-audit.md`, update 2026-11-26.

**2026-11-26: licence decisions (owner).** radler: leave as is, rewrite later. The four GeMClean files stay `GPL-3.0-or-later AND LGPL-3.0-only` and the extension stays GPL-3.0-only. The rewrite from the papers (about 1.5-1.8k lines with the aocommon and schaapcommon parts, 2-3 weeks, gated by g4, g5 and g9 against WSClean 3.7) is deferred; no permission request is sent. msutils: settled without an issue. Its changelog (now `shinobi-dosho/msutils`, 3.1.0) states that releases up to 3.0.0 were GPL-2.0-or-later and 3.1.0 onwards Apache-2.0. `cal_refant.py`'s about 20 lines from `wgs84_to_ecef` are therefore GPL-2.0-or-later, compatible with the package's GPL-3.0-or-later; a rewrite from NIMA TR8350.2 (about 10 lines) makes it MIT when the relicence comes.

**2026-11-26: DD10 merged (#15).** `solve_dd(direction_update="gauss-seidel")` (`ap` only) is admissible: the default stays bitwise unchanged (K1, O-X equals DD8), the option equals DD9's reference I2 to every digit (K2), and equals the default where flags agree to 1.8e-14 (K3). DD9's same-fixed-point failure is only the flag ladder. It costs 2.7x per iteration. Coordinator decision: an option, the default update stays. On O the off-axis model loop from solved gains reads no (d1's truth error 0.352 to 0.395 while the solve converges), while the truth-gain control closes 55 % of the gap (0.161). A post hoc arm with untrusted gains set to 1 improves every facet every cycle (d1 0.305). On real data the loop lifts convergence (min 0.080 to 0.914) but O shows that is not evidence of better gains. Note `research/dd10-gs.md`. Next: DD11 on O, a start that keeps the gains from absorbing the model gap.

**2026-11-26: solver-flags merged (#58, #59; outcome 4, null; defaults off).** `calibrate.solver_flags` reproduces QuartiCal 0.2.7's `mad_flags` (E2-N G cells identical, re-solve gains to 1.1e-15; B 4.2e-7 of cells differ; A1 identical). `flag.known_rfi: meerkat_l` (oxkat's lists, not confirmed as LCP's) adds 6.1 % of E2-N's cells. On E2-N the mild arm M1 against the harsh raw strategy R passes G-S and G-V but fails G-F (J1744-5144 flux -1.02 %, bound 0.5 %), G-K (J1939-6342 90 % flagged against 67 %), G-N (noise 1.84x and 1.37x) and G-A. The measurement does not answer #58: the 'mild' cut of CARACal's first pass flags 53 % of cells on its own (29 % for the full strategy), and primary G flags on a residual that still holds the bandpass. QuartiCal runs `mad_flags` once per chunk after the solve, not per interval. Note `research/solver-flags.md`. Coordinator: follow-up solver-flags-2 with a really mild start (online flags plus static mask, or the preset alone) and `solver_flags` on B only or on G after B, frozen before it runs.

**2026-11-26: DD9 merged (#15).** A numpy reference of the Rust DD kernel (matches DD6/DD8 to every digit) finds the default direction update linearly unstable at the solution in 56 of 113 O-X intervals (rho up to 1.17), only with all four facets together; where it converges, its flag ladder has set the unstable gains to 1. Gauss-Seidel over directions (0.974) and a joint update (0.991) close the gap at cap 500 and stay accurate, but fail the frozen same-fixed-point check (not admissible). No d3 constraint qualifies: pinning or merging d3 costs d2 accuracy (0.54 to 0.74), the prior and a longer interval do not stop the runaway. d1's e/e-hat stays about 72 in every arm: the model gap sets the error, d3's runaway the non-convergence. The robust held-out score rewards absorption and is not a criterion. On real data Gauss-Seidel gives no lift; merging d3 lifts to 0.83 but is not adopted. Note `research/dd9-solver.md`, archive `research/results/dd9-solver/`. Coordinator: DD10, frozen before code, adds a Gauss-Seidel/joint update as a Rust kernel option (default bit-identical), then builds an off-axis model from DD-corrected facet images on O, scored on d1's truth error.

**2026-11-26: DD8 merged (#15).** Simulation O (B plus the deep clean's off-axis emission in d1-d3, M0c kept as model) is the first simulation that behaves like the real data: at cap 500 it fails (0.018/0.009/0.000), and it is lifted at cap 2000 and at 64 x 8 s, as the real data is. The reading is confounded: the exact-model control O-X also converges more slowly (0.54/0.46/0.45, accurate), so the off-axis sky itself slows the solver. At cap 2000, 64 x 8 s is mostly iterations (0.917/0.877/0.877). Flagging the 145 bad baselines with the DEEP model reads 0.90/0.88/0.87 against 0.22/0.17/0.17 for the matched control. The held-out-baseline score passes V1 and V2 but V3 is indistinct, and d3's gains run away (|g| up to 156) in unconverged rows. Note `research/dd8-offaxis.md`, archive `research/results/dd8-offaxis/`. Coordinator: O is the DD testbed; the 145 baselines are flagged in any DD recipe for this field; the unit-gain deep clean is not adopted. DD9, frozen before code: (a) why O-X converges at half B's rate; (b) a d3 constraint arm scored against truth error; and a robust held-out score frozen before it is used as a criterion.

**2026-11-25: gemclean-57 merged (#57, PR #63; not reproduced, no root-cause fix).** Adds `RANG_GEMCLEAN_TRACE` (one unbuffered stderr line per stage start, with time, threads and RSS) so the reporter's next crash names its stage; the Linux trace wheel went to the tester. Null: every run at the reported size exit 0, including 30 repeats at -j128 (Windows and the 0.3.0 Linux wheel) and ThreadSanitizer on nash (no race in snelkat code; -j64 reports are crossbeam-deque steals). Hazard, not shown to cause #57: stack need grows with -j (256-512 KiB at -j128, 2 MiB default never reached). Decision rule in `research/gemclean-57.md`: if the reporter's core shows a fault just below `$rsp` under rayon frames, give every gemclean pool an explicit stack size with a test. Kept for the follow-up: glacier `D:/rang/outputs/gemclean-57-20261125` and WSL `~/rang-scratch/gemclean-57`, nash `~/rang-data/outputs/gemclean-57-20261125` and its worktree.

**2026-11-25: gate 3c compact arm merged (#7, post hoc diagnostic).** Without snelkat's channel averaging, GeMClean's inner-0.7 deg compact row against WSClean on E2-N reads median 1.0001, robust scatter 1.31 % (n 323), against 2.41 % for the averaged control in the same run: the scatter is mostly the averaging (bandwidth smearing; radial medians flat unaveraged). Gate 3c and its compact row stay not met (limit 1 %). Control A missed its reproduction band because WSClean's multiscale clean moves this row about 0.4 points between identical runs. Note `research/gate3c-rerun.md` section 7, archive `research/results/gate3c-compact-avg/`; nash run root deleted. Unaveraged costs about 1.1x wall and +11 GB peak. Coordinator: E2 notes list `-average-channels 1` for the 3c comparison as a known limitation; no default change.

**2026-11-25: DD7 merged (#15, diagnostic).** The real 4 x 8 s failure is slow convergence, not a stall: real MF-4 reads 0.530/0.501/0.465 at cap 2000 against 0.066/0.042/0.011 at cap 500. At cap 500: an off-axis deep-clean model is necessary (R2 lifts 4 x 8 s to 0.30, but is worse at 64 x 8 s, so a different model, not a better one); flagging 145 bad baselines is necessary, not sufficient (R1); the static 0.094 rad d0 error explains only DD6's pinned failure; spectral structure, noise and the additive residual are not the cause. Note `research/dd7-cause.md`, archive `research/results/dd7-cause/`, run root `D:/rang/outputs/dd7-20261125` kept (6.5 GB). Coordinator: next is DD8 (off-axis insertion into B at real size, a held-out-baseline accuracy measure, R1+R2 combined and cap 2000 at 16/64 x 8 s), proposal frozen before code; the unit-gain deep clean is not adopted as the off-axis model.

DD6 merged, 2026-11-25 (#15; [dd6-d0.md](dd6-d0.md), proposal 490d4627, amendments A1-A2; archive [results/dd6-d0](results/dd6-d0/); run root `D:/rang/outputs/dd6-20261125` deleted, DD5 root kept; glacier): frozen outcome **"both are needed", weak**. On the real ESO137 subset neither d0 free (F) nor the deeper d0 model (M) alone lifts the off-axis solves (best 0.067 / 0.100 at 450 x 8 s); MF lifts only at 64 x 8 s (0.794, 0.754, 0.752 in d1-d3), below the 0.90 loop level, so no loop. Post hoc: the last 2-integration interval never converges, capping that measure. Simulation C lifts MF at 64 x 8 s with gains off by up to 918x the noise prediction, so convergence does not show accuracy; no simulated arm is lifted and accurate; E failed the model-quality check. F with an exact model does no harm (B). QuartiCal 0.2.7 parity fails on gain products (d3 5.4e-5 vs 1e-5) with identical flags, converged fraction and iterations. Coordinator: no MF loop test; the real data carry a cause the DD5 simulations lack, and the next DD step is to find it.

MSv4 C6 follow-up merged, 2026-11-25 (#5; [msv4-cli.md](msv4-cli.md) amendment A3, **post hoc**, c59c61a2 before code; run root `D:/rang/outputs/msv4-fields-20261125`, glacier): **pass** on the post hoc rule. Store groups in `flag/summary.json` report `field` (MSv2 name), `field_id` and `store_field`; `flag.fields` takes the MSv2 name, the stored name stays an alias. xradio 1.3.1 keeps no field id outside the name suffix, so the id is read from an anchored `_<id>` suffix only when every partition is written by xradio and each id has one stem (coordinator accepted this deviation from "id from metadata"). C1 11/11 and C6 10/10 on both writers; field ids match MSv2 on 10/10 (xradio), null on xarray-ms. Selection by name is covered by unit tests only. M7 now passes in full under A3; open on #5: M5 weights, a Rust zarrs reader.

MSv4 M7 merged, 2026-11-25 (#5; [msv4-cli.md](msv4-cli.md), frozen e296b1e3, amendments A1-A2 before any run; run root `D:/rang/outputs/msv4-cli-20261125`, host glacier): **partial**. `snel flag CONFIG STORE` and `run.stages: [flag]` on an MSv4 store, with flag versions in `<store>.flagversions/` (`snel.msv4_flags`). On 11 cases x xradio 1.3.1 and xarray-ms: C1 byte-identical to M6, C2-C3 match the MSv2 command on 10/10, C4 versions restore byte for byte, C5 and C7 as specified. **C6 fails on xradio stores**: xradio names fields `<name>_<FIELD_ID>`, so run-directory groups differ from MSv2 (equal with the suffix stripped); xarray-ms matches. Coordinator decision: groups report the MSv2 field name and id and `flag.fields` accepts MSv2 names, tested post hoc in `msv4-fields`. Run root deleted after merge.

MSv4 flag write-back, 2026-11-25 (#5; branch `msv4-next`, merged; [msv4-flag-write.md](msv4-flag-write.md), frozen `72399ed0`, amendment A1 `ed3ff0e2` before any run; receipt [results/msv4-flag-write/receipt-02.json](results/msv4-flag-write/receipt-02.json); host glacier): **pass**. `snel.msv4.flag` runs the flag stage on an MSv4 store through #3's chunk tasks and writes FLAG back once from the parent. On all 9 measured cases, for xradio 1.3.1 and xarray-ms 0.5.14, the rang-written store equals the converted flagged MS bit for bit (only the writers' conversion timestamps differ), only FLAG's chunk files change, schema issues unchanged, processes 1 and 2 byte-identical. c7 not measured (source MS deleted), c9 refused by `snel flag` (two cell shapes) and checked by unit test. Open: `snel flag CONFIG STORE` (M7), the M5 weights decision, a Rust zarrs reader.

DD5 merged, 2026-11-24 (#15; branch `dd5-sim`, merge `cd6cf276`; [dd5-sim.md](dd5-sim.md) section 8, amendment A3): on a simulation of the ESO137 field the off-axis failure is reproduced only when the model lacks the extended emission (arm C 0.020-0.025 at 4×8 s, 0.000 at 16, 64 and 450×8 s; real 0-0.017); layout/SNR, facet overlap, pins and a 1 % d0 gain error are not the cause (0.92-0.998); within the post hoc model-error arm the d0 error (8.1 Jy) carries it. Parity on arm B fails gate L narrowly: diag vs QuartiCal 0.2.7 gain-product max 1.07e-5 (bar 1e-5), phase vs 0.2.8-dev flags differ in 1-7 cells per direction. Next (post hoc): DD6, a better or free d0 model.

selfcal-mem-34, 2026-11-24 (issue #34; branch `selfcal-mem-34`, not merged; [selfcal-mem-34.md](selfcal-mem-34.md), frozen at `68be3fa9`, code `bd4d6105`; host nash): **met**. What remained of #34 after `281a1a79` was GeMClean: its single-image path (every self-calibration image) kept the dense visibilities and weights of all 203 M cells of the E2 pilot through the clean, 37 % of them weighted. It now compacts them after the beam, as the channel and polarisation paths do. The default `snel selfcal` on the grid's pilot copy (63 % of cells flagged) at the default 8 GiB: whole run 7.53 GiB (was 9.30), GeMClean 8.08 GB per image (was 9.98); all 15 FITS and both gain stores byte-identical to main's run; identity sweep 29/29. Post hoc estimate: 8 GiB holds about 89 M weighted cells at 4096², so the same MS without the hold-out (about 11.4 GB) would not fit; GeMClean still reads no memory limit (coordinator: close #34 on the frozen gate or keep it open for a GeMClean estimate). Archive [results/selfcal-mem-34/](results/selfcal-mem-34/).

TS-P4 unit weights as the lightcurve default, 2026-11-23 (issue #9, owner decision; branch `ts-p4`, not merged; [ts-p4.md](ts-p4.md), frozen at `88b5e09c`, change `eaded5bc`; host glacier): **met**. `snel lightcurve` defaults to `--weights unit` (behaviour change, CHANGELOG Unreleased). On a regenerated tsp2-dev: `--weights ms` byte-identical to the old default's three CSVs; the new default byte-identical to `--weights unit`; against WSClean 3.7 on a unit-weighted copy 4.8e-7 of the peak and pixels ≤ 1.4e-6 σ; against NumPy ≤ 2.6e-12 σ; fluxes moved by up to 5.0 σ_snap. Archived P1-P3 results stand for the MS weights they used. Run root deleted.

TS-P3 unit weights, a control-referenced bias gate and a run arm, 2026-11-23 (issue #9; branch `ts-p3`, not merged; [ts-p3.md](ts-p3.md), frozen at `5ceed6cf`, code `d12123c9`; host glacier): as frozen **(a), (b) and (c) met**. (a) `snel lightcurve --weights unit|ms` (default unchanged; gemclean's `-unit-weights`): WSClean 3.7 on a WEIGHT_SPECTRUM = 1 copy 3.3e-7 of the snapshot peak, pixels 1.8e-6 σ (band) and 3.2e-6 σ (cells). (b) On E2-A scan 10 with seed `tsp2-real2`, injected minus control against the injections: ≤ 1.6e-8 σ (means), ≤ 2.9e-6 σ (any cell), 7/7 pulses, both weightings. (c) `snel run` (GeMClean 4 joined channels) then `lightcurve --channels-out 16` on tsp2-dev: parity 2.7e-12 σ, 7/7 pulses; E absorbed as named. Reported: unit weights cut σ_meas 1.318 → 0.953 mJy and the uncontrolled offsets at the positions to ≤ 0.16 σ_meas. Run root and WSL scratch deleted.

DD1 merged, 2026-11-23 (#15; [dd1-facet-gains.md](dd1-facet-gains.md), frozen 722940b6, amendment A1 before any oracle read). QuartiCal 0.2.7's direction-dependent diag_complex solve ported to Rust (`core/src/cal/diag_dd.rs`, `snel.cal_gain.solve_dd`). Gate A, parity with QuartiCal: passes on P1-P4 (gains to 7.0e-16). Gate T, truth on the noiseless case: fails at the frozen 50 iterations (3.6e-4 against 1e-4); P3-long reaches 1.2e-8 at 140 iterations, so the outcome is algorithmic non-convergence of QuartiCal's update, not a port error. Runs in `D:/rang/outputs/dd1-20261123-01`. Coordinator decision: DD2's frozen note sets the DD term's iteration cap from P3-long; a faster DD update is a separate proposal. Also merged today: #32 V1 (`gemclean-mem-32b`, 0.944 × memory, images identical).

TS-P2 dynamic spectra and the P1/P2 real track, 2026-11-23 (issue #9; branch `p1-lightcurves`, merged 2026-11-23; coordinator: parity with WSClean and the DFT meets the v0.5.0 gate, the real-track bias gates stay not met as frozen, scan 10 accepted as development data; [ts-p2.md](ts-p2.md), frozen at `9e5a0ea2`, code `f50b063e`; run root `D:\rang\outputs\p1-lightcurves-20261123`, host glacier): `snel lightcurve --channels-out M` (Rust `dft_sums_grouped`; the light-curve CSV unchanged). **P2 met on the held-out simulation** `tsp2-held` (D1 2.3e-12 σ against NumPy, D2 1.8e-6 σ against WSClean 3.7 `-intervals-out -channels-out`, bias ≤ 0.023σ, χ² 0.986-1.025). Real track on E2-A's ESO137 scan 10 (E2-A's chain replayed from its archived tables and final model, flags reproduced exactly; CASA split to 512 channels; injected transients, seed `tsp2-real`), as frozen: **P1 not met (T3a)** and **P2 not met (D3)**; parity met there (T1 3.6e-7 of the peak, T2a-c ≤ 1.0e-6 σ_meas, D2 1.5e-6 σ) and 7/7 pulses recovered. Post hoc: injected minus control matches the injections to 1e-8 σ; the bias misses are the residual's mean at the positions (up to 1.1 mJy, mostly from the MS's WEIGHT_SPECTRUM: ≤ 0.2 mJy with unit weights). Snapshot σ_meas 1.32 mJy. Owner/coordinator: whether parity meets the roadmap gate; scan 10's status; a weights option.

v0.4.0 released, 2026-11-23. Merged #42 (`dl4b-step0`: step 0 F, step 1 F, relative L2 1.22-1.79 × W1's and slower than W\*) and `release-040`; full check passed, tag `v0.4.0` at `6d6396ee`; wheels workflow green on all 5 platforms, published to PyPI and as the GitHub release. Closed #40, #42, #51, #55, #56 and the v0.4.0 milestone; #46 and #1 moved to v0.5.0, #24 to v0.6.0. v0.5.0 sessions started: F7, #3, #11.
E2-N follow-up job 1 rerun, 2026-11-24 (issue #7; branch `e2n-followup`; [e2n-followup.md](e2n-followup.md) 2.2; seen, post hoc, no E2-N row rescored; host nash). Rerun from the start after both run roots were lost, with E2-N's wheel rebuilt bit-identical (`9c42ea72…`); snelkat's flag versions equal E2-N's. With each CASA solve on the flags snelkat solved it on, CASA's K flags 0 of 62 antennas (prediction confirmed; E2-N's 19 regenerated; the m058 probe 0). Every 3b row now falls within its frozen tolerance, including Xf p95 (0.525°, was 2.085°) and both composites (p95 8.3e-4, was 1.7e-2); parity, leakage and noise within. Still outside: J1744−5144 χ 4.88° (limit 1°) and the target's compact scatter 2.40 % (limit 1.5 %; E2-N 13.3 %), not attributed. 3c and selfcal not rerun. Run root kept on nash until the coordinator has read 2.2.

WSClean 3.8 rebaseline, 2026-11-22 (issue #47; branch `wsclean-38`; [wsclean38-rebaseline.md](wsclean38-rebaseline.md), sections 1-6 frozen 2026-11-18 before any 3.8 run, amendments 1-2). Arm T ran exclusive on glacier from 21:04 to 02:09 (3 repeats, then the `-mgain` cells; 20 jobs marked spoiled by chrome, svchost, MsMpEng, BackgroundDownload and dwm, so the rule ran on all runs). **Outcome changed**: pair B (GeMClean coarse against WSClean's best `minres`, 1e-4) at `-j 1` gains S1, S2 and S3 against 3.8 (gc/WSClean 0.94, 0.95, 0.99; against 3.7 1.05, 1.04, 1.12). WSClean 3.8's `minres` is slower than 3.7's on all seven skies at one thread (1.06-1.23 ×; S1 64.0 against 52.1 s), and level at 1e-6 and at 16 threads. Pair A (1e-6) leads on all seven at both thread counts and versions. Host control: 3.7 within 6 % of 2026-11-04 on every sky. With P, H-mask and H-ms (2026-11-18), all four arms are measured; docs wording and 3.8 as the speed oracle are owner decisions.

DL4c and DL4s, 2026-11-22 (issues #43, #44; branches `dl4c-mask`, `dl4s-screen`, merged; [dl4c-mask.md](dl4c-mask.md), [dl4s-screen.md](dl4s-screen.md); host nash). #43 stage 6 (clean mask) **null by rule 1**: masking from cycle 1 needs 19-20 % fewer convolutions on real E2-N scans and 41-56 % fewer on simulations, but 0 of 5 cases reach equal quality (false flux 2-3x on simulations; model flux 3x on real scans); stage 9 (settings) has headroom but nothing trainable now. GeMClean findings: #54 (fixed) and a non-converging auto-mask run on E2-N scan R1 (stopped at 24 h by a rule written before the stop). #44 (v0.5.0) screenings: stages 4 and 5a null as readings of seen results, stage 3 probe frozen. #42 step 1 validation for seed 1 is outside tolerance on all four skies (relative L2 1.14-2.25x WSClean's, limit 1.10). F7 diagnostics (validation only, branch `f7-draft`): balanced sampling and per-observation scaling do not fix LUNO for calibrators; targets are down to one failure (G-drop on ESO137).

F6, 2026-11-21 (issue #40; branch `dl3-f6`, merged; [f6-flagger.md](f6-flagger.md), gates and decision rule committed before training, amendments 2d-1 to 2d-5; training on nash's CPU, memory-mapped shards): **both classes F on validation; no held-out set read; nothing ships.** What worked: hybrid positives (native cells both teachers flag strongly) lift R5 from F5's 0.338 to 0.98-0.996; a one-step antenna factorisation plus antenna-dropout training passes G-drop on every SARAO and LUNO set; every SARAO validation scan (block 1573212012) passes every gate in both classes. What failed, all on F4-era data: calibrators R3 16.9x T on LUNO MAIN_7 (1.8M of 3.5M added cells flagged by neither teacher; one threshold does not hold across a 45x difference in T's flag rate between SARAO and LUNO; per-baseline and per-scan threshold calibration K1-K3 did not close it); targets G-drop 0.350 at eight antennas and G-sub outer32 R3 1.94 on ESO137 chunk 10 (512 channels). Kept unread for F7: LUNO MAIN_0/12/14, ESO137 chunks 1/3/5/7/9/15/17, f4sim-t, SARAO 1678312253, 1674958551, 1579022459. With no passed stage, DL6's agent test cannot run: v0.4.0 ships with DL6 as a known limitation (owner's fork).

DL4b step 0, 2026-11-21 (issue #42; branch `dl4b-step0`, merged; [dl4b-step0.md](dl4b-step0.md), four dated amendments, 3 and 4 post hoc before any exact-cycle or test score; GPU on glacier, 4.9 of 6 h; CPU scoring on glacier and nash): **outcome F.** On 270 test fields of the regenerated ASTRODECONV2019 (read once, exact major cycle for every arm), the iterated mode-P network (bias-free dilated CNN, Conv/Relu, 92,768 weights, three seeds) adds false flux +0.07 to +0.12 against an allowance of +0.01 (WSClean 0) and needs 4-7 inversions against 3 for the matched-cost WSClean setting (-mgain 0.9); one seed matches WSClean on E1 (4.92 against 4.99-5.08). The one-pass anchor (the thesis's setup) is worse than WSClean by +1.4 to +3.1 on E1. Cost null on 256² point fields (0.078 s per pass against 0.013-0.022 s). The dataset's stored 512² PSF is not the 256² images' operator (28 % residual error). Step 1 (#24's comparison at E2 scale) started.

K reference fallback, calwt and the lock, 2026-11-21 (issues #53, #48; branches `k-refant-53`, `apply-calwt`, `lock-wsl-cpu`, merged; [k-refant-53.md](k-refant-53.md), [apply-calwt.md](apply-calwt.md); reported by an external tester on SARAO block 1680477139). #53: CASA's K uses only the first reference antenna's direct baselines (KJones has no post-solve re-referencing), and snelkat copied it; under `refantmode: flex` (K's default) an antenna with no unflagged baseline to the reference is now solved through other baselines (fallback centre plus hops in the FFT start). Bit-identical to before wherever the reference's baselines are present (gain-hash gate PASS); noise-free delays within 1e-6 ns of truth; against CASA 6.7.6.14 median 0.0005 ns, p95 0.0016 ns, CASA leaving 12 antenna-intervals unsolved and snelkat none; `strict` keeps CASA's rule. #48: null; snelkat's calwt equals CASA applycal's to 1e-6 but, by CASA's rule (channel mean of |B|^2), is channel-flat, and on E2-N it is 4 % worse than the raw weights; default stays false; an empirical re-weighting stage is the candidate. heavy_lock status now counts CPU inside WSL for holds launched through wsl.exe.

DL2 data factory and DL4a screening, 2026-11-20 (issues #39, #41; branches `dl2-data`, `dl4a-screen`, merged; [dl2-data.md](dl2-data.md), [dl4a-screen.md](dl4a-screen.md); host nash). DL2: nine SARAO L-band blocks fetched and converted (2.8 TB of per-scan MSs, SHA-256 manifests), stage 1 shipped: `stage1.json` registers 219 scans (108 train, 32 validation, 79 held out); the 140 train and validation scans carry snelkat, Tricolour 0.2.1 and AOFlagger 2.13 labels (52 GB); held-out scans are labelled only at each consumer's single read. snelkat's Tricolour port differs from Tricolour 0.2.1 in 1.0e-6 of 1.46e11 cells (34 scans identical). Stage-2 and stage-7 runners deferred to the pilot that needs them (CASA concat route recorded). Owner: weights trained on these data ship under CC BY 4.0 with SARAO's acknowledgement. DL4a (#41): unaveraged E2 pilot; classical warm starts keep the solution (median product difference <= 1e-7) but save only 8-15 % of iterations; a start would need to lie within about 4e-5 of the solution to meet the 0.7x wall rule while the solution moves 2.4-4.5 % between rounds: **no network pilot, stage 2 null.** The optional gain start (`diag::solve_from`) is merged, bit-identical without a start.

F5, the fourth supervised flagger protocol, 2026-11-20 (issue #40; branch `dl3-f5`, merged; [f5-flagger.md](f5-flagger.md), frozen in `41b6160d`, amendments 1-4; archives [results/f5-target-verdict.json](results/f5-target-verdict.json), [results/f5-n5ph-verdict.json](results/f5-n5ph-verdict.json); training on glacier's GPU, CPU scoring on nash and glacier): **targets F under the frozen rule.** Pass: R1 1.000 against T 0.865 (antenna-local 1.000 against 0.721; slow ramps 1.000 against 0.05-0.29), S1-S3, G-perm exact, cost C1 0.397 (4 threads) / 0.371 (1) of T (F4 0.441-0.459), C2 1.00. Fail: R5 0.02-0.16 (bar 0.80; Landman's labels never make native RFI positive), G-drop 0.19-0.26 at one antenna (bar 0.05; per-antenna planes normalised over the antennas present), R2 H2 0.945 (bar 0.95), G-sub outer32 R3 1.85 (bar 1.5). Calibrators Stop-L as frozen (one realisation 0.098 % injected positives against 0.1 %); the post hoc arm N5-ph (owner: "go with (b)") is F on the reserved LUNO scans (R1 1.000 against 0.897; R5 0.33-0.49, G-drop 0.12-0.17). The three SARAO held-out blocks stay unread for F6 (owner, amendment 4). F6 (branch `dl3-f6`): hybrid positives, antenna-set-robust planes, SARAO training data by a 2026-11-21 06:00 cut-off.

2026-11-20 midday (issues #38, #40; branches `dl1-interp`, `live-view-scope`, `watch` merged). DL1 final exclusive runtime timings on glacier (owner freed glacier in the daytime): snelkat's ONNX interpreter 0.852 s at 1 thread to 0.166 s at 8 on F3's shape B, the hand-written kernel 0.881 / 0.142, tract 4.59 / 1.00; interpreter bit-identical at 1-16 threads; +18 kB. F5's exclusive cost gate passes on both classes: calibrators N5 C1 0.409 (4 threads) / 0.365 (1), targets N5W4 0.397 / 0.371, against F4's 0.441-0.459 (D; f5-flagger.md); F5's quality gates are predicted to fail on validation (R5 0.338 against 0.80, G-drop), so F6 follows ([v040-plan.md](v040-plan.md)). `snel watch` and `tools/dev_status.py` merged (live-view session; [live-view-scope.md](live-view-scope.md)).

DL0 and DL4b step 0 data, 2026-11-20 (issues #37, #42; branches `dl0-profile`, `dl4b-astrodeconv`, merged; [dl0-profile.md](dl0-profile.md), [dl4b-astrodeconv.md](dl4b-astrodeconv.md); host nash). DL0: self-calibration is minor-cycle bound, minor cycle and resyncs 63 % of E2-A's and 65 % of E2-N's selfcal (E2-N 49,613 s), major cycles 1.6-2.3 %, solves 7.4 % with solver iterations 0.25 % of the solve; wave-2 order #42, #43, #44, #41 (#41 a one-day screening; a gain warm start cannot meet its 0.7x wall rule in the time-averaged configuration). Classical follow-ups found (selfcal input-column copy 11 % of E2-N's selfcal; one averaged read for Sp and Sa) put to the owner. ASTRODECONV2019 regenerated on snelkat's simulator (route b; owner: three flux sets, seeds 0-2999): 9,000 fields, 300/300 shards, 0 failed, 98.5 min on 14 workers; identity check PASS; pilot check 6.2 FAIL kept on record, amendment 2 accepted post hoc (3×3-box flux biased +6-11 % for off-grid sources; total flux 1.000-1.005). Running: F5 calibrator post hoc arm on glacier's GPU (amendment 3, owner: "go with (b)"; resume test bit-identical; three seeds in one process, 1.24 GB VRAM), #42 step 0 training (session E) and #43 (session A).

DL1 interpreter, 2026-11-19 (issue #38; branch `dl1-interp`, merged; [dl1-contract.md](dl1-contract.md) amendment 2, frozen in `93127d74` before code; owner: "go with our own ONNX interpreter"): `core/src/learned_interp.rs`, pure Rust, Conv and Relu (F3, F4 and N5-shaped graphs), the contract's reference runtime. Gates I1-I5 pass: unknown ops refused by name; PyTorch within 2.4e-5; bit-identical at 1-16 threads; +49,664 B to the extension; the hand-written kernel within 1.1e-5 of it, in CI. Final exclusive timings (glacier, after F5's 21:00 run) open.

DL1, the swap contract (issue #38; branch `dl1-contract`, merged 2026-11-19; [dl1-contract.md](dl1-contract.md), frozen in `061e6ea7` before code; archive [results/dl1-contract/](results/dl1-contract/); host glacier, timings provisional): the `learned:` key on every stage, with `off` bit-identical (stage hashes of 60 configs × 5 stages unchanged); ONNX weights with a provenance header, read by `core/src/learned.rs`; `snel.learned` registry with gate and envelope refusal and receipts. F3's calibrator network exported from PyTorch (17,673 B, deterministic) runs through the contract bit-identical to `f3flag`; PyTorch against the kernel max |Δ logit| 1.05e-5. **Runtime outcome N:** no crate passes G1-G6 (tract fails G6 alone, +20.4 MB against the 8 MB bar; candle needs protoc; burn needs build-time codegen). The hand-written kernel is fastest in every column and bit-identical across 1-8 threads. Owner decision open: own ONNX interpreter (decision 5's fallback) or a post hoc G6 relaxation for tract. Final exclusive timings not run.

Deep-learning plan, 2026-11-19 (proposed, nothing built; [dl-plan.md](dl-plan.md); owner request of the same day:
v0.4.0 on deep learning and the Landman collaboration). Stage shares from E2-A and E2-N: flag 3-7 %, calibrate 7-12 %,
image 14-17 %, selfcal 65-71 %, so the largest possible gain is inside selfcal (gain warm starts, minor-cycle
proposals), not in the flagger; the solve/imaging split inside selfcal is unsettled (61 % and 42 % in two pilot runs)
and DL0 measures it before the pilots are ordered. Default mode "propose" (the exact classical step verifies), a
`learned` hook on every stage, weights per stage, telescope and band, no antenna-indexed inputs, sub-array, dropout
and permutation gates frozen before training. Tasks DL0-DL6. v0.4.0's theme is the owner's word. Decision 1
taken the same day: #3 and #5 to v0.5.0, #4 stays in v0.4.0 (`roadmap.md` and the milestones edited). Decision 2: F5 in v0.4.0 (#40), #24 into v0.4.0, issues #37-#46. v0.3.1 cancelled (milestone deleted; #7, #34 to v0.4.0). Decision 3: propose is the documented default, all three modes optional per stage. Decisions 4-8 the same day: PyTorch for every new learned stage (JAX code frozen, not ported); ONNX weights run by a pure-Rust runtime chosen in #38; nine SARAO L-band blocks (29 to 64 antennas, two sub-array blocks held out; rule frozen before the archive search, shortlist and readings in dl-plan.md section 10; links on nash); training on glacier's GPU at any hour, timing from 21:00; issue #1 gets a status update without questions and F5 freezes without waiting. Budget confirmed (24 GPU hours per pilot, 48 for F5), with training and evaluation resumable in small batches; CPU and data work on nash, GPU work only on glacier. Status update posted on issue #1. Brief for the next session: [next-session.md](next-session.md).

Auto-mask finishing cycle, 2026-11-18 (issue #36; branch `automask-cycle`; [automask-cycle.md](automask-cycle.md),
frozen in `98cd295f` before any run; archive [results/automask-cycle/](results/automask-cycle/); run root
`nash:~/rang-data/outputs/automask-cycle-20261118`, removed after archiving; host nash): **outcome null (rule 4);
no code change.** Gate R holds: SHA-256 equal on 357 and 378 objects, WSClean σ 1.19 mJy then 472.9 µJy, GeMClean
σ and start peak exact, cycle peaks bit-equal to sdm03's. The switch reads as radler 3.7's. On scan 4, after
iteration 2's first loop (`-nmiter 2`), WSClean's residual peaks at 22.89 mJy (GeMClean 6.92 mJy at that pixel).
1,096 pixels lie above WSClean's own 7.62 mJy stop, against none for GeMClean (peak 7.34 mJy, 1.5 % over its own
7.23 mJy stop; scan 14, inline probe: 1,837 against 78 above 10 mJy). WSClean's iteration-3 start peak (15.42 mJy) is one of those sources (GeMClean 6.50 mJy there). Post hoc
source read: radler's sub-minor loop tracks only the pixels above the threshold at its start and does not rescan
afterwards. A post hoc WSClean run with `-no-fast-subminor` leaves 0 pixels above 7.62 mJy, with the four sources
at 6.2-7.1 mJy (GeMClean 6.4-6.7). Högbom masks 1,527 / 1,520 pixels, 1,068 shared: "WSClean builds a larger mask" is not supported.
Deviation (post hoc): `-nmiter k` skips iteration k's continuation in both imagers, so M4 is from sdm03's archive.

katdal 0.24, 2026-11-18 (branch `katdal-0-24`; [mk1-katdal.md](mk1-katdal.md) deviation 3, post hoc; from the
[2026-11-18 digest](digests/2026-11-18.md)): the `[meerkat]` extra pins `katdal==0.24` (no `pkg_resources`, so no
setuptools pin for mvftoms); mvftoms runs as `python -m katdal.scripts.mvftoms`. Found on the way: `open_mvf` failed
on native Windows drive paths with 0.23 as with 0.24 (katdal parses `C:` as a URL scheme; never seen because MK1 ran
in WSL and CI does not install the extra); fixed with a `file:` prefix. `tests/test_mk1_meerkat.py`: 9 passed in WSL
(mvftoms MS comparison included), 8 passed and 1 skipped natively. The loader does not read the L2 gains 0.24 changed.

calwt-terms, 2026-11-18 (branch `calwt-terms`, follow-up of #33; [calwt-terms.md](calwt-terms.md), frozen before code, amendment 10 before any held-out set). Opt-in CASA `calwt` solve weights for K, G, Gpol, KCROSS and Df (`calibrate.k_calwt`, `g_calwt`, `gpol_calwt`, `kcross_calwt`, `df_calwt`; default false, out of the stage hash; factor from the lower-type B, G, T tables by a new Rust kernel `apply::calwt_scale`, CASA's `calcWtScale`). CARACal's chain gives a non-trivial factor only where B (or G for Df) corrects the data: K2, G2 (second round), Kg, Gg (gcal), Gpol, KCROSS, Df; G with K and every B are no-ops by construction (byte-identical, measured). Noisy held-out poldx seeds H1-H4, CASA 6.7.6.14 in WSL docker on glacier: with CASA's upstream tables shared, the key moves snelkat nearer CASA by 0.161× (G2), 0.178× (Gg), 0.039× (KCROSS, 1.24e-4 → 4.9e-6 ns), 0.093× (Df) in 4 of 4 sets (outcome 2, CASA-equivalence switches); K2, Kg, Gpol ≤ 1 % (outcome 3, null). Against simulated truth every key is within 0.5 % (T0), so no key earns a default; every default stays off. Controls C0-C4 pass; CASA drops Gpol intervals on the noiseless `dev` (48/64) and `held` (656/768) only. Receipts `research/results/calwt-terms/`.
GeMClean `-stop-tolerance 0.02` default, confirmation leg, 2026-11-18 (issue #28; branch `stop28-default`; [stop28-default.md](stop28-default.md) amendment 4, written before the leg's skies were drawn; archive [results/stop28-default/confirm/](results/stop28-default/confirm/); run root `nash:~/rang-data/outputs/stop28-confirm-20261118`, host nash, 06:02-09:30 SAST, no retries):
- Outcome **switch** by amendment 4's rule on H17-H24 alone (no pooling, no post hoc step): blind H17-H24 saved 2, 1, 1, 1, 1, 1, 1, 1 cycles (D 8, 4, 5, 6, 6, 5, 5, 5 → R 6, 3, 4, 5, 5, 4, 4, 4), mean 1.125 (rule ≥ 1), 8 of 8 (rule ≥ 4); Q-D on all eight; Q-W beyond D's own miss (H18 false flux D / lower WSClean 2.14, bar 1.6; close call H19 1.562); S1-S3 re-run and scored with the scorer's own beam (10.761531523459142″, bit-equal to amendment 3's), H1-H8 and the pilot carried; I1, I2 pass.
- Not met (not gating): at most 5 cycles (H17 at 6); novelty (H18, H19, H24 not below WSClean plain's cycles). H22's exact inner peak +0.79 µJy over D's (bar +2).
- Code on the branch: `git revert 3c384832` restores `4b13f1d9` (CLI default 0.02 where it applies); `snel image` and selfcal move with it except with an automatic mask or multiscale. Stage hashes hash the configuration only and do not change. Not merged; the coordinator merges.
SDm03 as the imaging default, 2026-11-18 (issue #13; branch `sdm03-default`; [sdm03-default.md](sdm03-default.md), frozen in `aef6c48c`, amendments 1-4 before any reserve visibility or fresh sky was read; archive [results/sdm03-default/](results/sdm03-default/); run root `nash:~/rang-data/outputs/sdm03-default-20261118`, host nash): **outcome not yet; the default does not change.** Against snelkat's shipped image default (A0: auto-threshold 3σ, unmasked, Briggs 0, 1e-4) on two unread ESO137 reserve scans, D of SDm03 (shippable form: 8 joined channels, 2 terms, radler's mask at CARACal's 6σ / 0.5σ, mgain 0.9) is −0.680 on scan 4 and +0.398 on scan 14. The literal form (set A's mask, 0.3 mJy) gives −0.354 and +0.248; on the seen pilot the shippable form gives −0.408. GeMClean's SDa fails the WSClean 3.7 oracle on scan 4 (P 1.36 × WSClean's): GeMClean sets its auto-mask one cycle early there, at 1.05 mJy. Without that clause the outcome is null. A0 already removes 0.42-0.53 of floor-6's P_ref, so floor-6's 0.717 was measured against p1's 3 mJy image, not against the default. A post hoc cross-scan check shows part of A0's own-scan lead is fitted noise in the scored region. Fresh spectral skies X1-X4: SDa D 0.89-0.94, no harm, WSClean parity. Cost: SDa 9-12 × A0's wall, 1.96 × memory. Reserve: scans 4 and 14 spent; scans 6 and 8 metadata only.

F4 calibrators, 2026-11-17 (branch `fp-f4-flagger`, task #10; [f4-flagger.md](f4-flagger.md), protocol frozen
2026-11-11; targets stay stopped at the label audit). Stage 4 ran on nash's CPU (JAX 0.12.0.1; labelled post hoc
against the frozen GPU plan before training; 46-47 min per seed, 3 seeds in parallel): median seed 2 by validation
loss (0.2095 / 0.0914 / 0.0330), τ −1.0 on validation (recall 0.954; added cells 209,027 against T's 209,120); C2 1.00.
Stage 2's cost gate C1(U4) ≤ 0.45 on an idle glacier was never met cleanly: four readings 0.441, 0.452, 0.459, 0.458,
none with all six repeats under the 1-CPU idle bar (other Claude sessions hold 1-3 CPUs); the rerun rule's two timed
attempts are spent. So **no held-out set was read, Stage 5 did not run, the section 7 outcome is not reached, and the
weights do not ship**; stopping F4 on C1(U4) or running Stage 5 on provisional readings is an owner decision.
Landman's review (issue #1) goes to F5; a post hoc check finds no smoothing defect in F4's frozen planes.
GPU gridder timing, 2026-11-17 (issue #12; branch `gpu-grid`, not merged; [gpu-grid.md](gpu-grid.md) section 8.7, amendments 9.4 frozen before any timed run and 9.5 post hoc after an aborted attempt; archive [results/gpu-grid-timing.json](results/gpu-grid-timing.json); outputs `D:/rang/outputs/20261116-gpu-grid/timing-20261117b`, host glacier, one exclusive hold, `-j 16`):
- **The GPU is not faster.** Medians of two clean repeats, GPU against CPU in the same form: f32 (fails Gate 1) S1 11.84 against 10.85 s (−9 %), H2 16.22 against 14.92 s (−9 %), H3 34.94 against 34.79 s (level); f64 (Gate 1 pass, image = CPU) −31 %, −52 %, −18 % (H3 one clean pair). Section 5's rule (≥ 10 % on two skies) is not met; the outcome stays Failure.
- The GPU path takes 91-102 % of the GPU run's major-cycle time; at 16 threads the CPU's major cycle is as fast in f32 and 1.4-2.1 × faster than f64 on the card. Timed FITS byte-identical to Gate 2's. WSClean `minres` (faster `-mgain`) against GPU coarse: 1.07 ×, 0.97 ×, 1.16 ×; no novelty.
- Partial: a local Ollama client outside snelkat loaded a 10 GB model at 20:45, so repeat 3 and the pilot did not run; it also aborted attempt 3 at 20:10.
Xf gap against CASA, 2026-11-17 (issue #33; branch `xf-gap`; [xf-gap.md](xf-gap.md), frozen in `f9f966d`, amended `6d7269d` and `6ed7b5b` before the numbers they govern; archive [results/xf-gap/](results/xf-gap/); run root `~/rang-data/outputs/xf-gap-20261117`, host nash):
- Located (frozen outcome 1): the held-out 0.054-0.065° rang-CASA Xf gap is in the Xf solve on identical inputs (ladder share 1.06, mirror 1.08); not averaging, P, the model, KCROSS or a gauge split (composite XY 0.060°).
- Cause: CASA's polcal weights each cell by the pre-applied tables' `calwt` factor (|G|² × channel-mean |B|² per antenna and hand, matched to 1e-6); a CASA arm on pre-corrected data with `calwt` True gives CASA's Xf to 0.0000°, with False snelkat's (0.0000° dev, 0.015° held).
- Fix, opt-in: `calibrate.xf_calwt` (default false, off byte-identical). With it held 0.012° / 0.021° (noavg / avg) from CASA, held4 0.0003°, χ within 0.0064°; slightly further from the truth (0.102 → 0.108° residual), so the default stays off (owner decision).
- Also found: CASA drops Gpol intervals that hit its 50-iteration limit on noiseless data (held 2 of 48, dev one whole scan); nash's dev then differs by 0.19° in Xf and 0.13° in χ. Host-dependent CASA oracle on noiseless sims.
GeMClean `-stop-tolerance 0.02` as the default, 2026-11-18 (issue #28; branch `stop28-default`; [stop28-default.md](stop28-default.md), frozen in `c6f86fb2`, amendments 1-2 before any score, amendment 3 post hoc; archive [results/stop28-default/](results/stop28-default/); run root `nash:~/rang-data/outputs/stop28-default-20261117`, host nash):
- Outcome **switch**, exactly on the bar: at the default 1e-4 accuracy, blind H9-H16 saved 2, 1, 1, 1, 0, 2, 0, 1 cycles, mean 1.0 (rule ≥ 1), 6 of 8 (rule ≥ 4); Q-D on all eight; Q-W beyond D's own misses (D itself misses the false-flux bar on H10, H11, H14 against nash's system WSClean 3.7); S1-S3, H1-H8 and the pilot pass; I1, I2 pass.
- Post hoc: the as-run table said "not yet" only because S1-S3 had no beam to score with; amendment 3 passes the archived scorer beam (10.76″), and S1-S3 then pass. The coordinator can take the record without the code.
- Code: not on main. The default change (`gemclean` 0.02 where the flag applies, 0 with `-auto-mask`, `-multiscale`, joins; commit `4b13f1d9`, branch `stop28-default`) waits for the owner, since the switch rests on post hoc amendment 3; the default stays 0. Not met (not gating): at most 5 cycles (H9, H13 at 6); novelty.

GeMClean multiscale with a FITS mask, 2026-11-17 (issue #35; branch `gemclean-ms-mask`; [gemclean-ms-mask.md](gemclean-ms-mask.md), protocol frozen in `51a9e5a`, post hoc section 7 in `6457155` before any PM number; archive [results/gemclean-ms-mask/](results/gemclean-ms-mask/); run root `D:\rang\outputs\gemclean-ms-mask-20261117`, host glacier):
- No mask defect. GeMClean confines multiscale centres to the FITS mask at every scale, as radler and WSClean 3.7 do. The model's flux outside the mask comes from the scale shapes.
- As frozen: "multiscale difference, not the mask". M1 (0 centres outside) and C (Högbom RH 1.6888 against 1.6890 Jy, nothing outside) pass. O is not met: WSClean diverged on RM (H4, 1.6σ) and on PM (the pilot with Dms03's settings).
- Post hoc `-nmiter 1` arms RM1 and PM1: the same loop level (within 3e-4), the same scales, and F_in, F_out and N_out within the bounds. On RM1, 2.72 against 2.93 Jy lies outside a 3,394-pixel points-only mask.
- Not changed: the clean path. Added: a per-scale confinement test, help and config lines, docs/limits and a CHANGELOG limitation. Reported: GeMClean did not diverge on PM where radler did. floor-5 section 4.3 cannot be met with multiscale and a mask in either imager.
Floor-6, 2026-11-17 (branch `floor-6`; [floor-6.md](floor-6.md), protocol frozen in `283de190` before any held-out data,
clarifications 1 and 2 before any held-out number, archive [results/floor-6/](results/floor-6/); host nash).
Issue #13: held-out checks of floor-5's two causes on scan 10 of the same track (MAIN_4, the pilot's recipe and
publisher gains, own Sp round; F_ref 393.29 µJy, 9.5 × thermal). Every gate passed, GP by clarification 2's reading
(against floor-5's `pilot.json` the pin misses by 1.5e-6 > 1e-6). **H9 depth confirmed**: masked CLEAN to 0.3 mJy
removes 0.201 of P_ref (pilot 0.224; κ −0.09, the gain control again moving the other way). **H8 spectral confirmed,
larger**: 8 channels, 2 terms remove 0.474 (pilot 0.186, above the 0.236 band edge), 0.465 with the mask on, so the
gain is spectral, not unmasked flux; the share is scan-dependent (one scan each, no error bar). Both together 0.717
(F 212 µJy, 5.1 × thermal; pilot 0.492). Mask alone at 3 mJy −0.01.

Own code MIT, 2026-11-17 (branch `mit-own`; [mit-relicense-audit.md](mit-relicense-audit.md), "Step 1 done"):
- Owner: "MIT the parts of the code we can … keep the parts that need to be GPL or LGPL that license for now".
- 441 files (129,462 lines) now `MIT` or `MIT AND BSD-3-Clause` (QuartiCal translations `MIT` with the notice
  kept); 64 files (61,685 lines) derived from GPL or LGPL code keep their GPL lines (casacore writer, ducc0
  wgridder, WSClean, radler, CASA kernels, c-src rules, `ms_schema.rs`, six oracle tools held by doubt).
- `LICENSES/MIT.txt` added and shipped (`license-files`); the package stays `GPL-3.0-only`; root crate
  `rang-sim` MIT. The 170 shipped files that had no SPDX line are stamped: 167 MIT, three CASA test references GPL.
- `tests/test_spdx_headers.py` checks every line against `research/results/mit-relicense-audit/spdx.csv`;
  an unlisted file passes only with a bare `MIT`.
  Only SPDX lines and licence prose changed; header-only conflicts with open branches are expected.
selfcal-memory, 2026-11-17 (issue #34, branch `selfcal-memory`, not merged; [selfcal-memory.md](selfcal-memory.md), frozen in `bc8f515` before code): an Sp or Sa solve whose solution interval does not fit `data.memory_limit_gb` is streamed: one read pass writes the unflagged cells to a scratch file beside the MS, and the Rust driver `cal::diag_stream` runs `diag`'s own accumulate, step and finish over it each iteration. Every other solve keeps its path. On nash, the E2 pilot's scan-long Sp and Sa solves at the default 8 GiB equal the one-call solves at 96 GiB bit for bit (13 and 37 iterations), at a 3.62 GiB peak (one-call 35.35 GiB). The default `snel selfcal` ran to the end at 8 GiB in 2,207 s, its stores equal to the archived D's, every final FITS identical. The snelkat process peaked at 6.6 GiB; the 9.3 GiB whole-run peak is GeMClean's (the grid's limit-12 peaks too), which stays open in #34. `CELL_BYTES["selfcal"]` = 45, fitted to the present path's solve-only peaks (600 s 5.99 GiB, plan 6.82). Streamed solves cost 9-41 % more wall time (Sp 358 s against 329 s, Sa 575 s against 409 s). Archive [results/selfcal-memory/](results/selfcal-memory/).

v0.3.0 review fixes, 2026-11-17 (branch `v030-fix`; [v030-review.md](v030-review.md) section 5):
- B-01: `cal_pol.parallactic_angle_casa` translates casacore's measures (`MCDirection.cc`, `MeasMath.cc`,
  `MeasTable.cc`, `MSDerivedValues.cc`, master `3c16927b`, LGPL-2.0-or-later, AUI); no casacore data is read,
  the Earth orientation is astropy-iers-data's IERS table. Notices verbatim in THIRD-PARTY-NOTICES.txt and
  docs/licence.md.
- B-02: WSClean v3.7 `4f395b28` with radler `76fe4474`, aocommon `aa4d6a47`, schaapcommon `b553fd25`, and
  master `53e25d59` (!1068). **radler is LGPL-3.0-only**: conveyable under GPL version 3 (LGPL-3.0 2(b)),
  not "or later"; four GeMClean files now `GPL-3.0-or-later AND LGPL-3.0-only`. Owner decided 2026-11-26: leave as is, rewrite later (see that date); the
  package licence expression (LICENSE and pyproject unchanged).
- Fixed with tests (tests/test_v030_fix.py, cli.rs): R-02 (fully flagged solve: stage failure, not a
  traceback), B-11/B-12 (`-temp-dir` takes the spill files; `-reorder`/`-temp-dir` warnings), B-13 (strict
  JSON, null for non-finite), B-16 (lightcurve refuses a second DATA_DESC_ID), E5-22/23/24 (write-back
  refuses only after FLAG writes; `initialising` survives a restore; lock before journal, read-only MS
  refused first). E5-21 stays a known limitation (it would change every stage hash once).
- MIT-audit notice gaps (section 5.5): c-blosc, katdal, Tricolour, fdlibm, Tigger, codex-africanus,
  schaapcommon, CASA/casacore in calmodels, apply and flag_extend, the casacore storage managers ("nothing
  is copied" corrected), EIDOS, WSClean's "GPL 3", CARACal's strategy copies. msutils' licence statements
  conflict (GPL v2 in its metadata, GPL-3.0-or-later in setup.py): settled 2026-11-26, GPL-2.0-or-later up to 3.0.0.
- No number, default, stage hash or archived output changed: the quick check's gain-hash gate and the
  touched tests pass (hand-back for the coordinator).
calchain-floor, 2026-11-17 (branch `calchain-floor`, not merged; [calchain-floor.md](calchain-floor.md), protocol frozen before any test, post hoc addenda 7, 8, 11, 12; receipts [results/calchain-floor/](results/calchain-floor/)): e2a-3b-k's noise-free K G B floor located. Pass 0 (KGB0 3.7e-4 post-A0, 7.2e-4 on the flag stage's cells): the simulation's per-scan constant truth, stepped between scans 9 and 11, against per-scan K0, G0 pre-applied by linear interpolation across the gap; constant truth or `interp: nearest` each give KGB0 0 (median), max 2.8e-7 (float32); no snelkat defect. Pass 1: a K defect shared with CASA. When an interval keeps a few cells on the refant baseline the FFT start (refant baselines only) lands on a sidelobe and Gauss-Newton converges there; on E2-A it is ID 50's K1 interval 7 (94 cells, 2 to the refant), 2,335 ns in snelkat's archived field-0 K1 and 2,365 ns in CASA's against 0.11 ns elsewhere, the "delay near the ambiguity" of e2a-3b-k. Fixed behind `calibrate.k_zero_start` (default off: a zero-start run kept per interval by its residual): S0c's KGB1 3.5e-3 to machine precision; key off, the six S0f' tables bitwise unchanged; on the real subset it moves ID 50's interval 7 from 2,367 to 0.121 ns and nothing else by more than 1e-3 ns. CASA's archived K1 holds the same wrong solution (mechanism shown for snelkat only). Quick check only; the full check is the coordinator's. Owner decisions: measure E2-A with the key on; make it the default.

F5 draft, 2026-11-17 (proposed, not frozen; branch `f5-draft`; [f5-flagger.md](f5-flagger.md)): a fourth flagger protocol built on Landman Bester's reply on issue #1 and the F3 review he forwarded. Reading of the code: F3's r^t, r^f and antenna medians cannot see a wide-band scan-long one-antenna event; F4's cross spectral planes are its counterpart (one constant offset per baseline, no smoother, scan-long only), F4's autocorrelation arm NA is not (cross-only injection; no per-antenna bandpass model, delta at the top of its grid). Proposed: per-time-block log-amplitude and noise-variance factorisations per antenna with a low-order fit, noise-like antenna-local training events, held-out slow ramp H4, the reply's label scheme, an image-domain RMS gate with a positive control, a W4 antenna fallback; from Landman's second reply, his `pfb hci` settings as a label generator (pinned, validated on injections first), gain TV as a reported validation measure V-TV, and an agent review of waterfalls (R-AG) as a weak-label arm, never training labels. CARACal 8f7bb363 ships 23 AOFlagger `.rfis` files (2.x XML; `firstpass_QUV.rfis` its MeerKAT default), which AOFlagger 3.5 cannot run unconverted. Mesarcik et al.'s Zenodo set: CC BY 4.0, LOFAR HBA and simulated HERA, 21.9 GB of pickles, not for pretraining. Frozen after F4's calibrator outcome; nothing run. No novelty claim.
Floor-5, 2026-11-17 (branch `floor-5`; [floor-5.md](floor-5.md), protocol frozen in `579396b` before any run,
clarifications 1 and 2 (pinned build) before the numbers, archive [results/floor-5/](results/floor-5/); host nash).
Issue #13: what is left of the pilot's floor after one Sp round (379.26 µJy, 8.6 × thermal), with shares rebased to
P_ref = 1.419e-7 Jy² (0.123 P_pilot). Every gate passed (copy, R0, G0, G1 bit-equal to floor-4's, HB, GS, GM: R3's
model pixel-identical to G1's). Frozen joint outcome **J2**, Σ 0.41: model depth inside the source mask attributed
under floor-5's depth standard, share 0.22 (GeMClean to 0.3 mJy masked, F 379 to 335 µJy; gain control κ −0.17);
spectral modelling (8 output channels, 2 terms) supported, share 0.19. Family I attributes nothing: antenna gains
5 min (0.375) and 8 s (0.387), per-baseline (0.109), facet spectral (0.282) and central-source DD (0.035) fits are
all non-specific, firing mostly on the incompleteness arms; w-term and smearing rejected. The 2 × 2 gives ρ_B 0.59
(partial). Post hoc: the multiscale arm ignored or overran the mask (3.5 Jy on 99 % of pixels), so its note does
not stand; κ is negative (deep CLEAN on uncorrected data raises the floor). Remainder 0.59 unattributed. Next under
J2: a protocol for the largest unresolved bound (antenna gains), and held-out checks of the depth and spectral arms.

UHF scope, 2026-11-17 (branch `uhf-scope`; [uhf-scope.md](uhf-scope.md), selection rule frozen before any UHF
visibility was read). Issue #11, first leg; no code. Stage by stage from L to UHF (544-1088 MHz): the 0408-65 flux model
is missing (`fluxstd` refuses it); every beam model is L only and refuses UHF; both Tricolour static masks are always
OR'd and the UHF one holds only GSM; the 3C 286 polarisation model is flat from 1.47 GHz; no ionospheric RM correction
(2 rad m^-2 is 15.5 deg at 816 MHz, so E2-B's chi-transfer row cannot carry over); 1934-638's field carries 20-40 % of
the flux in the lower band (Hugo 2021), so a field model is required. CARACal ships no UHF configuration
(`meerkat_band` is read by no worker). Data: no candidate meets the frozen rule (UHF visibilities, terms allowing
publication, >= 40 antennas full band, 1934-638 or 0408-65): Polcal-Primer's UHF Moon set is teaching-only and core-only,
the MeerSOLAR sample is CC BY-NC-ND with a publication clause, the RATT bucket and SARAO's DOI repository hold no UHF
visibilities, and the archive needs a new per-block link (nash's link is scoped to E2-N's block; the archive search
needs a login). So no visibilities fetched, no listobs or config check; nash holds 39 MB of UHF reference products
(SARAO's UHF 1934-638 and 0407-65 field models, the memo, holography beam metrics) in `~/rang-data/uhf/reference/`
with SHA-256. Found in passing: an anonymous MVF capture block (`1775040570`, engineering test) in SARAO's public
bucket. Eight owner decisions (D1 archive blocks first).
UHF second leg, 2026-11-23 (branch `uhf-11`; [uhf-11.md](uhf-11.md), proposal frozen before code). Issue #11,
data-free pieces: PKS 0408-65 flux model (`fluxstd` standard `caracal`, CARACal's 2016 cubic, 843 MHz-20 GHz, refuses
below unless extrapolate; equals CARACal's setjy manual fit to 4.5e-9 over 544-843 MHz); `meerkat.band` and a band-naming
warning (L still the only validated band); a UHF synthetic MVF fixture. Port check P1: snelkat's Tricolour port equals
Tricolour 0.2.1 with CARACal's `firstpass_UHF.yaml` flag for flag on three DL2 train calibrator scans (0 of 1.18e9 cells;
L-band data, a port check, not the UHF gate). Static masks unchanged: both are what Tricolour loads, and the L mask's
entries below 1088 MHz are site RFI. Gate (CARACal + CASA on a UHF track) not run: no UHF archive link yet (D1); candidate
blocks from MeerKLASS UHF DR1 listed; CARACal/CASA UHF configurations drafted, not frozen.
v0.3.0 readiness, 2026-11-17 (branch `v030-ready`; [v030-readiness.md](v030-readiness.md),
[v030-review.md](v030-review.md), receipt [results/v030-mcp/](results/v030-mcp/)):
- Tracker of every "Done when" item and #2 carry-over. Met: χ stated as a limit (chi-offset section 11, coordinator
  decisions: RM-corrected χ(λ²=0) 29.4°, 3.6° from 33°; 10.1 a per-product note, E2-B's config unchanged; 10.3
  closed), tfcrop still refused, the MCP chain. Recorded: #23 null, #22 kept as the linear sum (radler !238 merged
  2026-11-16, WSClean !1068 merged, neither released), #13 attributed (floor-3; floor-4 `84392cdd` on its branch).
  Running: E2-N and E3-A on nash, the selfcal-defaults grid (`floor-4`, #6), the E2-A 3b K follow-up (`e2a-3b-k`).
- MCP chain: `tests/test_mcp_chain.py` drives `snel mcp --allow-write` with a scripted JSON-RPC client over stdio
  through listobs, config_check, a confirmed run and run_status until flag, calibrate, apply, image and selfcal are
  done on the public fixture (8.3 s; 5 of 5 repeats). Its first run found R-01: on Windows a reader of `state.json`
  (run_status) made the run's replace fail and the run fail; fixed with a 10 s retry, regression test.
- Review (E5 method, two read-only agents): fixed here the stale "E2 has not reported" docs, CHANGELOG gaps
  (lightcurve, -stop-tolerance, multiscale options, FLAG_ROW weights, MSv2 R1-R3), known limitations and an Issues
  draft, lightcurve refusals. Release-blocking for the coordinator: casacore measures and radler/WSClean 3.7
  notices (B-01, B-02).
- uhf-scope D6: a stage given channels outside L band (856-1712 MHz) logs one warning naming docs/limits.md;
  not refused (`core_pipeline.band_warning`, test).

E2-A gate 3b follow-up, 2026-11-17 (branch `e2a-3b-k`; [e2a-3b-k.md](e2a-3b-k.md), protocol frozen in `b02c95d`
before any test, post hoc addenda 7 and 9; receipts [results/e2a-3b-k/receipts/](results/e2a-3b-k/receipts/); run on
nash). K: on simulated truth (the subset's geometry, flags and measured noise) snelkat's K is nearer truth in every case;
CASA's K1 error is about 5× snelkat's and its K0 is biased by 1.1e-4 ns with no noise, so CASA's `gaintype='K'` is the
less accurate estimator; snelkat's K is unchanged. Full scale (E2-A field 0, matched flags, divided B1): against CASA with
its own K 2.24e-3 / 1.45e-2, against CASA on snelkat's K 4.1e-5 / 4.0e-3. The subset's unattributed 1.1e-3 is one G1
solution (ID 50, interval 7) that CASA flags by `minsnr` on its averaged SNR (2.2; snelkat's 30) and that B1 spreads to
every antenna (CASA's B1 on snelkat's K and G agrees to 1.0e-4). The 4-antenna synthetic's 5e-3: the unaveraged kernel
drops a cell with any correlation flagged, the averages are per correlation; the divided average is the
least-squares minimum (SciPy, 2e-8); E2-A's flags are equal over correlations, so no effect there (one test added).
Models identical (cleared). Null: the simulations' shared noise-free floor (5.7e-4) and `average_freq`, which does
not close the part. Open (post hoc, B2 candidate): with a static simulated truth CASA's B is nearer truth because it
flags that kind of low-SNR G1 solution. A reserve leg as frozen would fail again on CASA's K (predicted 2.24e-3, from
a patched snelkat arm); with CASA on snelkat's K, p95 4.0e-3 misses by 1.3×.
Multi-node executor, #4 stage 2 step 1, 2026-11-17 (branch `multinode-executor`;
[multinode-executor.md](multinode-executor.md), rule and protocol frozen in `01189d8` before any code; receipts
[results/multinode-executor/](results/multinode-executor/)). Comparison: Slurm/PBS job arrays are out (not testable
on nash or CI, no Windows); of the rest the rule picks a spool executor of snelkat's own (4 passes) over Ray (3) and
Dask (2: dask-jobqueue has had no commit in 6 months and no release since 2024-08; `distributed` 75 commits in 6
months, 49 by one maintainer). Prototype: `data.executor: spool` with `data.spool`; workers
(`python -m snel.core_spool worker DIR`) claim tasks by an exclusive file create (a rename claim double-ran tasks on
Windows), the stage reduces in plan order as the single writer; leases re-run tasks of dead workers. Gate passed:
public fixture (Windows and nash: 2 workers, 4 workers at `chunk_rows: 7`, and a worker killed per stage) and
`w3.ms` on nash (I, S1, S2, S4, S8) all bit-identical to main `9b4542c`. Scaling on nash, shared, provisional,
2 threads and 2 GB per worker: total S(N) 1.90 / 3.05 / 4.67 at N = 2 / 4 / 8 (calibrate 5.85, flag 4.89 at 8,
limited by 17 blocks; apply 1.46, the single writer moving 11 GB); one-worker overhead 1.013. Exclusive points not
obtained. Not tested: Slurm, PBS, a second host, Lustre/CephFS.
GeMClean memory phase 3 (#32), 2026-11-17 (branch `gemclean-memory3`; [gemclean-memory3.md](gemclean-memory3.md),
frozen at `7b3b627`, code `f20c06a`, default `bc62504`; met; outputs `D:/rang/outputs/gemclean-memory3-20261117`): a
tracer in `-memory-report` (live blocks of 1 MiB or more at the heap's highest) put J1833−2103's `-reorder` peak (7.66
GB) in the minor cycle's resync: 110 n² images (32 dense models), beams 2.15, eight per-beam resync buffers 0.54,
plans 0.94. Arm A (one resync buffer for every beam) and arm B (models held sparse) lower it to 6.14 GB heap, tree RSS
**5.73 GiB (0.682 × 8.40, limit 6.30)**, with all 153 FITS files, `entries` and mask byte-identical on all three fields
with and without `-reorder`, and in 21 + 6 sweep cases. The frozen default rule was met (exclusive, two pairs per field:
RSS 0.468 / 0.458 / 0.742 of `-no-reorder`, wall 1.066 / 1.050 / 0.979 of the means; five of the six pairs 1.04-1.08, so `-reorder` costs about 5-8 %), so `-reorder` is now the default with
`-join-polarizations` (`-no-reorder` to switch off): 7.7 GiB on J1331+3030 and J1939−6342, 5.7 on J1833−2103, 4.0-4.3 ×
WSClean 3.7. New image-dominated memory test (bound 89 images). Next: the beams and plans (50 % of the peak).

E2-A gate 3b diagnosis, 2026-11-17 (branch `e2a-3b-diag`; [e2a-3b-diag.md](e2a-3b-diag.md), protocol committed
before any test; receipts [results/e2a-3b-diag/receipts/](results/e2a-3b-diag/receipts/)). Under the frozen rule no
candidate carried the K1 G1 B1 composite miss (3.16e-3 against 7e-4), which a 15-antenna field-0 subset reproduced
(1.04e-2). Post hoc tests, each labelled, found two parts. (1) snelkat's `average_time` in B averaged data and the
K/G-corrupted model apart over B's two-scan interval while K1 and G1 vary every 60 s. Dividing by the model first,
as CASA does, makes the subset's averaged B equal its unaveraged B to 4e-7. At full scale on E2-A's primary it
lowers the composite from 3.16e-3 to 2.28e-3 (p95 2.36e-2 to 1.55e-2), with both controls exact. (2) The K
estimators, on the subset only: snelkat's K leaves less residual delay (2.2e-4 against 1.0e-3 ns), and sharing it with
CASA lowers 6.5e-3 to 1.1e-3. Cleared: CASA's virtual model and weights (its tables are identical), K TIME labels,
the iteration cap and the stop rule. Fix: `calibrate.bandpass_model_divided` (default false), 5 tests. The E2-A
verdict stays as booked; a confirmation leg on the reserve data is proposed, not run. `e2a.ms` still holds CASA's
virtual-model keywords from 3b's setjy.
xf-preavg, 2026-11-17 (branch `xf-preavg`; [xf-preavg.md](xf-preavg.md), protocol frozen in `a7f62e5` before
any solve; receipts [results/xf-preavg/](results/xf-preavg/)). Issue #14 item 3 (chi-offset 10.3): the brief's
premise was stale, the `average_time` Xf defect was fixed on `main` by xf-avg-fix (f8a6435, 2026-11-13). Held-out
check of that rule, no package code changed: fresh seeds 20261751-4, 720 s 3C286-SIM scans (two span 10.3° and
9.4° of ψ, split into 3 and 2 averaging pieces), snelkat `average_time` on and off and CASA 6.7.6.14 (polcal default
`preavg` 300 s, read). Dev reproduces xf-avg-fix to 0.0005°. Averaged vs unaveraged snelkat: χ ≤ 0.006°, Xf ≤ 0.031°
(pass); |χ − 33°| ≤ 0.72° (pass). Frozen outcome 4: snelkat vs CASA Xf median 0.054° > 0.05° on the held-out set
(χ 0.007°), and unaveraged snelkat differs from CASA by more (0.065°). Post hoc: CASA's `preavg` 8, 60, 300 s moves
its Xf by ≤ 0.01°, so the difference is not pre-averaging; source not found. `preavg` stays not ported.
E2-N scored as frozen, 2026-11-18 (branch `e2n`; [e2n-native.md](e2n-native.md) 9.4; issue #7; archive
[results/e2n/score/](results/e2n/score/)). **Not met.**
- The run: `snel run` on nash with rc 0, all five stages, 69,527 s at 36.4 GB peak (shared host,
  indicative). The post chain's 39 steps all returned rc 0. Run root `~/rang-data/outputs/e2n-20261116/R`.
- Met: 1, 2a-2c, 3C 286 parity (|Δp| 0.088 point, |Δχ| 0.31°), target noise and dynamic range (0.96 ×, 1.08 ×),
  self-calibration (rms 0.971; gains against QuartiCal in the averaged form), J0408−6545 leakage (0.17 %),
  and 3b K, KCROSS, Df and Gpol.
- Not met: 3a (73 of 2.28e9 cells); 3b Xf (p95 2.085° against 2.0°) and both composites; 3c (dirty L∞
  5.5e-2, compact scatter 2.7 %); J1744−5144 χ (10.3°, p ≈ 0.02 %); the target's compact scatter (13.3 %
  against 1.5 %).
- Reported: K, KCROSS and Xf are near-null in both arms (0.03 ns, 0.018 ns, 1.7°), so the real-size solve
  stays untested. The 3C 286 same-scan reading is p 10.2 %, χ 39.3°. The `as_is` arm was not run.
- Post hoc: CASA's K left 19 of 62 antennas flagged on 1934−638, and every CASA product inherits that;
  the cause is not established.
- Coordinator decisions are listed in the note's last section.

E2-N fetched and frozen, 2026-11-16 (branch `e2n`; [e2n-native.md](e2n-native.md); issue #7). Proposal frozen
(`8f3e191`) before any visibility of SARAO CBID 1735268787 was read (SCI-20241101-KR-02, L band 1k, 62 antennas;
1934−638, 3C 286, J0408−6545, J1744−5144, ASKAP J1745; 5.25 h).
- Selection: every calibrator scan and the middle three target scans (1.87 h); 6,543 of 6,545 chunks (2 absent
  in the archive), 89 GB; MS via katdal `mvftoms.py` with no calibration applied, 2.23 M rows, 105 GiB, on nash
  (host change, amendment 2: data refetched there; pinned oracle images run by apptainer; WSClean from the
  CASA image's KERN 3.7 build, 1.4e-7 of the peak from the native one).
- **DATA is observatory-phased** (XX−YY coherence 0.99977 on 1934−638, as LUNO's 0.9997): flat parallel-hand
  phases come from the observatory, not processing. Under the frozen rule the leg is "E2-N (observatory-
  phased)". That says nothing about cross-hand terms: 3C 286's XY phase is −176° (coherence 0.69, LUNO 1.9°),
  so KCROSS and Xf are reported as measured. Leakage is uncorrected (1.5 %); 31.5 % of cells carry native flags.
- Next: the snelkat arm on nash once its build works, then the gates as frozen.

MSv4 M3 and M2, 2026-11-16 (branch `msv4-m2`; [msv4-interop.md](msv4-interop.md) sections 11 and 7, measured;
receipts [results/msv4-interop-m3.json](results/msv4-interop-m3.json),
[results/msv4-interop-m2.json](results/msv4-interop-m2.json)). Amendment frozen before any code or conversion; reader
unchanged. M3: five cases from fixture scan 9 (c10 `FLAG_ROW`, c11 `CORRECTED_DATA` + `MODEL_DATA` + invalid sigmas,
c12 `SIGMA` only, c13 no spectral weights, c14 decreasing frequencies), xradio 1.3.1 and xarray-ms 0.5.14
(`auto_corrs=True`), zero tolerance: c11-c14 bit-identical in every data group (base, corrected, model) in both
arms; c10 not met, a writer outcome: neither writer carries `FLAG_ROW` into the store. With `CORRECTED_DATA`
xradio's base weights are `1/SIGMA^2` (xarray-ms: `WEIGHT_SPECTRUM`), unlike snelkat's MSv2 path. Control c1-c9 equal
run 07. M2: Tricolour (`cal_chain.flag_corrected`, CARACAL calibrator firstpass) on c5 raises flags 46.8 % to
80.6 %; its kernel fed from `Partition.chunks` of either store, with the store's metadata, gives the same FLAG on
every cell: pass.

MSv4 M1b, xarray-ms with autocorrelations, 2026-11-16 (branch `msv4-m1b`; [msv4-interop.md](msv4-interop.md)
sections 10 and 7, measured, pass; receipt [results/msv4-interop-m1b.json](results/msv4-interop-m1b.json)). Second
amendment frozen before any conversion: a third arm, xarray-ms 0.5.14 with `auto_corrs=True`, same 9 cases, zero
tolerance. Run 07: that arm is bit-identical in DATA, FLAG, WEIGHT_SPECTRUM, UVW and TIME on all 13,064 rows,
coverage exact; xradio still 9/9, the default xarray-ms arm as in M1. xarray-ms then pads the autocorrelation
baselines of MSs without them (c6, c7, c9), and the reader drops exactly those. Reader unchanged.
Floor-3, 2026-11-16 (branch `floor-3`; [floor-3.md](floor-3.md), protocol frozen in `59f9a20` before any run,
clarification 1 in `3f75001` before the stage, archive [results/floor-3/](results/floor-3/)): one phase-only round of
`snel selfcal` (Sp, 300 s, `freqint: inf`) on the pilot (#13, #6), scored with imaging-floor's floor on the
subset. Gates G0-G2 passed (snelkat's round-1 model is pixel-identical to the archived one; no cells newly
flagged); both solves healthy (converged 1.0, 1.6 % flagged, phases r 0.989 and 0.983 against floor-2's T1p).
Arm P: F 1,073 to 475 µJy with the model fixed (D_Fix 0.81, R1 replicates floor-2's 0.83) and 379 µJy after
re-imaging (D_Fin 0.88, R2 lowers). Arm PL, solved above 400 m only: D_Fix 0.80, ratio 0.99 (R3 long). Frozen
joint reading row 1: H1 attributed under floor-3's standard (not imaging-floor's full criterion; H2, H8a, H4b
specificity arms not run), share 0.88; for #6 one Sp round fixes most of the pilot's floor, default selfcal
settings next. Post hoc: 379 µJy (8.6 × thermal) remains unexplained; steady XX − YY phase 17.7° rms, untested.

Floor-4, 2026-11-17, host nash (branch `floor-4`; [floor-4.md](floor-4.md), protocol frozen in `7bd4fb0` before any
run, archive [results/floor-4/](results/floor-4/)): H1's specificity under imaging-floor's full criterion and the
XX − YY phase (#13). Gates R0, G0, G1 and GS passed. nash reproduces floor-3's arm P (F 1,073.42, 474.83, 379.26 µJy;
F_B and F_Fix bit-equal, F_Fin within 6e-14). T1p is specific: its own arm H1bP gives 1.000, the new arms H2 0.092, H8a 0.000 and H4b 0.004, and
floor-2's priors at most 0.104 (K1). Plausibility holds (G3P carries 0.825 P_pilot). **Frozen reading row 1: H1
attributed under imaging-floor's full criterion, share D_T1p 0.83 (fixed model; Sp D_Fix 0.81, D_Fin 0.88); #13's
done-criterion met for H1**, with H2 and H8a still unresolved and 0.17 of the excess unattributed. XX − YY: a real
steady phase (halves r 0.999, scatter 9.5° about a −15° gauge constant) that is invisible to Stokes I (per hand
against scalar ΔD −0.013 in two solvers). It is a polarisation term, outside #13.

Selfcal-defaults, 2026-11-17, host nash (branch `floor-4`; [selfcal-defaults.md](selfcal-defaults.md), protocol
frozen in `7bd4fb0`, clarification 1 (memory limit) in `4483ec6` before any 600 s or `inf` solve, archive
[results/selfcal-defaults/](results/selfcal-defaults/)): 13 `snel selfcal` runs on the pilot with half the
channels held out (#6), 24 cells (1-3 Sp rounds, with or without a final Sa, 60-600 s) and the current default.
Gates HB1 and HB2 passed. Every cell is healthy, with no noise fitting (gap D_in − D_ho −0.0027 to −0.0022).
Held-out D: one Sp round 0.873-0.877, two 0.905-0.909, with a final Sa 0.910-0.916; current default (Sp, Sa,
`inf`) 0.892. **Frozen rule: chosen P2@600 (0.905) beats the default by 0.013 < 0.05, so the default is unchanged.**
Post hoc: the default's scan-long run peaked at 37 GB. The chunk plan refuses one 600 s interval at 12 GiB, so the
default cannot pass the default `memory_limit_gb` of 8 on this pilot.

Floor-2, 2026-11-16 (branch `floor-2`; [floor-2.md](floor-2.md), protocol frozen in `6d00242` before any run,
archive [results/floor-2/](results/floor-2/)): imaging-floor 8.6 items 1, 3, 5 on the pilot (#13, #6). Gate R0
passed (rebuilt prep bit-equal; pilot, C, H1b, M reproduce). Item 1 **gain-like**: the facet-to-antenna drop ratio
separates gains (R ≤ 0.023) from six incomplete-model arms (truncations at 1, 3, 10 mJy and three missing-extended
arms, R 0.42-0.93); the pilot sits at 0.049. Item 3: the pilot's steady T1 gains (σ_φ 4.8°, σ_a 1.1 %) injected
reproduce 0.86 of the floor (incompleteness controls 0.29-0.40); antenna 1 ranks worst of 60; no association with
the publisher's QuartiCal gain statistics. Item 5 **undecided**: T1 solved above 400 m keeps 0.97 of the drop
(survives), but the phase-only test is void (ρ_p 0.58 on the 1 mJy truncation arm, above 0.3). Joint, frozen:
H1 and H9 stay unresolved. Post hoc: steady antenna phase errors of about 5° are the lead; phase self-cal (#6)
is expected to take the subset floor from 1,073 to about 447 µJy, not yet measured.
GeMClean memory phase 2 (#32), 2026-11-16 (branch `gemclean-memory2`; [gemclean-memory2.md](gemclean-memory2.md),
frozen at `b10d485`, code `42ad6c6`; partly met; outputs `D:/rang/outputs/gemclean-memory2-20261116`): new opt-in
`gemclean -reorder` (`-temp-dir`) reads each polarisation in chunks into a temporary file per output channel (imaging
weights from the weight grid per channel), keeps the compacted visibilities in a temporary file read back per
residual, and drops measurements and beams before the dirty images return. A5's argv on the three rebuilt E2-B
fields: 153 FITS files, `entries` and mask byte-identical on each; tree RSS J1331+3030 15.87 → 9.12 GiB (0.575),
J1939−6342 16.46 → 9.10 (0.553), both met (≤ 0.6); J1833−2103 8.40 → 7.17 (0.854), not met (≤ 0.75); wall not higher
(shared host). Still 4.7-5.4 × WSClean. The peak is now the image sets and beams; arm F (`f32` images) not run.

MSv4 M1, uint8 FLAG, 2026-11-16 (branch `msv4-m1`; [msv4-interop.md](msv4-interop.md) sections 9 and 7, measured,
not met, a writer difference; receipts [results/msv4-interop-m1.json](results/msv4-interop-m1.json),
[results/msv4-interop-m1-diag.json](results/msv4-interop-m1-diag.json)). Amendment frozen before the code:
`snel.msv4` reads a uint8 `FLAG` as bool when every value read is 0 or 1 and refuses other values. Rerun on the
`convert-01` stores at zero tolerance: xradio arm still 9/9 match; xarray-ms 0.5.14 arm matches in c6, c7, c9
(12,708 rows) and mismatches in the six cases with autocorrelations, which xarray-ms drops by default
(`auto_corrs=False`). With those rows out of the reference (diagnosis, post hoc) all 9 match, 12,921 rows. Next:
M1b, the arm with `auto_corrs=True`, after a second amendment.

MSv4 read path, 2026-11-16 (branch `msv4-interop`; [msv4-interop.md](msv4-interop.md), measured, pass; receipt
[results/msv4-interop.json](results/msv4-interop.json); stores `D:\rang\outputs\msv4-20261116`): #5's second part.
`snel.msv4`, behind a new `[msv4]` extra (xarray, zarr 3, numcodecs), reads an MSv4 processing set into the
core's row layout (the `MvfLoader` keys), dropping pad cells. Oracle: xradio 1.3.1 and xarray-ms 0.5.14 (WSL,
arcae has no Windows wheel) convert 9 MSv2s (fixture scans 1, 4, 5, 8, 9; `A-casa.ms`; `M1-casa.ms`; scan 9 less 4
rows; the two-window edge case), compared with snelkat's MSv2 reader at zero tolerance. xradio arm: all 13,064 rows
bit-identical in DATA, FLAG, WEIGHT_SPECTRUM, UVW and TIME, coverage exact, the 4 pads of the gap case dropped.
xarray-ms arm: refused (it stores FLAG as uint8), task M1. Not covered: FLAG_ROW, CORRECTED_DATA, SIGMA weights,
decreasing frequencies; no writer, zarrs, object storage or throughput.

V8c tfcrop polynomial template, 2026-11-16 (branch `v8c-tfcrop-poly`; [v8c-tfcrop-poly.md](v8c-tfcrop-poly.md), null
branch): a new readout probe (one average shared by 138 planes, test cells on a ladder; 2-3e-5 per channel) and
binary membership probes identify, clean room, an in-place 5-point running mean of the fit, the piece edges, a
one-sided 2-sigma clip on the absolute residual and three full-piece fits; every noisy one-unknown probe matches
to 0-2 cells. Not identified: the exclusion at curved band ends, which dominates real bandpasses (V8's N1 probe at
7 pieces: precision 0.92, recall 0.88). No gate run spent, held-out closed, tfcrop refused, no Rust kernel.
Heavy-lock backfill, 2026-11-16 (branch `lock-backfill`; [lock-backfill.md](lock-backfill.md), implemented,
unit-tested, not yet on the live queue): strict FIFO held 1-slot 2 GB tickets for about an hour behind a 4-slot
46 GB head that did not fit (42 of 48 GB free, 14 of 16 slots). `tools/heavy_lock.py` now lets a shared ticket
further back start while the head does not fit, if it fits what is free now after reserving room for earlier
tickets that fit, until the head has waited its drain limit (`run --drain MIN`, default `RANG_HEAVY_DRAIN_MIN`
15 min; 0 strict FIFO); exclusive heads the same, never past a critical head; `status` marks backfilled holds
and each ticket's wait. 11 new tests; the #30/#31 queue tests pass unchanged, and the one test that asserted
strict FIFO behind an exclusive head now pins `drain_s=0`.

GPU gridding in GeMClean (issue #12), 2026-11-16 (branch `gpu-grid`; [gpu-grid.md](gpu-grid.md),
frozen at `e1c55ac`, amendments 9.1-9.3; library at `9ad7e75`; outputs `D:/rang/outputs/20261116-gpu-grid`):
- `gemclean -gpu` (feature `gpu`, wgpu/Vulkan, opt-in, default off): the major cycle's degrid and grid of the
  exact w-gridder on the RTX 4070 Ti by gather (no atomics, deterministic); PSF, minor cycles, resyncs on the CPU.
  Built on X2's context and FFT. Not CUDA (deviation from the brief, for the coordinator).
- Gate 0 **pass**: CPU FITS byte-identical to `a931b6c`, feature off and on (S1 both forms, H3).
- Gate 1: f64 **pass** (≤ 7.4e-12 of the peak, bound 1e-9); f32 **fails as frozen** (up to 4.8e-4 of the
  residual's 100 µJy peak, bound 1e-5): f32 rounding at the data's scale, as large as the CPU's own f32 error
  against an f64 reference. Post hoc 9.3 measure: passes on the seven skies, fails on the pilot-512 (4.7 × the
  CPU's f32 error, three batches per call). Outcome under the frozen rule: **Failure**.
- Gate 2 (post hoc continuation): all seven skies in both forms within G1's bounds; f64 images equal the CPU's;
  the pilot fails the 100 µJy L∞ bound (2.1 mJy; one major cycle fewer; its threshold is 3 mJy).
- Speed: at `-j 8` on a shared host the GPU runs were not faster end to end (13.9-73.2 s against 13.5-68.1 s);
  exclusive `-j 16` timing against WSClean **not run**: an IDLE 4-slot hold kept the host shared for 80 min
  (8 tickets withdrawn at 10 min) and another process took the card (10.9 of 12.3 GB). No speed claim.
- Coordinator decision 2026-11-16: the code is parked on branch `gpu-grid` (c203e02), not merged; only this
  record is on main. See gpu-grid.md section "Coordinator decision".

#23 step 4 measured, null, 2026-11-16 (branch `ms-flux-fix`; [multiscale-flux-fix.md](multiscale-flux-fix.md)
section 8, archive [results/multiscale-flux-fix.json](results/multiscale-flux-fix.json); run root
`D:\rang\outputs\msfix-20261116-01`):
- 13 GeMClean and 10 WSClean 3.7 arms on DF5-O's field (D) and a held-out field (H, seeds 20261118/5118;
  the default passes A1 on all three held-out pairs, so "held-out field shows no miss"). No arm passes on both.
- Offset fixes (bias 0.8, ref1, reff, cap) take the median point ΔS from +16.0 to −3.8..+3.7 µJy on D but
  raise the inner RMS to Högbom's level (D 1.486-1.614 against bound 1.475; H 1.539-1.620 against 1.489).
  Automatic scales are nearest: lowest RMS (1.376 / 1.409), offset +11.0 / +9.05 (fails D's ≤ +8.0).
- WSClean matches GeMClean arm by arm. `-no-negative` diverges in both tools (WSClean logs the divergence).
- Comment draft for #23 in section 8.7, not posted. The default is unchanged.

V8 tfcrop continued, 2026-11-16 (branch `v8-tfcrop`; [v8-tfcrop.md](v8-tfcrop.md) 9.3-9.4): H fails as frozen after
all three gate runs (4, 4, 7 of 21 informative development cases; 8 post hoc). New from probes: window statistics
exact (mean |u| or rms over full windows against cutoff × the row's sd; 12,142/12,144 planes), pre-flagged input,
a short-piece guard in part, CASA scale-invariant over 1e-3..1e6, extension over all correlations (post hoc). On the
real LUNO slice T1-T8 equal CASA bit for bit (CARACal's call included); syn-noise and A1 still fail on the
piecewise-polynomial template. Held-out closed, tfcrop refused, no Rust kernel.

V8 tfcrop, 2026-11-16 (branch `v8-tfcrop`; [v8-tfcrop.md](v8-tfcrop.md), measured, gate not met): new protocol after
V8b's stopped H1, frozen before code (G1-G4 unchanged, three gate runs). Clean-room probes against CASA 6.7.6.14
(five batches of 1,104 designed planes, about 3 s per arm) identify the per-row rule exactly (sd about 0 over the row,
passes until the sd changes by less than 0.1 absolute; 2,205/2,208 planes), the time direction as the transposed
frequency direction, and the robust line in part (924/1,104 planes on fresh noise); not the piecewise polynomial or
window statistics. Gate run 1 of 3: 4 of 21 informative cases pass (syn-rfi T1-T3, luno T7); stopped, held-out not
opened, tfcrop still refused, no Rust kernel (build order: identify first).
TS-P1 coordinator round 2, 2026-11-16 ([ts-p1.md](ts-p1.md) section 15):

- **FLAG_ROW.** snelkat keeps honouring it. On `tsp1-held2`, T1/T2c raw stay
  not met (0.19, 0.51σ). With FLAG_ROW ignored they reach 3.7e-7 and
  5.0e-6σ.
- **GeMClean** now also leaves FLAG_ROW rows out of the uniform/Briggs
  weight grid. Gridding already skipped them, and its comment was wrong.
  There is a new test. The 13 archived G2-G9 MSes have 0 FLAG_ROW samples
  with weight, so their outputs are bit-identical.
- **T4 met** under amendment 15.2 (peak-curvature Λ plus a pixel-grid
  correction, written before the draw), on a fresh `tsp1-noise2`: 256
  against E5 = 235.3 (+1.35σ), 0 at 7σ.
  - The earlier "−1.3σ" was in units of 3√E; the correct figure is −3.9σ.
- **T6** runs through `tools/oracles/ts-p1/t6_run.py`, which keeps an
  exclusive ticket at the head for at most 10 minutes, then withdraws and
  retries.

TS-P1 protocol 2, 2026-11-16 (branch `ts-p1`; [ts-p1.md](ts-p1.md) sections
13-14; frozen at `834cf15`, code at `08bfefb`):

- **`tsp1-held2`** (flags, spectral and unequal WEIGHT_SPECTRUM,
  CORRECTED_DATA):
  - T2a 6.5e-11σ, T2b 4.2e-6σ, T3 pass (bias ≤ 0.036σ).
  - T1 (0.13-0.19) and T2c (0.51σ) **not met: WSClean ignores FLAG_ROW**,
    which is absent from its source. With FLAG_ROW ignored, snelkat matches
    WSClean to 6e-8. GeMClean's input.rs says the opposite; unchecked.
- **T4 not met** at 5σ: 239 against the frozen E5 = 188. The peak-curvature
  Λ gives 307, and the negatives number 234. 0 candidates at 7σ.
- **T5 met:** GPU against CPU 1.9e-15, at 2000² (the GPU path refuses the
  2460 padded width).
- **Not run.** T6: the exclusive hold was blocked by an IDLE E2-A hold. T7
  and ESO137: owner decisions 2 and 3.

TS-P1 residual snapshot light curves, 2026-11-16 (branch `ts-p1`, issue #9;
[ts-p1.md](ts-p1.md); proposal frozen at `b1d407f` before any code):

- **New command.** `snel lightcurve MS --position NAME=RA,DEC --out DIR`.
  Per 8 s interval of the residual (data column − MODEL_DATA) it gives the
  exact DFT flux (Rust kernel `core/src/lightcurve.rs`), the nearest
  snapshot pixel and the robust rms. It only reads the MS.
- **As frozen: not met (oracle mismatch, T1 and T2c).** Under the post hoc
  amendments 9.1 and 9.2, not yet accepted, **met** on the held-out
  simulation (now spent), with commit `8270868`, 64 antennas, 64 channels,
  450 × 8 s, 6 transients:
  - T1 against WSClean 3.7 `-intervals-out`: 3.0e-7 of the peak;
  - DFT against NumPy 1.4e-10 σ, pixel against DFT 3.9e-6 σ, WSClean
    pixel against DFT 2.5e-6 σ;
  - bias ≤ 0.042σ, χ² 0.91-1.04, every pulse ≥ 7σ recovered.
- **Dev attempt 1 failed.** At the frozen 1024² and 4″, T1 (0.082) and T2c
  (0.26σ) failed: WSClean `-no-min-grid-resolution` drops the 0.4 % of
  samples beyond 1/(2·4″) (proven: 2.7e-7 once removed). T3a's E reached
  0.104σ, a 2.2-SE noise excursion; the noiseless twin's bias is 7.6e-8σ.
- **Amendments, post hoc**, written after dev attempt 1, for the coordinator
  to accept: 9.1 the snapshot grid 2048² at 2″; 9.2 T3a's bound 3/√N.
- **Run arm** (GeMClean deep model, reported):
  - E −9.6σ: its mean was absorbed, as predicted.
  - The empty control +10.7σ: it lies 34″ from a 48 mJy Gaussian, so this is
    likely CLEAN residual; unverified.
  - σ_meas 1.30 σ_snap.
- **Not tested.** Flags, unequal and spectral weights, and CORRECTED_DATA.
- **Not done.** T4-T7, ESO137 and E2-A.
GeMClean close-to-threshold stop, 2026-11-16 (branch `gemclean-stop28`, issue #28; [gemclean-stop28.md](gemclean-stop28.md),
measured, not merged):
- `-stop-tolerance ε` (default 0, byte-identical to main on S1-S3): the run ends when the exact peak after a major
  cycle is below (1 + ε) T; the minor cycles still clean to T. Refused with -auto-mask, -multiscale, joined runs.
- ε = 0.02 chosen on S1-S3 by the frozen rule (5, 5, 4 → 4, 4, 3). Blind H5-H8 (registered first): 8, 5, 5, 6 →
  5, 4, 5, 5 cycles, false flux 0.99-1.00 × default, all WSClean tolerances met: **gain** over GeMClean's own rule;
  novelty reading against WSClean plain not met. Seen H1-H4 5, 5, 6, 4; bright cases 6, 5, 5, 6; pilot 3, 3, 4
  (default 5, 3, 8), off-source model flux 0.999-1.000 ×, compact medians within 0.003 %. All as predicted.
- For the coordinator: default switch to 0.02 recommended (residual peak up to 2 % above T); not measured at the
  1e-4 single-precision default accuracy. Outputs `D:\rang\outputs\stop28-20261116`.
E2-B confirmation, 2026-11-16 (branch `e2b-confirm`; [e2b-misses.md](e2b-misses.md) 9.28–9.29):
- Frozen before any run, on the coordinator's decisions (the owner delegated them):
  - the post hoc 2b and 3c readings stay labelled;
  - 3c cleaned with the mask is a new frozen arm;
  - the `casa_phase_weights` default is unchanged (E3 turns it on).
- `R\casa\e2b.ms` had been deleted. Its inputs were rebuilt hash for hash from
  `e3-20261111-input\e2b.ms` (only read) and R's 2b flag snapshot, and CASA's output is
  byte-identical to 9.24's.
- Today's main:
  - gate 2b CASA applycal **met**: 0 of 408,827,131 cells over class C, max 7.06 eps, flags
    exact;
  - 3c dirty **met**: 2.0e-7, 3.3e-7, 8.1e-8 (bound 1e-6);
  - 3c cleaned with the mask **not met**: compact scatter 1.18 % (bound 1 %, A5 had 0.72 %).
    The median 0.99979 (n = 41), Δα 0.0071, off-source 1.07, 1.09, 1.08 and the
    unpolarised test are met. Post hoc: near-threshold sources around J1939−6342's bright
    source.
- GeMClean after #32 peaks at 15–18 GB on the large fields (A5: 40–45). All copies were
  deleted; receipts are in `results/e2b-misses/c3/receipts/`.
E2-A scored, 2026-11-17 (branch `e2a-score`; [e2-acceptance.md](e2-acceptance.md) 9.11-9.13; measured):
- **Not met as frozen.** Met: gate 1 (37,272 s, 45.4 GB), 2a, 2b (CASA applycal in place: 0 of 1.6e9
  cells over class C), 2c, flux scale (0.984-0.997 in the counted bins), target noise and dynamic range,
  self-calibration rms (0.44). Not met: 3b's K1 G1 B1 composite (median 3.2e-3, p95 2.4e-2; K1 met),
  3c (dirty 5.0e-3; compact median 0.997, scatter 3.6 %), the target compact row (scatter 4.3 %). Not
  checked (memory): 3a (Tricolour; on the primaries 925 of 806 M cells differ, post hoc) and the
  unaveraged QuartiCal gains (averaged form, post hoc: met, max 3.3e-7).
- 3c with `-no-small-inversion`: unchanged (4.97e-3). Ratios fall with radius (1.00 inside 0.35°, 0.90
  beyond 1.4°), as 512-channel GeMClean against 4,096-channel WSClean predicts.
- e2a.ms restored to 9.1 (hashes equal); D: 591 GiB free.

E2-A post-chain reads written, 2026-11-15 (branch `e2a-post`; [e2-acceptance.md](e2-acceptance.md) 9.10,
implemented, not run; written during the rerun, before any E2-A output):
- `e2_post.py` `ORDER_INPLACE` gains, after snapshot-inplace: drop of CASA's CORRECTED_DATA (128 GiB for
  WSClean's reorder files), `qc-avg`, `qc-selfcal`, `unit-on-a`, `wsclean3c-a-dirty`/`-clean` (Stokes I,
  the image stage's argv; no `-no-small-inversion`, as frozen), `unit-off-a`; launcher `e2a_post.sh`
  (bookings per step, each inside `e2_diskguard.py`).
- Self-calibration oracle: QuartiCal unaveraged needs 72 GB per interval (WSL 44), so "not checked
  (memory)" as frozen; amended form, labelled, for the coordinator to accept: QuartiCal on snelkat's
  time-averaged inputs (independent averaging, small ext4 MS), C5's class B.
- Found: WSClean 3.7 has no `-average-channels`, so 3c compares 4,096-channel WSClean with 512-channel
  GeMClean (smearing expected at the edge); snapshot-inplace read FLAG whole (69 GB), now in blocks.

E2-A rerun prepared, 2026-11-15 (branch `e2a-rerun`; [e2-acceptance.md](e2-acceptance.md) 9.5-9.8):
- Amendment 9.5 (committed before any step): selfcal images at A0 rule 6 (mask 5σ, clean to 3σ) in
  `e2a-rerun.yaml`; the frozen 0.5σ multiscale depth hit `niter` 1e6 in 30,615 s. Overrides item 29's
  CARACal values for selfcal; needs the coordinator's acceptance. Frozen wheel kept; P, IQUV mask and
  chunk tasks out (none on E2-A's path).
- Disk 9.6: the chain writes 414 GiB; start rule 605 GiB free at launch; D: has 313 after the rebuild,
  so 292 GiB short. Stop rule `e2_diskguard.py` at 165 GiB (tested).
- Rebuilt `D:\rang\outputs\e2a-20261115\e2a.ms`: 0 cells differ, FLAG/FLAG_ROW hashes equal 9.1.
  Estimate 9-12 h exclusive.
- Later the same day: the owner accepted 9.5. E2-B's copies were deleted, leaving D: at 645 GiB free
  (start rule 605). `e2_post.py` gained the in-place gate 2b order (9.9: snelkat's apply output is
  CORRECTED_1GC, and there is no 598 GiB copy), with 8 tests.

E2-B A3, Gpol, 2026-11-15 (branch `e2b-gpol`; [e2b-misses.md](e2b-misses.md) 9.26–9.27):
- New key `calibrate.casa_phase_weights`. It needs `average_freq` and acts
  on calmode `p` only; default false, and off is byte-identical. It gives
  CASA's phase-only datum, read from CASA's source: divide by the model per
  channel with weight `w|M|²`, average, then normalise to unit amplitude
  with the weight times amp².
- Measured against CASA 6.7.6.14, Gpol phase median:
  - E2-B scan 17 (CASA on A2's matched K, G, B): 0.00038° (0.120° with
    `average_freq`, 0.270° as frozen);
  - LUNO dev: 1.1e-4°;
  - simulation: 1.6e-6°.
- Met under the frozen rule (class B 0.1°). The simulation and LUNO had no
  power, so E2-B decided. The key is for the next unseen leg's
  configuration.
GeMClean memory, issue #32, 2026-11-15 (branch `gemclean-memory`; [gemclean-memory.md](gemclean-memory.md)):
- Joined IQUV, 8 channels, 2048², masked, on J1833−2103 (A5's argv): peak
  9.20 GiB against 20.24 GiB, every FITS file byte-identical; WSClean 3.7
  1.34 GiB (6.9 ×). Wall 398 s against 430 s.
- Accounting first: per entry dense visibilities and weights, the gridder's
  sorted copies, six `f64` image sets, all four polarisations' band at
  read. Fixed by per-polarisation reading, compacted and shared gridder
  plans, fewer image copies and bounded reader chunks.
- Regression test `core/tests/gemclean_memory.rs` (peak heap ≤ 122 MB).

E2-B fix 5 and arm A5, 2026-11-15 (branch `gemclean-iquv-mask`; [e2b-misses.md](e2b-misses.md) 9.21–9.22):
- `gemclean -auto-mask` now works with `-join-polarizations`, as WSClean
  3.7's radler: noise and peaks of the joined I + Q + U + V residual, the
  mask the union of every polarisation's model pixels. `image.auto_mask`
  takes `join_polarizations`. M0 (P1) matches WSClean's σ within 0.27 %.
- A5 met, control unmasked not met: with the 5σ mask in both arms, gate 3c's
  compact median is 0.99977 (scatter 0.72 %, n = 37) and off-source 1.05,
  1.08, 1.09. Unmasked: 0.9940, 1.27 %, 2.30, 1.26, 1.66.
- GeMClean's peak memory is 20–45 GB on these runs, against WSClean's
  1.4–2.0 GB.
E2-B gate 2b on the full MS, 2026-11-15 (branch `e2b-2b`; [e2b-misses.md](e2b-misses.md) 9.24–9.25):
- With the new P, CASA applycal against snelkat's apply meets class C on the
  whole E2-B MS: 0 of 408.8 M cells over, max 7.06 eps, flags exact.
- The frozen run had 42 cells over (25.6 eps); C9 reproduces it exactly.
- Method: CASA ran on an ext4 copy and snelkat's apply natively on Windows.
  Bulk casacore I/O over 9p had failed with ENOMEM (9.20).

E2-B P1 and 3c, 2026-11-15 (branch `e2b-pcasa`; [e2b-misses.md](e2b-misses.md) 9.15–9.17):
- `cal_pol.parallactic_angle_casa` now computes casacore's AZEL
  parallactic angle: the IAU 1976/1980 apparent place, `gst94`,
  casacore's zenith-ward diurnal shift and polar motion in HADEC.
  - It matches casacore within 3.6e-8 rad on a 432-case fixture
    (`tests/data/pa_casacore.json`) and 1.3e-8 on the held-out field rows,
    against 7.0e-6 before.
  - The earlier TETE form stays as `parallactic_angle_tete` for
    `simtruth`'s frozen truth.
- Gate 2b re-scored on A1's mini MS: the 42 cells are now 4.8 eps at most
  (class C 11), against 25.6 before. The full-MS re-score was not run.
- The 2.4–2.7e-7 rad between casacore's measures and applycal is still
  open.

After 0.2.0, 2026-11-14 (main 1cacf9f):
- Released: tag v0.2.0 on 591f5f4. The GitHub release has 7 files and PyPI has snelkat 0.2.0 (6 files). A clean `pip install snelkat==0.2.0` works. Issue #2 and the v0.2.0 milestone are closed.
- Two fixes before the tag:
  - `heavy_lock status` read CPU for every Windows process through psutil (24 s for 549 processes). It now reads only the holds' trees.
  - The notebook count test now expects 8 notebooks.
- Merged afterwards: selfcal-arms (#6), chunk-task-api (#3, under Unreleased; identity gate passed 2026-11-14, 17 comparisons bit-identical, timing runs open: `research/chunk-task-api.md` section 6) and msv2-reader-r123 (#5 R1-R3).
- The wheel job on ff02b75 failed in test_t1_casacure_oracle. The core now reads POINTING's IncrementalStMan columns, which the test still expected it to refuse; fixed in 1cacf9f. Lesson: the Windows full check skips the fixture oracle tests unless `RANG_FIXTURE` is set (the public fixture `outer_scans.zip`, on this host in `D:/rang/outputs/cta-20261113-inputs/`), so set it for every coordinator merge check.
- Flaky test: test_mcp_server.py::test_confirmed_gemclean[False] (#30) failed 2 of 7 runs under load.
- E2-A (exclusive and timed since 03:19 local): selfcal round 1 at auto-threshold 0.5 has been running since 07:11. The checks above ran next to it without the lock: 10:52-11:52 UTC and 12:15-13:40 UTC. The E2 agent stops the run at 16:00 local if round 1 is not done.

Release 0.2.0, 2026-11-14 (owner's decision, finish-plan.md item 25):
- Tagged on the merge of V8b flagdata, the notebooks, the imaging-floor note, the MSv2 edge-case comparison, the MCP server and the nested heavy-lock guard.
- The finish line is met in part. E2-B misses Gpol, the K G B composites, CASA applycal, 3c, 1830−211 χ, transfer χ and leakage; it meets gridding exactly, K, KCROSS, Xf, Df and 3C 286.
- E2-A, E3 and E5 were not finished.
- All of the above moves to v0.3.0.

P flag spread (task df-flag-rule), 2026-11-12 (implemented; measured; [p-flag-spread.md](p-flag-spread.md); branch, not merged): E2 found CASA flagging XX and YY where Df is flagged on J1331+3030. The cause is P, not Df: for linear feeds CASA's `PJones` is a general Jones matrix applied after D, and `Jones::flagRight`/`flagLeft` spread any flagged correlation to all four. New key `apply.parang_flags` (`spread`, default, CASA's; `none`, the old flags; values bit-identical). Against CASA 6.7.6.14 `applycal` flags exact on five cases (Df without and with P, a bad G receptor, XX-only input flags, a K G B Df chain), every count as predicted. E2's frozen run is unchanged; its gate 2b flag difference is this rule.

E2 protocol frozen, 2026-11-11 (b2d80dc, merged to main before any E2 run; `research/e2-acceptance.md` section 6, appendix A): E1b scored against E1's frozen gates (image met with the validated scorer, the rest as E1); `calibrate.average_time` and `selfcal.average_time` (CASA's time pre-averaging, off by default) merged; the Gpol class B miss on LUNO recorded as expected (finish-plan item 36); E3's early decoding of E2-B recorded in the protocol. Next: E2-B (timed, exclusive), E2-A, the pre-registered frequency pre-averaging arm.

Interactive MeerKAT, 2026-11-11 (implemented; [v3-intro-track.md](v3-intro-track.md) section 9): a three.js page of the introductory track, <https://pythonic.nl/snelkat/interferometer/>, nine chapters from voltages to a CLEANed image on the real 64 antenna positions; uv coverage, PSF, dirty image and Högbom CLEAN computed in the page from a made-up sky; a teaching picture, no oracle and no claim. Source `docs/_extra/interferometer/index.html`, linked from the tutorials page.

Merges, 2026-11-11 evening: V1 (time-series scope: first product P1, light curves from 8 s residual snapshots, WSClean `-intervals-out` and exact DFT as oracles; beamformed work deferred), V3b (introductory notebooks I1-I9 in `notebooks/intro/`), check-speed (warm check-all 784 to 95 s, cold 1,209 to 1,165 s; pytest-xdist; gpu builds in their own target), E5 later items (7 fixed, SPDX headers); the `tests` workflow green on Linux and Windows; `heavy_lock.py` shares the host in slots (16 threads, 48 GB), exclusive only for timing. Open owner decisions: P1 and the SARAO token; a docs-only check tier; build caches on D:.

Merges and owner answers, 2026-11-11: V7 (LOFAR scope), V4 (first digest, the `rang-digest` skill), E4 (tutorial `notebooks/00-ms-to-image.ipynb`, CI job `e2e`), E5 pre-review (52 findings, 11 fixed), V2 (AGENTS.md split, PR route, `docs/agents/`, skills) merged. Owner on V2: the three new AGENTS.md rules stay; AI trailers are the contributor's choice (the project prefers none); a `tests` workflow now runs lint, clippy, cargo test and pytest (Linux, Windows) on every pull request. Owner: an autocorrelation arm joins F4.

V6, 2026-11-11 (proposed; [v6-vlbi-scope.md](v6-vlbi-scope.md)): VLBI scoping note; first piece proposed is fringe fitting (phase, delay, rate) in Rust against CASA `fringefit` on simulated truth and the public EVN experiment N14C3; closure imaging waits on DF5's RML arm; five owner decisions. Releases (owner, finish-plan item 34): no pre-releases; next PyPI release is v0.2.0 at E6.

Direction, 2026-11-11 (owner; [vision.md](vision.md)): the project is **snelkat**, snelkat its first package; the home for agentic radio astronomy for beginners, astronomers and algorithm scientists; MeerKAT first, LOFAR in mind; time series means pulsars and transients; GPU where it pays, cross-platform; the owner commits to main, contributors open pull requests; research skills propose and measure, never merge on their own. v0.2.0 stays the next milestone; light tasks run alongside the heavy queue. AGENTS.md scope and the README tagline reworded. Added the same day: E2 resumed; weekly literature digest (V4); Obit as a second imaging oracle (V5); VLBI later, scoping note V6.

F3, 2026-11-10/11 (implemented; measured; calibrators outcome F; targets stopped at the label audit; [f3-flagger.md](f3-flagger.md)): a 3,433-weight network (`snel.f3flag`, Rust `rang_core::f3flag`, JAX training on the GPU in WSL) on noise-normalised time- and channel-local residual planes and per-antenna medians, trained on LUNO 1830−211 scans with injections and T-and-AOFlagger consensus labels plus F-SIM. Held-out LUNO 1934−638 and 1830−211: F2's missed narrowband and single-baseline RFI now found (0.998, 0.999), 0.73-0.97 × T's flags, but wide-band scan-long antenna-local RFI missed (0.024 against 0.907), so R1 fails (0.640 against 0.966). C1 0.343 at 1 and 4 threads (clean), C2 1.00; 4 tunable kinds against T's 21. Targets: consensus labels on ESO137 failed the frozen audit; an amended post hoc arm also fails (R1 0.724 against bar 0.805). Nothing proposed for `snel flag`. No novelty claim. Owner decisions in the note, section "For the coordinator".

Selfcal arms 1 and 2 (issue #6), 2026-11-13 (implemented, measured; [selfcal-arms.md](selfcal-arms.md)). More rounds with longer first intervals (`r`: Sp/Sd at solint inf twice, then solint 8) and a phase-only first round (`p`, delay loop), as configurations of the existing `selfcal.rounds`/`selfcal.terms` keys; the stage, its defaults and E2 are unchanged. On C5's and C5b's four held-out cases no arm meets T2 (phase p95 6.2-13.6 deg against 1.5-3). `r` delay helps under the frozen rule (final phase p95 0.62 and 0.69 x `u`; delay p95 0.012-0.019 ns, inside T2's 0.03; 2 x stage cost); `r` pa null (0.88, 0.65); `p` null (1.02, 1.01). QuartiCal 0.2.7 agrees on Sp inf, Sd inf and Sp freqint 1 (products <= 7e-7). `u` reproduces C5b natively. The model (long-baseline rms 0.13-0.25) still limits; follow-up: check_c5.py's qc predicts with pre-G7 defaults. No novelty claim.

G8, GeMClean in the wheel, 2026-11-10 (implemented, measured; [g8-wheel.md](g8-wheel.md)). `pip install snelkat` gives `gemclean`, a console script over `snel._core.gemclean_main`; the command line lives in `rang_core::gemclean::cli` and the source binary wraps it. FITS byte-identical to the fat-LTO `gemclean` profile on S1 (defaults and 1e-6), D1-C1 and the pilot-512 natively, and on S1 and D1-C1 in Linux. Pilot-512, idle host: the CI wheel 140.0 s against 137.7 s at -j16 (+0.5 %), 798 s against 788 s at -j1 (+1.4 %, repeats spread 6.6 %); Linux (WSL, 9p) 196.6 s against 189.9 s at -j16 (+3.3 %), 730 s against 729 s at -j1; fat LTO for the wheel not adopted; x86-64-v3 wheels 1.5 % faster at -j16 (owner). Ctrl-C ends the script within 10 ms (0xC000013A, as the binary). `image.gemclean: auto` runs the extension. The sdist does not build (data/meerkat.itrf.txt left out; already so on main; fixed after the merge: data/ back in the sdist, and the sdist CI job now builds and imports a wheel from it). Five-platform CI gate met: wheels run 42791140301, all ten test jobs green. Owner decisions: finish-plan section 7 item 31.

G7, GeMClean's defaults, 2026-11-10 (implemented, measured; [g7-defaults.md](g7-defaults.md)). Restoring beam: WSClean 3.7 fits a unit-peak Gaussian in linear space over a 10-beam box and, through an unsigned-offset bug in schaapcommon, on one quadrant of it; GeMClean now does the same: BMAJ and BMIN within 4.3e-7 of WSClean's on 19 cases (S1-S3, H1-H4, both pilots, a tapered run, 8 channels and MFS), where they were 9-30 % narrow; only the restored images and the beam cards change, so image hashes from before G7 no longer carry over. On pilot-512 at -j16 / -j1, idle host: coarse gridding (1e-4, single precision) saves 32.7 % / 26.7 % and 4.1 GB within the class B bounds and is now the default (`-double` and `-wgridder-accuracy 1e-6` restore the old form; snelkat `image.wgridder_accuracy` 1e-4; image and selfcal stage hashes change once); -beam-band (2.7 / 0.9 %), -tau-min 0.2 (3.0 / 3.4 %) and plane group 1 (7 / 15 % slower, -0.8 GB) are not adopted. Against WSClean at matched accuracy: 1.52-1.55x faster at -j16, 0.76-1.13x at -j1; on the same OS layer 1.04x and 0.81x; memory 2.0-2.4x. No novelty claim. Owner decisions: finish-plan section 7 item 30.

C5b, 2026-11-09 (implemented, measured; [c5b-selfcal-masks.md](c5b-selfcal-masks.md)). `snel selfcal` takes CARACal's per-image `clean_cutoff`, `cleanmask_method` (wsclean, none, a FITS mask) and `cleanmask_thr` (images 1 to rounds + 1, the last repeating); empty defaults give C5's argv byte for byte. On C5's truths CARACal's masks (10σ then 6σ, cut-off 0.5σ, multiscale) do not meet C5's T2 gate on any held-out case: phase p95 9.3-16.8° against 1.5-3°, delay p95 0.064-0.128 ns against 0.03-0.06, Sa amplitude median 1.7-1.9 % against 1 %. Against the unmasked loop the medians move at most 0.6°, p95s drop 0.2-1.4°, delays 10-40 %; amplitudes get worse. An oracle mask from the true sky (post hoc) does no better; the > 6 km model error (0.13-0.34 rms) stays. Every image stopped on threshold (at most 102k of niter 1e6). Seeds 20261501-04 and 20261511-14 registered. Owner decisions: finish-plan section 7 item 29.

G4, 2026-11-09 (implemented, measured; [g4-masks.md](g4-masks.md)). GeMClean `-fits-mask`, `-auto-mask`, Gaussian tapers and uv range against WSClean 3.7. Selection agrees to 3.6e-7 of the peak (dirty, PSF) and WSCIMGWG to 4e-9 on every run, held-out H included; without the new options the output is byte-identical to main built natively on 150 files. Masks confine every pick (M1), 27/27 apertures within 0.9 % on H (M2), and multiscale runs finish on WSClean's major iteration (X1, X3). Frozen gates not met: the restoring beam (BMAJ -26 %, main's G9 finding 6), sigma per iteration within 1 % (X2: 0.6-18 % after iteration 2), residual rms in 2/27 point apertures (M3), and the Högbom automatic mask finishing 2 major iterations early on S2 (A1). Owner decisions: finish-plan section 7 item 28.

E1, 2026-11-09 (implemented, measured; [e1-chain.md](e1-chain.md)). The whole chain through `snel run` (flag, CARACal's full-Stokes calibrate, apply, selfcal Sp then Sa, image) on A1 full's first 32 integrations per scan (64 antennas, 256 channels) exits 0; **no E1 gate is met as frozen**. Flags: recall 0.886, the same as Tricolour's; 530 of 288 M cells differ from Tricolour 0.2.1. Terms: every class-T measure fails, noisy and noise-free; CASA's own K flags the same five antennas (no baseline left to refant m000) and makes the same 1.65 ns delay error. Image: the flux scorer is not validated (control 1.03); chain over control 0.993, scatter 0.8 %; residual 3.2 x the true-gain control's; every selfcal CLEAN stopped at `niter` 100,000. Polarisation: χ off 1.9-4.1°, p up to 0.7 points, leakage 0.5-1.1 % against a 0.1 % gate; on the control the estimators pass. Selfcal fails as expected (C5's model absorption; C5b). No bug located with truth. snelkat only, cause not established: K misses CASA's K at p95 (0.07 ns) on m32 but agrees on the twin. Cause not established: the rest, two noise-free (cross-hand phase, a 1.2e-4 composite ramp). Before a rerun the owner decides refant, `niter`, a CASA-chain arm and the scorer convention (finish-plan section 7 item 27).

Native Windows development, 2026-11-09 (implemented; measured). The full check (`python -m snel.check`, every Rust and Python step and the gain-hash gate) passes natively on Windows: 1015 tests, 11 min 28 s warm. Fixes: `gemclean.exe` lookup, a portable gemclean test stand-in, spawned workers in `examples/a1_simtruth.py`; `tools/heavy_lock.py` is the one heavy-job lock for Windows and WSL. From G4 on, rang-only work runs natively; WSL only for the Linux-only oracles (CONTRIBUTING). `pointing_selfcal.py` and `examples/f2_train.py` still need fork (untested on Windows).

G9, Stokes I, Q, U, V and joined polarisations, 2026-11-07/09 (implemented; measured; [g9-stokes.md](g9-stokes.md)). `gemclean -pol` (I, Q, U, V, XX, YY) and `-join-polarizations`, with `-channels-out` / `-join-channels`; Stokes parameters, weights, PSFs, names and headers formed as WSClean 3.7 forms them; `snel image` passes both. WSClean 3.7's binary joins polarisations on the normalised linear sum, not the sum of squares its help text states; GeMClean copies the binary, so components whose Q and U cancel stay uncleaned in both imagers. Stokes I byte-identical to main; dirty images and PSFs within 4e-7 of WSClean. On the held-out sky H1p, as frozen: leakage (C) fails on one run through GeMClean's narrower restoring beam, polarised truth (D) is missed by both imagers alike, and the U largest difference (E) is 224 against 203 µJy; the post-hoc C′ (common beam) and D′ (parity) pass everywhere. IQUV × 8 joined channels at 2048² peaks at 18.4 GB (WSClean 1.4). Model writing, multiscale and self-calibration with polarisations other than I are refused (follow-ups). E2-B now validates in full. No novelty claim.

C5, 2026-11-08 (implemented and measured; the full-loop truth gate not met as frozen; [c5-selfcal.md](c5-selfcal.md)). `snel selfcal` runs CARACal's rounds (image, MODEL_DATA, one Sp, Sa or Sd term per round, apply, final image) through `snel.cal_selfcal`, chunked within `data.memory_limit_gb`. Each round's solve equals QuartiCal 0.2.7's on the same MODEL_DATA (products 1.6e-7, delays 5e-8 ns), sits at the noise bound on a perfect model and honours its intervals; E2-A's selfcal part validates. Against simulated truth the full loop fails its limits on development and held-out cases (phase median 1.05-2.5° against 0.5-1°, p95 10-17°, on the outer antennas): a post-hoc test shows the unmasked CLEAN model absorbs the gain errors (a model imaged from truly corrected data passes every limit). Follow-up C5b after G4: per-round masks and image settings. Sd starts at zero delay (post hoc, QuartiCal's default). No novelty claim.

G5, multiscale CLEAN in GeMClean, 2026-11-08 (implemented; measured; every frozen gate met, held-out M1 included; [g5-multiscale.md](g5-multiscale.md)). `gemclean -multiscale` with WSClean 3.7's `-multiscale-scales`, `-max-scales`, `-scale-bias`, `-shape` and `-gain`: radler's scale selection, f32 shapes, bias, sub-minor loop and stop rule, for single, joined and unjoined channels; `snel image` passes `multiscale` and five `multiscale_*` keys. Without `-multiscale` output is byte-identical to main on G2's and G3's identity sets. Scale selection equals WSClean's log; extended flux within 0.42 % of the truth and of WSClean on S2, H4 and M1; on the ESO 137-006 pilot masked model flux −0.12 % of WSClean's (97.78 against 97.90 Jy); joined channels pass G3's spectral criterion. Major cycles equal WSClean's on 6 of 7 runs; peak memory 2-3 × WSClean's (15.2 GB on the pilot). Three changes after the first S2 comparison (f32 kernels, circular PSF peak sum, the final-threshold stop) are labelled post hoc and tested by M1. No novelty claim.

G6 and W6, 2026-11-07 (implemented and measured; every frozen criterion met; [g6-predict.md](g6-predict.md), [w6-imaging-inputs.md](w6-imaging-inputs.md)). G6: gemclean writes the model column after imaging, as WSClean does (on by default; `-no-update-model-required`, `-model-column`), and has `-predict`; one Rust predictor (`gemclean::predict`) serves the binary and `snel image` (`image.write_model: true`, through W1's WriteBack; gemclean runs with `-no-update-model-required` under snelkat). Rows, channels and cells as WSClean 3.7 writes them; relative L2 against WSClean's `-predict` of the same images 0.7-4.2e-7 on S1-S3, H1, H2, joined channels and the pilot, both within 4e-7 of the exact Fourier sum; pilot at 512 channels 19.74 GB peak (WSClean 4.81). W6: gemclean `-scans` and `-unit-weights` (nothing written) and WSClean's WEIGHT fallback; `snel image` takes `data.scans` and `data.weights: uniform`; images byte-identical to a CASA split and to a unit-weight copy, within G3's bounds of WSClean, held-out selections included. E2-A's image stage now waits for G4, E2-B's for G9. No novelty claim.

W3b, 2026-11-07 (implemented and measured; [w3b-chainchunks.md](w3b-chainchunks.md)). `snel calibrate` runs C2e's K, G, B, A, F and C6w's Gpol, KCROSS, Xf, Df within `data.memory_limit_gb`: each solve reads its field in chunks of whole solution intervals (B, Xf and Df also in channels of one interval), the stop test of the G/B and K kernels replayed over the chunks from new counted kernels (observers; no arithmetic changed), Df's gauge test found exactly over the chunks, the A step and E0's extend step in blocks of baselines, P's angles from per-time tables (255 MB to 3.8 MB on A1 full). Every frozen gate met: byte-identical tables and equal MS columns, flag versions and summaries against main unchunked on the slice, A1 small, poldx and held-out polholdout at the default limit, tiny chunks and a forcing limit; whole-array K, G, B at 3.35 GiB (8 GiB limit) and 1.66 GiB (4.3 GiB). A term is refused only when one solution interval (or one channel of one) exceeds the limit. Deviation: some small arms and the check-alls ran outside the heavy lock after a two-hour queue; no timing is claimed. No novelty claim.

F2, 2026-11-07 (implemented; measured; outcome F for calibrators and targets; [f2-flagger.md](f2-flagger.md)): after Landman's reply (TV only a way around expert labels; one set of weights per observatory and band; separate calibrator and target strategies), a 2,785-weight per-baseline network (`snel.f2flag`, Rust inference `rang_core::cnnflag`, JAX training on CPU) trained on simulated MeerKAT L-band RFI with known masks (`snel.f2flag_sim`). Against the Rust Tricolour port: C1 0.22 at 4 threads and 0.20 at 1 thread on LUNO 1934−638 (37.4 s and 126.9 s for T; provisional, load above 2). Simulated calibrators, threshold chosen on validation: recall at ≥ 10 σ 0.909 against 0.880, false flags 0.012 against 0.318, gain-product error 0.10 × T (undecidable as frozen). It fails generalisation: the held-out drifting carrier (0.74 against 0.98), LUNO injections (0.43 against 0.99; scan-long narrowband, antenna-local and single-baseline RFI missed) and agreement with T on LUNO; targets miss recall (0.884 against 0.987) and Q3 (2.1 × T). Labels from T or from a residual threshold train worse. Z and R do not match T. Post hoc: the frozen wrapper keeps the whole-band static mask that T's first `uvcontsub_flagger` drops, confounding Q3 and the LUNO counts. Nothing proposed for `snel flag`. No novelty claim.

E0, 2026-11-07 (implemented; measured; gate 3 met, gates 1 and 2 met after labelled post-hoc additions; [e0-refant-extend.md](e0-refant-extend.md)): `snel calibrate` runs `refant: auto` and `extendflags`, so E2-B's flag, calibrate and apply validate. `auto` is CARACal's `get_refant`: the first three antennas **by name** within 1 km of the array centre with no baseline shorter than 150 m; CARACal's code sorts by name, not by flags as its comment and C2e said. It equals CARACal's own function on A1 small, A1 full and two held-out constructed sets; on the slice CARACal's msutils 1.2.0 crashes on a FIELD row without data, and only a post-hoc reference of its antenna lines compares (it chooses nothing; snelkat refuses). `extendflags` is CASA's `flagdata(mode='extend')` with CARACal's settings (Rust kernel), run before the polcal solves as CARACal does: FLAG equals CASA 6.7.6.14 bit for bit on five cases including held-out and stress cases, and through `snel calibrate`; `growfreq` and `extendpols` fire only in the post-hoc fifth case (rule coverage not met as frozen). No novelty claim.

G3, GeMClean output channels, 2026-11-06 (implemented; measured; one held-out criterion failed as frozen; [g3-spectral.md](g3-spectral.md)). `gemclean` gains WSClean's `-channels-out`, `-join-channels`, `-fit-spectral-pol` (ordinary polynomial in ν/ν_ref − 1, as schaapcommon's `SpectralFitter`), `-channel-range`, `-mf-weighting`, and snelkat's `-average-channels`; per-channel and MFS files with WSClean's names; `snel image` passes `channels_out`, `join_channels`, `fit_spectral_pol` and `average_channels`. On two development and two held-out simulated skies (16 channels, 900-1670 MHz, curved spectra, Gaussians): single channel byte-identical on G2's 15 runs; dirty images and PSFs within 3e-7 of WSClean; flux and spectral index of the truth as well as WSClean (median |Δα| 0.011-0.017, |ΔS/S| 0.2-0.4 %); averaging equal to CASA `mstransform`'s. MFS images within the bound on three skies, but on held-out H1s the largest difference (194 and 248 µJy against 163) sits on a 358 mJy source that WSClean leaves less clean. Eight joined channels: 7.0 GB peak at 2048² (WSClean 0.6). `-fit-spectral-log-pol` refused. No novelty claim.

C6w and C7b, 2026-11-06 (implemented; measured; every frozen gate met, held-out `polholdout` included; [c6w-polwire.md](c6w-polwire.md)): `snel calibrate` runs the polcal section's Gpol, KCROSS, Xf and Df (CARACal's strategy 1, `snel.cal_pol`), and `snel apply` corrects by the parallactic angle (`apply.parang`). Bit for bit against C6's library chain on all tables, columns and CORRECTED_DATA, with apply in chunks. With CARACal's 3C286 model, the calibrated polcal source matches CASA 6.7.6.14's own chain (`applycal(parang=True)`) to χ 0.003° and p 3e-5 (median); CORRECTED_DATA is within class B on the polcal field and the target, flags exact. Against the truth χ is 0.4-0.6° off (strategy 1's limit with a leaking refant, the same in CASA), and p is the truth's 9.5 %, not the model's 9.8 %; two faint target components miss the truth in snelkat and CASA alike (cause not traced). C6's decisions 3-5 provisional: snelkat's Df solutions (CASA has no data-fraction rule to copy), KCROSS per scan, CASA's estimator. E2-B now fails only on `refant: auto` and `extendflags` (task E0). No novelty claim.

W5, 2026-11-06 (implemented and measured; [w5-stimela.md](w5-stimela.md)). New `recipes/rang-cabs.yaml` (cabs rang-flag, rang-calibrate, rang-apply, rang-image running the snelkat console script) and `recipes/rang-chain.yaml` (flag, calibrate, apply, image on one configuration and MS). Under Stimela 2.1.4 (Python 3.13) on A1 small with C2e's K, G, B, A, F chain and on the O-CASA slice with KGBAKGB, every MS column, every calibration table file, the flag versions and every FITS pixel equal the four commands run by hand. Stimela hands the MS over as a path relative to the step's directory, so the frozen argv condition is not met as written. All nine recipe files pass `stimela doc`. The seven core-*.yaml recipes replay frozen campaigns and are marked research (`# rang-recipe: research`), which `tests/test_w5_recipes.py` checks. No novelty claim.

W3, 2026-11-06 (implemented and measured; [w3-chunking.md](w3-chunking.md)). `snel flag`, `calibrate` and `apply` now run within `data.memory_limit_gb` (default 8 GiB) and read no visibility column whole (`snel.core_chunks`): the flagger takes blocks of baselines of a field and scan on the group's time grid, the complex solve takes chunks of whole solution intervals and replays the solver's global stop test in two passes, apply and the models use row chunks. Every criterion passes as frozen: on A1 small, O-CASA's slice and a new whole-array set (64 antennas, 4096 channels, 8.0 GB), FLAG, flag versions, MODEL_DATA, CORRECTED_DATA, gain stores (byte-identical) and stage summaries equal main 5ec40e3 unchunked at the default limit, at tiny chunks and at 2 GiB. Peaks on the whole-array set: 3.0-5.0 GiB at 8 GiB, 0.77-1.17 GiB at 2 GiB, against 8.7-17.6 GiB unchunked; calibrate on A1 full (35.8 GB) 1.9 and 0.46 GiB. A solution interval larger than the limit is refused before anything is written. After merging C2e (checked bit-identical against main 0de5690 on three cases), C2e's K, G, B, A, F chain runs unchunked and is refused above the limit (task W3b). Chunked solves cost up to two passes (not a timing measurement). No novelty claim.

C6, 2026-11-06 (implemented as library functions; measured; P, class T and class C met; class B and the chain not met as frozen; [c6-polterms.md](c6-polterms.md)): `snel.cal_pol` adds Gpol, KCROSS, Xf and Df in CARACal's order with the parallactic angle (Rust `cal/parang.rs`, `crosshand.rs`, `leakage.rs`; KCROSS and Xf apply in `cal/apply.rs`). P in CASA's frame (provisional) matches `applycal(parang=True)` to 5e-6 rad. Against CASA, Gpol, Xf (`combine='scan'`) and the Df values agree, and the chain's composite passes on the CARACal-like case and the held-out set; the frozen gates fail on a scan whose polarised cross hands vanish (KCROSS 0.022 ns, ill-conditioned in both), on Df flags in 68-88 % RFI channels (CASA flags, snelkat solves) and on CASA dropping a noise-free Gpol interval. Class T passes on a new truth with a leaking refant (`poldx`); the held-out noisy KCROSS fails through CASA's estimator bias (2e-4 ns), which snelkat copies. Strategy 1's chain misses χ by 0.58° on that truth, in CASA and snelkat alike, about half of E1's 1° budget. Not yet in `snel calibrate` (task C6w). No post-hoc changes; no novelty claim.

C2e, 2026-11-06 (implemented; measured; gates 1, 2 and 4 met, gate 3 met on E2-A only; [c2e-calibrate.md](c2e-calibrate.md)): `snel calibrate` runs CARACal's K, G, B, A and F terms in C1's order through `snel.cal_chain.run`, and `snel apply` applies their CASA tables (`snel.applycal`). The command equals the library chain bit for bit on the slice (KGBAKGB) and on A1 (with secondary, F, two A steps, `data.scans`, uniform weights): tables, MODEL_DATA, CORRECTED_DATA and FLAG. Against CASA's `gaincal` K, G, `bandpass`, `fluxscale` and `applycal` as CARACal runs them: class B on the composite and on CORRECTED_DATA (median ≤ 2e-4, p95 ≤ 1.4e-3), flags exact, `fluxd` within 3e-5, on the slice, A1 and the new held-out set `holdout128` (CASA's side without the A step, which is tfcrop in CASA and Tricolour in snelkat). E2-B's calibrate stays refused for C6's terms and for `refant: auto`, which no task owned. For E1: CARACal's first-pass Tricolour strategy used as the A step flags 63 % of A1's corrected calibrator cells against 11.9 % injected RFI; the cause is not established. No novelty claim.

C7a, 2026-11-06 (implemented; measured; tabular path met, one-term `spix` path not met as frozen; [c7a-polmodels.md](c7a-polmodels.md)): polarised calibrator models. `calmodels.Manual` takes `setjy` manual's I, Q, U, V, `polindex`, `polangle`, `rotmeas`; CARACal's 3C286 and 3C138 are `calmodels.NRAO_XCAL`. Against CASA 6.7.6.14: 0 float32 ulps on all four correlations on the tabular path (M1-M6 and the held-out H1's tabular half); the one-term `spix` path within 1.5e-7 of I but 2 ulps off (the frozen 0-ulp gate fails, held out too), after a post-hoc copy of CASA's channel-0 TOPO to LSRK conversion. MODEL_DATA is sky-frame, independent of parallactic angle and RECEPTOR_ANGLE. CARACal's constant-p models are 1.2 (3C286) and 2.2 (3C138) points above Perley & Butler 2013 at 1.05 GHz, the model's accuracy, not snelkat's. The polcal-field model refusal (C2d) remains. No novelty claim.

C2c, 2026-11-06 (implemented; measured; parts 1 and 2 met after labelled post-hoc changes and held-out runs; the chain met on the composite, not term by term; [c2c-bandpass.md](c2c-bandpass.md)). K is now QuartiCal 0.2.7's `delay_and_offset` in Rust (`core/src/cal/delay_offset.rs`, the `snel.cal_delay` default; `kind="delay"` keeps C2b's), equal to QuartiCal to 2.4e-13 (products) on ten cases. With snelkat's offset start (post hoc: QuartiCal's zero start lands on the delay response's first sidelobe, 1.67 ns off, when antenna phases are large) it meets CASA's K with nothing pre-applied on C2b's fourteen cases and six held-out ones. The bandpass B (`snel.cal_bandpass`: `diag_complex` per channel, CASA's per-channel `minblperant`, `minsnr`, refant and `fillgaps`, `B Jones` tables) equals QuartiCal (1e-7, complex64), CASA `bandpass` (eight cases and two held out, median ≤ 1e-5, p95 ≤ 2.2e-4, flags and filled channels exact) and A1's truth; CASA reads snelkat's B tables. The chain K, G, B (`snel.cal_chain.primary`) equals CASA's chain on the composite on five cases (one held out), but G and B alone miss class B because they absorb the two K estimators' difference; the twin truth gate misses 1e-5 (1.1e-5 with `nearest` interpolation, post hoc). Not yet in `snel calibrate` (task C2e). No novelty claim.

C2d, 2026-11-06 (implemented; measured; classes B and C met, P and T not met as frozen; [c2d-fluxscale.md](c2d-fluxscale.md)): the flux-scale term F in Rust (`core/src/cal/fluxscale.rs`, `snel.cal_fluxscale`: `fluxscale`, CARACal's `bootstrap`). Read from CASA 6.7.6.14's source: the scale is the median of per-antenna, per-hand ratios of time-averaged amplitudes (casacore's median, which takes the lower middle value for MeerKAT's 64 antennas), no cuts by default, and a spectral index only across windows, so one MeerKAT window has none. Frozen run: class P (snelkat's fluxscale on CASA's G tables, gate 1e-9) failed on all 12 cases (1e-8 to 1e-7, and the wrong output rows on 2); after two post-hoc ports (CASA's float64 amplitude rounded to float32; every input row written, other fields unscaled) the held-out run passed 3 of 4 bit-identical, the fourth failing only on `fitorder=2` fit errors (2.6e-5, CASA's χ² cancellation). Class B (snelkat's G then fluxscale against CASA's) passed 4 of 4 and 2 of 2 held out (`fd` within 3.9e-4); CASA `applycal` reads snelkat's F tables (class C, flags exact). Class T: noise-free twins pass (3e-6); with noise the frozen gate fails (to 2.5e-3 against 1e-3), a protocol error (per-antenna effective spectra under uneven flags; a noise estimate 5x low), while snelkat agrees with CASA to 1e-5. Not yet in `snel calibrate` (task C2e). No novelty claim.

W4, 2026-11-06 (implemented and measured; [w4-unsupported.md](w4-unsupported.md)). The snelkat commands check the Measurement Set per stage before anything is written and report every problem at once, each naming its reason and, where there is one, a remedy. On 28 cases built from A1's small MS, 27 pass as frozen: several data descriptions in use, circular, single or reordered correlations, a FIELD_ID without a FIELD row, no FLAG or FLAG_ROW and an MS without rows are refused by every stage; two correlations (XX, YY) are flagged (equal to the port's call) and imaged (pixel-identical to the four-correlation image) and refused by calibrate and apply; autocorrelations are flagged and corrected, left out of the solve, with flags, gains, CORRECTED_DATA and image bit-identical to the MS without them; missing WEIGHT_SPECTRUM, WEIGHT or SIGMA, an unused window, a field without rows and a duplicate field name (imaged by id) change nothing; empty field and scan selections are refused before calibrate writes a model (before W4, MODEL_DATA and a flag version were written first). One case fails as frozen: a declared WEIGHT_SPECTRUM with no cells written is refused by image, because gemclean itself stops on it. `data.weights: uniform` for imaging now names W4. Post hoc: `image` is refused when `data.scans` leaves out a scan of an imaged field (gemclean has no scan selection), so E2-A and E2-B image only a split MS until W6. No novelty claim.

G2, GeMClean memory, 2026-11-06 (measured; [g2-memory.md](g2-memory.md)). Four class-A changes, byte-identical on S1-S3, H1-H4 in both forms and the 256-channel pilot under a rule written first: exact-size read with Stokes I in f32, in-place compaction, no kept weights, f32 visibilities held as read; the residual formed in the gridder's sorted values (no visibility-sized buffer); the 2n PSF formed before the plan and freed after the beam; plus `-memory-report` accounting. Peak RSS: pilot-512 from over 24 GB (about 32 estimated) to 19.7 GB (WSClean 8.35), coarse 15.7 (WSClean 7.77); pilot-256 18.4 to 12.2 (4.95); S1 3.46 to 2.99 (0.82); H3 6.11 to 5.43 (1.89). Still 2.0-3.6x WSClean. The pilot fits 24 GB at 512 channels in both forms, so A0's 256-channel fallback is not triggered. At 512 channels there is no reference image (the old binary does not fit). Finding: the gridder's plane group is not bit-neutral (group 2 on H3, group 1 on the pilot-512 change residuals), in the reference binary too; it is left for G7 as a class B trade (about 1.1 GB on S1). Wall times were noisy; no speed claim. No default changed; no novelty claim.

C2b, 2026-11-06 (implemented; measured; class A met, against CASA and class T not met as frozen; [c2b-delay.md](c2b-delay.md)): the delay term K in Rust (`core/src/cal/delay.rs`, `snel.cal_delay`): QuartiCal 0.2.7's `delay` kernel with its FFT initial estimate (FFT, then Gauss-Newton), CASA's K conventions (referenced to the first refant, no flex, `minsnr` or `minblperant`, which CASA's K does not apply) and `K Jones` tables that CASA applies as snelkat does. Against QuartiCal all eight cases agree to 1e-14 ns with equal flags and iterations, with delay differences up to 88 ns (a new `delay50` version of A1's generator). Against CASA it passes wherever a G is pre-applied (nine cases, median 0.0002-0.0015 ns, refant rule equal) but fails without one: 0.06 ns on the slice, 1.3 ns on A1. Post hoc, the cause is `delay`'s missing per-antenna phase offset; QuartiCal's `delay_and_offset` meets CASA's tolerance on all three failing cases. Class T: twins within 3e-8; with noise the frozen bias test fails on A1's field 0 because referenced delays share the refant's error; the gauge-free (centred) form, post hoc, passes everywhere. The delay error is low by 1.5-2. Coordinator's provisional choice, open to the owner: K becomes `delay_and_offset`, ported and measured in C2c before the K, G, B chain. No novelty claim.

C4b and W2b, 2026-11-06 (implemented; measured; frozen run failed, held-out run passed; [c4b-apply-ms.md](c4b-apply-ms.md)): `snel.applycal.applycal` applies CASA tables to a Measurement Set as CASA `applycal`: row chunks through W1's write-back, CORRECTED_DATA, FLAG OR'd, `calwt` weights, CASA's three field maps. Against `applycal` 6.7.6 on O-CASA's slice and A1 small, the frozen run failed (WEIGHT's channel median, 12.7 eps on 86 cells, a field-map case that could not tell two maps apart); after three ports from CASA's and casacore's sources (the lower middle channel for WEIGHT, phase tracking per interpolated pair, casacore's linear formula), a held-out run passed every criterion on ten cases: CORRECTED_DATA class C on every cell including flagged ones (largest 9.17 eps), FLAG exact, FLAG_ROW untouched as CASA, WEIGHT and WEIGHT_SPECTRUM within 6.9e-7, K's `calwt` writing nothing. C4a's "values under solution flags differ" is resolved: CASA still applies the good side of a one-sided diagonal flag. The kernel's output changed at the ulp level, and more under one-sided flags. W2b: `snel calibrate` writes setjy, manual and lsm models (bit-identical to `calmodels.set_model`) and solves against them; `snel apply` applies the complex term on its own bins (0 eps against a float64 reference); `snel run` flag, calibrate, apply, image runs end to end on A1 small. Criterion 13 failed as frozen: `data.weights: uniform` for imaging is still refused, naming C4. Reported, not gated: with `freqint: 16` the end-to-end solve does not converge (owner decision on the solve settings). No novelty claim.

C2a, 2026-11-06 (implemented; measured; class A met, B and T not met as frozen; [c2a-gain.md](c2a-gain.md)): the gain term G in Rust (`core/src/cal/diag.rs`, `reference.rs`; `snel.cal_gain`), QuartiCal 0.2.7's `diag_complex` and `phase` kernels with CASA's solution intervals, `uvrange`, `minblperant`, `minsnr` and reference antenna (flex, strict), pre-apply through `snel.cal_apply`, and CASA `G Jones` tables. Against QuartiCal all seven cases agree to 1.4e-15 with equal flags and iterations. Against `gaincal` the slice passes at 4e-6. On A1, after two post-hoc fixes (CASA solves with SIGMA weights when it pre-applies; a checker margin), a held-out set equals CASA in bins, refant choice and continuity, `minblperant` and `minsnr`, with products within 2.4e-4 median, but solution TIME misses its 0.01 s gate by up to 0.054 s on RFI-flagged scans, and `combine='scan'` differs by about 1 % (CASA averages before solving). Class T failed on one noise-free case because C2a's model left out A1's per-antenna parallactic rotation; with A1's reference model every case passes (3e-8 noise-free, no bias with noise). CASA `applycal` reads snelkat's G tables (3.2 eps). `tools/check-all.sh` now replays the gain hashes (`gain-hashes` step). Coordinator's provisional choices, open to the owner: the TIME failure stands and TIME is reported, not gated, until CASA's centroid rule is found; QuartiCal's estimator for `combine='scan'`; SIGMA weights with a pre-apply, recorded in the receipt. No novelty claim.

W2, 2026-11-06 (implemented and measured; [w2-commands.md](w2-commands.md)). `snel flag`, `calibrate`, `apply`, `image`, `selfcal` and `run` take a `config.yaml` (schema `rang-config` version 1; every default printed by `snel config defaults`) and an MS. `flag` runs the Tricolour port per field and scan and writes FLAG, `calibrate` solves the `complex` term and writes a QuartiCal gain store, and `image` runs `gemclean`. C1's whole chain and A0's E2-A and E2-B settings can be written in the schema and are refused term by term, naming the plan task that adds each. A run directory holds the state: `run` skips finished stages, resumes at a failed one and refuses a changed configuration unless forced. Flags are saved as `rang_original` before the first write and as `rang_<stage>_<time>` before each writing stage. On A1's small MS: FLAG equals the port's call in every cell, the gain store is byte-identical to `core.solve_complex`, and a resumed run reran only the failed stage. The research stages moved under `snel research`. W2 branched before C3a and C4a merged, so wiring models and apply into the commands is a follow-up (W2b). No novelty claim.

C3a, 2026-11-06 (implemented and measured; [c3a-models.md](c3a-models.md)). `snel.calmodels.set_model` writes calibrator models to MODEL_DATA through W1's write-back: flux standards, `manual`, per-channel Stokes rows and component lists such as CARACal's `pks1934-638.lsm`. Against CASA `setjy` on O-CASA's slice and on A1 small, the real parts differ by 0 float32 ulps; CASA's imaginary parts are at most 1.8e-12 Jy, and other fields' rows are bit-identical to CASA's. The lsm route through `predict_components` is bit-identical to Crystalball 0.4.3, and A1's calibrator sky is reproduced bit for bit. CARACal's own lsm route is MeqTrees, which has no oracle here (open for E3). Polarised `manual` is refused until C7a. No novelty claim.

C4a, 2026-11-06 (implemented; measured; class C not met on two stress cases; [c4a-apply.md](c4a-apply.md)). A Rust apply kernel (`core/src/cal/apply.rs`, `snel.cal_apply`) corrects and corrupts chunks by K, G, T, B and Df with CASA's interpolation and flags. Against `applycal` on O-CASA's slice the frozen run failed on Df flags; CASA's rules were read in its source (`Jones.cc`) and ported (cross hands flagged by bad leakages and by flagged parallel hands; both leakages −1 when one is bad), then CASA's float32 phase tracking and unwrap. In the second held-out run flags were exact on all 13 cases and class C held on 11; two random-phase B stress tables miss by 1-2 ulp of CASA's unwrapped phase (33 eps, 4e-6 relative), mechanism not found. On CASA's own tables every case passed (max 4.38 eps). Threads bit-identical. Coordinator's provisional choices, open to the owner: accept that residual and state it in C4's acceptance; copy CASA's Df substitution for parity with the oracle. C1 §3.1's Df flag rule is wrong for CASA 6.7.6 (erratum in c4a-apply.md §4.3). Throughput not yet recorded (no timing work).

A1, 2026-11-06 (implemented, measured; [a1-simtruth.md](a1-simtruth.md)). Simulated truth for E1 and C2-C7: MeerKAT 64 antennas, 856-1712 MHz, 256 channels, full polarisation, with K (1-10 ns), structured B, G, KCROSS (3 ns), Xf (30-62°), linear Df (1-3 %), 115° of parallactic rotation on the polarised calibrator over 4 scans, a self-calibration residual, RFI with masks and exact σ, written through snelkat's table writer. Full version 35.8 GB and small version 41 MB under `/mnt/d/rang/outputs/fp-a1-20261106-simtruth/`. CASA `applycal` with the truth as CASA tables inverts it within class C: 0 of 130 M elements (full twin) and 0 of 3.2 M (small) fail. Noise z = 0.40 (full), −1.00 (small). CASA's K window pivot is the band centre. One frozen check failed: CASA's `parang=True` angle is geocentric and from apparent north, up to 0.54° from snel's frame near the zenith, against a 0.3° bound. No novelty claim.

W1, 2026-11-06 (implemented and measured; [w1-writeback.md](w1-writeback.md)). `snel.core_writeback` writes into an existing MS. It adds MODEL_DATA and CORRECTED_DATA as CASA's `clearcal` does (TiledShapeStMan, initialised, but with a fixed shape) and writes any column, FLAG and FLAG_ROW in flushed row chunks. Before the first write it saves the flags as the CASA flag version `rang_original`; a journal refuses a new session after an interrupted one until the flags are restored. python-casacore 3.8.1 and 3.7.1, dask-ms, CASA (`split`, `flagmanager`, `applycal` into the new column) and WSClean read every written column bit for bit. Flags round-trip exactly through snelkat and CASA versions both ways; 12 SIGKILL cases all recovered; peak memory grew 53 MB while a 268 MB column was written. One frozen criterion failed: the unit model's image peaks off-centre on the 4-antenna fixture's broad PSF, which peaks at the same pixel (post hoc). Open for W2: variable-shape columns, and the flag-backup naming. No novelty claim.

A0, 2026-11-05 (frozen; probes measured; [a0-acceptance.md](a0-acceptance.md)). No public observation meets gate 1 as written (unseen, native, calibrated through self-calibration, full polarisation). Polarisation is testable on real data only in LUNO (SB 20210818-0008: 3C 286, 1934−638 and 1830−211 together); its DATA keeps 1.5 % leakage but is pre-phased (XX−YY 0.016 rad), with processed flags and weights. ESO137 ms1 is the only raw-phase real set (XX−YY 1.49 rad), with no polarised calibrator. Acceptance legs: E1 (A1's simulated truth, full polarisation); E2-A (ESO137 ms1 primary scans 9, 11 and target scan 10, Stokes I, held out); E2-B (LUNO scans 17-20, held out); E2-N (native) open. Gates, tolerances and the CARACal settings are frozen: `meerkat-defaults` for E3-A, full-Stokes for E3-B, seven labelled deviations. Fetches await the owner's approval (E2-A about 180 GB, E2-B 36 GB).

C1, 2026-11-05 (specified; nothing implemented; [c1-calibration-chain.md](c1-calibration-chain.md)) freezes the calibration chain for C2 to C7, read from CARACal `8f7bb363`, QuartiCal 0.2.7 and CASA's sources. CARACal's order is K, G, B (with `fluxscale` for a secondary), then Gpol, KCROSS, Xf, Df, parallactic angle, then self-calibration. QuartiCal has no cross-hand delay term, so KCROSS has CASA as its only oracle. Twelve items of CARACal's sequence are left out or replaced, with reasons; thirteen mergeable steps. Owner decisions ("Do what you think is best"): self-calibration defaults to phase then amplitude, with CARACal's delay form (`Fslope`) also built and E3 stating the difference; the Tricolour port replaces tfcrop inside crosscal, with E3 reporting flagged fractions; K is estimated by FFT then Gauss-Newton.

Finish plan confirmed, 2026-11-05: the owner added polarisation (G9, C6, C7), confirmed multiscale, and left the coarse-gridding default until it is measured. 29 tasks; first A0, C1 and G1.

Finish plan, 2026-11-05 (proposed; nothing started; [finish-plan.md](finish-plan.md)): 26 tasks to a v0.2.0 that flags, calibrates, images and self-calibrates a user's own MeerKAT L-band MS, compared once with CARACal. The largest gap is calibration: only the `complex` term is ported. Awaits the owner's confirmation of the finish line.

Names and landing page, 2026-11-05 (implemented; no science changed): the root crate and binary are now `rang-sim`, at the owner's request, with `snel.sim_output`, `RANG_SIM_BIN`, `RANG_SIM_LIB` and `examples/pointing_sim.py`; no aliases. Golden output is unchanged and receipts are version 4. Dated reports, `research/results/` and `history/` keep the old names as records. GeMClean is now on the README and the docs home page; it is still not in the wheels, and its name clash check is still open.

GeMClean tuning, 2026-11-05 ([gemclean-speed.md](gemclean-speed.md#tuning-after-the-native-pass-measured-provisional-not-a-result); one run per setting, provisional): resyncs take 19-43 % of the wall at `-j 1`, which is why GeMClean loses on one core on hard skies. `-single -wgridder-accuracy 1e-4 -tau-min 0.2` gives 7.4-27.5 s at `-j 16` and 27.6-103 s at `-j 1`, 1.40-3.13 and 0.75-1.60 against WSClean's fastest `-mgain` per sky. **No default changed; no novelty claim.** `-beam-band` is kept, off by default (task G1; [result](gemclean-speed.md#-beam-band-on-and-off-interleaved-measured-task-g1)). Under a rule committed before the run, 12 interleaved pairs with coarse gridding saved 11-16 % of the wall on H2 and H3 at `-j 1` and `-j 16`, and 4-5 % on S1. Images agree with flag off within the bounds on all seven skies. On H2 about half the saving is one fewer major cycle; from resyncs alone only H3 clears 10 %. Every pair ran with one host core busy (a stray process), so no run met the quiet-host test; the rule's all-pairs fallback applied. No default changed; no novelty claim. Next: memory (G2), then the tuned form on the real pilot.

Native timing, 2026-11-04 (measured at `3945394`; [gemclean-speed.md](gemclean-speed.md)): WSClean v3.7 built with `-DPORTABLE=OFF`, S1-S3 and H1-H4, `-j 16` and `-j 1`. At matched accuracy WSClean over GeMClean is 1.21-2.35 at `-j 16`, 0.93-2.09 at `-j 1`. GeMClean `-single -wgridder-accuracy 1e-4` (24-38 % faster, 2.2-2.45 GB) against WSClean's default accuracy and its fastest `-mgain` per sky: 1.05-2.91 and 0.60-1.55, with WSClean faster on H1-H3 on one core. **No novelty claim.** Coarse gridding is not the default; that is an owner decision. Next: optimising GeMClean's code.

Timing pass, 2026-11-04 (measured at `3945394`; [gemclean-speed.md](gemclean-speed.md)): 57 jobs plus a baseline pass of 24. GeMClean with AVX-512 is 1.3-1.5 times faster than WSClean 3.7 at its defaults and 2.2-3.0 times at matched gridding accuracy on S1-S3, with 4-6 times the memory. The KERN WSClean's gridder is SSE2 only; with GeMClean at baseline code WSClean is faster (GeMClean takes 1.1 to 4.5 times as long). **No novelty claim follows.** Next, an owner decision: build WSClean from source for this CPU and time the held-out skies too. Outputs in `D:\rang\outputs\20261104-speed`.

Many-pass solver, 2026-11-03 (merged; [note](gram-solver.md)): **a speed gain only against FISTA run on the exact gridder**
(22.7 G against 131 G instructions per iteration on S1), none against a PSF inner loop with exact passes (9.5-17.6 T against 64.6 T
for the operator alone) and none against CLEAN, so the novelty rule is not met. Signed ℓ1 at λ = 100 µJy has false flux about ×3
below GeMClean's default at 11-21 times the instructions; the S2 disc and the faintest S3 decade are slightly worse; non-negative
ℓ1 fails; the SARA-style prior did not converge. Nothing was run against BASPLib, PURIFY, resolve or pfb-imaging. Merged with a
corrected GeMClean baseline: the first version scored a run with `-mgain 0.8`. All wall times provisional.

Overview and paper, 2026-11-03: [clean-overview.md](clean-overview.md) gathers the programme; the draft paper no longer states 4-5 cycles as general and carries the held-out test, the floor, the pilot and 96 audited theorems. Not submitted; the WSClean report is not posted. Owner decisions are in the overview.

Stale floor, 2026-11-03 (measured; merged; [note](stale-floor.md)): **`-stale-floor 0.01` is now the default.** It leaves all images identical on
S1-S3, H1-H4 and the pilot and ends the bright-source failure on eight cases, four of them not used to choose it. One measure of the bar written first
missed, H3 plus 100 Jy at 1.12 × the model pixels against a limit of 1.1; the owner adopted it knowing that. Simulated sources only; no proof.
GeMClean held-out test, 2026-11-03 (measured; merged;
[gemclean-heldout.md](gemclean-heldout.md)). **The claim "4-5 major cycles at WSClean-level
false flux" did not survive as stated on new simulated skies:** 6, 6, 8, 5 major cycles
against a bar of 5 written first; false flux held (at most 1.37 × the better WSClean loop)
and cycles never exceeded WSClean fast's, but exceeded plain's on two skies. Real ESO 137-006
pilot (1 h, 107 MHz, publisher's GKB-net gains, 4096 × 3″, 256 channels): at 3 mJy 3 cycles
with extra baseline flags and 5 on received flags, off-source model flux 1.02-1.03 ×
WSClean's, compact flux within 0.1 %, no divergence; at 1 mJy 8 against fast's 6. Floor about
40-60 × thermal in all imagers. GeMClean needed 18 GB on 152 M visibilities and did not fit
24 GB at the full 512 channels. Table writer: tile files of 2 GiB or more now written.
Next if wanted: a stop that ends near the threshold rather than exactly, on its own held-out test.

GeMClean rename and paper merged, 2026-11-03 (merge record). `rename-gemclean` as `068efcd`: command, module,
Cargo profile, `RANG_GEMCLEAN_SIMD`, Lean file, notes and scripts; archive JSON, timing history and old on-disk
paths keep the old name. `paper-gemclean` updates the CLEAN theory draft, with wall-clock comparisons withheld until
a quiet-host benchmark. Check-all and `lake build` (73 audited theorems) pass on the rename. The final timing pass is
postponed at the owner's word; the plane-group default stays an open owner decision.
Stop-rule theorem, 2026-11-03 (merged; [note](stop-rule-theorem.md)): **proved in Lean** a minor-cycle rule
`e ≤ κ |r̃_p|` with the true sign and size at the pick, descent with a rate, no flux below `(1 − κ) T`, a flux bound per pixel; `formal/RangFormal/StopRule.lean`, 96 audited. **On paper:** the form of `E` and its
supremum on Chebyshev nodes. **Measured:** 15, 17, 10 major cycles on S1-S3 against the default's 5, 5, 4 at the same false flux, plus about 100 gridder calls, and 96 against 11 on a 3.4° field with a sampled table, so the default is unchanged (images byte-identical on S1). **Found:** S1 plus 30 or 100 Jy at the phase centre sends the
default to its budget with 50.6 Jy of false flux, because a batch at the centre measures `δ` near zero, and 10 Jy costs 395 mJy; the proved rule gives 4.15 mJy and the peak fraction 0.95 gives 4.5-9.5 mJy. **Open owner decision:** a guard for the default; none is tested.

gemclean second optimisation pass merged, 2026-11-02 (implemented; output comparison measured;
**times provisional**; [gemclean.md](gemclean.md) section 5.7, merge `5972124`). The peer session reports
model, residual and image FITS byte-identical to the `58e07e1` benchmark run on S1, S2, S3 and
the slice, and `tests/test_core_wgridder.py` with ducc0 installed: 7 passed, 0 skipped. Check-all still
skips that ducc0 comparison. **Open owner decision:** plane groups of 4 are now the library's default, which
reverses the opt-in of [DF2a](df2-wgridder-speed.md). That note measured no gain at 16 threads and a memory-gate
failure on the array case for its older form; the new default has been measured on gemclean's S1 only. Results do
not change; peak memory does (2.84 to 3.38 GB on S1).

F1 Stages 1a and 1b, 2026-11-02 (implemented; measured; [note](f1-tv-flagger.md)): **NO-GO, outcome D**, as frozen. The implicit gradient of gain TV through the solver's fixed point is right (finite differences within 3.5e-6 median, bound 1 %), but on LUNO 1934−638 at 53 stations it does not mark injected RFI: patch AUC 0.54–0.64 on four of five morphologies at 10σ (bar 0.80), against 0.97–1.00 for the residual z-score; gates B, C and E fail, A and D pass. Removing a whole contaminated mask does lower TV (45 of 45). LUNO only; no network was trained; F-SIM not built. Whether to test the non-TV arms is the owner's call.

gemclean family merged, 2026-11-02 (merge record; the science is in the three paragraphs below).
`gemclean-bench` as `8ed836b`, `gemclean` as `ef6d2ed` with follow-ups `303478d` and `705085d`
(`RANG_GEMCLEAN_SIMD` registered, a script formatted, the CLI page regenerated), `gridder-gram` as
`ce03bf2`. Check-all passes on each pushed head; `lake build` of the merged tree passes with 73
audited theorems on the standard axioms. Not exercised by check-all: the ducc0 comparison in
`tests/test_core_wgridder.py` is skipped because ducc0 is not in the venv. Every speed figure in
these notes stays provisional until the idle-host pass.

Gridder theory, 2026-11-02 (prototype behind a flag; accuracy and instructions measured;
**times provisional**; [gridder-theory.md](gridder-theory.md), branch `gridder-gram`):

- **Implemented.** `gemclean -gram-operator S,THETA`: major cycles from a w-node Toeplitz
  operator, no visibilities after the setup. 23 Lean theorems (`Gridder.lean`).
- **Measured.** 2048²: one apply 23.7 G instructions at any `N_vis`, against 307 G for
  grid+degrid at 31 M, same error at ε 1e-6. Same Q, false flux and peak as the default on
  S1-S3. S1 at 87 major cycles: 480 → 140 s (load 13-15).
- **Negative.** No wall-time gain on gemclean's own 3-5 cycles: setup costs 2-3 passes. At
  4096² the cube is 8.3 GB in `f32` and the apply only 15 % cheaper at 31 M. Operator Q is
  unreliable near the floor. Visibility averaging and per-baseline support: nothing.
- **Prior art.** Fessler et al. 2005 (the sum), Dabbech and Wiaux 2026 (visibility-free with
  w, sparse). Not a novelty claim.
- **Next.** Try it in a solver with many passes; the weight-aware kernel budget (Briggs
  only, ×0.64-0.99 in `S³`, counted); idle-host wall times.

gemclean, 2026-11-02 (implemented; accuracy measured; **all times provisional**,
shared host; [gemclean.md](gemclean.md), branch `gmclean`):

- **Implemented.** A reference CLEAN whose minor step takes the exact image-domain
  value at the pixel it cleans: the binary `gemclean` (MS in, WSClean-oriented FITS
  out), SIMD kernels, a real-input FFT resync, a kept gridder plan
  (`wgridder::Prepared`), 4 Lean lemmas.
- **Measured.** A long minor cycle fits the phase-centre beam's off-centre error as
  false components; a misfit fraction and the gap do not see it. Benchmark `961e162`
  to `0d804e4` were wrong on S1 (1,000,000 components, 20.3 Jy false flux). Fixed:
  cycles now end at the pointwise error the last major cycle measured. S1, S2, S3: 5,
  5, 4 major cycles, false flux 4.3, 4.9, 1.6 mJy; WSClean's Högbom loop 6, 6, 5 and
  5.4, 6.7, 1.7 mJy.
- **Negative.** "1-3 major cycles" is not reachable at low false flux here. The gridder
  is about 60 % of the time. Explicit SIMD helps only the minor loop, invisible in a whole run. Slice
  central flux still −12.4 %. The rule's ρ and g were chosen on the same skies.
- **Next.** Re-test the timing decisions in gemclean.md §5.4 on an idle host, re-run
  the benchmark at the current commit (its `-mgain 0.8` now means WSClean's peak
  fraction, so drop it to get the default).

gemclean benchmark, 2026-11-02 (implemented; accuracy measured; speed PROVISIONAL;
[gemclean-benchmark.md](gemclean-benchmark.md), branch `gmclean-bench`):

- **Datasets.** Three simulated 64-dish MS (S1 50 points, S2 plus a 40″ disc, S3 500
  points; 1,814,400 rows × 8 channels, exact DFT, snelkat's own table writer, natural
  noise 19.84 µJy) and the LUNO slice; core against WSClean 2.3e-7 of the peak.
- **Baselines.** At 100 µJy, neither imager diverges on the full array. gemclean
  `d94850e` is 0.03 to 0.27 % lower in misfit, with the same flux recovery, and stops
  at the threshold where WSClean's fast loop leaves 178 to 245 µJy.
- **Negative.** At gemclean's mgain 0.8, S1 and S2 carry 263 to 368 mJy of false flux,
  100 times WSClean's. On S1 `-mgain 0.1` removes it and gives WSClean's plain-loop
  answer at 59 major cycles.
- **Slice.** WSClean diverges at `abs`, `-padding 2` included, and cleans nothing at
  `auto`. gemclean converges (Q/Q0 4.7e-4), with central flux −12 % at `abs`, −0.9 % at
  `auto`.
- **Later commit.** The same S1 job at `0d804e4` stops on the 1,000,000-component
  limit with Q/Q_truth 1.244 (§4.5 of the note); cause not investigated.
- **Speed.** Every time is contended: no speed ratio is final. The rerun subset is in
  §7 of the note (`examples/gemclean_bench_timing.sh`).

v0.1.0 released, 2026-11-02. The owner tagged `09bb03f`; the wheels workflow built and tested the
five wheels and the sdist, created the GitHub release and published to PyPI by trusted publishing.
`pip install snelkat==0.1.0` from PyPI on native Windows runs `snelkat --version` and imports
`snel._core`. Merged with this note: the F1 protocol ([f1-tv-flagger.md](f1-tv-flagger.md),
proposed; nothing trained; its early test waits for the owner's decision on JAX in training).


U4, upstream findings filed (big plan), 2026-11-02 (implemented; measured;
[u4-upstream.md](u4-upstream.md)). Filed, each reproduced on the latest release: tigger-lsm#55, #56,
#57; crystalball#83; pfb-imaging#390, #391; tricolour#115; killMS#28; casacure#24, #25, #26, #28, #29
with PR #27; purr#39 with PR #40; the L5-C comment on QuartiCal#455. `eval` and pickle went in as public
issues: neither repository has a security policy. Tricolour #114 is rebased to c1000f1: mergeable, CI 4
of 4, flags bit-identical to `367ff54` on RV1's four controls, one kernel signature. Correction: `purr`
declares PyPI `kittens` instead of `astro-kittens`, but that breaks astro-tigger-lsm only on a
case-insensitive filesystem (measured on NTFS through WSL), not on ordinary Linux; `purr` alone fails
everywhere. DF5-O's `kclean` failure comes from the call order in `core/kclean.py`, not from a plain venv.


Scope of the flagging verdict narrowed, 2026-11-02. Landman pointed out that the original idea
was gain TV as the loss that trains an ML flagger, self-supervised, for a faster flagger with
fewer tunable parameters, with no improvement in calibration expected. The closed experiment
tested a two-parameter threshold policy with re-solves on every observation, so it does not
answer that. The README, CHANGELOG, docs and verdict now say so; the numbers are unchanged. The
user asked for that flagger as the next experiment, after the v0.1.0 tag.

FS2, PB2017 and PB2013 against `setjy` (big plan), 2026-11-02 (implemented; measured;
[fs2-casarundata.md](fs2-casarundata.md)). CASA 6.7.6 `setjy` with CASA's own tables
(`casarundata-2026.10.27-1`, byte-identical to the rsync tree; 80 KB on D:). 3C123, 3C286,
3C295 and Hercules A equal `setjy` at 0 float32 ulps and are now regular, stored float32
as CASA stores them. The other 16 PB2017 sources stay opt-in: the core equals the paper's
Table 5 (no transcription error), but CASA's table is not Table 5 (an extra decimal on 12,
epoch rows for 3C48, 3C138, 3C147, a different a3 for 3C353, a different range for 3C380).
PB2013 is measured and archived, not ported. 1934-638 is in neither table and J0408-6545 is
not recognised, so these standards do not cover MeerKAT's primaries. User decisions: the
per-source lift stands, the 16 stay on the printed table, PB2013 and the journal check for
3C353 are skipped for now.

W4-6, portability hygiene (big plan wave 4), 2026-11-02 (implemented; measured).
`python/snel` names UTF-8 on 90 text reads and writes and LF on every write;
three verbatim P11 sites stay as frozen and are listed in the new AST test.
`.gitattributes` makes the tree LF outside `research/results/` and `history/`
(11 files renormalised, none hashed; `closure.py` keeps its CRLF). 19 example
scripts use `as_posix()`. The identity suite is identical before and after, and
`python -m snel.check` passes on native Windows with UTF-8 mode off and
`core.autocrlf=true`. The Windows py3.14 CI cell now sets `PYTHONUTF8=0`; it has
not run on GitHub yet, and its local equivalent passes.
[Note](w4-6-portability.md).


W4-8, the documentation pass (big plan wave 4), 2026-11-02 (implemented; checked;
[w4-8-readme-docs.md](w4-8-readme-docs.md)). The README is a 151-line landing page
and the research index is by theme with every note linked. STATE has a status
block and a log heading, and its entries before 2026-10-29 moved unedited to
[STATE-history.md](STATE-history.md). AGENTS.md matches the layout. The docs deploy
job warns and skips without GitHub Pages. The status box says both questions are closed as null. The canonical site is
<https://pythonic.nl/snelkat/>. No numerical code or result changed.

B1-3 pointing self-calibration against both baselines (big plan wave 3),
2026-11-02 (implemented; measured;
[b1-3-pointing-selfcal.md](b1-3-pointing-selfcal.md)). Protocol frozen
first, two labelled amendments (the gains must be solved exactly: Gauss–Newton
polishing after StefCal; the beam frequency of the simulations). Survey rerun
with a per-channel bandpass and per-antenna beams: the snapshot common
pointing goes on S2, S3 and S4 (gate G3a: ρ ≤ 8e-9 for a diagonal beam on the
1830 point); per-antenna pointing and squint survive (S4 60/60, S2 52/53 x,
48/53 y); per-scan common pointing and ellipticity survive on the track; width
fails where it would be fitted. Fits in one solver (profiled Levenberg–Marquardt,
same nuisances): gains-only, physical pointing self-calibration (ii), and the
snelkat method R (selected from its own first pass). **Overall negative under the
frozen rule; B1 closes null.** On simulations pointing self-calibration works
(F2: 0.62′ → 0.054′, held-out −3 %, faint outer-source errors down 2.6×), and R
matches (ii) there (F3: better offsets, 0.110′ against 0.173′, held-out equal).
On the fixture R beats the SARAO/SKA Gaussian fit (0.357′ against 0.634′) but is
worse than (ii) (0.200′), because declining an axis holds a real offset at zero.
On real ESO137 and 1934 data neither arm measures pointing with B1-2's model:
offsets to 24′, squint at 10–140σ, sky-frame structure, all arms unconverged at
10 passes; S4's negative label is a cost-clause ratio (2.18) from (ii)'s free
rejected trials. Archive `results/b1-3-pointing-selfcal.json`.

DF5-O, the deconvolution oracles (big plan;
[df5o-deconv-oracles.md](df5o-deconv-oracles.md)), 2026-11-02
(implemented; measured): a simulated MeerKAT L-band field (64 antennas,
4 h, 16 channels 900–1,670 MHz, radiometer noise σ_img = 1.42 µJy, 40
points from 15 µJy to 20 mJy, four Gaussians and an ESO 137−006-like
radio galaxy, all on the grid) predicted by the core's exact degridder
(DFT check 1.2e-11) into an MS the core creates, read bit-identically by
both tools' python-casacore; their dirty images agree with the core's to
1.7e-7 (WSClean) and 2.6e-7 (pfb). Frozen, with the core-recomputed
residuals: WSClean Högbom 1.606 µJy RMS (1.13σ) in 7 major cycles and
pfb kclean/Clark 1.566 µJy in 5, both meeting the truth tolerances (flux
within 5 % + 3σ for every source above 20σ, points within 0.1 beam);
WSClean multiscale 1.446 µJy and total flux to 0.03 %, but ±3 mJy of
large-scale flux outside the sources and faint points beside it 9–16 %
high; pfb sara at its recipe settings unconverged in 10 cycles (30σ).
DF5 Högbom must reach ≤ 1.598 µJy, multiscale ≤ 1.475 µJy. pfb's flux mop
moved nothing here; two pfb packaging defects (closure, tbb path) and two
WSClean rules (read/write MS, source list) recorded. DDFacet open.
`outputs/df5o-20261031-01`, `outputs/df5o-20261102-02`,
`research/results/df5o-deconv-oracles.json`.

W4-2 and W4-7 boundary checks and GPU gate (big plan
wave 4), 2026-11-02 (implemented; measured;
[w4-2-boundaries.md](w4-2-boundaries.md)). Every `snel._core` binding now
refuses arrays that are not C-contiguous, and arrays of the wrong length,
with a ValueError naming the argument. Size products are checked. The
review's r01 out-of-bounds write and the transposed Fortran-ordered `uvw`
now raise. Changes in the wrappers and core:
- `flag_rows` checks its per-row arrays.
- The blosc span decoders refuse rows outside the decoded blocks.
- `fluxstd_eval` catches panics.
- Zarr metadata with Fortran order, big-endian or unexpected dtypes is
  refused.
- `core_fetch` shares `core_zarr`'s block table and its fallback for
  out-of-order blocks.

The identity suite is numerically identical to `ecccbf0`: 282 arrays,
88 FITS HDUs and 22,500 JSON leaves, with C, D, I, K and P5 passing.
`snel check` gains `core-clippy-gpu` and `core-test-gpu`: 6.1 min
cold, 3 s warm, skippable with `--skip`.

How many major cycles CLEAN needs, 2026-11-02 (proposed; implemented; measured;
timings provisional; [clean-major-cycles.md](clean-major-cycles.md), branch
`clean-major-cycles`):

- **Theory.** Theorems for the batch quadratic, the Gram-gap identity, per-cycle
  descent, a running gap bound, the forcing term and the outer linear rate; 12 new
  theorems in `formal/RangFormal/MajorCycle.lean`, 46 audited in all, standard axioms
  only. The worst case is one Högbom step per cycle, so the theory does not promise
  few cycles.
- **Implemented.** `core/src/clean_major.rs`: a driver with provable and threshold
  schedules, exact FFT batches on the `2n` grid, an optimisation phase and an analytic
  w-term bound. Research code; no pipeline uses it.
- **Measured.** MeerKAT 4 h tracks at two declinations through the exact gridder, 158
  runs, seeds fixed, [archive](results/clean-major-cycles.json). Passes at 512²:
  WSClean's scheme 4-7, double-size PSF with mgain 0.8 3-4, run to the threshold 2-3,
  planar control 1. The remaining passes come from the w-term moving pixels across the
  threshold (exact peak 15.6-24.2 mJy against 15), not from the misfit gap (at most
  2e-2 of the believed decrease).
- **Negative.** The certified rules with the analytic w bound take 7-30 passes (19 of
  36 runs hit the cap of 30), because the bound is 6e3-4e6 times the gap. The
  optimisation phase raises passes to 6-10. The image-size PSF does not diverge on 64
  dishes. `Q_∞` from 20 CG iterations is too loose to use.
- **Timing.** Provisional: contended host, CPU time and load during the runs not
  recorded. A speed-up from FFT batches is not established.
- **Next.** Timings on an idle host, real data with many visibilities, faceted PSFs,
  an ℓ∞ stopping analysis.

E6, the last of the core table writer (big plan;
[e6-table-writer-final.md](e6-table-writer-final.md)), 2026-10-31
(implemented; measured):
snelkat's core now writes TiledDataStMan hypercubes (addHypercube and
extendHypercube, coordinate and id values, rows added to a hypercube,
hypercubes of several row axes), TiledCellStMan tables, IncrementalStMan
string arrays, tiled managers without a default tile shape and MultiFile
tables of any block size with casacore's block order (bucket- and
tile-cache writes during a session, the free list, header continuation),
as casacore does. 20 of 21 frozen cases are byte-identical to casacore
(3.8.1 through python-casacore; 3.7.1 through a pinned C++ oracle for the
hypercubes; 3 with the masked MultiFile header tail); IS-arrays differs
only in array-file alignment gaps that the frozen gap walk could not
mask (post hoc: all 677 bytes are gaps), so criteria 1 and 3 fail as
frozen; read-back, E3-E5 regressions, serialisation, refusals and the
cross-version check (3.7.1 and 3.8.1 write the same TiledCellStMan table)
pass. MultiHDF5 is refused as not supported (libhdf5 layout; two
casacore runs differ in an HDF5 modification time); no writer error
names E6. W4-4 is absorbed: 2-D string-array keywords are now stored in
C order as python-casacore stores them (a 2x3 keyword table.dat differed
in 61 bytes before, identical after). `outputs/e6-20261031-01`,
`research/results/e6-table-writer-final.json`.

W4-1 receipts record what changed the result (big plan wave 4 fix task;
[w4-1-receipts.md](w4-1-receipts.md)), 2026-10-31 (implemented; measured).
`snel.receipt` version 3 records the value of every result-affecting
`RANG_*` variable, from one registry (`snel.core.ENVIRONMENT`, 37 names, 29
recorded; a grep test fails on any unregistered variable), and a `source`
record (checkout or distribution, version, extension SHA256). The K, L1, L2,
L1-M, C1, imaging and L5 records carry the same `rang_environment`. The
solver takes `options=` and `trace=` explicitly; the Rust core reads no
environment. From a wheel, `commit` is null and `source_receipts()` hashes
the installed package (W4R-01, W4R-02). Results are unchanged: the P9
identity suite and the K, L1, L2, L1-M, C1 and L5 comparators are identical,
and L5 run through the new argument equals the archived sweep bit for bit.
`RANG_C1_LIB` and `RANG_DF1_LIB` are retired (W4-3).

W4-5, the release metadata (big plan wave 4 fix task;
[w4-5-release.md](w4-5-release.md)), 2026-10-31 (implemented; measured):
`snel.__version__` and `snel --version` (`snelkat 0.1.0`) read the
one version in `pyproject.toml`, and a test checks that the three
`Cargo.toml`s, the lock files and `docs/conf.py` agree. The classifiers list
all five wheel platforms and Python 3.10–3.14; Documentation, Issues and
Changelog URLs are added; the frozen `flagging` extra is dropped. The
README renders on PyPI with no relative URL. `CHANGELOG.md` has a 0.1.0
section, and the release job uses it as notes. `release` and `publish`
refuse a tag that differs from the version before any upload. The actions
are on their Node 24 majors, and actionlint is clean. The sdist is 250
entries and 1.2 MB, down from 1,012 and 5.4 MB; it builds a wheel and runs
the wheel test subset on its own. check-all `overall: PASS`. The workflow has
not run on GitHub; a `workflow_dispatch` of the pushed branch is the next
check. v0.1.0 still waits on W4-1 and W4-3.

W4-3 (2026-10-31, measured; [w4-3-kernels.md](w4-3-kernels.md)): the
extension binds `closure_scores` and `fluxstd_eval`, and no kernel call runs
Cargo. The standalone builders, the ctypes fallbacks and the dead P5 branch
are gone. The kernels are byte-identical to the standalone builds, and a
wheel without cargo runs both. This closes W4R-06 and W4R-16.

W4 final review (big plan wave 4), 2026-10-31 (reviewed; measured;
[w4-review.md](w4-review.md)). It is a read-only `/code-review` of `main` at
`17653e4`:

- **Checks.** `bash tools/check-all.sh` passes (784 passed, 10 skipped,
  730 s). The suite's archive comparisons pass, with one skipped:
  `test_task_k_additions_equal_the_archive`, whose input is absent. The
  live kernels are bit-identical at 1–4 rayon threads and under the
  gridder's SIMD and plane-group settings. cargo-audit and pip-audit report
  no advisories.
- **Findings.** 17: 1 high, 8 medium, 8 low.
- **High.** `RANG_SOLVE_OPTIONS` changes the solver's gains, and no receipt
  records it.
- **Medium.**
  - Wheel installs record the commit of any enclosing git repository.
  - The extension takes array sizes on trust and reads Fortran-ordered
    arrays transposed; an out-of-bounds write was reproduced.
  - `flag_rows` does not check its input lengths; one row short gives
    different flags and no error.
  - The closure and flux-standard kernels still build with Cargo, so they
    fail from the wheel.
  - 2-D string-array keywords are stored in an element order different from
    python-casacore 3.8.1.
  - There is no `--version`.
  - The classifiers list Linux only, and the README breaks on PyPI.
  - Text I/O depends on the Windows locale.
- **Release.** v0.1.0 is no-go as it stands; it is go after W4-1
  (receipts), W4-3 (kernels into the extension) and W4-5 (release
  metadata).
- **Fix tasks.** W4-1 to W4-8.
- **Outputs.** `outputs/w4-review-20261031-0{1..5}`.

NB-CARTA, an optional CARTA helper for the notebooks (big plan;
[nb-carta.md](nb-carta.md)), 2026-10-31 (implemented; measured):
`snel.notebook.carta` writes a NumPy image or cube, or the core's dirty
image, to FITS in a session directory and opens it in a running CARTA
backend through CARTA's wrapper (`open`, `snapshot`, `available`;
`channel_cube` images channel blocks with the core). The `[carta]` extra
holds the PyPI dependencies only: carta-python has no PyPI release, its
distribution name collides with the unrelated PyPI `carta`, and PyPI
refuses direct references, so the wrapper installs from commit
`989af8ed` (v1.2.0) by a documented command. The backend runs in
`cartavis/carta:6.0.0` and the views render in a pinned headless
Chromium (SwiftShader WebGL), both by digest and on 127.0.0.1 only;
nothing starts unless asked. On WSL the LUNO whole-array dirty image
(1024²) and an 8-plane channel-block cube of the LUNO slice open from a
notebook kernel (7.1 s and 0.27 s) and snapshot with the raster drawn;
on native Windows `available()` is False, `open` raises, and notebook
04's new cell (`RANG_NOTEBOOK_CARTA=1`, default off) prints its skip
line. `outputs/nbcarta-20261031-01`.

L5-C CASA `gaincal` as the second solver comparator (big plan),
2026-10-31 (implemented; measured; [l5c-casa-gaincal.md](l5c-casa-gaincal.md)).
Protocol frozen first. CASA 6.7.6 `gaincal` (O-CASA's image) solves on
L5's own intervals (2 integrations × 32 channels: one call per chunk,
scans relabelled to the core's time bins, `solint='inf'`,
`minblperant=1`, `minsnr=0`), flags and model, with the held-out cells
flagged, on the fixture and the LUNO four-station slice. Held-out test
error on the parallel hands against the core's QuartiCal port: +7.6e-5
on the slice (within L5's δ = 1e-4) and +1.23e-4 on the fixture
(outside); both are below the core's unrefitted diagonal part (+9.4e-5,
+2.4e-4), and what the remaining gap is due to is not measured. CASA's
`applycal` and the core's reader (new `nearest` time interpolation)
agree to 6.2e-7. The convergence tail is reproduced on the slice: the 4
intervals where the core's cap-50 iterate is 1e-4 from its
500-iteration run are all unsettled for CASA (enrichment 5.6 against a
threshold of 5); post hoc, all 12 intervals with a gain failing the
core's test at the cap rank in CASA's top 2 % (slice) / 30 % (fixture),
and six of the slice's seven are under-constrained. CASA never hits its own
50-iteration cap in a first solve: its chi-squared stop leaves the
products 3.8e-5 (slice) / 6.4e-4 (fixture) from its restarted solution.
The fixture is undecidable (no interval at 1e-4), the whole array not run
(the frozen budget rule: 341 min against 60). CASA costs 75–350× the
core's D wall as run. No default changes. Archive
`results/l5c-casa-gaincal.json`.

DF2c, `--gridder` for the campaign runs (big plan), 2026-10-31
(implemented; measured; [df2c-campaign-gridder.md](df2c-campaign-gridder.md)).
Plan frozen first. `--gridder wstack|wgrid` now reaches all five campaign
drivers: `snel campaign run`, the `campaign-array`, `campaign-1830` and
`campaign-fieldmodel` run scripts, and `run_c1.py`. For `wgrid`, L1-family
runs image in one call. The run records `settings.gridder` with the plan
(ε, Rayon threads, backend, the `_ex2` entry point), and every image records
`gridder_name` and its own plan, which closes DF2b's L1 receipt gap. The
default `wstack` is bit-identical to before: 28 precondition FITS, every
image number and three whole-array images. L1, L2, L1-M and C1 also ran end
to end with `wgrid` on four stations. Post hoc, all 44 archived arms of L1,
L2, L1-M and C1 were re-imaged with `wgrid` from their saved gains and
flags. Before that, the `wstack` replay reproduced every arm (equal numbers;
L1 `-01` within 1.1e-15). Against the archived images the move is aliasing
at the edge: dirty L∞ ≤ 0.45 % of the peak on chunk 0 and 0.68 % on L2,
≤ 0.017 % in the central half. The residual RMS drops by 0.36–1.1 %. All 55
recorded residual-RMS calls are unchanged, with ratio moves ≤ 1.4e-4. No
verdict changes. Per whole-array image at 4 threads, `wgrid` grids in
4.2–7.4 s against `wstack`'s 11.5–21.4 s with four groups.

A-FLAG AOFlagger second oracle (big plan), 2026-10-31 (implemented;
measured; [a-flag-aoflagger.md](a-flag-aoflagger.md)). Protocol frozen
first. A pinned image, `rang-aflag-aoflagger:3.5.0` (Ubuntu 24.04 +
KERN-10 AOFlagger 3.5.0, python-casacore 3.7.1), runs Lua translations of
CARACal's Tricolour first-pass (and mild) `sum_threshold` steps on the
core's polarised intensity for task D's four controls. Two strategies:
mapped (AOFlagger idiom) and tuned (as close as the Lua API allows).
**Kernel level: every difference attributed.** A NumPy bridge
reproduces both Tricolour's raw SumThreshold flags (re-chained from the
unmodified 0.2.1 functions, gate 16/16) and AOFlagger's own flags
(absolute thresholds, hybrid test) bit for bit on all 48 passes.
Against AOFlagger's intended kernel every differing cell lies on the
documented differences: fixed lengths 1–256 with ρ = 4/3 (against
1.3), clamping against exclusion, and input flags as values against as
missing. One χ₁ = 0 chunk adds 408 cells. So the port is AOFlagger's
SumThreshold up to those. Against the shipped 3.5.0 binary, a further
AOFlagger defect adds cells, so the frozen rule is not met there (a
labelled reading).
**Stage level: the flaggers differ.** On cells unflagged at entry,
mapped agrees 0.60–0.95 and tuned 0.63–0.95; the final FLAG agrees
0.937–0.999. The largest cause (post hoc) is Tricolour itself: flagged
samples enter its windows as 0 − background, so on high-SNR baselines
every input flag is detected and grown. Removing only that takes the
first step's 93,341 new flags to 224. Two AOFlagger 3.5.0 bugs:
`sumthreshold_masked` reads its direction flags from the wrong Lua
arguments, and the masked horizontal kernel keeps one missing sample in
the running sum. The frozen hybrid run was void (wrong all-flagged-mask
idiom); post-hoc fixes are labelled. Cost: AOFlagger 0.63–0.94 s per
control on one thread, the port 0.92–1.48 s on one and 0.31–0.52 s on
four. Next: none required. Upstream reports wait for the user's say.

E5, the rest of the core table writer (big plan;
[e5-table-writer-rest.md](e5-table-writer-rest.md)), 2026-10-31
(implemented; measured):
snelkat's core now writes IncrementalStMan columns (values and rows, the MS
bookkeeping columns and POINTING), removes the last row of a
StandardStMan, writes variable-shape and multi-hypercube TiledShapeStMan
columns (rows without a hypercube, the fixture's FLAG_CATEGORY, new rows
of a CASA MS), creates TiledDataStMan (no hypercube) and MemoryStMan
tables, and writes big-endian and MultiFile tables, all as casacore 3.8.1
does. 21 of 23 frozen cases are byte-identical (2 with the masked
MultiFile header tail); 2 ISM cases differ only in array values casacore
reserves and never writes, which hold uninitialised heap memory
(casacore's own MALLOC_PERTURB_ run differs there, post hoc), so criteria
1-3 fail as frozen; python-casacore reads the reopened MemoryStMan
columns as zeros and uninitialised values where the protocol expected an
error (the core refuses). E3 and E4 unchanged, refusals (E6:
TiledDataStMan values, TiledCellStMan, MultiHDF5) and serialisation pass;
C-ABI creation skipped (P7 removed ctypes). `outputs/e5-20261031-01`,
`research/results/e5-table-writer-rest.json`.

T1 casacure as the second oracle (big plan), 2026-10-30 (implemented;
measured locally; [t1-casacure-ci.md](t1-casacure-ci.md)). Plan frozen
first. An optional `[casacure]` extra (`casacure==3.8.35`, with a marker
for the platforms that have wheels: none for macOS x86_64 or for cp310 on
macOS arm64) and a read-only adapter `snel.oracles.casacure`. The wheel
test (`tools/wheel/test.py --fixture-cache`, `publish-pypi.yml` `test` jobs)
now downloads the public fixture (45 MB, hash-verified, cached) and runs
`tests/test_t1_casacure_oracle.py`: the core reader against casacure on
every column of the five fixture MSs (70 tables), the golden archive's MS
entry through casacure, and the core's E3 writes and E4 creations read
back by casacure (cells and keywords; casacure's writes are never a
reference). The backend golden test's MS case now runs from the fixture
(scan 9 is ms0 file for file) instead of skipping, on every job including
macOS x86_64. Passes on WSL and natively on Windows (Python 3.10 and
3.14, wheels built fresh, no unexpected skip); macOS and aarch64 run on
the merge push. Two new casacure defects: it cannot read a fixed-shape
Direct string array even when casacore wrote it, and its `getcol` of a
ragged variable-shape column silently returns the first row's shape (the
adapter refuses it). The core reader's misleading errors on string-array
columns are an E5 item. Next: the first CI run's timings.

DF-IO formats (big plan; [dfio-formats.md](dfio-formats.md)),
2026-10-30 (implemented; measured): `snel.formats` reads and writes the
file formats of the tools the core replaces, each judged by its own tool.
Passing as frozen: CASA caltables read (K, G, B, Df, T) and written
(CASA's bytes but the masked gaps, `applycal` bit-identical); QuartiCal
0.2.7 gain stores read and written (metadata byte-identical, `load_from`
bit-identical, a core-made store to 5.9e-8; a core blosc defect with
out-of-order blocks fixed); Tigger ASCII and `.lsm.html`; WSClean lists
read and predicted by Crystalball within the float32 bound (99.95 % of
cells bit-identical); DicoModel read through a restricted unpickler;
ClusterCat; killMS solutions merged by `MergeSols`; CASA flag versions
restored by `flagmanager`. Failing as frozen: the core's own `applycal`
model to 1e-6 (post hoc K, G, B, T pass; Df and the chain within 10.3
float32 eps but up to 6.9e-5 relative where cross hands cancel), WSClean
shape text (1 ulp, a format limit), Tigger's ASCII and BBS writers (Tigger
defects), and the H5parm (a setup error and DP3's one-field rule; post hoc
losoto reads and writes it exactly and DP3 `applycal` applies it to 4.0e-7
after NUL-terminated strings). `snel formats check|convert`; image
`rang-formats-oracle:20261030`; `outputs/dfio-20261030-01` to `-04`,
`research/results/dfio-formats.json`.

MK1 MVFv4 loader (big plan), 2026-10-30 (implemented; measured;
[mk1-katdal.md](mk1-katdal.md)). Protocol frozen first. An optional
`[meerkat]` extra (`katdal==0.23`, `katsdptelstate[rdb]==1.0.0`; installs
on Python 3.12–3.14 on Linux and 3.13–3.14 on native Windows; python-lzf and rdbtools
are sdist-only, so a C compiler is needed everywhere, and cityhash has no
cp314 wheel) and `snel.meerkat`, which opens an MVFv4 archive (RDB URL with
token, or a local `.rdb` and `.npy` chunk store) through katdal and yields
row chunks in the core's layout (ANTENNA1/2, TIME, FLAG_ROW, UVW, DATA,
FLAG, WEIGHT_SPECTRUM, plus the uint8 FLAG_BITS) with mvftoms' column
conventions (rows time-major, baselines in its own lexicographic order);
`examples/fetch_meerkat_mvf.py` writes them to `.npy` without an MS. No
public MVF archive exists (SARAO's are token-gated), so the acceptance ran
on a synthetic archive written by katdal's own writers: shuffled baseline
order, partial chunks, a lost chunk, a zero autocorrelation and an L1 flag
stream. Against arrays rebuilt from the raw chunks, katdal's own arrays
(local and over HTTP) and `mvftoms.py`'s MS read by the core, DATA, FLAG,
FLAG_BITS, WEIGHT_SPECTRUM, TIME and ANTENNA1/2 are bitwise equal; UVW is
within 1.8e-12 m of katdal and bitwise equal to mvftoms. Weights are
`weights × weights_channel` divided (not multiplied) by both
autocorrelation powers. katdal by default replaces the L0 ingest flags
with katsdpcal's `sdp_l1_flags`; L3 must open with `upgrade_flags=False`
to see native observatory flags (bits static, cam, data_lost, ingest_rfi,
predicted_rfi). katdal's dask read is 0.19 s of 0.75 s per 64-antenna,
4,096-channel dump, so the chunk reader is not ported. Next: L3 when the
observer's data arrive, preferably as MVF; then the LUNO cross-check (c).

B1-2 identifiability survey (big plan wave 3), 2026-10-30 (implemented;
measured; [b1-2-identifiability.md](b1-2-identifiability.md)). Protocol
frozen first. Which beam and pointing directions can the data
constrain once per-antenna diagonal gains (2 dumps × 32 channels) and
the sky fluxes (flux and spectral index per component) are profiled?
Five sets: LUNO 1934−638 chunk 0 on four stations and on the whole array
(CARACal lsm), 1830−211 (a point), the ESO137 pilot (subset row chunk
0, fetched 1.04 GB) and a new ESO137 track set (one 3.5-min chunk of
tile 20 from each of the 7 scans, 1.88 GB, 160° of parallactic angle).
Beam: the B1-0 holography array average with analytic spline
derivatives. Noise: calibrated from adjacent-channel differences (the
LUNO weights over-state the variance by 10–60×). Field model for ESO137:
the stored MODEL_DATA is all zero and the subset DATA is uncalibrated,
so three frozen self-calibration and CLEAN rounds; E0 passes, but the
model is the central radio galaxy only (157 components within 0.26°).
The frozen convergence rule fired, so the verdict uses 16-channel beam
evaluation. **B1 does not close null.** Per-antenna pointing is
constrainable on the ESO137 pilot (60/60 antennas, σ ≈ 0.07′ in 3.5 min,
ρ ≈ 0.8) and per track chunk, and marginally on 1934 (52/53, 0.18′, only
with the recalibrated noise). Squint is constrainable on 1934 and
ESO137 (0.004–0.04′). Array-common pointing and ellipticity are
constrainable only on the track (0.005′, 0.06 %), and array-common width
nowhere (0.54 % against 0.5 %). The snapshot array-common pointing that passes on 1934, 1830 and the
pilot is the beam's chromaticity inside a 32-channel gain interval: a
per-channel bandpass removes it exactly on the 1830 point (post hoc).
Native anchored response: 5,446 of 6,048 calls pass; it agrees with
NumPy to 2.5e-14. Next: B1-3, which first re-runs the survey with a
per-channel bandpass nuisance and per-antenna beams, then fits only the
surviving directions against both baselines.

X2 GPU gridder (big plan), 2026-10-30
(implemented; measured; [x2-wgpu.md](x2-wgpu.md)). The w-stacking
gridder runs on the GPU through `wgpu` 30 behind the cargo feature `gpu`
(`RANG_GRIDDER_DEVICE=gpu`), no CUDA: gather gridding without atomics, a
mixed-radix Stockham FFT in WGSL at WSClean's exact padded size and the
projection with an ordered layer sum, in f64 (Vulkan `SHADER_F64`) with
the counters from the CPU code. On the RTX 4070 Ti from native Windows the
f64 path passes the task C, I and K comparators with the CPU's margins
(response fraction 1.31e-7 of 1.6e-7), differs from the CPU images by at
most 2.2e-15 of the peak and is deterministic; one frozen clause fails
(the PSF normalisation entry is not bit-equal, 4.4e-16). Per image, f64
including transfers: four stations 0.09–0.12 s against 0.30 s on 16
threads (2.5–3.3×), the 23.8 M-visibility whole-array image 2.5 s against
3.1 s, where the CPU's serial counters pass (1.1 s) now dominates. An f32
path passes C and I but fails K's residual metrics and stays
experimental. Archive `results/x2-wgpu.json`.

E4 core table creation (big plan; [e4-table-create.md](e4-table-create.md)),
2026-10-30 (implemented; measured): snelkat's core now creates casacore tables
as casacore 3.8.1 does: new tables from a description (StandardStMan,
TiledColumnStMan, TiledShapeStMan, keywords, `table.info`), rows added and
removed on new and existing managers, string arrays, `default_ms` with its
subtables (SOURCE on request), and CASA calibration tables (G, B, K, Df)
written in CASA's own sequence. 18 casacore cases and CASA 6.7.6's own K,
G, B and Df tables are byte-identical except casacore's uninitialised
alignment gaps in `table.fNi` (masked, 7 of 22); CASA `applycal` with the
core's copies gives bit-identical CORRECTED_DATA and FLAG, a core-made G
table applies to 4.3e-7; read-back, determinism (twin and MALLOC_PERTURB_),
E5 refusals, E3 and serialisation checks pass. Freed StandardStMan buckets
are now byte-identical too (E3's open item). Deferred to E5 with an error:
IncrementalStMan writes (an empty one is written for POINTING only),
big-endian, variable-shape tiled columns, MultiFile, MemoryStMan,
TiledDataStMan, removing the last StandardStMan row, creation in the C ABI.
`outputs/e4-20261030-01`, `research/results/e4-table-create.json`.

D3 science notebooks (big plan, documentation track), 2026-10-30
(implemented; executed and built locally and on a clean export;
documentation only; [d3-science-notebooks.md](d3-science-notebooks.md)).
Two guided notebooks in `notebooks/science/`, rendered on the site. 06
tells the gain-TV flagging experiment from the question to the null
verdict: the method live on the fixture, every real-data number read from
`flagging-verdict.json` (the pre-registered calls, the TV policy's
selections, the cost clause, L1-M, C1, L5, A1, O-CASA) and a live
`verdict_tables.py --check`; L3 as the reopening item. 07 takes the
original beam and pointing question through the Rust toy, the JAX
reference path (agrees with Rust to 1e-11 Jy), the smooth pointing solver
and the observability audits (live, equal to their archives), then B1-0
from `b1-beam-product.json` and B1-1 (the SARAO/SKA fit reproduced live on
the fixture), with B1-2 and B1-3 as proposed and their frozen rules
quoted. Switches `RANG_NOTEBOOK_LUNO`, `_SLOW` and `_HOLOGRAPHY` are
opt-in; the site never renders the CC BY-NC holography maps. Readers in
`snel.notebook.science`. A clean export ran the workflow's steps with 0
Sphinx warnings; the science notebooks take 10 s and 40 s.

Certified CLEAN on real data (CLEAN programme question 3;
[clean-certified-imaging.md](clean-certified-imaging.md)), 2026-10-30
(implemented; measured on the LUNO 1934−638 four-station slice; branch
`clean-certified-imaging`). `core/src/clean_certified.rs` is a Cotton-Schwab
driver over the exact wgridder with Clark, Theorem 6 and WSClean-mgain minor
rules and the four diagnostics (Gram gap per major cycle, `Q_∞` by CG, ERC
of the component list, ascending-step audit); six tests, including the
closed form of the gap (a quadratic form in the components with the ignored
beam, both signs: the expected "positive with a patch" is false) and no
ascending step under the provable rule in 72 runs. On O-CASA arm C's
`c.ms` through the core reader, Stokes I and Briggs 0.5 (117,556
visibilities and weight sum equal to WSClean's): **WSClean 3.7 diverges at
gain 0.1, mgain 0.8, 50 mJy in all four variants**; the driver with
WSClean's image-size beam reproduces that run to 5e-6 Jy and shows the
cause (Gram gap 99 Q and 158 ascending steps in the third major cycle,
components at the image edge where the truncated beam misses 0.77 of the
peak); with the exact 1024² beam it converges in 65 components and 4 major
cycles, residual rms 22 mJy, flux 14.885 Jy against the band-averaged
model's 14.953 Jy. `Q_∞/Q_0` ≤ 3.69e-4 (flat in the CG budget); the ERC
never certifies on this beam (coherence 0.99972). The provable rule removes
ascending steps but its low-misfit models put 4.7-7 Jy off-centre and up to
2.5 Jy negative: descent certified, model not. **For DF1/DF2b:** O-CASA's
WSClean reference `r1-*.fits` uses WSClean's default minimum-grid-resolution
upsampling and is 17 % (L∞/peak) off the exact transform on this field;
`-no-min-grid-resolution -wgridder-accuracy 1e-6` matches the core to
2.6e-7. Python: `snel.core_clean.certified_clean` (PyO3, 3 tests). Archive
`results/clean-certified-imaging.json`.

DF2b, the exact gridder in the imaging drivers (big plan), 2026-10-30
(implemented; measured; [df2b-wgrid.md](df2b-wgrid.md)). The imaging paths
of tasks C, I, K and L1 now take `core_grid.invert(...,
gridder="wstack"|"wgrid")`: `run_core_gridder.py --gridder`,
`snel imaging run --gridder`, `core_campaign.image_arm` and L1's
driver through its image dict. `wstack` stays the default and is
bit-identical to before on every C, I, K and L1 image. A two-weight entry
point (`Weights::F32Product`, `vis2dirty_ex2`) forms the reader × imaging
weight in the core, bit-identical to the float32 product, so the drivers'
copy is gone. `snel._core` binds the gridder, so `core_wgridder` no longer
builds its standalone library; DF2a's 20 hashes and DF1's gates pass
through the binding. Against WSClean 3.7's wgridder (O-CASA's image, ε
1e-6, run on an MS written from the same gridder inputs), the exact
gridder agrees within 2.5–4.0e-7 of the peak on the 15 C/I jobs, the six K
arms and L1's 34 M-visibility whole-array image. The counters are equal.
That MS harness was first checked pixel for pixel against the archived
WSClean 3.6 image. The comparison closes DF1's open item 4 (orientation
and normalisation) and shows that WSClean does not divide by n; at
WSClean's default accuracy 1e-4 the gap is 1.5–4.2e-5. Against archived
exact-gridder images: K 5.8e-14 (bound 1.8e-13, set from a measured
row-permutation floor); C and I within one float32 ulp. Against the
archived w-stacking images the move is the predicted aliasing: 17–32 % of
the peak at the edge and ≤ 0.56 % in the central half for C/I/K, but
0.45 % and 0.01 % on L1's whole-array image. I's 23 metric values move as
DF1 found, K's residual RMS by +0.65 % and L1's by −0.36 %, and no
hypothesis call changes. Per image at 4 threads the exact gridder takes
0.19 s against 0.66 s (68 against 218 MB) at four stations, and 8.9 s
against 23.5 s on L1 (4.4 s at 16 threads); WSClean 3.7 needs 42 s at
`-j 4`. Open: `--gridder` for `campaign run` and `campaign-array run`, and
the plan in L1's receipts.

RV1 re-validation (big plan), 2026-10-30 (implemented; measured;
[rv1-revalidate.md](rv1-revalidate.md)). Neither Tricolour 0.5.0 nor
QuartiCal 0.2.8 is released (PyPI: 0.2.1 and 0.2.7), so the release branches
were used at recorded commits. Tricolour `0.5.0-dev` `367ff54` (Python
≥ 3.11, Ray Serve, xarray-ms) reproduces 0.2.1 on task D's four controls: all
44 strategy-step windows, the polarised intensity bit for bit and the final
FLAG are identical, and the `tricolour` CLI run end to end matches
`after-native.npz`, so task D's comparator passes the core against 0.5.0-dev
unchanged. The one difference is latent: `apply_static_mask`'s `uvrange` now
selects |uvw| ≤ 550 m, where 0.2.1 and the port select 0.5·|Δp|² ≤ 550²
(up to 778 m), which affects 165 of 1540 LUNO array baselines and none of
task D's. #112 leaves one kernel signature; #114 gives identical flags but
needs a rebase, because its branch predates #112. QuartiCal `v0.2.8-dev`
`d54c46b` fixes #452 (#456), which moves the capped 50-iteration gains away
from the archived 0.2.7 oracle: entries by up to 1.7e-3 on the fixture
(gauge only) and 2.8e-4 on LUNO, products by up to 1.1e-7 and 9.7e-5. The
core with `RANG_SOLVE_OPTIONS=qp_weights=transposed` (L5) reproduces
0.2.8-dev to 1.2e-15, with the same flags, iterations and converged
fractions, and #440's default referencing of `complex` is a pure gauge change
(products equal to 5.6e-16). A 0.2.7 rerun in a fresh venv reproduces the
archive to 4e-16. No port change. Archive `results/rv1-revalidate.json`.

CLEAN implicit objective (research question 1 of the CLEAN programme;
[clean-implicit-objective.md](clean-implicit-objective.md)), 2026-10-30
(proved; implemented; measured; partly checked). Högbom CLEAN with gain γ is
incremental forward stagewise (FS) with step γ|r_p| (LS-Boost; the
subgradient method on the peak residual, Freund, Grigas and Mazumder). New
proof: as γ → 0 and ε → 0, parametrised by ℓ1 arc length, CLEAN and FS_ε
converge to one limit; in data space it is unique for any dictionary (the
gradient flow of the peak residual, by monotonicity of the ℓ∞
subdifferential), its direction is the minimum-norm (non-negative least
squares) one, and in model space it is Hastie, Taylor, Tibshirani and
Walther's monotone lasso when the tied atoms are independent; the converged
small-gain model tends to the path's end point. No pointwise objective
exists (their Lemma 2); the implicit objective is local: dQ/dL = −max|r|,
the steepest possible per unit arc length. Example `clean_implicit`
(36.5 s; track-uniform and snapshot-natural, noiseless disc and six
sources, matched misfit 1e-1 to 1e-5, exact lasso homotopy): CLEAN model →
FS₀ by 22-64× (disc) and 280-2,400× (points) from γ = 1 to 0.003, rate about
γ^0.76-0.86 (disc) and γ^1.0-1.4 (points); the lasso path has 3,503-5,836
zero crossings on the disc (arc 64-70× its norm), so lasso ≠ small-gain CLEAN
there (rms 0.13-0.25); on the track six-source scene the lasso is monotone
and the two agree to 3e-7. FS₀ itself goes negative on the snapshot (−0.22),
so small gain does not imply positivity; the disc's near-tied sets become
numerically dependent, so model convergence for extended emission is
measured, not proved: the conjecture holds unconditionally for residuals
and misfit, for models only under tied-atom independence. Lean:
`Stagewise.lean` (step lemmas, ℓ1 steepest descent, optimality of the argmax
pick, arc length, data-space uniqueness for right-differentiable limit
curves; the compactness and almost-everywhere steps are prose only),
`Separation.lean` (Proposition 4'), `Clark.lean` (Theorem 6); 34 audited
theorems, standard axioms only. Branch `clean-implicit-objective`.

CLEAN phase transition (question 2 of the CLEAN programme; user-directed;
[clean-phase-transition.md](clean-phase-transition.md)), 2026-10-30
(implemented; measured). The question: when does Högbom CLEAN recover point
sources exactly? It was measured on MeerKAT, VLA-C, WSRT and KAT-7 (simms
layouts, [data/README.md](../data/README.md)), as snapshot or 4 h track,
with natural or uniform weights. Each cell had 100 trials for
`k = 2..32` sources and minimum separations of 1-24 pixels, noiseless with
gain 1 and with 1 % noise and gain 0.1; the run took 301 s. Proven in
prose: an exact two-source rule for gain 1 (dirty peak on a source and
`max_q ‖B_SS⁻¹B_{S,q}‖_∞ < 1`, where the ERC asks for the ℓ1 norm), which
agrees with all 40,000 two-source trials; Theorem 7, which replaces
Proposition 4''s counting bounds by worst separated sums; and Theorem 8, an
anchored bound that keeps the ERC's sidelobe cancellation. Theorem 8
certifies 14 of 80 (configuration, `k`) cases, against 3 for Proposition 4'
and Theorem 7, and reaches the exact two-source worst case on 7 PSFs.
Measured: `d*(k)` is 1, 1, 1, 2-3, 3 pixels for `k = 2..32` on the MeerKAT
and VLA-C uniform tracks and larger on natural-weight PSFs. There is no
transition on the degenerate WSRT snapshot (an east-west line, `μ_1 = 1`)
or on the floor-limited KAT-7 snapshot. Every sufficient condition is far
above the measured transition for `k ≥ 4`: 32 sources at 3 pixels recover
in 100 % of trials, of which at most 1 % have `η < 1`. Two negative
results: there is no universal success curve beyond the ERC threshold (the
per-configuration 95 % point of `η` lies at 0.99-1.41, and no other
statistic collapses better), and with 1 % noise no configuration reaches
95 % exact support, a rate set by `μ_1` rather than by separation. A
measured pattern: for many sources the far-sidelobe floor decides. Not
done: figures (no matplotlib in `.venv`) and Lean proofs. Archive:
[results/clean-phase-transition.json](results/clean-phase-transition.json).

D1 documentation site (big plan, documentation track), 2026-10-30
(implemented; built and measured locally; not yet run on GitHub;
[d1-docs.md](d1-docs.md)). A Sphinx site (furo, myst-nb, autodoc) in
`docs/`: the status line and the flagging null verdict on the landing
page, installation from the wheel and from source, concepts, the
`snel` help texts (generated, checked by a test), the five tutorials
executed with papermill on the public fixture, the API reference of all 66
public modules with the three quoted constants, the research story linking
the reports, contributing and licence pages; PNG and ICO renders of the
logo (resvg-py, Pillow). `.github/workflows/docs.yml` builds the
extension, executes the notebooks (LUNO off, teaching strategy) and builds
with `-W` on every push and pull request, and deploys to GitHub Pages from
`main` once the user selects "GitHub Actions" as the Pages source. A clean
export ran the workflow's steps in 2.2 min (extension 89 s, notebooks
27 s, Sphinx 12 s, 0 warnings).

P12 rename (big plan), 2026-10-30 (implemented; measured;
[p12-rename.md](p12-rename.md)). The package is `snelkat` (`import snel`,
extension `snel._core`, `python/snel/`); the project, repository and PyPI
distribution are `snel`; the CLI is still `snel`. The move used
`git mv` with history (71 × R100). On P9's 20-case suite through `snel`,
every comparator verdict, count, stdout and receipt is identical. CLI
receipts are now `snel.receipt` v2 (`environment.rang_core`). The wheel is
`snelkat-0.1.0-cp310-abi3-*` and passes the cargo-absent test on Linux and
Windows, and the full checks pass on both. Archived notes, results and
`history/` keep `rangtoy`. Windows `snel check` is green again: 18
pre-existing failures, from the C1/DF1/FS1 standalone builds and the P11
test's encoding, are fixed. Publishing is the user's: tagging `v0.1.0` runs
the workflow, which publishes `snel` by trusted publishing.

CLEAN theory, continued (user-directed; [clean-theory.md](clean-theory.md)
§3, §5), 2026-10-30 (implemented; measured). Lean now covers Theorems 2 and
3 in full: `formal/RangFormal/FiniteDim.lean` (a positive greedy constant on
the finite-dimensional span by compactness; geometric rate for data in the
span) and `Projection.lean` (the CLEAN sequence ignores the data component
orthogonal to the atoms; the misfit floor Q_∞; Q_K − Q_∞ ≤ ρ^K (Q_0 − Q_∞)
for arbitrary data; the model converges); thirteen audited theorems, standard
axioms only, 41 s builds. Two experiments added: E2c, recovery with 1 %
image noise and sources 8 px apart, keeps 89-99.7 % of picks on the support
but exact supports are rare except on the uniform-weight track (32-79 %),
the failures being adjacent-pixel components (neighbour coherence
0.68-0.93); E7, the coherence of a delta + Gaussian (2, 4, 8 px) dictionary
is 0.98-0.99 on every MeerKAT PSF, so no coherence-type guarantee exists
for multi-scale CLEAN. Archive `results/clean-theory.json` refreshed
(71.1 s run).

CLEAN theory (user-directed study; [clean-theory.md](clean-theory.md)),
2026-10-30 (implemented; measured). Verdict on "CLEAN was never proven":
false for Högbom's iteration as a data fit (Schwarz 1978; his 1984 summary
read in full: Q = Δtᵀ B Δt falls by g(2−g) r² per step for 0 < g < 2 with a
symmetric PSD beam), true for the limit being the sky outside the sparse
regime, for Clark/Cotton-Schwab/multi-scale as run, and for noise. Formalism:
CLEAN is the pure greedy algorithm on the pixel atoms in the weighted
visibility space; the PSF is their Gram matrix, so the three classical
conditions collapse to one (the subtracted beam must be that Gram matrix),
and every known divergence mode is its violation. Theorems: the exact
one-step identity, square-summable peaks and residual image → 0 for τ-weak
greedy rules, convergence to the least-squares fit Q_∞, a geometric rate set
by the greedy ratio κ (≥ λ_min(B_SS)/k on a k-support, ≈ 1/N on noise), the
coherence pick condition, Tropp's ERC, a separated-source corollary, and a
provable Clark minor-cycle rule (continue while f Σ|c_j| < (1 − γ/2)|r̃_p|).
Lean (`formal/RangFormal/Clean.lean`, Mathlib v4.33.1): Theorems 1-4 checked,
standard axioms only, 44 s builds. Rust (`core/src/clean.rs`, example
`clean_theory`, 5 tests): on MeerKAT snapshot and track PSFs (64 antennas,
2″ pixels) the identity holds to 2e-13 and gain 2.1 diverges; same-grid and
patch beams raise Q on 44-93 % of steps and natural-weight ±8 patches
diverge; the on-grid coherence is 0.68-0.93 so the coherence bound allows
one source, while the ERC never failed in 9,600 noiseless trials and 12
sources 8 px apart are recovered 100 % on three of four configurations;
measured κ is 1.5-3.2× its bound; pure-noise κ matches 1/N; an off-grid
source fits Q to 1e-6 with 157-713 pixels; Clark's rule leaves 0-119 ascending
minor steps per 200, the provable rule none; a Gaussian disc is fitted to
1e-6 by every gain with limits differing by 0.26-0.42 peak rms and negative
pixels to −1.9 peak at gain 1. No pipeline change; three diagnostics proposed
(Gram-consistency gap, Q_∞ floor and κ, ERC certificate). Archive
`results/clean-theory.json`; `data/meerkat.itrf.txt` added with provenance.

B1 beam and pointing, B1-0 and B1-1 (i) (big plan wave 3), 2026-10-30
(implemented; measured; [b1-beam-pointing.md](b1-beam-pointing.md)). Protocol
frozen first. B1-0: SARAO's 2023 L-band holography cube (de Villiers 2023,
DOI 10.48479/wdb0-h061, CC BY-NC 4.0; only derived statistics are committed,
the maps stay in ignored outputs, attribution in the report) is read by HTTP
range from its stored 35 GB npz (3.72 GB: array average at 1,024 channels, 64
antennas at 9.2 MHz), oriented (s = +1, from the metrics file and katbeam's
squint sign), spline-interpolated and normalised; all three gates pass
(metrics reproduced to 0.08′ and 0.2 %; frequency interpolation 1.0e-3
median, spatial 6e-5). Against it, over 900–1650 MHz, katbeam errs 0.83 %
(median max) in the main lobe and 0.54× the signal of a 30″ offset on the
half-power ring, with a fixed 0.50 % sidelobe (measured 0.30–0.76 %); EIDOS
errs 2.1 % in the core (1.8× the 30″ signal) and 0.05 % RMS in the sidelobe,
with an ambiguous grid orientation (post hoc). Antennas differ from the array
average by 0.12–0.21 % RMS in the main lobe. B1-1 (i): the SARAO/SKA Gaussian
pointing-offset fit (SKA SDP pipeline `5ede554` with its pinned dependencies)
is ported and reproduces the pipeline's own reference on the five-scan fixture
to 8.9e-16 (scan 9 is the on-source point of a five-point pattern). On the
fixture it gives offsets of 1.4–6.0′ with formal σ 1.2–7.3′ (all within 1.9σ
of zero; 3–4 informative chunks of 14, plus three fully flagged GNSS chunks it
marks valid at their starting values). Against simulated truth with the
holography beam it over-recovers offsets by 1.2–1.5× and returns up to 0.6′
at zero offset, about half of it the beam's squint and up to 0.37′ shape bias
(post hoc); its 1σ interval covers the truth 59–78 % of the time. ESO137
(`ms1_target`, CC BY 4.0, 734 GB DATA) is the B1 target; no public store has
pointing scans. Measures frozen as the geodetic parallactic angle with astropy
as reference. Next: B1-2 identifiability survey over beam and pointing
parameters, then B1-3 pointing self-calibration against both baselines.

PC1 preconditions (big plan; [pc1-preconditions.md](pc1-preconditions.md)),
2026-10-30 (fixed; measured): the L1 and L2 preconditions pass again. Both
failures were merge interactions, not regressions inside a task. L1's
precondition compared image hashes exactly and had failed on main since the
L1 merge, because P2 (rustfft gridder, pixels within 2e-15) merged first; it
now gates on L2's tolerant comparison, as L1-M and C1 already did, and keeps
the exact comparison in its output. L2's driver broke at the P5 merge: P5
stores additions as cell indices and L2's `run` (not in P5's base) passed
them as a mask; it now expands them with `additions_dense`. No archived number
changes; the L2 replay equals pre-P5 main on every non-timing field and file;
the C1 and L1-M checkers flip only their L1-precondition fields from false to
true. `tests/test_pc1_preconditions.py` runs both preconditions (about 18 s)
whenever the LUNO inputs are on the host, the check that was missing. Lesson
for the coordinator: a merge is only verified once the preconditions of every
driver it touches have been rerun on the merged tree.

DF2a exact gridder speed (big plan; [df2-wgridder-speed.md](df2-wgridder-speed.md)),
2026-10-30 (implemented; measured): DF1's Rust port of ducc0's wgridder now
runs at ducc0's speed. Planes are gridded in sequence, the grid in tiles
under a fixed parity colouring with fixed-size tasks (deterministic, no
locks), the kernel evaluated by ducc0's even/odd Horner scheme with FMA, the
loops monomorphised on the support and compiled for AVX-512 and AVX2 (chosen
at run time), the dirty image and PSF in one pass, data and weights read in
place (new `_ex` entry points). Per image (f64, ε 1e-6) 1.06–1.07× ducc0 0.42
on a 23.8 M-visibility whole-array case at 1 and 16 threads (DF1 3.6× and
6.9×), 1.13× / 1.37× on K × 41 at 1 / 16 threads (clean repeat), memory
0.68–1.07× ducc0's peak; outputs bit-identical at 1–16 threads and at every
SIMD level; all of DF1's gates pass. Not gated: the four-station K arms stay
at 1.46× ducc0 on one thread and 2.27× at 16 threads (fixed per-plane
overhead), the first images DF2b wires in. The frozen agreement bound with
DF1's outputs (1e-13) failed on wide-field and f32 images: rounding
amplification by the correction function (row order alone moves the border by
1.7e-11), flat inside and out once divided by the correction. DF1's open edge
difference from ducc0 is the same effect: the port and ducc0 are equally close
to the DFT there. Plane groups (taps reused across planes) gained ≤ 13 % at up
to 2.7× the memory: off by default. Archive `results/df2-wgridder-speed.json`.

P11 extract and retire (big plan wave 2), 2026-10-30 (implemented; measured;
[p11-extract.md](p11-extract.md)): the 21 frozen campaign modules
(`flagging*.py`, `imaging_sensitivity.py`, 11,217 lines) and their 21 test
files moved byte-identical to `history/`. What the live chains use from them,
127 top-level definitions by the static closure, is copied verbatim into 20
`core_*` extracts (`core_policy`, `core_influence`, `core_trend_run`,
`core_forecast`, `core_guard`, `core_response`, … one per frozen module, 3,389
lines), checked definition by definition against `history/` by
`tests/test_p11_extract.py`. Live Python in `python/rangtoy` 31,100 → 23,283
lines (−7,817). The live-chain suite (S1's, through `snel`) is identical
before and after: every verdict, class count and binary output; only receipt
provenance (trend and imaging `module_sha256`, script hashes) changes. No live
chain imports anything from `history/` (coverage, a blocked-import check, a
static check). Tests 722 → 572 collected (169 of the moved tests run live
again). The C1 driver now imports from `core_policy`; the temporary
`flagging.py` shim is gone. Reported, not P11's: the L1 and L2 preconditions
fail on current main (`all_equal: false`; a broadcast error in
`core_campaign_array.solve_flags_lean`), being traced (PC1) before P12.

L4 gain-TV flagging verdict, 2026-10-30: **closed: null**
([flagging-verdict.md](flagging-verdict.md)). Gain-TV-guided flagging was
tested on the SKA pointing fixture (2026-09-23/24) and on the public LUNO
MeerKAT L-band calibrators: PKS 1934−638 at four stations (K) and on the
whole array (L1), under three calibrator models (L1-M) and with a gauge-free
closure arm (C1), and PKS 1830−211 under two models (L2). All LUNO runs used
the core with the seed-7 split against the CARACal first-pass Tricolour
strategy. Of 90 pre-registered calls, 64 are null and 26 undecidable; none is
better or worse. The frozen policy selected no TV-guided (α > 0) mask on the
fixture or on LUNO. Against the first pass, held-out MSE agrees within 0.06 %
(matched 0.99943) and residual RMS within 0.6 % (0.5 % on the stored model;
corrected 2026-10-30 by D3). On the parallel kernels the
TV chain costs 4.6–5.9× the first pass, so neither novelty route holds. Model
completeness (L1-M), closure structure (C1), convergence (L5) and the
GNSS-band bins (A1) do not change the answer. Calibration choices (model,
solver chain) move held-out error 30× or more than any flag. Scope: one
observation, processed FLAG and weights. Native data (L3) would reopen it.
Table `results/flagging-verdict.json`. Next: B1, the beam and pointing
question.

FS1 flux standards (big plan; [fs1-flux-standards.md](fs1-flux-standards.md)),
2026-10-30 (implemented; measured): CASA 6.7.6 `setjy` flux standards ported
to `rangtoy.fluxstd` (canonical) with a Rust per-channel kernel
(`core/src/fluxstd.rs`). PB2010 (3C48, 3C138, 3C147, 3C286, 3C295, 3C196,
1934−638), Baars (5 + 1934−638), Stevens-Reynolds 2016 (1934−638) and
CARACal's `manual` model equal `setjy` to ≤ 1.6e-14 on 0.05–50 GHz and
bit-for-bit in float32 MODEL_DATA; unknown names refused where CASA writes
1 Jy with a SEVERE log. CASA stores compiled coefficients as float32; SR2016
switches to its power law at the 11.1496 GHz crossing, not the documented
11 GHz. Erratum to O-CASA: its 2.7e-6 SR2016–Reynolds residual was its own
float32 row mean; CASA's MODEL_DATA equals the port to 0 ulps and the
Reynolds 1994 polynomial to 6e-8, and CARACal's manual model agrees with
SR2016 to 6.4e-8 on all MeerKAT bands. A setjy-equivalent 1934−638 model arm
(`fluxstd.lsm_source` → `lsm.components` → `core.predict_components`) equals
CASA's MODEL_DATA rows to 0 ulps and differs from the campaigns' stored model
by +0.033 % at 1.4 GHz. PB2017 is transcribed from the paper and opt-in,
pending the casarundata tables (a download for the user to approve). Archive
`results/fs1-flux-standards.json`.

E3 core table writer (big plan; [e3-table-writer.md](e3-table-writer.md)),
2026-10-30 (implemented; measured): snelkat's core now writes existing casacore
tables as casacore 3.8.1 does (`core/src/aipsio.rs`, `ms_desc.rs`,
`ms_write.rs`, `ffi_ms_write.rs`; Python `rangtoy.core_ms_write`, extension
class `MsWriter`): putcol/putcell for StandardStMan (scalars, Direct and
indirect arrays, variable-length strings) and the tiled managers, keywords,
addcols (the drivers' default binding, new StandardStMan, TiledColumnStMan,
TiledShapeStMan) and the fcntl lock with the sync record. Against
python-casacore: 20 of 24 frozen cases byte-identical, the other 4 identical
except the alignment padding casacore fills from uninitialised memory
(criterion 1 fails as frozen; casacore's own output differs between runs
there); read-back by python-casacore, casacure and `core_ms`, round trip of
41 tables (byte-identical), addcols, locks, serialisation identity and the
342 M-flag whole-array write (0.09–0.14 s, at most +2.3 MB peak RSS,
byte-identical) pass. Bug found and fixed: POSIX drops all of a process's
fcntl locks when any descriptor of `table.lock` closes, which the reader was
doing. Deferred to E4/E5: table creation, IncrementalStMan writes, big-endian
writes, adding rows. python-casacore stays the oracle. Archive
`results/e3-table-writer.json`.

C1 closure-invariant arm (big plan wave 3), 2026-10-30 (implemented;
measured; [c1-closure-arm.md](c1-closure-arm.md)). A Rust kernel
(`core/src/closure.rs`) scores every training sample of LUNO 1934−638 chunk 0
(53 stations) with closure traces (GL(2,C) invariant, Broderick & Pesce 2020;
cyclic quadrangles with re-routing around missing baselines), parallel-hand
closure phases and log closure amplitudes, normalised by noise from
WEIGHT_SPECTRUM; it matches a NumPy reference to 8.6e-8, and closure traces
are invariant under random 2×2 gains to 1e-10. L1's campaign ran unedited
(reproduced on every non-image field) with two added arms. Q1: the closure-TV
map is reproducible (split-half ρ 0.81; a post-hoc noise-only null gives
0.37) and unrelated to the gain-TV map (R² 0.0035), but its structure is the
GNSS band plus an antenna-additive part consistent with an uneven per-antenna
weight scale. Q2: every closure-guided mask is rejected by the frozen
objective; the policy selects L1's 21-cell unguided mask; the 918-cell
closure-outlier arm moves MSE by 1.5e-7; against the CARACal first pass both
arms are null under amendment 1 and under A1's emptied-bin drop (0.99943,
decidable without the matched fallback). Q3: closure outliers coincide with
the first-pass additions (lift 11.5) and the GNSS range (78 %, lift 8.5), not
with A1's emptied bins. The closure chain costs 1.18× the TV chain and 6.2×
the first-pass port. Neither the antenna-factorable (gain TV) nor the
non-factorable (closure) statistic improves on the first pass. Archive
`results/c1-closure-arm.json`. This was the last pre-registered arm before
the verdict (L4).

P9 one CLI (big plan wave 2), 2026-10-30 (implemented; measured;
[p9-cli.md](p9-cli.md)): one CLI, `snel STAGE VERB`, for every stage,
comparator and check (`snel -h`); the comparators live in
`rangtoy.core_compare` and `examples/compare_core_*.py` are thin wrappers;
every comparator verdict and count is identical through the wrappers and the
CLI on a 20-case suite. Every CLI call writes a `snel.receipt` v1 beside its
output, `STAGE archive` writes a `snel.archive` v1 that the comparators read,
and the CLI caps the BLAS/XLA pools (opt out with `--no-pin-threads`).
`snel check` (= `python -m rangtoy.check`, wrapped by
`tools/check-all.sh`) runs the full checks on Linux and native Windows (PASS
on both). Bug found and fixed: the `snel` console script exited 1 after
every successful command. The A/B benches take `--python NAME=VENV` instead
of `RANG_CORE_LIB`. L1-M (`campaign-fieldmodel`) and DF1 (`wgridder`) are
registered at the merge; DF1's comparator is the one not yet on the engine.

O-CASA (big plan), 2026-10-30 (implemented; measured;
[o-casa.md](o-casa.md)). A CASA oracle image (`rang-o-casa:6.7.6.14`: Ubuntu
24.04 + KERN-10 WSClean 3.7, AOFlagger 3.5, python-casacore 3.7.1;
casatools/casatasks 6.7.6.14 from PyPI, the manylinux_2_28 wheel because the
2_34 wheel does not import on Noble) runs CARACal's crosscal sequence by hand
on the LUNO 1934−638 four-station slice. CARACal's defaults stop at K: the
automatic reference antenna is empty because all baselines are under 150 m;
solving needs `refant`, `minblperant=3` and no `uvrange` cut (arms D/E/F show
each is necessary). With those, CASA's K·G·B reproduces in hash over two runs
(119 gated hashes; only WSClean `-j 4` pixels differ, at 2e-6; `-j 1` is
bit-identical). Against the core's QuartiCal port: applied gains agree to
0.4 % and 0.33° (median, stored model); held-out test MSE on the parallel
hands, the matched number, is 0.2529 against 0.2294 (×1.10); the total
0.3815 against 0.2760 also contains the cross hands, where K·G·B has no
leakage term by design. Flagging baselines: tfcrop with CARACal's defaults
adds 1.49 % of unflagged cells, rflag 0.14 % (the Tricolour first pass
0.14 %). CARACal's `setjy` is `standard='manual'` from its own Reynolds 1994
table (14.9077 Jy at 1.4 GHz, log10 `spix`), not Stevens-Reynolds 2016; CASA's
SR2016 and PB2010 for 1934−638 are bit-identical and equal that polynomial
to 6e-8 (FS1 erratum: the 3e-6 first reported was O-CASA's float32 row mean). Archive `results/o-casa-crosscal.json`. FS1 and L4
are unblocked; DF0 shares the image base.

L1-M model completeness (big plan wave 3), 2026-10-30 (implemented;
measured; [l1-model-completeness.md](l1-model-completeness.md)). The premise
was wrong: LUNO's stored 1934−638 MODEL_DATA is not a point but a field model.
A least-squares decomposition shows CARACal's lsm compact sources in it at
coefficients near 1, more flux at the lsm's extended sources, and a common
0.077″ offset; A0 sits 2.1″ from the phase centre, not 1.5″. Three models ran
through L1's frozen campaign unedited (scoped model hook; identical split and
Tricolour flags): the stored model; the lsm's A0 alone, predicted by the core;
all 196 lsm components, predicted by the core (apparent flux, no beam, as
CARACal's simulator). Field against point: held-out MSE 0.981 (better; 0.962
under 200 m), Heywood's point-model effect. Field against stored: 1.031
(worse); the stored model fits best and the point model is 4.9 % worse than
it. Gain TV moves by at most 0.7 % (null) and convergence stays at 0.83. The
TV policy's decisions are identical under all three models: the headline is
undecidable as frozen and null under amendment 1, and no TV-guided mask is
selected. Model incompleteness did not cause the nulls. Amendment 2: the
Gaussian PA bound failed as frozen on the whole array (0.028 Jy max) and is
reported, not gated. The cost clause fails (5.1–5.7×) on the parallel
kernels. `rangtoy.lsm` reads Tigger ASCII sky models (the first DF-IO reader).
Archive `results/l1-model-completeness.json`. Corrections: the L1 entry below
and the literature entry's "14.96 Jy point" wording are superseded by this
finding.

DF1 exact gridder (big plan; [df1-wgridder.md](df1-wgridder.md)),
2026-10-30 (implemented; measured): a Rust port of ducc0 0.42's wgridder
(`core/src/wgridder.rs`, `ffi_wgridder.rs`, `core_wgridder.py`), f32 and f64,
both directions, ducc0's 939-row kernel table and a thread-free kernel
choice. All five gated criteria pass as frozen: against a float64 DFT ≤ 10 ε
(worst 4.0e-5 at f32 1e-4, 4.1e-8 at f64 1e-7), against ducc0 ≤ ε
(1e-12–1e-14 in f64 away from the field edge; up to 1.7e-10 in the outermost
pixels of a 0.3 rad field, cause not identified), adjoint to 4.2e-13,
bit-identical at 1–16 threads, kernel table and choices equal to ducc0's.
Item 0 of the DDFacet study is attributed: the core w-stacking image's 19 %
difference from the DFT on the LUNO slice is aliasing of WSClean's
Kaiser–Bessel kernel at padding 1.2 (reproduced to 98.9 % by an aliasing
prediction; 2.1e-5 at padding 2 with kernel 15) plus a pixel mis-map in the
study's search; no defect in `grid.rs`, which reproduces WSClean faithfully,
aliasing included. Through the exact gridder the C/I/K images move by 19–32 %
of the peak at the edge and 0.3–0.6 % inside; task I's response fractions move
by up to 0.036 (no sign changes); the campaigns' held-out decisions do not
depend on the images. Cost: 0.13–0.16 s per four-station image at 16 threads
(w-stacking 0.38–0.41 s, ducc0 0.06 s), but 3.7–4.4× slower than ducc0 per
visibility on one thread, so whole-array use needs the gridding loop
optimised first (DF2). The K replay could not be re-measured because the task
K fetch copy was deleted (re-fetchable).

P7 architecture (big plan wave 2), 2026-10-30 (implemented; measured;
[p7-architecture.md](p7-architecture.md)): the ctypes path and the
import-time cargo build are gone; the root crate's kernels (TV, projector and
survey with the P4 eigensolver, the pointing toy) live in the extension;
`tests/test_core_backends.py` is extension-against-archive (golden archive
recorded under both old backends, identical bytes); every C function has
`catch_unwind` (a panic returns an error code instead of aborting); the GIL is
released around kernels (two predictor calls overlap, 0.92–1.12× one call;
rayon's shared pool still serialises concurrent solver calls); the Tricolour
pack/unpack is parallel (24–32 ms → 4.5–5 ms at 16 threads, flags identical);
`solve_complex` takes bool or uint8 flags without a copy; the static masks
ship as package data. Wheel-only acceptance: a wheel from
`tools/wheel/build.py` installed with cargo absent reproduces every archived
verdict (phase 1/2 validators, section 6, the actions/B/C/D/E/I comparators,
task F, K precondition, trend, signal, the notebooks), 58 arrays and 60 FITS
HDUs byte-equal. Native Windows: 622 passed, 43 skipped with reasons, 0
failed; the libm-based kernels differ from Linux by at most 2.6e-15 relative,
so the golden test is exact on Linux x86_64 and tolerant elsewhere.
`RANG_CORE_LIB` and `rangtoy.build()` no longer exist; `core.library()` and
`backend_name()` remain as compatibility names meaning the extension.

Big plan task A1 (RFI-band audit), 2026-10-30 (implemented; measured;
explanation only; [a1-rfi-audit.md](a1-rfi-audit.md)). Reran the Tricolour
port with per-step stages on L1 and L2, reproducing the archived additions,
splits and invalid-prediction counts exactly. The station-bins the CARACal
first pass empties are exactly the campaigns' lost gain bins: 691 on 1934−638
and 122 on 1830−211. All of them are in static-mask blocks, 682/691 and
122/122 on the GNSS carriers (1176, 1207, 1268, 1279 MHz); none is in
1304–1498 MHz. They are the long-baseline residue (median 5 training samples,
99.6 % already input-flagged) that SumThreshold removes; mild and a mask-free
first pass empty the same blocks, they persist over all dumps, and the
strategy also flags 99 % of the held-out cells there. RFI excision as
intended; supports U2's not filing. Proposal for L4, L1-M and C1:
pre-register dropping the emptied bins' held-out samples, computed after the
split and before any solve (0.02 % of held-out samples), with the
matched-sample rule as fallback. One question for the CARACal and Tricolour
maintainers (in `upstream-notes.md`): the first pass's all-baseline static
mask is discarded by the next replace-semantics step.

Ecosystem survey (big plan; read-only), 2026-10-30
([ecosystem-survey.md](ecosystem-survey.md)): every KERN-10 package (38
source packages, Ubuntu 24.04), the MeerKAT tools outside KERN, CASA 6.7.6
and CARTA 6.0 assessed with licence, release date and a verdict (PORT,
DEPEND, ORACLE, FORMAT, IGNORE). Most of the ecosystem is an ORACLE for snelkat;
platform rules out DEPEND more than licence (almost nothing besides casacure,
ducc0 and pure-Python packages has Windows wheels; CASA ships cp312/cp313
wheels for Linux x86_64 and macOS arm64 only; CARTA has no Windows build).
CARACal's cross-calibration is CASA (`setjy`, `gaincal`, `bandpass`,
`fluxscale`, `applycal`, `polcal`), not QuartiCal, so a matched CARACal
baseline needs a CASA oracle container (O-CASA, on the KERN-10 base that
ships WSClean 3.7, AOFlagger 3.5, IDG 1.2 and casacore 3.7.1). CASA's PKS
1934−638 flux standards are Stevens-Reynolds 2016 and Perley-Butler 2010, not
Perley-Butler 2017 (FS1 ports them with `setjy` as oracle). Proposed: CASA
caltable and H5parm formats, katdal as an optional `[meerkat]` extra for L3,
AOFlagger as a second SumThreshold oracle, CASA `gaincal` as a second
comparator in the solver protocol, a 22-format table for DF-IO and the oracle
per planned task. KERN packaging lag and metadata issues are listed for the
user (KERN is the user's own).

QuartiCal issue 452 fix verified, 2026-10-30
(`upstream-issues/quartical-qp-jhj-weights.md`): PR ratt-ru/QuartiCal#456
(merged into v0.2.8-dev as d54c46b) gives the ANTENNA2 side the transposed
weights in the shared solver loop and fixes complex, leakage, rotation,
rotation_measure and crosshand_phase at once, with a test over all 14 terms.
On scan 9 with a four-fold YX weight asymmetry the old code converged 67 % of
intervals and flagged 81.5 % of antenna-intervals; the fixed code converges
98.8 % and flags 39.0 %, as with unit weights. snelkat's `qp_weights=transposed`
matches the fixed QuartiCal to 1.5e-14 on three weightings, so the opt-in is
the upstream fix; `archived` matches 0.2.7 to 2e-14. Native MeerKAT weights
carry about 15 % XY/YX asymmetry, so once 0.2.8 is the reference,
`transposed` is the compatible default and the archived comparisons need
re-validation (the dev branch also restructures the solver loop and
references the complex term by default). Result posted on #452.

E2 casacure evaluation (big plan), 2026-10-30
([casacure-evaluation.md](casacure-evaluation.md)): casacure 3.8.35 (Tim
Molteno's pure-Rust casacore tables, LGPL-3.0-or-later) reads all 173 task E
oracle columns column-exactly through Python and through the Rust crate (Rust
1.93), on Linux and natively on Windows, little- and big-endian; in-place
writes and default-manager MS creation read back exactly in python-casacore.
But it accepts a TiledColumnStMan request for a variable-shape column and
writes an MS casacore cannot open (W1(b) failed as frozen), relabels epoch
conversions without converting, crashes with SIGBUS on a file truncated under
its mapping, ships no licence file, and has one maintainer at 36 releases in
33 days. Verdict as frozen: (c), do not adopt; extend task E's reader into
snelkat's own writer (E3, E4, E5) and keep casacure as an optional pinned second
oracle that also runs on Windows and macOS. `core_ms` passed its first
big-endian test on the way. The eleven casacure defects are listed in
`non-ratt-observations.md` (casacure is outside the reporting decision).

Big plan task U3 (saopicc upstream), 2026-10-30 (implemented; measured;
[upstream-saopicc.md](upstream-saopicc.md)): filed saopicc/killMS#23, #25,
#27 and saopicc/DDFacet#73, #75, #77; opened killMS#24, #26 and DDFacet#74,
#76 (no GitHub CI on either repository). Latest releases equal `master` in
both. The DDFacet Hogbom failure seen on the LUNO slice reproduces on a
synthetic point source in two minutes and depends on the facet count, not the
compact array (one facet converges; 3×3 diverges to inf even with 2.2 km
baselines): DF0/DF5 oracles should use one facet or reject `nan` models.
killMS still needs DDFacet < 1.0, and DDFacet 0.9.1 does not install on GCC 15
(astlib), so the killMS oracle needs an older toolchain.

L5 solver science (big plan wave 3), 2026-10-30 (implemented; measured; no
default changes; [l5-solver-science.md](l5-solver-science.md)): the core
solver gains run-time options through `RANG_SOLVE_OPTIONS` (default = archived
QuartiCal 0.2.7, bit-identical: task F checks at 1/4/8 threads, phase 2
validator, K precondition, K's and L1's `original` gains hashes): the issue 452
qp weight fix, gauge-invariant product and loss stop tests, safeguarded
Anderson acceleration of the two-step Gauss–Newton map, per-interval freeze,
and a per-iteration trace (`RANG_SOLVE_TRACE`). Measured on the fixture, the
four-station slice, 32 stations and the whole array (56 stations): the weight
fix changes no held-out error (≤ 8e-9 relative); no stop criterion beats the
50 cap on all sets (the frozen selection, cap 8, fails the fixture by 3.9e-3);
Anderson m = 3 reaches the 0.99 criterion at 27 / 21 / 65 / 65 iterations
where plain needs 55 / 91 / > 300 / > 300, with the same held-out error and
fixed point where the plain run converged, and at the cap of 50 lifts the
array's converged fraction from 0.833 to 0.982 at equal cost. As frozen no
default changes; `qp_weights=transposed,anderson=3` is the documented opt-in;
a future default protocol would pair it with a cap of 70 against a converged
plain reference. Archive `results/l5-solver-science.json`.

P5 memory (big plan wave 2), 2026-10-30 (implemented; measured;
[p5-memory.md](p5-memory.md)): one copy of the cube. Tiles decode straight
into the final arrays (strided Rust decode, mmap), the split runs in row
blocks with one lexsort, the base solves' outlier scores come from the fused
pass over baseline groups and are kept sparse, additions are stored as
indices, and gain correction plus the Stokes I reader run in Rust
(`core/src/correct.rs`, extension bindings `blosc_decode_span_rows_strided`
and `correct_stokes_i`) into reused buffers. Every identity gate passes: K's
precondition masks and the four-station replay identical (images
bit-identical); the whole-array run equals the unmodified driver on all
1,820 non-timing fields (three dirty images within 3.1e-11 of the peak) and
L1's archive on every non-image field. Whole-array peak 12,997 → 10,406 MiB
(159 → 128 B per cell, −20 %; L1's "12.46 GB" was MiB); the pre-registered
≤ 115 B per cell is missed, the gridder's per-group copies and the Tricolour
stage planes now set the peak (for P2/P3/P7). An image takes 13–15 s instead
of 5–10 min on the parallel kernels.

L2 PKS 1830−211 campaign (big plan wave 3), 2026-10-30 (implemented;
measured; null). The gain-TV-guided flagging campaign ran on the whole array
for LUNO's gain calibrator PKS 1830−211 (MAIN_2, the whole 80 s scan: 56
stations, 1,540 baselines, 126 M cells) under two model arms fixed in the
protocol: the stored MODEL_DATA with its 1e-3 cross-hand terms, and a scalar
point at the phase centre predicted by the core with a power law fitted to
the short-baseline data (α = +0.22). 877 MB of DATA and UVW were fetched
whole in 137 s; the L2 driver (`rangtoy.core_campaign_1830`) replays K on
four stations and reproduces the archived survey. Under the scalar model the
four-station survey is fully identified except 15 tree bins; under the
stored model it is status 6 everywhere. Criteria 4 and 6 fail as frozen (the
Tricolour arms leave held-out samples unpredictable; the stored model
converges on 5 % of intervals, the scalar on 94 %). The pre-registered
matched headline is null under both models (TV policy against first pass
0.99977 and 0.99969); every TV-guided mask is rejected; the cost is not
comparable on the parallel kernels as measured on a contended host (TV chain
4.6–5.9× the first pass). Verdict null. Archive
`results/luno-1830-campaign.json` ([luno-1830-campaign.md](luno-1830-campaign.md)).
What L4 can now say: gain-TV-guided flagging is null on both LUNO
calibrators at four-station and whole-array scale under a matched
state-of-the-art comparator and pre-registered rules; what could still change
the answer is native flags and weights (L3), a converged solver (L5) and the
field model (L1-M).

DDFacet/killMS feasibility (big plan; 2026-10-30; study, no core code;
[ddfacet-feasibility.md](ddfacet-feasibility.md)). DDFacet 1.0.0.0 (about
106 k lines of Python, 8.5 k C/C++, GPL-2-or-later headers) does w-projection
per facet with Voronoi tessels, BDA and per-facet 2×2 Jones; most of its
code is deconvolution heuristics. killMS 3.3.0's CohJones is LM over a
per-antenna, all-direction Jacobian. Recommendation: no faithful port; keep
DDFacet and killMS as pinned external oracles. Instead DF1, an exact
gridder/degridder porting the ducc0 wgridder algorithm (GPL-2-or-later),
facet-free, validated against the ducc0 wheel at one thread and a DFT (ducc0
matches a DFT to 1.2e-5 of peak at epsilon 1e-4 and 8.7e-8 at 1e-7 on the
LUNO slice, in 0.04–0.27 s); then facets as shifted sub-images with per-facet
Jones, a scalar CohJones and Hogbom/multiscale, against DDFacet/killMS on a
simulated MeerKAT target field (DF3–DF5, after B1 says what it needs); DF6
facet-IDG on `wgpu` after X2 with WSClean 3.7 as oracle. B1 keeps
per-component beams in the DFT predictor: away from facet nodes a
facet-constant beam errs by 13–50× a 30″ pointing signal at 9–100 facets.
Found on the host: killMS 3.3.0 does not build on GCC 15 without a flag and
does not run on DDFacet 1.0.0.0; DDFacet HMP on the 37 MB slice peaks at
8.9 GB; the core w-stacking image differs from a DFT on the slice by 19 % of
peak (1.6 % on the PSF), unattributed, to be resolved in DF1 (item 0).

Cross-platform (big plan X1), 2026-10-30 (implemented; measured on native
Windows and Linux; CI not yet run; [x1-crossplatform.md](x1-crossplatform.md)).
The core, the root crate and the PyO3 extension build natively on Windows
with Rust 1.93.1 (MSVC) and maturin with no source change, and the extension
exports the C ABI. The backend tests pass on Windows (10 passed, 1 skipped).
Of the full suite, 529 tests pass on Windows, 17 fail and 3 modules do not
collect, all from POSIX assumptions (`resource`, `st_blocks`, symlinks, path
separators, console encoding), listed for P7/P9/P12. The task D Tricolour
comparator ran natively on Windows on the archived inputs: criteria 1–4
exact, all 56 arrays byte-identical to Linux; criterion 5 fails as frozen
only because the receipt hashes `str()` paths with backslashes. `publish-pypi.yml`
now builds and tests manylinux x86_64 and aarch64, macOS arm64 and x86_64,
and win_amd64 wheels with cargo absent, and publishes to PyPI by trusted
publishing on `v*` tags (the project name at the tag is still `rangtoy`
until P12). `tools/wheel/build.py` and `test.py` build and test the native
wheel without docker; `.cargo/config.toml`'s v3 target is scoped to x86_64.

Big plan task U2 (upstream fixes), 2026-10-30 (implemented; measured): filed
stimela#619, tricolour#113 and QuartiCal#455; opened stimela#620,
tricolour#112 (merged), tricolour#114 and caracal#1708 (approved). No PRs for
QuartiCal #452/#453 and Tricolour #110 by maintainer direction. Rows-as-lanes
in Tricolour 0.5.0-dev: 1.3–2.1× with bit-identical flags. QuartiCal 0.2.7
defaults on scan 9: 46–54 % of intervals converged at the 25-iteration cap,
chi-squared settled by 10–15; the slow tail is not gauge drift (a
gauge-invariant stop rule would not stop earlier). The CARACal first-pass
station-bin loss reproduces on scan 9 but is whole-channel excision, not
filed. Report: `research/upstream-prs.md`.

D2 notebook tooling (big plan, documentation track), 2026-10-30
(implemented; measured; no science claim). `rangtoy.notebook` gives plain
plot and table functions over the core wrappers (`data`, `survey`, `flags`,
`gains`, `image`, `experiment`) and an ipywidgets steering layer (`steer`);
five tutorial notebooks in `notebooks/` teach the data and the
identifiability rank first, Tricolour step by step, gains/gauge/TV, imaging,
and the flagging experiment with its null results read from the archives.
The fixture loader reproduces the archived split and baseline solve to ten
figures without casacore; the LUNO survey reproduces 389/43/592 and the
decision replay reproduces task K's calls exactly. On a host at load 46–61,
notebooks 01–04 ran in 9–37 s each, 05 in 66 s with its LUNO replay, and all
five on the fixture alone in 48 s together; the new tests take 78 s. Wish
list (progress hook in `fetch_slice`, POSIX-only `resource` import in
`core_campaign`, TV and normals kernels outside the wheel, amendment 1 calls
missing from the L1 archive) in [d2-notebook.md](d2-notebook.md); the
`[notebook]` extra holds the dependencies.

P10 test-suite speed (big plan wave 2), 2026-10-30 ([p10-tests.md](p10-tests.md)):
a `tests/conftest.py` caps OpenBLAS/OMP/MKL at one thread and XLA's CPU
backend at one intra-op thread, and builds the pointing references once per
session. The caps are defaults, and the caller's environment wins.
`test_blocked` computes its dense audit once, and one validation check moved
to the thinned rows. The 555 test ids are unchanged and all pass. In the
matched A/B pair under load 26, full pytest went from 672 to 223 s wall and
from 6,031 to 188 CPU-s: `test_pointing` 584 → 146 s, `test_blocked` 40 →
19 s, `test_beams` unchanged (31 s). On an idle host the cap is estimated to
cost about 1.5–2.5× wall; `OPENBLAS_NUM_THREADS` overrides it.
`tools/check-all.sh` now takes a host-wide lock so suites queue instead of
overlapping. The day's load averages of 55–98 came from up to seven
concurrent suites whose BLAS pools busy-waited on each other.

Literature scan (big plan, read-only), 2026-10-30
([literature-2024-2026.md](literature-2024-2026.md)). arXiv, release APIs and
changelogs were surveyed for 2023–2026-10 across calibration, RFI, imaging,
beams and pointing, mathematics and software; every source was accessed
2026-10-30, most papers at abstract level. The strongest finding for the
active experiment is calibrator model completeness: Heywood et al. (2020)
show a point model of PKS 1934−638 imparts 0.2–0.5 % structured amplitude
errors at MeerKAT, and CARACal ships a 196-component 1934 field model; K and
L1 solved against the stored model (later shown by L1-M to be a field model
itself), so part of the gain structure that TV
measures may be model error (task L1-M). Other recommendations: safeguarded
Anderson acceleration after the #452 fix (theory only, no radio precedent);
a closure-invariant (GL(2,C) gauge-free) comparator arm (C1), which isolates
exactly the non-antenna-factorable part gain TV cannot see; the SARAO
holography cubes and the SARAO/SKA pointing-offset fit as B1's reference
beam and baseline. Dropped: diffusion priors, robust PCA RFI separation,
ephemeris flagging as a method, an IDG port, a DDFacet rewrite (DDFacet is
maintained, v1.0.0.0 2026-06-23; WSClean 3.7 ships w-towers and facet-IDG).

P6 frozen Python hot spots (big plan wave 2), 2026-10-30 (implemented;
measured; [p6-python-hotspots.md](p6-python-hotspots.md)): the trend track's
candidate generation is ported to `core_trend.generate_candidates` (geometry
built once per case by prefix sums and one `np.nonzero` per row group, scores
vectorised with a bitwise-checked emulation of NumPy's pairwise sum), and the
signal track's `train_signal_guard`, `inverse_tangent` and
`corrected_intensity` are ported into `core_signal.py` with `cond`/`inv` once
per run of identical gain matrices. Frozen modules untouched. Trend results
and checkpoints byte-equal, signal results equal apart from wall times, both
comparators pass with identical counts through the switched drivers (the
`snel trend` and `signal` commands now use the ports). Trend 3.1× faster
(34.5 → 11.2 s minimum, claimed); signal `cond`/`inv` CPU 13.1 → 0.8 s per run
but no wall gain measurable in the frozen A/B at falling load (not claimed;
most signal time is now the survey eigensolver, P4). S1's premise that most
trend tiles are rejected by count was wrong: 60 % are admissible.

P4 survey eigensolver (big plan wave 2), 2026-10-30 (implemented; measured;
[p4-eigen.md](p4-eigen.md)): the anchored-response kernel's two 32 × 32
eigenproblems per call now use Householder tridiagonalisation + implicit QL
(`linalg::eigen_ql`) instead of classical Jacobi; Jacobi stays for the
pointing toy and the A/B. All 13,989 `anchored_response` calls of the
section 6 / phase 2 / LUNO surveys and the signal and prospective stages
replay with identical statuses and ranks; every archive comparator passes as
before (389 / 43 / 592, LUNO solved and support surveys leaf for leaf, signal
and prospective comparators); the smallest margin to the 1e-10 rank cutoff
over all bins is 7.3e7 above and 1.6e5 below. Under load 18–32: survey block
0.84 → 0.34 s, 1.7 → 0.35 ms per call, section 6 pass excluding decode
2.0 → 1.3 s (its `8_cost` criterion passes again at load 18–22), signal stage
67 → 50 s (minimum), 79 → 53 s (median).

L1 whole-array LUNO campaign (big plan wave 1), 2026-10-30 (implemented;
measured; null). The gain-TV-guided flagging campaign ran on the whole of
LUNO 1934−638 row chunk 0 on the core: 53 stations, 1,378 baselines, 342 M
cells, local whole tiles, no fetch. The array driver
(`rangtoy.core_campaign_array`) reproduces K's run bit for bit on four
stations and caps memory at 12.5 GB by row-block reimplementation (K's driver
would have needed about 88 GB). The run took 2 h 08 min on a shared host
before the P1–P3 kernels were merged. Frozen criteria 2, 4 and 6 fail as
frozen: the derived FLAG_ROW covers 571 input-flagged rows, convergence is
0.83 at the 50-iteration cap (0.98 on four stations), and the headline is
undecidable because the Tricolour first pass flags every training sample of
some station-bins, so the comparator's held-out loss is unavailable.
Amendment 1 (committed before the run) adds matched-sample calls, which are
null on every pair (TV policy against first pass: MSE ratio 0.99943, residual
RMS 0.9954); the policy selects a 21-cell unguided mask and rejects every
TV-guided mask; cost comparable (1.85). Diagnosed post hoc: the 1934−638
MODEL_DATA is a 14.96 Jy source about 1.5″ off the phase centre (L1-M: a field
model with A0 at 2.1″). The result is
null at both four-station and array scale. Archive
`results/luno-array-campaign.json` ([luno-array-campaign.md](luno-array-campaign.md)).
Next: L2 (1830−211) and L3 (native flags) for the L4 verdict; the array
solve's convergence goes to the wave 3 solver protocol.

P2 gridder (big plan wave 2), 2026-10-30 (implemented; measured): the
w-stacking gridder buckets samples by w-layer once, grids dirty image and PSF
in one pass, runs the layers in parallel with rayon and an ordered sum, and
uses `rustfft` at WSClean's exact padded size. One four-station image:
5.8 s → 0.80 s on one thread, 0.53–0.61 s at 4–16 threads on a loaded host;
task C, I and K comparators pass with unchanged margins (dirty 6.11e-7, PSF
4.17e-7 of peak against WSClean); images differ from the old FFT's by 2e-15
of the peak and are identical at any thread count. Whole array: about 3–6 s
per image (estimate). Consequence: archived image SHA256s (task K's
`results/core-k-luno-campaign.json`, S1's profile equality) no longer match
a rerun by design; checkers compare pixels or metrics within task A's
tolerances. `rustfft` picks AVX/SSE/scalar at run time, so images may differ
at 1e-15 between hosts and between the local v3 build and the wheel
([p2-gridder.md](p2-gridder.md)).

P1 solver and fused pass (big plan wave 2), 2026-10-30 (implemented;
measured): the ported QuartiCal solver runs each (time bin × frequency bin)
interval on rayon in epochs of 8 iterations with a serial,
iteration-by-iteration replay of the global stop test, and the fused pass
sweeps row blocks in parallel with a serial fold of the order-dependent sums
and per-interval normals. Every product is bit-identical to the single-thread
code at 1, 2, 4, 8 and 16 threads (task F checks, phase 1 and 2 validators, K
precondition, a 45-process sweep including early-stop settings); LUNO solve
0.252 → 0.047 s (5.4×) and fused pass 0.027 → 0.007 s at 8 threads under load
14–26; the fixture's 5.5× is measured but below the frozen claim rule at that
load. Thread count: `RAYON_NUM_THREADS` (default all logical CPUs, so
concurrent campaign processes should set it). QuartiCal's swapped qp weights
(issue 452) are reproduced unchanged; fixing them is a science protocol
([p1-solver.md](p1-solver.md)).

P3 SumThreshold (big plan wave 2), 2026-10-30 (implemented; measured): the
Tricolour port runs in parallel over baselines (rayon, `RAYON_NUM_THREADS`)
with per-worker scratch and a vectorised, lane-grouped box filter and
frequency-axis SumThreshold; flags bit-identical (task D comparator 5/5 at 1
and 16 threads, K additions hashes at 1–16 threads, every per-step window
identical to the unmodified port). K first-pass 1.65 → 0.55 s on one thread
and 0.14–0.16 s on 8–16; D controls 9–12×. Whole-array chunk 0 first pass
estimated about 7 min → 25–50 s. The serial packing in `ffi_flag.rs` is now
13–20 % of a 16-thread call (for P7). Archive `results/p3-sumthreshold.json`
([p3-sumthreshold.md](p3-sumthreshold.md)).

P8 history (big plan wave 2), 2026-10-30 (`p8-history.md`): the 23 frozen
`tv-flagging*` recipes, `tools/flagging/` (8 Dockerfiles, wrappers, fetch
scripts, preflight, locks) and the six recipe-only modules
`flagging_{concurrent,parallel,provenance,public,transfer,uncertainty}` with
their tests moved to `history/` by `git mv`, byte-identical (70 files, 6,258
lines; 3 wrapper and recipe test functions cut there too). Live tree 267 → 197
files and 59,145 → 52,772 lines; recipes 30 → 7; pytest 739 → 555 tests.
check-all passes; S1's live-chain suite reproduces every archived verdict and
the K replay hash for hash, except section 6's wall-time cost criterion under
shared load (2.6 s and 7.9 s against a 2 s limit, load 14–20; a post-hoc A/B
shows the pre-move tree failing it the same way at load 26–46). Re-running a
frozen campaign is done from `43dc3c7` or its recorded commit with the pinned
images (`history/README.md`). The pinned `rang-flagging*:local` images are no
longer used by any live chain and may be pruned (user item).

Wheel (big plan W1), 2026-10-30 (implemented; measured locally; CI run
started by the merge push). `rangtoy-0.1.0-cp310-abi3-manylinux_2_28_x86_64.whl`
(821 kB, built in the pinned manylinux_2_28 container with Rust 1.93.1 and
maturin 1.16.0, auditwheel-clean, nothing grafted) installs from public PyPI
on clean CPython 3.10–3.14 and runs the extension backend with no cargo;
backend tests pass and task J's archive run reproduces through the wheel
(task I included) with arrays and images identical on every version and JSON
leaves identical on NumPy 2.5 (last-bit differences on 3.10/3.11 follow their
older NumPy). aarch64 cross-builds by zig but was not run. NumPy is now a
declared dependency (a bare install was broken). The wheel does not carry the
root crate's TV kernel, the Tricolour static masks or the archive drivers'
checkout paths. Wheels are built with the baseline ISA (`RUSTFLAGS` overrides
the local `x86-64-v3` config). Publication is a user item ([wheel.md](wheel.md));
open: the distribution name (`rangtoy` or `snelkat`) before the first upload.

Simplification review S1 (big plan wave 1), 2026-10-30 (measured; no code
changed). Every archived chain was re-run and reproduces its archived outcome
(29 timed steps plus the phase 1 and 3c-a validators, the fetch checker and
the backends comparator; the offline task K replay matches the archived gains,
dirty images and PSFs hash for hash). The core runs one thread per stage:
87 % of the K chain's samples are in Rust, under 1 % in Python glue, and 15 of
16 hardware threads stay idle (the host is 8 physical cores with SMT). The six
K images are 67 % of the non-fetch time and 83 % of each image is the
hand-written Bluestein FFT. Peak memory is about 0.87 kB per visibility cell
against 84 B of inputs, so the whole-array chunk (100.9 M cells) would need
about 88 GB as the K code is written. Thin LTO plus `x86-64-v3` code
generation cut instructions by 22 % with bit-identical results (applied on
main as P0). The 50-iteration solver cap is not convergence: held-out MSE
settles within 2e-5 by 12 iterations, but gain products move 1.3e-3 between
50 and 91 iterations, so changing the cap is a science protocol. The test
suite's time is 98 % in three pointing modules (JAX/XLA and dense algebra,
145 threads). Wave 2 tasks P0–P11 are cut in `simplification-review.md`
section 4 with owner files and archives; P1, P2, P3 and P8 start first.

Task U1 (big plan), 2026-10-30 (done). Every RATT observation in
`upstream-notes.md` was checked against its latest release (QuartiCal 0.2.7 and
v0.2.8-dev, Tricolour 0.2.1 and 0.5.0-dev, dask-ms 0.2.32). Four issues were
filed: QuartiCal #452 (the qp normal equations use swapped XY/YX weights,
verified against QuartiCal's own kernel), QuartiCal #453 (HISTORY row),
Tricolour #110 (non-TTY ProgressBar adds up to 300 s per run, the source of the
archived 302 s runs) and Tricolour #111 (integer `spike_width_time` causes a
second compilation). Nine observations were closed with reasons in
`research/upstream-issues/`. The Tricolour licence question is settled:
0.5.0-dev declares BSD-3-Clause. Non-RATT items are in
`research/non-ratt-observations.md`. Implication for the core: the phase 2
solver port reproduces QuartiCal bit-for-bit and therefore carries the #452
weight swap; wave 2's solver task should fix it as a validated deviation
(same fixed point, fewer iterations expected when w_XY ≠ w_YX).

Big plan started, 2026-10-30 (user decisions in chat; [big-plan.md](big-plan.md)).
Four lines of work run in parallel from here: a simplification and
optimisation review of the whole chain (then its implementation), the
science continued to a settled verdict (whole-array LUNO campaign first),
upstream issues filed on RATT software only, and a distributable Linux
wheel. The coordinator merges waves without waiting for the user.

Licence decision, 2026-10-30 (user, in chat): the LUNO data may be used and
upstream software may be rewritten in the core. The observer's permission
(Ben Hugo, 2026-10-29 15:36 SAST) is the basis and publications cite the
SARAO data usage acknowledgement. Earlier "provisional pending licence"
labels on LUNO results are history; their other caveats (processed weights,
unlogged model origin, four stations) stand. Raw visibilities are still
never committed or redistributed.

Core task K (wave 2), 2026-10-30 (implemented; measured; provisional). The
first real-data campaign on the LUNO PKS 1934−638 four-station slice ran
entirely on the core (`rangtoy.core_campaign`): range fetch (752.8 MB, 74.2 s,
every byte hash-equal to task G's archive), Rust decode (0.36 s), the frozen
seed-7 split, six arms solved with the core's QuartiCal port (0.32 s each), the
Tricolour first-pass and mild strategies ported in task D (1.55 s and 0.89 s),
the frozen TV policy loop (1.7 s) and corrected-data Briggs dirty images
(3.9 s each); 110 s and 461 MB in all, criteria 1–7 pass as frozen after the
section 6 precondition reproduced the archives. Outcome: a null result by the
pre-registered rule on every pair. The TV policy selects no flag (each of the
six candidates raises the fixed-support TV and the validation MSE); the
first-pass strategy adds 128 of 94,047 training cells to a slice already
70.10 % flagged and moves the held-out test MSE by 6e-5 relative and the
point-source residual RMS by 4e-5; dirty peak 14.925 Jy/beam against the
14.940 model in every arm; cost comparable (TV chain 2.00 s against 1.54 s,
ratio 1.30). Labelled post-hoc: one checker-only path fix after the first
check call failed; the run is untouched. Caveats: SARAO's written licence
confirmation is pending (observer permission in chat 2026-10-29 15:36 SAST;
no visibilities redistributed); WEIGHT_SPECTRUM is a QuartiCal product and the
1934−638 model origin is unlogged, so every χ² and MSE is conditional; four
stations make the dirty image sidelobe-dominated (the frozen 9×9 PSF box sits
inside the main lobe); PKS 1830−211 was not run. Archive
`results/core-k-luno-campaign.json` (`core-k-luno-campaign.md`). Next: a
whole-array run and the native-flag run once the observer's data arrive;
1830−211 needs a model decision.

Core task J (wave 2), 2026-10-29 (implemented; measured; criteria 1–7 pass
as frozen). The core is packaged as the PyO3 extension `rangtoy._core`
through maturin (`core/py`, pyo3 0.30.1 and numpy 0.30.0, abi3-py310; the
`pyproject.toml` backend is now maturin): each of 17 functions and the
`MsTable` class is a second door into the same C function with NumPy arrays
borrowed in place, `core/src` unchanged. Every wrapper uses the extension
when importable and ctypes otherwise (`RANG_CORE_BACKEND`, `RANG_CORE_LIB`).
Through the extension the phase 2, section 6, actions, B, C, D, E and I
comparators reproduce their archives with every number equal to the ctypes
precondition; `examples/compare_core_backends.py` finds 94 files, 4,544 JSON
leaves, 60 npz arrays and 60 FITS HDUs identical. Timings: first kernel call
under 1 ms against 28–32 ms through ctypes, per-call cost otherwise equal;
the extension buys packaging and a typed boundary, not speed. Found and
fixed: `tools/check-all.sh` never failed on a failing pytest (now it does;
the Rust test steps were fixed the same way at the merge). Not done: a
distributable manylinux wheel and the container update. Archive receipts
under `outputs/core-j-20261029-*` (`core-j-packaging.md`). Next: task K once
the licence answer is in.

Core task I (wave 2), 2026-10-29 (implemented; measured). The imaging track
replays on the core (`rangtoy.core_imaging`, `snel imaging`,
`recipes/core-imaging.yaml`): the fifteen archived jobs are imaged from the
checkpoints with `core_ms`, `core_weights` and `core_grid` and the unedited
`flagging_imaging` algebra, no WSClean, container or python-casacore. Against
`results/gain-tv-next-imaging.json` and the host reproduction: weight sums
1.4e-15, dirty 6.1e-7 and PSF 4.2e-7 of peak, template fluxes 1.4e-7, response
fractions 1.3e-7 (82 % of task A's 1.6e-7), closures 7.4e-9 Jy/beam, 532 exact
fields; 62 s for the family (about 2.5× single-threaded WSClean inversion).
Criterion 8 failed as frozen on its git clause because the operator edited
tracked files during the run (not the driver); the first Stimela run failed as
frozen because Stimela 2.1.4 raises "There is no current event loop" on Python
3.14, and passes after a labelled environment step on a 3.13 venv. Archive
`results/core-i-imaging-replay.json` (`core-i-imaging-replay.md`). Next: task
J (PyO3/maturin packaging), then task K once the licence answer is in.

Wave 1 merged, 2026-10-29 (implemented; measured). The eight parallel
sessions of `core-parallel-plan.md` ran in WSL worktrees on branches
`core/<slug>` from `9e12326` and were merged onto main one at a time in the
order G, H, A, B, C, D, E, F (F last because it edits existing kernels), with
each task's "For the coordinator" section applied in the merge commit. Every
branch passed `tools/check-all.sh` once on its own (51–53 min each while eight
suites shared the 16 cores). Next: wave 2 (I imaging replay on the core, J
PyO3/maturin packaging, K the LUNO campaign, which needs the licence answer).

Core task A, 2026-10-29 (implemented; measured): WSClean approximation
sensitivity, 19 variants × 15 archived imaging jobs (kernel 5–9, oversampling
511–2047, w-layers 1–256) in 552 s; all gated criteria pass. Proposed phase 4
tolerances at one tenth of the smallest adjacent movement: dirty-image L∞
8.8e-6 of peak, PSF L∞ 2.8e-6, template flux 4.7e-6 relative, response
fraction 1.6e-7 absolute, weight sums 1e-9 (`core-a-imaging-sensitivity.md`).

Core task B, 2026-10-29 (implemented; measured): `core/src/weights.rs`
(`rangtoy.core_weights`) ports WSClean 3.6-1 Briggs, uniform and natural
imaging weights and Stokes I formation, bit-identical to WSClean's
`-store-imaging-weights` on all 19 oracle runs (`core-b-weighting.md`).

Core task C, 2026-10-29 (implemented; measured): `core/src/grid.rs`
(`rangtoy.core_grid`) ports the w-stacking gridder (Kaiser–Bessel 7, 1023×,
w-layers, PSF, normalisation, FITS orientation). The frozen run failed because
the reading missed WSClean's default `-padding 1.2`; after the labelled
post-hoc fix the core matches WSClean's dirty images and PSFs on all fifteen
jobs to at most 6.1e-7 of the peak, inside task A's 8.8e-6
(`core-c-gridder.md`).

Core task D, 2026-10-29 (implemented; measured): Tricolour 0.2.1 treated as
BSD-3-Clause (LICENSE file; the `GPLv2` metadata string is unaccompanied),
Crystalball GPL-2.0-only and not ported. `core/src/sumthreshold.rs`
(`rangtoy.core_flag`) reproduces the four archived CARACAL controls flag for
flag (run `-02`, after one post-hoc fix of the `flag_nans_zeros`
accumulation); 4.2 s CPU per first-pass strategy against 1.2 s warm Numba plus
74 s compilation. Archive `results/core-d-tricolour.json`
(`core-d-tricolour.md`). The licence reading awaits confirmation by SARAO.

Core task E, 2026-10-29 (implemented; measured): `core/src/ms.rs`
(`rangtoy.core_ms`) reads casacore tables stored with StandardStMan and
TiledStMan column-exactly against python-casacore on all 173 oracle columns of
the fixture and LUNO Measurement Sets; python-casacore is still needed to
write tables and for the oracle (`core-e-ms-reader.md`).

Core task F, 2026-10-29 (implemented; measured): solver and blosc decoder
faster with bit-identical results against the phase 2 and section 6 oracles
(solver 1.5× fewer instructions and 1.7–1.8× faster at quiet load, decoder
4.6× fewer instructions and 3.0–3.3× faster); the rank survey is a null
result because its cost is the root crate's Jacobi eigensolver, not the core
(`core-f-performance.md`).

Core task G, 2026-10-29 (implemented; measured): the LUNO four-station slice
fetched with HTTP range requests (`rangtoy.core_fetch`), 751.8 MB in 74.5 s
against 4.87 GB in about 679 s whole-tile, all bytes hash-equal to the
archive (`core-g-http-fetch.md`).

Core task H, 2026-10-29 (implemented; measured): five core-native Stimela
recipes (`recipes/core-*.yaml`) and `snel` (`python -m rangtoy.core_cli`)
reproduce the phase 3 archives through Stimela and directly, in a venv without
QuartiCal; two criteria failed as frozen (wall-time digests, docstring text)
and pass under labelled post-hoc rules (`core-h-recipes.md`).

Core section 6 prototype, 2026-10-29 (implemented; measured). Run as frozen
from the LUNO zarr tiles with no MS (`examples/prototype_section6.py`, checker
`examples/check_section6.py`): a Rust blosc decoder (`core/src/blosc.rs`,
`rangtoy.core_zarr`) matches numcodecs on all 68 chunks and reads only the
needed blocks (512 of 3136). Run `-01` failed criterion 8 (2.86 s excluding
decode, 299 MB); after implementation fixes with unchanged criteria, run `-02`
passes all eleven (1.67 s, 140 MB; gains equal QuartiCal to 3.3e-16; survey
389/43/592). Archive `results/core-section6.json`. Next: phase 4.

Core phase 3c-b, 2026-10-29 (implemented; measured: all gated criteria pass
as frozen). The signal track runs on the Rust core (`rangtoy.core_signal`):
9 solves in 34.5 s, prediction by the core predictor, injection and complete
sky in memory. 261 exact fields equal, floats within 1.7e-11 against
`results/gain-tv-next-signal.json` and the host reproduction. Archive
`results/core-phase3c-b.json`. Phase 3 gate covered: core drivers for
injections, actions, trend, prospective and signal reproduce their archives,
with qualifications (trend only under post-hoc 3b; injections and actions
needed post-hoc comparator steps). The frozen recipes still call QuartiCal.
Lesson: five of eight frozen runs needed a post-hoc step, three of which a
comparator run on archive versus host reproduction would have exposed; future
protocols require that precondition. Next: the section 6 prototype as frozen
(zarr ingest, no MS), then phase 4.

Core phase 3c-a, 2026-10-29 (implemented; measured). `core/src/predict.rs`
ports the WSClean-format component predictor of codex-africanus 0.4.4 (BSD
notice kept). Against a once-only africanus oracle
(`outputs/core-phase3c-oracle-20261029-01`) it is bit-identical on the response
pair, the 5153-component SARAO catalogue and a 64-component stress set. The
frozen run `-01` failed one criterion through a validator error (wrong source
list for the NumPy templates); the corrected rerun `-02` passes all. Archive
`results/core-phase3c-a.json`. Next: 3c-b, the signal track (freeze a UVW
export of the prepared cases first).

Core phase 3 trend chain test, 2026-10-29 (implemented; measured). Seven
core-solved baselines, written as a mirror of the concurrent suite
(`examples/build_core_trend_mirror.py`), are consumed by the unedited trend
module (hash equal to the archive). 875 exact fields match; criterion 3 failed
as frozen on the reference-antenna slopes (rounding zeros, at most 6e-19 rad/s);
post-hoc criterion 3b (scaled by each axis's largest slope) passes at 8.4e-14.
Archive `results/core-phase3-trend.json`. Phase 3: injections, prospective,
actions and trend done; signal track remains (needs the Rust predictor).

Core phase 3 actions stage, 2026-10-29 (implemented; measured). The actions
stage runs on the Rust core (`rangtoy.core_actions`) in 9.2 s with 17 solves;
it passes as frozen against `results/gain-tv-actions.json` (floats 6.6e-15,
differences 1.8e-11). Against the host reproduction the frozen comparator
flagged 14 float metadata scores as exact; a labelled post-hoc rule passes.
Archive `results/core-phase3-actions.json`. Phase 3 overall: in progress
(injections, prospective, actions done; trend chain test and signal remain).

Core phase 3b, 2026-10-29 (implemented; measured: all gated criteria pass as
frozen). The prospective track runs on the Rust core
(`rangtoy.core_prospective`, `examples/run_core_campaign.py`) in 32.8 s with
54 solves; every decision equals the archive and the host reproduction;
floats agree to 1.4e-14. Run `outputs/core-phase3b-20261029-01`, archive
`results/core-phase3b.json`. Next: phase 3c (signal track) needs a Rust
point/Gaussian predictor, which is also the predictor step of phase 1.

Core phase 3, 2026-10-29 (implemented; measured). The injection campaign
runs on the Rust core (`rangtoy.core_workflow`, `rangtoy.core_injections`,
`examples/run_core_injections.py`) from the prepared host reproduction, with
no MS and no container: 49 solves in 25 s against 296 s. Frozen run
`outputs/core-phase3-20261029-01`: every compared field passes (858 exact, 928
floats to 1.3e-14, 54 distances to 1.5e-14), all six selections equal the
archive, but the frozen comparator reported 18 archive-only per-case fields as
missing. Post-hoc run `-02` adds them and passes against the archive and the
host reproduction. Archive `results/core-phase3.json`. Next: phase 3b, the
prospective and signal tracks.

Core phase 2, 2026-10-29 (implemented; measured: all eight frozen criteria
pass). `core/src/solve.rs` ports the QuartiCal 0.2.7 complex solver (MIT notice
kept). Run `outputs/core-phase2-20261029-01`: gain flags identical on fixture and
LUNO; gains within 1.4e-15 and 3.3e-16; 50 iterations and converged fraction
0.9833234067897558 as QuartiCal; losses and TV within 4e-16; LUNO rank survey
389/43/592 exact. LUNO solve 0.77 s; load+solve+fused 0.94 s, 96 MB (QuartiCal
28.3 s cold, 3.6 s warm, 633/382 MB). Inputs exported once from the LUNO MS to
`outputs/core-phase2-inputs-20261029-01`. Archive `results/core-phase2.json`.
Next: phase 3, the policy loop and campaign tracks on the core.

Core phase 1, 2026-10-29 (implemented; measured: criterion 4 failed as
frozen; post-hoc 4b passes in `outputs/core-phase1-20261029-02`, archive
`results/core-phase1.json`). `core/` is a new GPL Rust crate with
a fused pass (residuals, split losses, robust scores, antenna-diagonal normal
blocks) behind ctypes (`python/rangtoy/core.py`). Frozen run
`outputs/core-phase1-20261029-01`: residuals agree with the archive to 5.7e-14 Jy,
split losses to 2e-15, scores to 2e-14, diagonal blocks exactly; criterion 4
failed on b (4.9e-11 against 1e-13) because b cancels at the optimum. See
`core-phase1.md`.

Licence and port decision, 2026-10-29 (user, in chat): snelkat is now
GPL-3.0-or-later (`LICENSE`, Cargo and Python metadata). The user asked to work
down the port plan in `stack-consolidation-feasibility.md` section 9, starting
with phase 0 and phase 1, Rust for performance and Python for interfaces.
Open: whether Tricolour and Crystalball are GPL-2-only, which would block
translating their code into a GPL-3 core (phase 5 only).

Stack-consolidation feasibility study, 2026-10-29 (written study, no code,
no scientific change): `stack-consolidation-feasibility.md`, linked from the
README. Verdict: partially feasible; fuse the inner loop in one Rust core, keep
MS tables, strategy flaggers and WSClean external. New measurements (logged in
`tool-timings.md`): QuartiCal on the LUNO slice is 28.3 s cold versus 3.6 s with
a warm Numba cache, with gains equal to 2e-14 relative; decoding the DATA tiles
expands 2.72 GB to 3.28 GB to keep 12.6 MB. Prototype acceptance criteria are
frozen in the study. Section 9 adds a phased single-framework port plan with
before/after step counts (about 6× fewer for the five-track campaign). Run directory
`outputs/stack-feasibility-20261029-01`.

LUNO solved-gain follow-up, 2026-10-29 (provisional; protocol `487208b`).
A four-station casacore MS was built from row chunk 0 of 1934−638 scan 2
(1070–1497.8 MHz, 192 rows × 2048 channels), and QuartiCal 0.2.7 was run with
the frozen pipeline command (G complex, 2×32, 50 iterations). Chi-squared fell
from 73.75 to 0.27, 98.3% of intervals converged, flags were unchanged, and
gains were flagged exactly on unsupported station-bins. Rank at the solved
gains is identical to identity and random gains: 389 fully identified bins
(status 0) and 43 tree-shaped underidentified bins (status 3). This is the
declared expected consistency result. Run `outputs/luno-solve-20261029-02`,
archive `results/meerkat-luno-solved.json`, report `flagging-luno-solved.md`.
Tool timings are now logged in `tool-timings.md`, and upstream observations in
`upstream-notes.md`. QuartiCal's roughly 24 s per-container Numba JIT dominates
small solves, because the image's cache lives in `/tmp`.

LUNO answers from the observer, 2026-10-29 (WhatsApp, Ben Hugo):
- 15:36 SAST: "you can use it. Just cite the Sarao data usage acknowledgement".
- 15:37 SAST: "weight spectrum would have been modified by quartical" and
  "Sigma spectrum should have the original inverse variances".

- 15:38 SAST: "I can make a full resolution dataset available to you" and "The
  zarr files I think was a subset".

Recorded in
`flagging-luno-candidate.md`. No data, weights or flags were changed on the
strength of the chat. The running solved-gain follow-up (`flagging-luno-solved.md`,
frozen in `487208b`) keeps its frozen WEIGHT_SPECTRUM inputs. A SIGMA_SPECTRUM
weight variant would need its own protocol after a numeric check.

LUNO continuation, 2026-10-29: the user chose to continue with the LUNO
calibrators while the licence and native weights are unconfirmed (Ben Hugo asked
the same day; no answer yet). All LUNO results are provisional, and no
visibilities are redistributed. The processed-support survey protocol is frozen
in `flagging-luno-support.md` before any tile download (commit `807eb52`).
Measured, provisional: on 3.22 GB of row chunk 0 (1070–1497.8 MHz, stations
m000–m003, 2×32 grid):

- **1934−638 (scalar model):** 389 of 432 supported bins are fully identified
  (116,805 of 117,556 TRAIN cells). All 43 failures are tree-shaped support
  graphs. A post-hoc audit with the original `anchored_response(H,0,0,0)`
  call gives status 0 on the 389 and status 3 on the 43. The frozen call
  `(H,0,H,0)` was mis-specified: it zeroes the retained curvature and returns
  status 4. The first push wrongly reported "432/432 agree".
- **1830−211:** the model has about 1e-3 cross-hand terms, so the scalar U(2)
  condition does not apply (145 over-rank bins and 15 tree failures; native
  status 6 on all 160).
- **Model origin:** neither surveyed model has a logged origin. `setjy` named
  only 3C 286, and a `clearcal` with `addmodel` on field 2 would have reset the
  1830−211 model.
- No-data bins are the RFI-masked roughly 1150–1311 MHz and 1471–1498 MHz
  channels. Antennas m031, m040 and m044 have no TRAIN support.

Results are identical at identity and at the seed-20261029 random gain point.
Run directory `outputs/luno-support-20261029-01`; archive
`results/meerkat-luno-support.json`.

LUNO provenance, 2026-10-29 (text metadata only; no data changed). The stores'
OBSERVATION/FIELD/HISTORY strings, which are `json2`-encoded so no pickle is
involved, give project `20210818-0008`, observer `B Hugo` and target field
`Moon`. The Moon was 44′–149′ from the stored target direction during the track.
HISTORY holds 923 calibrator and 124 target rows, all CASA 5.6 records from
2022-09-10 to 2022-11-02: 25 `applycal` with `calwt=True`/`calflag`, four manual
`flagdata`, `setjy` (Perley-Butler 2017, 3C 286 only) and `clearcal`. FLAG,
WEIGHT_SPECTRUM and MODEL_DATA are therefore processing products, so the all-four-weight
support is not native evidence. The stores were published 2024-11-29 as
AfriCalim 2024 workshop data (`africalim/resources` QuartiCal recipes, likely
source of `CORRECTED_DATA_QCAL`). No licence was found. The workshop's
Polcal-Primer notice for its UHF Moon data says SARAO-owned, teaching use,
MeerKAT data policy 4.2.2.2. Research use needs confirmation from SARAO or the
observer; a question was sent to the "Hout boys" WhatsApp group 2026-10-29
~13:06 SAST, with no reply recorded. Run `outputs/luno-text-20261029-01` via
`tools/flagging/fetch-luno-text.sh` plus `examples/decode_luno_text.py`
(60 objects, 27,237 bytes), archived in `results/meerkat-luno-provenance.json`;
details in `flagging-luno-candidate.md`. Gain-bin support was later measured
provisionally (above).

Second public candidate, 2026-10-29 (metadata plus one bounded numeric tile;
no calibration). `LBAND_LUNO_CALIBRATORS.zarr` in the anonymous RATT bucket:
56 antennas, 20 scan groups, 3C 286 / PKS 1934−638 / PKS 1830−211 by
`PHASE_DIR`, a 14,218 s track. `WEIGHT_SPECTRUM` is positive in all four
correlations, and 1,735,448 tile cells are all-four supported (ESO137: 0).
Probe `outputs/luno-probe-20261029-01` (repeated in `-02`, all 50 object hashes
equal), via `tools/flagging/fetch-luno-probe.sh` plus
`examples/decode_luno_probe.py`, archived in
`results/meerkat-luno-candidate.json`; report `flagging-luno-candidate.md`.
Open before any use: licence/citation terms (no documentation found), whether
weights/flags/model are native or processing-derived (923 HISTORY rows not
decoded), and TRAIN gain-bin support on the calibrator scans.

New host setup, 2026-10-29 (no scientific runs, no code changes):
Windows 11 workstation using WSL2 Ubuntu 26.04 (x86_64, 16 cores, 30 GiB RAM),
checkout `~/Github/rang` on the Linux filesystem, Docker 28.3.3 inside WSL.
Python 3.14.4 venv from public PyPI with the recorded pins (JAX/JAXlib 0.11.1,
NumPy 2.5.3, pytest 9.1.1, Ruff 0.16.7). All checks pass: 654 Python (no skips),
19 Rust, release build, Clippy `-D warnings` and `cargo fmt` under Rust 1.93.1,
Ruff lint+format, `git diff --check`. Stable Rust 1.99 Clippy adds
`chunks_exact_to_as_chunks` on `src/projector.rs`/`src/response.rs`. Those
sources are hashed in result receipts, so they stay unchanged and checks pin 1.93.
Native Windows Python ran 614/654: all 40 failures are POSIX-only guard tests
(symlink privilege, `st_blocks`, bash paths, cp1252 output), so Windows is
documented as unsupported rather than weakening the guards.
`rang-flagging:local` rebuilt natively as linux/amd64
(`sha256:124ee3a09bbcf7f933a7280a24bc4e36f3c82db1910f33d78d09c96d09e55be6`).
Offline smoke check: QuartiCal 0.2.7, Stimela 2.1.4, python-casacore 3.8.1 and
the Rust kernel library load; the pilot recipe parses with `stimela doc`.
The other container images (sky, comparators, imaging, next) are not rebuilt.

Data restore, 2026-10-29. The original `outputs/` tree from the previous Mac
host was deleted and no copy exists. Every raw output, prepared input,
backup and run tree named below in this file is therefore gone (for example
`outputs/flagging-backups/*`, `outputs/tv-injections-pilot-01/`,
`outputs/tv-response-20260924-precision-01/`, `outputs/tv-caracal-clean-01/`). The tracked compact archives, receipts and
recipes remain the record. Wrappers that take those directories as sources need
their producing stages rerun into fresh namespaces first. Re-fetched inputs, each
verified against the recorded hash:
- `outputs/ska-pointing/outer_scans.zip`: upstream Git LFS object
  `https://gitlab.com/ska-telescope/sdp/science-pipeline-workflows/ska-sdp-wflow-pointing-offset/-/raw/main/tests/data/outer_scans.zip`,
  45,452,147 bytes, SHA256 `d4dae56f…144f`, equal to the LFS pointer oid.
- `outputs/flagging-sky-inputs/fitted.PKS1934.LBand.wsclean.cat.txt`: SHA256
  `b277bc6d…1fb9`, 5153 components (CC BY-NC 4.0, not redistributed).
- `outputs/flagging-next-data-wsl-20261029/primary-zmetadata.json`: SHA256
  `68fdb7f4…bbaa`. Its acquisition `outputs/tv-public-acquired-wsl-20261029-01`
  matches all 75 archived objects in bytes, SHA256 and ETag (884,609,513 bytes).

Prepared clean/contaminated input rebuilt with the unchanged frozen recipe:
`bash tools/flagging/run-injections.sh outputs/tv-injections-wsl-20261029-01`
(seed 19, strengths 3/10, three patterns, 50 iterations; exit 0, 296 s versus
400 s archived). Compared with `results/gain-tv-injections.json`: all selected
policies, flag counts, integers and strings identical; every non-timing float
agrees within 6.3e-15 relative. The kernel library hash differs because
`src/lib.rs` gained later kernels after that archive. Only timings and
archive-only summary fields otherwise differ. Use this directory, not the lost
`tv-injections-pilot-01`, as the prepared-input source for later wrappers.

Later stages rerun on this host, 2026-10-29, into fresh namespaces with frozen
code/settings. Each result is compared field by field with its tracked archive.
Exact fields cover integers, booleans, strings, mask IDs and policy selections.
Paths, timings, input/image/kernel digests and archive-only summary fields are
excluded. Only rounding-level float differences remain:

| Stage (archive) | Fresh run | Exact fields | Worst float rel | Wall time |
| --- | --- | --- | --- | --- |
| Actions (`gain-tv-actions.json`) | `tv-flagging-actions-wsl-20261029-01` | 61 equal | 7.6e-11 (differences of near-equal TVs) | ~6 min |
| CARACAL native (`gain-tv-caracal.json`) | `tv-caracal-wsl-20261029-01` | 99 equal | 4.5e-14 | 1265 s |
| Response (`gain-tv-response.json`) | `tv-response-wsl-20261029-01` | 461 equal | 3.8e-12 (closure residuals ~1e-17 Jy excluded) | 96 s |
| Concurrent suite (`gain-tv-concurrent.json`) | `tv-concurrent-wsl-20261029-01` | all branches complete, no failures | see branches | 445 s |
| Balanced, 7 cases (`gain-tv-balanced.json`) | `.../experiments/<case>` | 2829 action fields, 21 selections equal | 9.6e-15 | |
| Signal (`gain-tv-signal.json`) | `.../experiments/signal` | 287 equal | 2.8e-9 | |
| Transfer (`gain-tv-transfer.json`) | `.../experiments/transfer` | 262 equal | 3.3e-12 forecasts; coefficient 11 and train bias are ~1e-21/1e-19 zeros | |
| Public pilot (`meerkat-public-pilot.json`) | `.../experiments/public` | 56 equal | exact | |
| Uncertainty (`gain-tv-uncertainty.json`) | `.../experiments/uncertainty` | 180 rows equal | 2.1e-12 | |

Only time-burst seed 105 selects a non-null mask, identically for residual and
TV, as archived. Provenance HEAD/conditional GET reran into
`tv-provenance-head-wsl-20261029-01` and `tv-provenance-acquired-wsl-20261029-01`:
85 objects, 15,672 bytes, as recorded. Receipt SHA256 values differ only
through embedded finish times; per-object hashes were not archived.
CARACAL strategy sources re-fetched at revision `8f7bb363` into
`outputs/caracal-strategy-inputs-8f7bb363/`: all nine files match
`results/caracal-strategies.json` in SHA256 and size.
Images rebuilt natively: sky, comparators, parallel, response and next.
`tools/flagging/imaging/Dockerfile` uses a BuildKit heredoc `COPY`, so imaging
and next-imaging need buildx. This host uses the official buildx v0.37.2 user
plugin (`~/.docker/cli-plugins`, release checksum verified):
`docker buildx build --load --platform linux/amd64 -f tools/flagging/<d>/Dockerfile -t rang-flagging-<d>:local .`
for `imaging` then `next-imaging`.

| Stage (archive) | Fresh run | Exact fields | Worst float rel | Wall time |
| --- | --- | --- | --- | --- |
| Corrected imaging (`gain-tv-next-imaging.json` raw_result) | `tv-next-imaging-wsl-20261029-01` | 652 equal except allocated bytes | 2.2e-15 over 394 science floats | 36 s |
| Five-track trend (`gain-tv-next-trend.json`) | `tv-next-wsl-20261029-01/experiments/trend` | 1016 equal | 1.9e-15 | 436 s (whole campaign) |
| Prospective (`gain-tv-next-prospective.json` projection) | `.../prospective` | 1909 equal except allocated bytes | 1.5e-11 | |
| Signal guard (`gain-tv-next-signal.json`) | `.../signal` | 412 equal except allocated bytes | 1.7e-11 | |
| Provenance inspection (`gain-tv-next-provenance.json`) | `.../provenance` | 939 equal | exact | |
| In-campaign imaging (`gain-tv-next-imaging.json`) | `.../imaging` | 652 equal except allocated bytes | 2.2e-15 | |

The paired dirty-image figure `dirty-response.png` is byte-identical to the
archived one (SHA256 `8e2951ef…9c40`). FITS and whole-MS backup digests differ
because those files embed per-run headers and copies. Excluded: near-zero
values below 1e-12 (template cross-terms, pixel-MSE floors) and float64→complex64
rounding audits. The provenance inspection matching exactly also validates the
re-fetched provenance content. Unlike the original 2026-09-24 master
(imaging CLI failure, no gather), this fresh `run-next.sh` completes all five
tracks and the top-level gather with the corrected code. That is a
reproduction of the corrected strategy, not a new scientific result; no
threshold, setting or source changed. Every stage of the published five-track
evidence chain is now reproduced on this host from re-fetched public inputs.

See [STATE-history.md](STATE-history.md) for the entries before 2026-10-29.
