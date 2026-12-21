# MIT rewrite plan: every non-MIT part of rang-core

2026-12-09. Plan only; no code changed. Base: origin/main `bba1b14d` (register unchanged since `b51bec72`). Branch `mit-plan`.

**Owner, 2026-12-09:** "rang should be MIT, so make a plan to rewrite all non MIT parts in the issue tracker."

This supersedes the deferral in [mit-relicense-audit.md](mit-relicense-audit.md) ("Owner decision, 2026-11-17")
and its section 4 routes P (permission), L (LGPL module) and G (optional GPL package): the route is now R,
clean-room rewrite, for every part. P, L and G stay fallbacks only on the owner's word. No permission request
is drafted, and nothing goes to AUI/NRAO (owner decision 2026-11-12). The precedent is `cal_select.py`,
rewritten clean-room on 2026-12-08 ([cal-select.md](cal-select.md) section 7).

Inputs: the register [results/mit-relicense-audit/files.csv](results/mit-relicense-audit/files.csv) and
[spdx.csv](results/mit-relicense-audit/spdx.csv) as of `bba1b14d`, [docs/licence.md](../docs/licence.md),
[THIRD-PARTY-NOTICES.txt](../THIRD-PARTY-NOTICES.txt). Line counts are the register's, not the audit's
2026-11-17 prose, which has drifted. The plan's author read no upstream source and none of the GPL files
below, only the register and the audit text.

## 1. Summary

| | Files | Lines | Derived lines (register estimate) |
| --- | ---: | ---: | ---: |
| b-copyleft | 28 | 33,194 | 14,705 |
| c-src | 36 | 28,856 | 1,192 |
| d | 3 + 1 (`docs/_extra/interferometer/index.html`, spdx.csv only) | 3,182 + 809 | 2,280 |
| **to rewrite** | **68** | **66,041** | **18,177** |
| b-permissive (notices only, section 3) | 9 | 10,829 | 6,445 |

29 issues (28 rewrite units and the relicense step), label `licence: mit-rewrite`, `kind: correctness` and
their `area:` label. Tracking issue: #326 "MIT: rewrite every non-MIT part".

| Milestone | Units | Files | Lines | Derived |
| --- | ---: | ---: | ---: | ---: |
| v0.7.0 (S and M units that touch v0.7.0 work) | 16 | 36 | 35,949 | 4,718 |
| v0.8.0 (L, and M29, which has to come last) | 5 | 12 | 21,752 | 11,110 |
| v0.9.0 (S and M units that touch no v0.7.0 work) | 8 | 20 | 8,340 | 2,349 |

Milestones as filed followed effort (S/M on v0.7.0, L on v0.8.0). Moved on 2026-12-09 (owner decision 5,
section 9): S/M units that touch no v0.7.0 work went to v0.9.0 (M5, M14, M19, M20, M23, M24, M25, M28). The L units are the
core paths and **start first** (spec notes in the v0.7.0 window) although they land in v0.8.0.

Effort: S up to 1 week of agent time, M 1-3 weeks, L more than 3. Sum: 14 S, 11 M, 4 L, about 45-55 weeks
of agent work; with 4-5 independent sessions about 10-14 weeks elapsed. The wgridder (M4) and the table writer
(M1) set the pace. The audit's 12-17 weeks for a fully clean-room route covered the b-copyleft code only and kept
the c-src files as they are; this plan also rewrites the rule-bearing code of the 36 c-src files and the data
items, and adds a spec note, a spec review and a similarity check to every unit.

## 2. Units

| Unit | Title | Files | Lines | Derived | Class | Effort | Milestone | Order |
| --- | --- | ---: | ---: | ---: | --- | --- | --- | ---: |
| M1 | casacore table writer (SSM, ISM, MultiFile, tiled, table.dat, caltable write) | 7 | 11,351 | 6,760 | b-copyleft, c-src | L | v0.8.0 | 2 |
| M2 | casacore table reader and AipsIO | 3 | 3,530 | 0 | c-src | L | v0.8.0 | 1 |
| M3 | MS v2 and NewCalTable schema strings (data) | 1 | 2,130 | 2,130 | d | S | v0.7.0 | 3 |
| M4 | ducc0 wgridder (exact gridder/degridder and kernel table) | 1 | 4,837 | 3,550 | b-copyleft | L | v0.8.0 | 4 |
| M5 | WSClean w-stacking gridder (CPU, WGSL shader, NumPy reference) | 3 | 1,868 | 1,090 | b-copyleft | M | v0.9.0 | 10 |
| M6 | imaging weights and tapers | 2 | 942 | 570 | b-copyleft, c-src | M | v0.7.0 | 5 |
| M7 | GeMClean multiscale CLEAN | 1 | 2,034 | 800 | b-copyleft | L | v0.8.0 | 8 |
| M8 | GeMClean auto-mask and joined-channel/polarisation clean | 2 | 1,623 | 280 | b-copyleft, c-src | M | v0.7.0 | 7 |
| M9 | `-pol` parser and Stokes formation | 3 | 2,101 | 199 | b-copyleft, c-src | M | v0.7.0 | 6 |
| M10 | restoring-beam fit | 1 | 3,148 | 65 | b-copyleft | S | v0.7.0 | 9 |
| M11 | GeMClean WSClean conventions (CLI, predict, spectral fit, model rows) | 4 | 5,407 | 405 | c-src | M | v0.7.0 | 22 |
| M12 | CASA refant and solve constraints | 1 | 368 | 185 | b-copyleft | S | v0.7.0 | 11 |
| M13 | CASA bandpass rules and fillgaps | 2 | 501 | 90 | b-copyleft, c-src | S | v0.7.0 | 12 |
| M14 | CASA fluxscale | 3 | 1,282 | 406 | b-copyleft, c-src | M | v0.9.0 | 13 |
| M15 | CASA gain and delay solve rules | 4 | 3,550 | 107 | c-src | M | v0.7.0 | 14 |
| M16 | CASA apply and caltable interpolation | 3 | 3,064 | 30 | b-copyleft, c-src | M | v0.7.0 | 15 |
| M17 | CASA polarisation calibration and CASA-frame parallactic angle | 3 | 2,648 | 97 | b-copyleft, c-src | M | v0.7.0 | 16 |
| M18 | setjy manual flux and spectral models | 1 | 788 | 0 | c-src | S | v0.7.0 | 19 |
| M19 | statwt reweighting restated from casadocs | 2 | 732 | 0 | c-src | S | v0.9.0 | 18 |
| M20 | flagdata extend mode | 3 | 885 | 195 | b-copyleft, c-src | S | v0.9.0 | 17 |
| M21 | CARACal recipe, defaults and chain order | 5 | 7,452 | 370 | c-src | M | v0.7.0 | 20 |
| M22 | automatic reference antenna (WGS84, get_refant) | 1 | 268 | 20 | b-copyleft | S | v0.7.0 | 21 |
| M23 | sky-model formats (Tigger writer and readers) | 1 | 1,160 | 170 | b-copyleft | M | v0.9.0 | 23 |
| M24 | killMS and H5parm solution formats | 2 | 483 | 0 | c-src | S | v0.9.0 | 24 |
| M25 | EIDOS comparison control | 1 | 656 | 24 | b-copyleft | S | v0.9.0 | 27 |
| M26 | breizorro-style clean mask | 1 | 428 | 150 | b-copyleft | S | v0.7.0 | 25 |
| M27 | data facts: MeerKAT RFI lists, antenna positions, observatory table | 2 | 1,531 | 20 | d | S | v0.7.0 | 26 |
| M28 | oracle tools (not shipped) | 5 | 1,274 | 464 | b-copyleft, c-src, d | S | v0.9.0 | 28 |
| M29 | relicense step: MIT for the whole package | - | - | - | - | S | v0.8.0 | 29 |

Every b-copyleft, c-src and d row of `files.csv`, plus the class-d row of `spdx.csv` that has no register row,
is in exactly one unit (checked by script; leftover set empty). Mixed files have one home unit: `gemclean.rs`
(M10), `input.rs` and `correct.rs` (M9), `diag.rs` (M15, only its CASA SNR piece), `apply.rs` (M16),
`cal_pol.py` (M17), `cal_refant.py` (M22), `sky.py` (M23), `meerkat.py` (M27).

**Whole file or piece.** For 39 of the 68 files the derived share is under 10 % (`gemclean.rs` 65 of 3,148 lines,
`input.rs` 24 of 1,052, `apply.rs` 30 of 1,785, the c-src calibration and recipe files). Those units rewrite the
pieces named in the register's `piece` column, after an excision step (section 4, step 2), and restate the
c-src rules from public documents. The near-complete translations (`ms_write.rs`, `ism.rs`, `multifile.rs`,
`tiled.rs`, `wgridder.rs`, `grid.rs`, `weights.rs`, `multiscale.rs`) are rewritten whole. Owner decision 1.

## 3. b-permissive: notices only

Nine files translated from MIT or BSD upstreams; compatible with MIT, nothing to rewrite. Their notices stay in
the file and in THIRD-PARTY-NOTICES.txt after the relicence:

| File | Upstream | SPDX now |
| --- | --- | --- |
| `core/src/solve.rs`, `cal/delay.rs`, `cal/delay_offset.rs`, `cal/diag_dd.rs`, `flag_residual.rs` | QuartiCal 0.2.7, MIT | `MIT` |
| `core/src/sumthreshold.rs`, `python/rang/core_flag.py` (and the two static masks with `TRICOLOUR-LICENSE`) | Tricolour 0.2.1, BSD-3-Clause | `MIT AND BSD-3-Clause` |
| `core/src/predict.rs` | codex-africanus 0.4.4, BSD-3-Clause | `MIT AND BSD-3-Clause` |
| `core/src/blosc.rs` | c-blosc 1.21.6, BSD-3-Clause | `MIT AND BSD-3-Clause` |

Also permissive and kept: the fdlibm constants in `gpu/shader.rs` (SunPro), the two codex-africanus regexes in
`sky.py`, katdal's helpers in `meerkat.py` (BSD-3-Clause). The package's licence expression at the end is
therefore `MIT AND BSD-3-Clause AND SunPro` in SPDX terms, with the project's own licence MIT (owner decision 6).

## 4. Clean-room protocol

Stricter than the audit's section 4 (where the spec writer could read the source) and it supersedes it:
**nobody on the rewrite side reads the upstream source.**

| Role | Who | May read | Must not read |
| --- | --- | --- | --- |
| Coordinator | the coordinator session | everything needed to open and merge the unit | - |
| Spec author | a fresh agent session (or a person) that has not read this upstream or rang's port | public documents and papers (section 5 per unit), user documentation, `--help` output; black-box runs of the upstream tool and of rang's current GPL implementation (inputs and outputs only); rang's MIT code and call sites for the interface | upstream source (any version, any mirror, including source listings in doxygen pages); the unit's GPL files and their git history (`git log -p`, blame); the porting notes that record rules read in source (below); the register's `upstream_files`/`piece` columns beyond the function names |
| Spec reviewer | another session, not the implementer | the spec note | as the spec author |
| Implementer | a fresh session, never the spec author's upstream reader | the frozen spec note, rang's MIT code, the oracle scripts' pass/fail output; the unit's tests only after the code is written, and then only failing assertions (cal-select §7 step 3) | as the spec author, and also the documents' code samples beyond what the spec quotes |
| Similarity checker | a session that may read the upstream and is barred from later spec or implementer roles for it | upstream source and the rewrite | - |

Porting notes that record rules read in source, off-limits on the rewrite side (audit section 4 and the
register): `core-e-ms-reader.md`, `e3-table-writer.md`, `e4-table-create.md`, `e5-table-writer-rest.md`,
`e6-table-writer-final.md`, `df1-wgridder.md` (its kernel sections), `core-c-gridder.md`, `core-b-weighting.md`,
`c2a-gain.md` §1, `c2c-bandpass.md`, `c2d-fluxscale.md` §0.1, `g4-masks.md` and `g5-multiscale.md` §1, `g9-stokes.md`, `e2b-misses.md` 9.13-9.16, `apply-reweight.md` 2 and 7,
`dfio-formats.md`, `o-casa.md`, `breizorro-mask.md` (method sections), the unit's issue comments that quote
source, and **`mit-relicense-audit.md` sections 1 and 4** (they quote upstream expression: the `getSplit` loop
condition, `fillChanGapArray`'s variable names and comment, fluxscale's names). The register's `piece` column and
the unit issues name functions only and may be read. Their gate definitions, fixtures and tolerances may be read (they are behaviour); a spec author who needs
one gets it as an excerpt from the coordinator.

Steps per unit:
1. **Open.** The coordinator names the oracle fixtures, the gate (byte-identical or a written tolerance) and
   the sessions; nothing else from the old implementation is passed on.
2. **Excise** (piece units only). The coordinator or a third session replaces each derived piece by a stub (the
   signature, `todo!()`/`raise NotImplementedError`, and the behaviour in one line from the spec) on the unit's
   branch. The implementer starts from that commit and never sees the removed lines.
3. **Spec note** `research/mit-spec-<unit>.md`, committed before any implementation (frozen, as a proposal
   note): one rule per row with the public sentence it rests on and the document's URL and fetch date (the
   cal-select §7 table form); decisions where the documents are silent marked "own"; black-box observations with
   their inputs, outputs and the command that produced them; the interface. A spec reviewer checks it for
   copied expression.
4. **Implement** from the spec alone. New file header: `SPDX-License-Identifier: MIT`, "written clean-room
   from research/mit-spec-<unit>.md".
5. **Validate** against the oracles as black boxes: byte-identical outputs on fixtures where the unit's gate
   says so, otherwise the tolerance written in the spec note before the run. The current GPL implementation is
   kept until the gate passes (run as an oracle from a pinned commit or archive), then deleted.
6. **Similarity check** (after the gate): the checker compares the rewrite with the upstream (identifier
   overlap, shared 5-grams of tokens, control-flow alignment of the functions named in the register) and records
   the numbers in the spec note. Any shared non-trivial sequence goes back to a new implementer with that part
   re-specified.
7. **Provenance.** The register row becomes class `c`, upstream `-`, `piece` `-`, `decision` "rewritten
   clean-room <date>, research/mit-spec-<unit>.md"; the spdx.csv line `MIT`. Files with permissive pieces left
   (`diag.rs` QuartiCal, `meerkat.py` katdal, `sky.py` codex-africanus, `shader.rs` fdlibm) become b-permissive
   with `MIT` or `MIT AND <licence>` and keep their notices. The THIRD-PARTY-NOTICES entry goes
   when no derived code of that upstream is left. The spec note lists every document read and every URL
   fetched; the coordinator checks the implementer's transcript for upstream-source hosts before merging.

**c-src files: what "restate" means.** Their code is rang's own decomposition, but its author read the upstream
source, so it is not clean (the cal_select.py precedent). Assumed here, and in the S/M ratings: the coordinator
(step 2) marks the functions that encode an upstream rule or format; a fresh implementer rewrites those from the
spec note, one public sentence per rule; plumbing that encodes no upstream rule stays. The cheaper alternative,
keeping the code and adding a public sentence per rule without a rewrite, is for the expert to accept (owner
decision 1).

**Data-only items** (M3, M27, part of M18): facts are cited, not copied. A script regenerates each list or table
from primary public sources and records the source of every value; the old copy is used only to diff against.
Schema names, types and units are interface data; prose comments are rewritten or dropped (M3).

**Validation, unit by unit.** Not uniformly byte-identical:
- table writer (M1): exact read-back by casacore, python-casacore, casacure and CASA, not byte identity (the
  audit found no public document of the ISM bucket split, BucketCache slots or FilebufIO buffering). Owner
  decision 2;
- wgridder (M4): KernelDB re-derived; `test_kernel_table_is_ducc0s` removed by design; GeMClean outputs move
  within a written tolerance;
- calibration (M12-M17): the gain-hash gate and stage hashes stay byte-identical where the rule is unchanged,
  else rebaselined with the tolerance in the pull request;
- transcribed test references (`test_e0_refant_extend.py`, `test_cal_fluxscale.py`,
  `test_a3_casa_phase_weights.py`, `core_grid.kernel_reference`) are deleted or replaced by archive comparisons
  in the same unit as their kernel.

These are licence changes, not scientific claims: ordinary checks apply (AGENTS.md "Claims"), plus the spec
note frozen before the code.

**Training-data caveat.** The implementer is a language model that may have seen casacore, CASA, WSClean,
radler or ducc0 in training. Whether that counts as clean is a legal question this plan cannot settle (audit
section 7; cal-select §7). Mitigations: fresh sessions with no upstream access, a public sentence behind every
rule, step 6's similarity numbers, and the provenance record. Proposed: the owner decides whether to accept the
caveat, and a licensing expert (for example the Software Freedom Conservancy, or a FOSS-licensing lawyer)
reviews this protocol before the first L unit is implemented and the end state before M29. If the expert rejects
model implementers, the fallback is human implementers for the affected units, or audit route G for what is left.

**This session.** The plan's author read the register, the audit and the licence pages, and no upstream source
or GPL file. The audit quotes upstream expression for the ISM bucket split, `fillChanGapArray` and fluxscale, so
this session is not clean for M1 (ISM part), M13 and M14; for the other units it can serve as a spec author,
subject to the owner's view on the function names it has seen.

## 5. Per-unit detail

The audit supplied the upstream files, licences, gates and tolerances of M1, M4-M17, M20 and M23. Everything
else was added for this plan from memory and is unchecked: journal volumes and pages, the permissive alternatives
and their licences, and the gates or tolerances of M2 (10 % timing), M3, M18, M19 and M22-M27. The spec author
confirms each before the spec note is frozen; "to confirm by spec author" marks the least certain.

### M1 (#252). casacore table writer (SSM, ISM, MultiFile, tiled, table.dat, caltable write) (L, v0.8.0)

- **Files** (lines/derived, class): `core/src/ms_write.rs` (6,610/3,830, b-copyleft); `core/src/ism.rs` (2,173/2,100, b-copyleft); `core/src/multifile.rs` (796/600, b-copyleft); `core/src/tiled.rs` (263/230, b-copyleft); `core/src/ms_desc.rs` (469/0, c-src); `core/src/ms_create.rs` (884/0, c-src); `core/src/caltable.rs` (156/0, c-src).
- **Upstream and licence:** casacore 3.8.1 storage managers (SSMBase, SSMStringHandler, StManArrayFile, FilebufIO, BucketCache, TSMCube, IncrementalStMan, MultiFile, TiledStMan, SetupNewTable, ColumnSet); CASA NewCalTable write sequence. LGPL-2.0/2.1-or-later (AUI).
- **Public specifications:** AIPS++ Note 229 (MS v2 definition); casacore-notes (casacore.github.io/casacore-notes, e.g. the Table system and data-manager notes, to be listed by the spec author); casadocs MS and caltable pages; the bytes casacore writes, read as data from tables made by python-casacore/casacure (black box: write known values, diff the files). Not the casacore doxygen pages (they carry source listings).
- **Permissive alternative:** No permissive implementation of the casacore table format is known to this plan (spec author to survey and confirm licences). Alternative output formats already permissive: MSv4 via xradio/zarr (BSD/Apache).
- **Oracle and validation:** casacore 3.8.1 / python-casacore / casacure as black box; the current rang writer run as black box. Gate: every table read back exactly (all values, keywords, shapes) by python-casacore, casacure and CASA 6.7.6 on the e4/e5/e6 fixtures; byte identity with casacore's files (today 20 of 21 frozen cases) is a target, not a gate: the audit found no public document of the ISM bucket split, BucketCache slot history or FilebufIO buffering. Tests: test_core_ms_write.py, test_e4_table_create.py, test_e5_table_writer_rest.py, test_e6_table_writer_final.py, test_t1_casacure_oracle.py.
- **Depends on:** M2 (shared format spec), M3 (schema strings).
- **Note:** Owner decision: accept losing byte identity of the written files (exact read-back instead).

### M2 (#255). casacore table reader and AipsIO (L, v0.8.0)

- **Files** (lines/derived, class): `core/src/ms.rs` (2,430/0, c-src); `core/src/aipsio.rs` (815/0, c-src); `python/rang/formats/_aipsio.py` (285/0, c-src).
- **Upstream and licence:** casacore 3.8.1 table format sources (AipsIO.cc, TypeIO.cc, RecordDesc.cc, RecordRep.cc, storage-manager readers). LGPL-2.0-or-later. Class c-src: format, nothing transcribed.
- **Public specifications:** AIPS++ Note 229; casacore-notes; casadocs MS description; tables written by python-casacore/casacure with known content, read as bytes (black box). A format spec note written from these alone.
- **Permissive alternative:** Same as M1; MSv4 (xradio) for new data paths.
- **Oracle and validation:** Black box: python-casacore reads of the same tables. Gate: byte-identical arrays and keywords on every MS and caltable fixture in tests/data and the dev fixtures; reader timing on a small cut within 10 % of today.
- **Depends on:** none (first: its spec note is the base of M1).

### M3 (#257). MS v2 and NewCalTable schema strings (data) (S, v0.7.0)

- **Files** (lines/derived, class): `core/src/ms_schema.rs` (2,130/2,130, d).
- **Upstream and licence:** column names, comments and keywords from table.dat written by casacore 3.8.1 and CASA 6.7.6. LGPL-2.0-or-later (interface data, class d).
- **Public specifications:** AIPS++ Note 229 (column names, types, units, required keywords); casadocs caltable description; table.dat files produced by casacore read as data.
- **Permissive alternative:** Names, types and units are interface facts. Comment prose: regenerate from Note 229's own descriptions or leave empty.
- **Oracle and validation:** Gate: names, types, units, keywords identical; python-casacore, casacure and CASA open every created table; comment strings may differ (byte identity of table.dat given up) unless the owner/expert accepts them as interface data.
- **Depends on:** owner/expert decision on the interface-data argument.

### M4 (#259). ducc0 wgridder (exact gridder/degridder and kernel table) (L, v0.8.0)

- **Files** (lines/derived, class): `core/src/wgridder.rs` (4,837/3,550, b-copyleft).
- **Upstream and licence:** ducc0 0.42.0 (42ce8ab5) wgridder_impl.h, gridding_kernel.{h,cc} (KernelDB rows verbatim), gl_integrator.*. GPL-2.0-or-later, no BSD option (only fft.h is BSD-3-Clause OR GPL-2.0-or-later). Max-Planck-Society, M. Reinecke, A. M. W. Yau.
- **Public specifications:** Arras et al. 2021, A&A 646, A58 (wgridder); Barnett, Magland & af Klinteberg 2019, SIAM J. Sci. Comput. 41, C479 (ES kernel); Ye et al. 2022, MNRAS 510, 4110 (w-stacking accuracy); Gauss-Legendre quadrature (textbook). Kernel parameters (beta, e0 per support and oversampling) re-derived by optimising the published error criterion, not copied.
- **Permissive alternative:** FINUFFT (Apache-2.0) as a permissive reference for the ES kernel and spreading (licence to confirm by the spec author); ducc0's FFT part is BSD-3-Clause.
- **Oracle and validation:** ducc0 0.42.0 (pip) and the current wgridder.rs as black boxes. Gate: df1 criteria 1-3 (agreement with ducc0 to 1e-12-1e-14 of the peak at the same epsilon, adjointness <= 1e-12, thread-independent SHA256); df2a speed within a margin frozen in the unit's note (timing on a small cut). test_kernel_table_is_ducc0s is removed by design. Downstream GeMClean images: tolerance written per fixture (not byte-identical, kernel changes).
- **Depends on:** none; M7/M8 rebaseline after it.
- **Note:** Conflicts with #132 (porting more ducc0 code adds GPL lines): do #132 inside this rewrite or after it.

### M5 (#261). WSClean w-stacking gridder (CPU, WGSL shader, NumPy reference) (M, v0.9.0)

- **Files** (lines/derived, class): `core/src/grid.rs` (1,095/850, b-copyleft); `core/src/gpu/shader.rs` (313/180, b-copyleft); `python/rang/core_grid.py` (460/60, b-copyleft).
- **Upstream and licence:** WSClean 3.6-1 wstackinggridder.{cpp,h} ("GPL 3", no or-later), wsmsgridder.cpp, msgridderdata.h. GPL-3.0. A. R. Offringa, ASTRON. fdlibm constants in shader.rs (SunPro, permissive: keep the notice).
- **Public specifications:** Offringa et al. 2014, MNRAS 444, 606 (w-stacking); Jackson et al. 1991, IEEE TMI 10, 473 and Beatty et al. 2005, IEEE TMI 24, 799 (Kaiser-Bessel gridding); WSClean documentation (wsclean.readthedocs.io).
- **Permissive alternative:** Drop or move the path: it is a WSClean-matching replay/oracle path; the production gridder is M4.
- **Oracle and validation:** WSClean 3.7 and the current grid.rs as black boxes. Gate: dirty image and PSF within 6.1e-7 of the peak on the 15 core-c-gridder jobs (run -05 tolerance); GPU equals CPU within the X2 tolerance. core_grid.kernel_reference (a transcription) replaced by a reference from Jackson 1991 or deleted.
- **Depends on:** M6 (weights feed it).
- **Note:** Owner decision: rewrite or drop the w-stacking path.

### M6 (#263). imaging weights and tapers (natural, uniform, Briggs, rank filter) (M, v0.7.0)

- **Files** (lines/derived, class): `core/src/weights.rs` (764/560, b-copyleft); `python/rang/core_weights.py` (178/10, c-src).
- **Upstream and licence:** WSClean 3.6 structures/imageweights.*, 3.7 Set*Taper; schaapcommon reordering.cc; aocommon polarization.h, BandData. GPL-3.0 / GPL-3.0-or-later (ASTRON).
- **Public specifications:** Briggs 1995, PhD thesis (NMT), robust weighting; WSClean weighting and taper documentation; tapers (Gaussian, Tukey, edge) textbook; wavelength from frequency (c/nu).
- **Permissive alternative:** Paper-only algorithm; no library needed.
- **Oracle and validation:** WSClean 3.7 IMAGING_WEIGHT_SPECTRUM and the current weights.rs as black boxes. Gate: bit-identical IMAGING_WEIGHT_SPECTRUM on the 19 core-b-weighting runs and the g4 taper gates; GeMClean G2/G3 identity hashes unchanged.
- **Depends on:** none.

### M7 (#265). GeMClean multiscale CLEAN (L, v0.8.0)

- **Files** (lines/derived, class): `core/src/gemclean/multiscale.rs` (2,034/800, b-copyleft).
- **Upstream and licence:** radler 76fe4474 multiscale_algorithm.cc, subminor_loop.cc, multiscale_transforms.h (LGPL-3.0-only); WSClean 3.7 / 53e25d59 CalculateMsLimits (GPL-3.0).
- **Public specifications:** Cornwell 2008, IEEE J. Sel. Top. Signal Process. 2, 793 (multiscale CLEAN); Offringa & Smirnov 2017, MNRAS 471, 301 (WSClean multiscale, scale bias, sub-minor loops); WSClean multiscale documentation; WSClean 3.7 run as black box for scale choice and the shape function.
- **Permissive alternative:** Paper-only algorithm.
- **Oracle and validation:** WSClean 3.7 and the current multiscale.rs as black boxes. Gate: g5-multiscale gates B and C1 at their frozen tolerances; f32 bit-match of the shape function is not required (tolerance written in the unit's note); dropped-scale rule kept as own code.
- **Depends on:** M4 (gridder rebaseline), M8 (minor-loop interface).
- **Note:** radler decision of 2026-11-26 (rewrite later) is closed by this unit.

### M8 (#267). GeMClean auto-mask state machine and joined-channel/polarisation clean (M, v0.7.0)

- **Files** (lines/derived, class): `core/src/gemclean/mask.rs` (557/220, b-copyleft); `core/src/gemclean/joined.rs` (1,066/60, c-src).
- **Upstream and licence:** radler 76fe4474 radler.cc Perform, gain_calculations.h, generic_clean.cc, subminor_loop.cc, image_set.cc (LGPL-3.0-only); aocommon image.h MedianAndStdDevFromMAD (GPL-3.0).
- **Public specifications:** Offringa & Smirnov 2017 section 3 (auto-masking, joined deconvolution); WSClean documentation (auto-masking, -auto-mask-nmiter, joined channels and polarisations); MAD-to-sigma factor 1.4826 (standard statistics); black-box runs of WSClean 3.7 for the continued-loop gain.
- **Permissive alternative:** Paper-only algorithm.
- **Oracle and validation:** WSClean 3.7 and the current files as black boxes. Gate: g4-masks gates S and M; joined-channel runs within the g3/g6 tolerances; #36 behaviour kept.
- **Depends on:** none; defines the minor-loop interface M7 uses.

### M9 (#269). -pol parser and Stokes formation (M, v0.7.0)

- **Files** (lines/derived, class): `core/src/gemclean/stokes.rs` (542/165, b-copyleft); `core/src/gemclean/input.rs` (1,052/24, b-copyleft); `core/src/correct.rs` (507/10, c-src).
- **Upstream and licence:** aocommon aa4d6a47 polarization.h ParseList (GPL-3.0); radler image_set.h (LGPL-3.0-only); schaapcommon b553fd25 reordering.cc ExtractData, ExtractWeights, Stokes I rule (GPL-3.0-or-later).
- **Public specifications:** Hamaker, Bregman & Sault 1996, A&AS 117, 137 (Stokes relations); AIPS++ Note 229 Stokes enumeration; WSClean -pol and -join-polarizations documentation; black-box WSClean runs for the weight rule (min(4 w_XX, 4 w_YY)).
- **Permissive alternative:** Paper-only.
- **Oracle and validation:** Gate: g9-stokes C, D, E; G2/G3 identity hashes byte-identical; error messages own wording.
- **Depends on:** M6.
- **Note:** Only stokes_cell (input.rs, ~24 lines) and the Stokes I rule (correct.rs, ~10 lines) are derived in those two files: rewrite the pieces, not the files.

### M10 (#271). restoring-beam fit (S, v0.7.0)

- **Files** (lines/derived, class): `core/src/gemclean.rs` (3,148/65, b-copyleft).
- **Upstream and licence:** schaapcommon b553fd25 gaussianfitter.cc Fit2DGaussianCentred (GPL-3.0-or-later); WSClean 3.7 imageoperations.cpp FitBeamSize (GPL-3.0); radler Perform glue (c-src).
- **Public specifications:** Levenberg-Marquardt (More 1978, Lecture Notes in Math. 630); elliptical Gaussian fit to the PSF main lobe (textbook); WSClean beam-fitting documentation; black-box WSClean BMAJ/BMIN/BPA on fixtures.
- **Permissive alternative:** Paper-only.
- **Oracle and validation:** Gate: g7-defaults gate B (1e-3 relative in BMAJ/BMIN, 0.1 deg in BPA) against WSClean 3.7.
- **Depends on:** none.
- **Note:** Only ~65 b-copyleft + ~150 c-src lines of 3,148; the rest of gemclean.rs is own.

### M11 (#273). GeMClean WSClean conventions (CLI, predict, spectral fit, model rows) restated (M, v0.7.0)

- **Files** (lines/derived, class): `core/src/gemclean/cli.rs` (4,208/300, c-src); `core/src/gemclean/predict.rs` (615/50, c-src); `core/src/gemclean/spectral.rs` (362/40, c-src); `python/rang/core_model.py` (222/15, c-src).
- **Upstream and licence:** WSClean 3.6/3.7 commandline.cpp, wsclean.cpp, settings.cpp, msprovider.cpp FillModelColumn behaviour (GPL-3.0); schaapcommon spectralfitter.cc conventions (GPL-3.0-or-later). Class c-src.
- **Public specifications:** WSClean documentation and wsclean -help output (interface: option names and defaults); WSClean spectral-fitting docs (-fit-spectral-pol, -fit-spectral-log-pol); black-box WSClean runs.
- **Permissive alternative:** Option names are interface; help text is already own wording.
- **Oracle and validation:** Gate: CLI tests and docs/cli.md unchanged in meaning; g3/g6 predict and spectral gates at their tolerances; MODEL_DATA byte-identical on the predict fixtures.
- **Depends on:** M9.
- **Note:** Restatement: the spec note lists each convention with its doc sentence; one shared error phrase (cli.rs:383) reworded.

### M12 (#275). CASA reference-antenna and solve constraints (flex/strict refant, minblperant, minsnr) (S, v0.7.0)

- **Files** (lines/derived, class): `core/src/cal/reference.rs` (368/185, b-copyleft).
- **Upstream and licence:** casa6 9269a52 SolvableVisCal.cc applyRefAnt, verifyConstraints. LGPL-2.0-or-later (AUI).
- **Public specifications:** casadocs gaincal and bandpass task pages (refant, refantmode, minblperant, minsnr); casadocs 'Synthesis Calibration' chapter; black-box CASA 6.7.6 probes (as V8b did).
- **Permissive alternative:** QuartiCal referencing (MIT) already in the core.
- **Oracle and validation:** CASA 6.7.6 and the current reference.rs as black boxes. Gate: c2a class B (products within 4e-6); test_cal_gain.py, test_c2e_calibrate.py; tools/gain_hash_gate.py byte-identical, or a rebaseline with the tolerance written in the pull request.
- **Depends on:** none.

### M13 (#277). CASA bandpass rules and fillgaps (S, v0.7.0)

- **Files** (lines/derived, class): `core/src/cal/bandpass.rs` (163/90, b-copyleft); `python/rang/cal_bandpass.py` (338/0, c-src).
- **Upstream and licence:** casa6 9269a52 StandardVisCal.cc BJones::fillChanGapArray (b), Calibrater::genericGatherAndSolve rules (c-src). LGPL-2.0-or-later.
- **Public specifications:** casadocs bandpass task page (fillgaps: linear interpolation of amplitude and phase; solnorm, bandtype B); CASA probes.
- **Permissive alternative:** Paper-only.
- **Oracle and validation:** Gate: c2c part 2 (8 of 8 exact) against CASA 6.7.6; gain-hash gate.
- **Depends on:** M12.

### M14 (#279). CASA fluxscale (secondary flux bootstrap and spectral fit) (M, v0.9.0)

- **Files** (lines/derived, class): `core/src/cal/fluxscale.rs` (623/350, b-copyleft); `python/rang/cal_fluxscale.py` (441/0, c-src); `tests/test_cal_fluxscale.py` (218/56, c-src).
- **Upstream and licence:** casa6 9269a52 / 6.7.6.14 SolvableVisCal.cc fluxscale, Calibrater::fluxscale; casacore 3.7.1 LSQFit.cc, median. LGPL-2.0-or-later / GPL-2.0-or-later.
- **Public specifications:** casadocs fluxscale task page; weighted least squares in log S - log nu (textbook); CASA quirks (median rule above 100 values) from black-box probes.
- **Permissive alternative:** Paper-only.
- **Oracle and validation:** CASA 6.7.6 as black box. Gate: c2d (bit-identical on 10 of 12, fluxd within 3.9e-4). tests/test_cal_fluxscale.py (CASA rules in NumPy) replaced by CASA archive comparisons.
- **Depends on:** M12.

### M15 (#281). CASA gain and delay solve rules (solint, combine, SNR, K) (M, v0.7.0)

- **Files** (lines/derived, class): `python/rang/cal_gain.py` (1,355/0, c-src); `python/rang/cal_delay.py` (625/0, c-src); `core/src/cal/diag.rs` (1,296/80, c-src); `tests/test_a3_casa_phase_weights.py` (274/27, c-src).
- **Upstream and licence:** casa6 VisEquation collapse2, divideCorrByModel, SolveDataBuffer enforceAPonData, KJones.cc, Calibrater.cc, VisCalSolver2 formSolveSNR. LGPL-2.0-or-later. Class c-src (diag.rs: QuartiCal kernels MIT, only the SNR piece is CASA).
- **Public specifications:** casadocs gaincal and solve-parameters pages (solint, combine, uvrange, refant, minsnr, gaintype K/G/T); casadocs 'Synthesis Calibration'; CASA probes.
- **Permissive alternative:** QuartiCal (MIT) semantics for the solver core, already used.
- **Oracle and validation:** Gate: c2a/c2e and c6w at their frozen tolerances; gain-hash gate byte-identical or rebaselined with a written tolerance; test_a3_casa_phase_weights.py transcription replaced by archive comparisons.
- **Depends on:** M12.
- **Note:** Mostly restatement (derived ~80 lines).

### M16 (#283). CASA apply and caltable interpolation (M, v0.7.0)

- **Files** (lines/derived, class): `core/src/cal/apply.rs` (1,785/30, b-copyleft); `python/rang/applycal.py` (786/0, c-src); `python/rang/formats/caltable.py` (493/0, c-src).
- **Upstream and licence:** casa6 RIorAParray trackPhase (b), Jones.cc, VisCal.cc, CTPatchedInterp.cc, CTTimeInterp1.cc, Calibrater.cc, VisJones::updateWt2, calcWtScale; casacore Interpolate1D. LGPL-2.0-or-later / GPL-2.0-or-later.
- **Public specifications:** casadocs applycal task page (interp modes, spwmap, calwt); casadocs 'Synthesis Calibration' (apply, weight calibration); CASA probes.
- **Permissive alternative:** Paper-only.
- **Oracle and validation:** Gate: c4a/c4b class C and c6 tolerances against CASA 6.7.6; CORRECTED_DATA byte-identical on the apply fixtures where today's are.
- **Depends on:** M12.
- **Note:** tools/oracles/w3b/angles_memory.py (copy of an old applycal function) is dropped with this unit (M28).

### M17 (#285). CASA polarisation calibration (KCROSS, Df, Xf) and CASA-frame parallactic angle (M, v0.7.0)

- **Files** (lines/derived, class): `core/src/cal/crosshand.rs` (454/27, b-copyleft); `core/src/cal/leakage.rs` (626/0, c-src); `python/rang/cal_pol.py` (1,568/70, b-copyleft).
- **Upstream and licence:** casa6 KJones.cc DelayFFT::searchPeak (b fragment), KcrossJones, XJones, DJones guessPar, VisEquation (c-src); casacore measures MCDirection.cc, MeasMath.cc, MeasTable.cc, MSDerivedValues.cc (parallactic_angle_casa, b). LGPL-2.0-or-later.
- **Public specifications:** casadocs polcal task page and the polarisation calibration chapter; Hamaker, Bregman & Sault 1996; IERS Conventions 2010 (Petit & Luzum, IERS TN 36) and the casacore measures notes (casacore-notes) for the APP->TOPO->HADEC route; astropy (BSD-3-Clause) as permissive frame reference.
- **Permissive alternative:** Frame 'rang' (astropy, BSD) already exists (~7e-6 rad from CASA).
- **Oracle and validation:** Gate: tests/data/pa_casacore.json within 2e-7 rad (e2b 9.13-9.16); c4/c5 polcal tolerances against CASA 6.7.6.
- **Depends on:** M12, M16.

### M18 (#287). setjy manual flux and spectral models (S, v0.7.0)

- **Files** (lines/derived, class): `python/rang/calmodels.py` (788/0, c-src).
- **Upstream and licence:** CASA Imager.cc sjy_setmanualflux (GPL-2.0-or-later); casacore SpectralIndex, SkyCompRep, Flux, Polynomial (LGPL-2.0-or-later); CARACal nrao_xcal.yml values. Class c-src.
- **Public specifications:** Perley & Butler 2013, ApJS 204, 19 and 2017, ApJS 230, 7 (flux scales, coefficients are published facts); casadocs setjy task page (manual mode, spix, reffreq); Reynolds 1994 (PKS B1934-638 model, as used by CARACal; to confirm by spec author).
- **Permissive alternative:** Published coefficients; no code needed.
- **Oracle and validation:** Gate: model visibilities byte-identical on the setjy fixtures; CASA 6.7.6 setjy within the c2 tolerances.
- **Depends on:** none.

### M19 (#288). statwt reweighting restated from casadocs (S, v0.9.0)

- **Files** (lines/derived, class): `core/src/reweight.rs` (335/0, c-src); `python/rang/reweight.py` (397/0, c-src).
- **Upstream and licence:** casa6 master StatWtVarianceAndWeightCalculator::computeVariance, StatWtTVI::weight (read 2026-11-21). LGPL-2.0-or-later. Class c-src.
- **Public specifications:** casadocs statwt task page (classic variance (v_r + v_i)/2, divisor N, WEIGHT as median of WEIGHT_SPECTRUM).
- **Permissive alternative:** The register estimates ~0 derived lines: restatement only.
- **Oracle and validation:** Gate: WEIGHT and WEIGHT_SPECTRUM byte-identical on the apply-reweight fixtures.
- **Depends on:** none.

### M20 (#290). flagdata extend mode (S, v0.9.0)

- **Files** (lines/derived, class): `core/src/flag_extend.rs` (345/125, b-copyleft); `python/rang/flag_extend.py` (247/30, c-src); `tests/test_e0_refant_extend.py` (293/40, b-copyleft).
- **Upstream and licence:** casa6 9269a52 FlagAgentExtension.cc computeAntennaPairFlags (LGPL-2.1-or-later, AUI and ESO); casacore MSIter, BaseTabIter; CASA FlagDataHandler, FlagMSHandler.
- **Public specifications:** casadocs flagdata task page (mode='extend', extendpols, growtime, growfreq, growaround, flagnearfreq, flagneartime; ntime/combinescans); CASA 6.7.6 probes as V8b did.
- **Permissive alternative:** Paper-only.
- **Oracle and validation:** Gate: e0 gate 2 (FLAG bit-identical to CASA 6.7.6.14); the casa_cube transcription in test_e0_refant_extend.py replaced by CASA archive comparisons.
- **Depends on:** none.

### M21 (#292). CARACal recipe, defaults and chain order restated (M, v0.7.0)

- **Files** (lines/derived, class): `python/rang/core_pipeline.py` (3,403/310, c-src); `python/rang/core_config.py` (2,371/60, c-src); `python/rang/cal_chain.py` (825/0, c-src); `python/rang/cal_apply.py` (395/0, c-src); `python/rang/cal_selfcal.py` (458/0, c-src).
- **Upstream and licence:** CARACal 8f7bb363 crosscal, polcal and selfcal workers, schema defaults, interpolation table. GPL-2.0 (only/or-later unstated). Class c-src.
- **Public specifications:** caracal.readthedocs.io (worker and parameter reference, defaults); CARACal configuration files as user inputs (interface); published CARACal paper (Jozsa et al. 2020, ASCL/ADASS; to confirm by spec author); black-box CARACal runs already archived.
- **Permissive alternative:** Recipe order and defaults are facts of a published workflow; keep rang's own decomposition.
- **Oracle and validation:** Gate: c2e, c5, c6w chain tolerances against CARACal as shipped; core_config parse of every config in tests/data and recipes/ byte-identical; stage hashes unchanged.
- **Depends on:** M15, M16.
- **Note:** Large files, small derived share (~690 lines): rewrite the pieces named in files.csv, then reclassify.

### M22 (#294). automatic reference antenna (WGS84 and CARACal get_refant) (S, v0.7.0)

- **Files** (lines/derived, class): `python/rang/cal_refant.py` (268/20, b-copyleft).
- **Upstream and licence:** msutils 1.2.0 wgs84_to_ecef (GPL-2.0-or-later up to 3.0.0); CARACal 8f7bb363 get_refant (c-src, GPL-2.0).
- **Public specifications:** NGA TR8350.2 (WGS84 definition, geodetic to ECEF); caracal.readthedocs.io refant: auto description; black-box CARACal choices on archived runs.
- **Permissive alternative:** msutils is Apache-2.0 from 3.1.0 (licence to confirm on the 3.1.0 release): a permissive reference exists.
- **Oracle and validation:** Gate: refant tests pick the same antenna as CARACal on every fixture; ECEF within 1e-9 m relative.
- **Depends on:** none.

### M23 (#296). sky-model formats (Tigger lsm.html writer; Tigger, Crystalball, DDFacet, killMS readers) (M, v0.9.0)

- **Files** (lines/derived, class): `python/rang/formats/sky.py` (1,160/170, b-copyleft).
- **Upstream and licence:** Tigger ModelClasses.renderAttrMarkup, ModelHTML.save (GPL-2.0-or-later); readers c-src from Tigger, Crystalball 0.4.3, DDFacet 1.0, killMS 3.3.0 (GPL-2.0); two codex-africanus regexes (BSD-3-Clause: keep with notice).
- **Public specifications:** Sample model files (formats as data); WSClean component-list documentation; LOFAR makesourcedb/BBS sky-model format documentation; Tigger run as black box (read our files, write its own).
- **Permissive alternative:** Drop the lsm.html writer and the Crystalball/DDFacet/killMS readers if not needed (owner decision 6 of the audit).
- **Oracle and validation:** Gate: round trip of every sky fixture; Tigger reads rang's lsm.html with the same components; readers give identical component tables on the fixtures.
- **Depends on:** none.

### M24 (#298). killMS and H5parm solution formats (S, v0.9.0)

- **Files** (lines/derived, class): `python/rang/formats/killms.py` (190/0, c-src); `python/rang/formats/h5parm.py` (293/0, c-src).
- **Upstream and licence:** killMS 3.3.0 kMS.py, MergeSols.py field list (GPL-2.0); losoto 2.7.1 H5parm layout (GPL-3.0-or-later). Class c-src.
- **Public specifications:** de Gasperin et al. 2019, A&A 622, A5 (LoSoTo, H5parm layout); LoSoTo documentation; solution files read as data (h5py dump); killMS files as data.
- **Permissive alternative:** h5py (BSD-3-Clause) for I/O.
- **Oracle and validation:** Gate: round trip and losoto/killMS read-back of files rang writes; arrays identical on the dfio fixtures.
- **Depends on:** none.

### M25 (#300). EIDOS comparison control in beam_holography.py (S, v0.9.0)

- **Files** (lines/derived, class): `python/rang/beam_holography.py` (656/24, b-copyleft).
- **Upstream and licence:** EIDOS 1.1.2 recon_par (_reconstruct). GPL-3.0.
- **Public specifications:** Asad et al. 2021, MNRAS 502, 2970 (EIDOS, Zernike reconstruction); Zernike polynomials (textbook).
- **Permissive alternative:** Drop the control (it compares, users do not need it); also drop eidos from the beam extra.
- **Oracle and validation:** Gate: if rewritten, reconstructed beams within 1e-6 of EIDOS on the holography fixtures; if dropped, the comparison test removed.
- **Depends on:** none.
- **Note:** Recommended: drop.

### M26 (#302). breizorro-style clean mask (S, v0.7.0)

- **Files** (lines/derived, class): `python/rang/mask.py` (428/150, b-copyleft).
- **Upstream and licence:** breizorro 0.2.0 breizorro.py make_noise_map and the mask steps (GPL-3.0, metadata 'GNU GPL v3'); noise map named after DDFacet MakeMask.py.
- **Public specifications:** breizorro README and --help (behaviour); running-minimum / median-absolute-deviation noise maps (standard image statistics); binary morphology (scipy.ndimage docs, BSD); black-box breizorro runs.
- **Permissive alternative:** scipy.ndimage (BSD-3-Clause) for filters and morphology.
- **Oracle and validation:** Gate: masks identical to breizorro 0.2.0 on the breizorro-mask fixtures (research/breizorro-mask.md), or a written pixel tolerance.
- **Depends on:** none.

### M27 (#304). data facts: MeerKAT RFI lists, antenna positions, observatory table (S, v0.7.0)

- **Files** (lines/derived, class): `python/rang/meerkat.py` (722/20, d); `docs/_extra/interferometer/index.html` (d, no register row).
- **Upstream and licence:** oxkat 421d14c5 config.py L-band RFI lists (GPL-3.0, citing the SARAO MeerKAT Cookbook); simms ad6d0a4a meerkat.itrf.txt and kat7/vla-c/wsrt (GPL-2.0-only); casacore-data 20250826 observatories (licence not checked). meerkat.py's katdal helpers are BSD-3-Clause (keep the notice).
- **Public specifications:** Frequency allocations of the emitters (ITU Radio Regulations; GNSS interface documents for GPS/GLONASS/Galileo/BeiDou; ADS-B 1090 MHz; GSM/LTE bands), MeerKAT RFI measurements in the literature (spec author to cite); SARAO-published MeerKAT antenna positions (source and licence to confirm); observatory positions from each observatory's own publication or astropy's site registry (licence to confirm).
- **Permissive alternative:** Regenerate each list and table from primary sources by a script that records where every number comes from.
- **Oracle and validation:** Gate: each regenerated list compared with the old one, differences listed and justified; flagging stage hashes on the fixtures unchanged or rebaselined with a note; positions within 1 mm of the old file.
- **Depends on:** none.
- **Note:** Also covers python/rang/data/meerkat.itrf.txt, data/meerkat.itrf.txt (include_str! in gemclean/sim.rs), data/kat7|vla-c|wsrt.itrf.txt, python/rang/data/casacore_observatories.json (no register row: data).

### M28 (#306). oracle tools transcribing AOFlagger, Tricolour, CARACal, applycal (S, v0.9.0)

- **Files** (lines/derived, class): `tools/oracles/aoflagger/st_bridge.py` (341/150, b-copyleft); `tools/oracles/aoflagger/posthoc/s1_values.py` (98/40, b-copyleft); `tools/oracles/aoflagger/tricolour_dump.py` (330/130, d); `tools/oracles/casa/crosscal.py` (391/120, c-src); `tools/oracles/w3b/angles_memory.py` (114/24, c-src).
- **Upstream and licence:** AOFlagger 3.5 SumThresholdMissing (GPL-3.0); Tricolour 0.2.1 (BSD-3-Clause); CARACal 8f7bb363 crosscal_worker calls (GPL-2.0); an old copy of applycal._field_angles (c-src).
- **Public specifications:** Not shipped in the package. Options: keep as GPL-marked repository tools (their SPDX lines stay), replace with calls to the upstream binaries as black boxes, or delete when their campaigns are closed.
- **Permissive alternative:** Call AOFlagger/CARACal themselves instead of transcriptions.
- **Oracle and validation:** Gate: the campaigns they serve are closed or reproduce from the replacements.
- **Depends on:** M16 (angles_memory).
- **Note:** Not needed for an MIT package; needed for an MIT repository.

## 6. Order

By risk (b-copyleft before c-src before d) and value (the paths every run takes), within dependencies. The
"Order" column of section 2 is the start order; units in the same wave run in parallel sessions.

| Wave | Units | Why first |
| --- | --- | --- |
| 1 | M2 reader spec, then M1 writer and M3 schema; M4 wgridder; M6 weights; M9 Stokes | Every run reads and writes an MS; every image goes through the wgridder, the weights and the Stokes formation. Largest derived share (M1 6,760, M4 3,550). M2's format spec is the base of M1 |
| 2 | M8 auto-mask and joined clean, M7 multiscale, M10 beam fit, M5 w-stacking (or drop) | GeMClean's deconvolution; M8 defines the minor-loop interface, M7 rebaselines after M4. The radler parts make the wheel GPL-3.0-only |
| 3 | M12 refant, then M13, M14, M15, M16, M17; M20, M19, M18 | CASA calibration kernels; M12's constraint rules are used by all solves |
| 4 | M21 CARACal recipe, M22 auto refant, M11 GeMClean conventions | c-src restatements (rules, defaults, CLI); low derived share |
| 5 | M23, M24, M26, M27, M25, M28 | Formats, masks, data facts, comparison controls, oracle tools |
| 6 | M29 | After every other unit |

Dependencies (from the units): M1 after M2's spec and with M3; M5 after M6; M7 after M4 and M8; M9 after
M6; M11 after M9; M13-M17 after M12; M17 after M16; M21 after M15 and M16; M28's `angles_memory.py` with M16;
M29 after all. Issue #132 (port the ducc0 wgridder updates WSClean 3.8 ships) would add GPL-derived lines: it is
done inside M4 or after it, from a public description, not as a port.

**New work meanwhile.** The 2026-11-17 rule stands and tightens: no new code derived from GPL or LGPL source.
A change to a file under rewrite goes into the old file only if it is a bug fix the rewrite's spec then records
as behaviour.

## 7. Licences meanwhile, and the end state

**Meanwhile.** Each unit's files become `MIT` (class c) at merge. Files not yet rewritten keep their GPL lines.
The distributed package (wheels, sdist, `rang._core`) stays **GPL-3.0-only** until M29: radler's LGPL-3.0-only
and WSClean's "GPL version 3" parts keep it there until M5-M11 have landed, and the remaining "GPL v3"/"GPL-2.0"
upstreams with unstated versions (EIDOS, breizorro, CARACal, killMS) make an intermediate GPL-3.0-or-later step
not worth the bookkeeping. v0.7.0 (and v0.8.0 if released before M29) ship under GPL-3.0-only; earlier
releases stay under the licence they were released with.

**End state (M29).**
- `LICENSE` the MIT text (today in `LICENSES/MIT.txt`); `pyproject.toml` `license`, `core/Cargo.toml`,
  `core/py/Cargo.toml`, root `Cargo.toml` `MIT` (with the permissive notices of section 3, owner decision 6);
- audit re-run: `classify.py` with no b-copyleft, c-src or d row among shipped files; `files.csv` rows of every
  rewritten file class c with their spec note; `spdx.csv` regenerated by `spdx.py`, its `HELD` list empty for
  shipped files; `tests/test_spdx_headers.py` changed to refuse any GPL term in a shipped file;
- `docs/licence.md` rewritten (one licence, the permissive notices, the oracle tools); `THIRD-PARTY-NOTICES.txt`
  keeps QuartiCal, Tricolour, codex-africanus, katdal, c-blosc, fdlibm and drops every GPL/LGPL entry;
  `CONTRIBUTING.md` (inbound MIT), README, `CITATION.cff`;
- the files with no SPDX line (notebooks, examples, docs) stamped `MIT`;
- repository-only GPL copies marked or removed: `research/results/` CARACal strategy YAMLs (with
  `CARACAL-LICENSE.txt`), `data/kat7|vla-c|wsrt.itrf.txt`, and whatever M28 keeps;
- the expert's review recorded in this note before the push.

## 8. Issues

Label `licence: mit-rewrite` (new), `kind: correctness`, and `area: io`, `area: imaging`, `area: calibration`,
`area: flagging`, `area: selfcal` or `area: infrastructure` per unit. Bodies follow the improvement-backlog form
(files, lines, upstream and licence, public specifications, oracle and validation, effort, dependencies, "Source:
research/mit-rewrite-plan.md"). Titles start "MIT M<n>:". Overlap check against all issues on 2026-12-09
(before and after the backlog filed alongside, #240-#359): no duplicates. Not duplicates but touching units:
- would port GPL code: #132 (ducc0 wgridder updates; M4) and #268 (read Dysco-compressed columns; Dysco's
  licence to confirm, GPL as far as this plan knows): write it from the Dysco paper (Offringa 2016, A&A 595, A99)
  under the section 4 protocol, or after M2;
- change files under rewrite: #242, #243, #270 (reader, M2) and #246-#249 (writer, M1). Own code, not derived,
  but done in the old file it is lost at the rewrite: do them inside M1/M2 or after.

Tracking issue: **#326** "MIT: rewrite every non-MIT part" (v0.8.0, with checkboxes per wave).

| Unit | Issue | Labels (besides `licence: mit-rewrite`, `kind: correctness`) | Milestone |
| --- | --- | --- | --- |
| M1 | #252 | `area: io` | v0.8.0 |
| M2 | #255 | `area: io` | v0.8.0 |
| M3 | #257 | `area: io` | v0.7.0 |
| M4 | #259 | `area: imaging` | v0.8.0 |
| M5 | #261 | `area: imaging` | v0.9.0 |
| M6 | #263 | `area: imaging` | v0.7.0 |
| M7 | #265 | `area: imaging` | v0.8.0 |
| M8 | #267 | `area: imaging` | v0.7.0 |
| M9 | #269 | `area: imaging` | v0.7.0 |
| M10 | #271 | `area: imaging` | v0.7.0 |
| M11 | #273 | `area: imaging` | v0.7.0 |
| M12 | #275 | `area: calibration` | v0.7.0 |
| M13 | #277 | `area: calibration` | v0.7.0 |
| M14 | #279 | `area: calibration` | v0.9.0 |
| M15 | #281 | `area: calibration` | v0.7.0 |
| M16 | #283 | `area: calibration` | v0.7.0 |
| M17 | #285 | `area: calibration` | v0.7.0 |
| M18 | #287 | `area: calibration` | v0.7.0 |
| M19 | #288 | `area: calibration` | v0.9.0 |
| M20 | #290 | `area: flagging` | v0.9.0 |
| M21 | #292 | `area: calibration` | v0.7.0 |
| M22 | #294 | `area: calibration` | v0.7.0 |
| M23 | #296 | `area: io` | v0.9.0 |
| M24 | #298 | `area: io` | v0.9.0 |
| M25 | #300 | `area: imaging` | v0.9.0 |
| M26 | #302 | `area: selfcal` | v0.7.0 |
| M27 | #304 | `area: infrastructure` | v0.7.0 |
| M28 | #306 | `area: infrastructure` | v0.9.0 |
| M29 | #308 | `area: infrastructure` | v0.8.0 |

## 9. Owner decisions

**2026-12-21, replaces decision 5 below and adds to the unit gates:** the rewrite is its own track (milestone
"MIT rewrite"), tied to no release. A unit is bit-equal with the current code where it can be; where it cannot, it has
a written tolerance well below the image noise and a stated cause for the difference; tables read back exactly
(decision 2 stands); no unit is slower on nash ([roadmap.md](roadmap.md)). The release named in each heading of
section 5 is history.

1. **Whole files or pieces.** Rewrite only the derived pieces and the rule-bearing c-src functions (about
   18,200 derived lines plus the c-src rules, excision step), or rewrite all 68 files (66,000 lines).
   Recommended: pieces for the 39 files under 10 % derived, whole files for the near-complete translations.
   For c-src code: rewrite the rule-bearing functions (assumed in the ratings), or keep them with a public
   sentence per rule if the expert accepts that.
2. **Byte identity of written tables.** Accept exact read-back by casacore, python-casacore, casacure and CASA
   instead of byte identity (M1, M3).
3. **Training-data caveat and legal review.** Accept language-model implementers under section 4's
   mitigations, and choose the expert (for example the Software Freedom Conservancy) and when: recommended before
   the first L unit is implemented and again before M29.
4. **Drops instead of rewrites.** The EIDOS control (M25, recommended drop, and eidos out of the `beam` extra),
   the w-stacking path (M5), the lsm.html writer and the Crystalball/DDFacet/killMS readers (M23), the oracle tools
   (M28: keep as GPL-marked repository tools, or drop).
5. **Milestones.** S/M on v0.7.0, L on v0.8.0, as asked; this competes with v0.7.0's CARACal-replacement goal.
   The owner can move units or make the whole set v0.8.0.
6. **"MIT" with permissive notices.** The end state keeps BSD-3-Clause and SunPro notices (section 3); the
   package expression is `MIT AND BSD-3-Clause AND SunPro`. Accept, or rewrite those too (not planned).
7. **Fallbacks.** If a rewrite misses its gate or the expert rejects the protocol: audit routes P (ducc0,
   ASTRON permission), L or G, each only on the owner's word. No request is drafted; nothing to AUI/NRAO.

### Decided 2026-12-09 (owner: "follow your recommendations")

1. **Pieces, not whole files.** Rewrite only the derived pieces and the rule-bearing c-src functions,
   not all 68 files (about 18,200 derived lines plus the c-src rules).
2. **Read-back, not bytes.** Written tables are accepted on exact read-back by casacore,
   python-casacore, casacure and CASA where byte identity is impossible (M1, M3).
3. **Training-data caveat and review.** The caveat is stated (section 4); a licensing expert reviews
   the protocol before the first L unit is implemented and again before M29. The coordinator asks the
   owner before contacting anyone; no one has been contacted.
4. **Drop rather than rewrite** the items listed in decision 4: the EIDOS control (M25, with eidos out
   of the `beam` extra), the w-stacking path (M5), the lsm.html writer and the Crystalball, DDFacet and
   killMS readers (M23; the Tigger reader is still rewritten), the oracle tools (M28). For M28 the
   coordinator's reading: not rewritten, kept as GPL-marked repository tools while the v0.7.0 CARACal
   and Tricolour comparisons need them, deleted when those campaigns close (section 5, M28 options).
5. **Milestones.** The CARACal goal of v0.7.0 comes first; the L units run in parallel at lower
   priority. M1, M2, M4, M7 and the switch M29 stay on v0.8.0. S/M units that a kept v0.7.0 issue edits
   (the clean-room rule allows only bug fixes in a file under rewrite), or that a kept unit depends on,
   stay on v0.7.0: M3, M6, M8, M9, M10, M11, M12, M13, M15, M16, M17, M18, M21, M22, M26, M27. The rest
   moved to v0.9.0: M5, M14, M19, M20, M23, M24, M25, M28. **Open:** M29 comes after every unit, so
   either the v0.9.0 units land before v0.8.0 ships or M29 moves to v0.9.0; nothing was moved (owner).
6. **End state** MIT plus the kept BSD-3-Clause and SunPro notices (`MIT AND BSD-3-Clause AND SunPro`).
7. Fallbacks unchanged: only on the owner's word.

## 10. For the coordinator

- Done: this note; 29 unit issues #252-#308 and the tracking issue #326 (section 8); label `licence: mit-rewrite`.
- [results/mit-relicense-audit/units.py](results/mit-relicense-audit/units.py) holds the units and checks
  that every non-MIT register row is in exactly one; section 2's table is its output against `bba1b14d`.
- Owner decisions 1-6 taken 2026-12-09 (section 9); the expert's review is still to arrange (ask the
  owner first). Next: wave 1: M2's spec note by a fresh session under section 4, M4's spec note in
  parallel.
- Every brief for a unit carries section 4's "must not read" list and "after every push read CI
  (`gh run list --branch <branch> -L 3`) and fix red runs".
