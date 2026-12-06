# Proposal: provenance-checked numbers in research notes

Status: **proposed, 2026-11-11 (digest [2026-11-11](../digests/2026-11-11.md), rank 5);
DRAFT protocol added 2026-12-05 (last section), not frozen.
Frozen and measured 2026-12-05 in [provenance-check.md](../provenance-check.md):
not useful (held-out recall 11 of 41, 2.6 false alarms per note). Process tooling
for agent work; no science or novelty claim.**

## Hypothesis

A checker that requires each number on a note's result lines (the
"implemented, measured" summary and the gate tables) to cite a receipt
(`python/rang/core_receipts.py`), a result archive under `research/results/`
or a named run path, and that re-reads the cited value, catches number
errors in agent-written notes that the current review misses, at a few
seconds per note.

Sources: Zhou 2026 ([arXiv:2611.05251](https://arxiv.org/abs/2611.05251)):
agents fabricate or misreport numbers under task pressure; enforced provenance
as the remedy. Wang et al. 2026 ([arXiv:2609.35900](https://arxiv.org/abs/2609.35900)):
reproduction fails on unstated choices. Inguglia 2026
([arXiv:2605.28916](https://arxiv.org/abs/2605.28916)): auditability of coding
agents.

## Oracle and data

- **Audit set:** 10 merged notes chosen at random (seeded) from those with a
  result archive, e.g. [g7-defaults.md](../g7-defaults.md),
  [c5b-selfcal-masks.md](../c5b-selfcal-masks.md), [f3-flagger.md](../f3-flagger.md).
- **Oracle:** a manual audit of the same notes' result lines against their
  archives, done blind to the checker's output, before the checker is run.

## Tolerance to freeze (proposed)

- **Useful:** the checker finds every mismatch the manual audit finds (recall
  1.0 on the audit set) with ≤ 1 false alarm per note, in ≤ 10 s per note.
- **Not useful:** recall < 1.0, or the citation format adds more than about 10 %
  to a note's length (measured on the audit set).
- Either way, the audit's mismatch count is recorded as a measure of how often
  notes carry wrong numbers.

## Expected cost

Small: a script under `tools/` and a citation convention in V2's contribution
path; no core code. The manual audit is the largest part (about 2 h).

## Owner decisions

1. Approve, and whether it waits for V2's contribution path to land.

## Homework and draft protocol, 2026-12-05 (DRAFT, not frozen)

Task proposals-20 (#20). Desk work only: nothing built, run or measured.
Ranking: [ranking-2026-12-05.md](ranking-2026-12-05.md). Tags: [abs]
abstract only; papers marked [digest] were not read again today.

### What the cited papers are

- Zhou 2026, 2611.05251 [abs]: a number is accepted only if a recorded
  tool output or the request contains it, or the report cites its place in
  a paper. On IXPE: **47 of 65 planted defects passed the automatic
  checks, 1 also passed a cross-provider code review; that review rejected
  40 of 69 correct changes.** So an automatic provenance rule alone misses
  most planted errors, and a strict reviewer has a high false-alarm rate.
  No code link.
- Zubeldia et al. 2026, 2611.17052 [abs] (NeurIPS 2026): 357 injected
  errors in 30 real papers, detection rate and false-positive rate on
  clean papers; model choice moves detection by about 50 points; running
  code helps on numerics. The benchmark design to copy: **inject known
  errors**, score recall and false alarms.
- Barnes 2026, 2611.23334 [abs]: the six-level PROOF scale and `vaibify`
  (github.com/RoryBarnes/vaibify). Vocabulary, not a tool rang needs.
- Wang et al. 2609.35900, Inguglia 2605.28916 [digest].

### Corrections to the stub

- "Recall 1.0 on the mismatches the manual audit finds" is undefined if
  the audit finds none, and one audit of 10 notes cannot support a recall
  figure. Add injected errors, as Zubeldia et al. do.
- Zhou's 47 of 65 says a citation rule will not reach recall 1.0 on
  planted defects in general; the bar below is set on the error classes a
  re-read can catch (a number that differs from its cited source), and
  the rest is reported.

### Novelty, oracle, state of the art

- No science or novelty claim. No upstream tool to match: the oracle is a
  blind manual audit plus the injected set.
- What exists in rang: receipts (`python/rang/core_receipts.py`,
  `tests/test_core_receipts.py`, `tests/test_w4_1_receipts.py`), result
  archives under `research/results/`, a research-index test. Nothing
  re-reads a note's numbers. The repository records such errors found late
  (digest 2026-11-18's corrections; the withdrawn ruling of 2026-12-03 in
  STATE).

### Cost and claim class

- 1-2 agent-days, no host time beyond the test suite, no data, no owner
  data decision. The manual audit (about 2 h) is the coordinator's or the
  owner's if it is to be blind to the agent that writes the checker.
- **Claim class (AGENTS.md):** tooling; ordinary checks. The skeleton
  below is the written tolerance for the pull request.

### Draft protocol

- **Hypothesis.** A checker that re-reads each cited number on a note's
  status and result lines from its archive or receipt finds every injected
  value error and every audited mismatch of that class, at ≤ 1 false alarm
  per note and ≤ 10 s per note.
- **Not claimed:** that notes are otherwise right (wrong method, wrong
  reading of a rule, uncited numbers), or anything about agents in general.
- **Citation convention (the design choice to settle first):** a number is
  "cited" when its line or table links a file under `research/results/` or
  names a receipt, and the value (to the printed precision) occurs in that
  file. No new syntax in the prose; the checker reports uncited numbers as
  a count, not a failure.
- **Data:** 10 merged notes with an archive, drawn with a seed registered
  before the draw; a second 10 held out. Per note, 5 injected errors in a
  copy (a digit changed, two table cells swapped, a unit dropped, a sign
  flipped, a number from another arm), seeds registered.
- **Stages:** (1) blind manual audit of the first 10 notes' result lines,
  count recorded whatever follows; (2) checker written and tuned on the
  first 10; (3) one read on the held-out 10 with fresh injections.
- **Decision rule (held-out notes):**
  - **Useful:** injected-error recall ≥ 0.95 on cited numbers, every
    audited mismatch of the cited class found, ≤ 1 false alarm per note,
    ≤ 10 s per note. Then it joins `tools/check_all.py --quick` as a
    warning, and becomes an error only on the owner's word.
  - **Partly useful:** recall met but more than half of result-line
    numbers are uncited: the convention, not the checker, is the work;
    reported with the count.
  - **Not useful:** recall < 0.95 or false alarms > 1 per note.
- **Owner decisions:** approve; who does the blind audit.

### Assessment

P(useful) about 0.6; P(partly useful) most of the rest. The cost is the
lowest of the five and the audit count is a result either way: it is the
first measurement of how often this repository's notes carry a wrong
number. **Recommendation: do it first.**
