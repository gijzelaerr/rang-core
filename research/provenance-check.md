# Provenance checker for note numbers: frozen protocol

Task provenance-check, branch `provenance-check` from main `5a58f9d5`. Proposal 1 of
[ranking-2026-12-05.md](proposals/ranking-2026-12-05.md), approved by the owner 2026-12-05; freezes
the draft in [provenance-checked-handbacks.md](proposals/provenance-checked-handbacks.md).

**Status now (2026-12-05): implemented and measured; outcome not useful** (held-out recall 11 of 41, bar 0.95; 2.6 false alarms per note, bar 1.0; [Measured result](#measured-result-2026-12-05)). `tools/provenance_check.py` stays as a report with unvalidated flags and does not join the check. **Status at freeze (2026-12-05): proposed; nothing built, drawn, injected or run.** Process tooling:
no science or novelty claim. Results go under "Measured result"; nothing above it changes except by
dated, labelled amendment.

## 1. Hypothesis

A checker that reads only a note's text and the result archives the note links finds planted value
errors in the note's cited numbers: recall ≥ 0.95, at most 1 false alarm per note (mean), at most
10 s per note.

**Not claimed:** that a note is otherwise right (method, reading of a rule, uncited numbers), that
the planted defects resemble real ones in frequency or kind, or anything about agents in general.
Zhou 2026 (arXiv:2611.05251, abstract only) reports 47 of 65 planted defects passing automatic
provenance checks; the prior here is that the bar is not met.

## 2. What "cited" means (the reference matcher)

The reference matcher belongs to the experiment (the injector, `tools/provenance_inject.py`), not to
the checker. It fixes the eligible targets, the recall denominator and the uncited share. The
checker may use any rule of its own.

- **Archives of a note:** every markdown link in the note whose target resolves, relative to
  `research/`, to an existing `*.json` file under `research/results/`, plus every `*.json` file
  under a linked directory of `research/results/` (recursive). Files over 20 MB are skipped.
- **Leaves:** every JSON number (not booleans, not numeric strings) at any depth, lists included.
- **Lines in scope:** every line outside fenced code blocks.
- **Number token:** an optional sign (`-`, `−`, `+`; a hyphen directly after a digit is a range, not
  a sign), digits with optional thousands commas, optional decimals, optional exponent. Not a
  token: anything inside an inline code span, a link target or a URL; a date (`2026-12-05`), a time
  (`00:42`), a dotted version (`0.2.7`); a number touching a letter, `#`, `/` or `_` on its left or
  a letter or `_` on its right (`S1`, `#57`, `x86`).
- **Significant digits:** the mantissa's digits without leading zeros. A token needs **≥ 3**.
- **Cited (eligible):** a token of value v, printed with d mantissa decimals and exponent e, is
  cited when some leaf x of the note's archives has |f·x − v| ≤ 0.5·10^(e−d)·(1 + 1e-9), with
  f = 1, or f = 100 when the token is followed by `%` (one optional space). Signs must agree.

This departs from the draft, which asked for the archive link on the number's own line or table;
few tables carry links, so the whole note's archives count.

## 3. Population, development set, held-out set

- **Population P:** `research/*.md` (top level) at commit `5a58f9d5`, read with `git show`, without
  `README.md`, `STATE.md`, `STATE-history.md` and `tool-timings.md`, keeping notes with cited tokens
  on at least 8 distinct lines.
- **Development set:** 10 notes, `random.Random("provenance-check dev 20261205").sample(sorted(P), 10)`.
  Any number of injected copies with seeds `dev-<n>` may be used to write and tune the checker.
- **Held-out set:** 10 notes drawn from P without the development notes and without
  `g7-defaults.md` and `f3-flagger.md` (opened by the session before this freeze), by a secret seed.
- If P has fewer than 22 notes the sizes are amended before the hash registration (section 5).

## 4. Planted defects

One injected copy per note, five defects on distinct lines, generated in this order (each avoids
lines already used); `random.Random(f"{seed}:{note}")`, Python version recorded.

| Class | Defect | In the bar |
| --- | --- | --- |
| W | two cited tokens in different cells of one markdown table, with different text, exchange places | yes |
| O | a cited token is replaced by another leaf of the same archive file, printed in the token's format (decimals, exponent, `%` factor, commas): first choice a leaf under the same last key at another path, else a leaf within a factor 10 in magnitude; the new text must differ | yes |
| U | the unit after a cited token is deleted (`%`, `×`, s, ms, min, h, GB, MB, Jy, mJy, µJy, rad, deg, ns, Hz, kHz, MHz, GHz, K, dB, λ, ″, ′, arcsec, arcmin); the number is unchanged | no (reported) |
| S | a cited token's sign is flipped (a leading `-` or `−` removed, else `-` inserted); value not 0 | yes |
| D | one mantissa digit of a cited token is replaced by a different digit (the leading digit not by 0) | yes |

- A class without a target in a note is replaced by one more D, recorded as `substituted_for`.
- A D or S result that happens to match another leaf is kept and recorded (`chance_cited`).
- The injector asserts for every defect: the text changed, the line is in scope, the lines are
  distinct, swap texts differ, and the clean copy equals the committed note byte for byte.
- U changes no value; a re-read cannot see it. It is planted to record that, outside the bar.

## 5. Blinding (no auditor was named)

The draft's blind manual audit has no auditor: the owner named none, and the session that writes
the checker cannot audit blind to itself. **The manual-audit arm is void**, and with it the draft's
clause "every audited mismatch found". In its place:

- The held-out seed is `secrets.token_hex(16)`, drawn inside the injector and never printed. It
  chooses the ten held-out notes and their defects, so the session knows neither.
- The injector writes the clean copies, the injected copies and `manifest.json` (seed, commit,
  Python version, per note the hashes of both copies and each defect's class, line, old and new
  text) under the ignored `outputs/provenance-check/heldout/` of the worktree, and prints only the
  SHA256 of `manifest.json`. The session does not list, read or search that directory.
- The hash is appended to this note and committed **before any checker code**.
- Until the read, the checker runs on the ten development notes only: not over `research/`, not in
  a repository-wide test, not inside `tools/check_all.py`.
- **One read.** After the commit that freezes the checker, `tools/provenance_score.py --heldout`
  runs once: it refuses a dirty tree and an existing result, records the checker commit, verifies
  the manifest hash, and writes the result and the revealed manifest to
  `research/results/provenance-check/`. The manifest is reproducible from the revealed seed at
  commit `5a58f9d5` (sorted lists, `sort_keys`, LF bytes).
- An injector fix after the hash registration is post hoc and dated.

Already seen by the session before this freeze: `g7-defaults.md` lines 1-30 and the head of one of
its archives, `f3-flagger.md` lines 1-50 (both excluded from the held-out draw), the "Start here"
entries of `README.md` and the status block of `STATE.md`.

## 6. Scoring

- **Lock-free.** The checker receives a note's text and its path, and may open only archive files:
  no clean copy, no git, no stored baseline of the note. (Against a baseline any edit is a
  difference and recall is 1 by construction.)
- **Flag:** a line number and a token span on that line. Only number re-read flags count; other
  messages (dead links, missing archives, counts) are report-only and are not false alarms.
- **Detection:** a flag on the defect's line overlapping the changed token (either cell for W; the
  token that lost its unit for U).
- **Recall:** over the held-out defects of classes W, O, S, D, substitutions included (N ≥ 40).
  Met when misses ≤ floor(0.05·N).
- **False alarms per note:** every flag on the clean copy, plus every flag on the injected copy
  that detects no defect and is not also on the clean copy (same line, same token text). No
  adjudication enters the bar. Met when the mean over the ten held-out notes is ≤ 1.0; the
  per-note counts and the maximum are reported.
- **Time:** wall of one check, the slower of the clean and injected copy, ≤ 10 s for every
  held-out note, on glacier (shared).
- **Uncited share:** on the clean held-out copies, the share of tokens with ≥ 3 significant
  digits that the reference matcher does not cite.

## 7. Decision rule (held-out notes, one read)

- **Useful:** recall, false alarms and time all met, uncited share ≤ 0.5. The checker then joins
  `tools/check_all.py --quick` as a warning, and becomes an error only on the owner's word.
- **Partly useful:** recall, false alarms and time met, uncited share > 0.5: the citation
  convention, not the checker, is the remaining work.
- **Not useful:** recall or false alarms not met. The tool may still merge as a report (cited and
  uncited counts), with its flags labelled as not validated; it does not join the check.

Tolerance: the three numbers above (0.95, 1.0 per note, 10 s). No other reading decides.

## 8. Reported beside the rule (secondary, registered now)

- Recall per class, U included; recall for tokens of 3 against ≥ 4 significant digits; recall
  without `chance_cited` defects. None of these changes the outcome.
- The session's own reading of every flag on the 20 clean notes (wrong number in the note, false
  alarm, undecided): **not blind**, a first count of wrong numbers in merged notes, no more.
- Development-set scores, labelled as tuned.

## 9. Cost

Seconds per note; no host time beyond the test suite; no new dependency.

## Registration, 2026-12-05 (before any checker code)

- Injector: `tools/provenance_inject.py`. P has **170 notes**. Development notes:
  `core-i-imaging-replay`, `dd4b-eso137`, `dd6-d0`, `dl4s-screen`, `flagging-luno-solved`,
  `flagging-response-precision`, `gemclean-memory`, `msv4-flag-write`, `sband-gate`, `ts-p3`.
- **Held-out manifest SHA256: `36de00675a2018d64324a65c89fb8b30aeaa0b182b715f8430038021f9a659c1`** (10 notes, 50 defects; seed, notes and defects not
  seen).
- The injector's assertions were run, without writing or printing a copy, over all 170 notes
  (two throwaway seeds each, ten on the development notes): 0 failures; per 2,100 defects W 400,
  O 420, U 387, S 420, D 420, substitutions 53, `chance_cited` 68.
- **A1, clarifications made while writing the injector (no checker exists):** a hyphen directly
  after a letter, `)`, `]` or `_` makes the number part of a name (`pilot-512`), not a token; a
  hyphen directly after a date, time or version is a range; a number followed by a letter or digit
  (superscripts included, `4096²`) is not a token; class O looks at the first five matching leaves
  of a token; archives are read from the working tree and their hashes are in the manifest.

## Measured result, 2026-12-05

Commits: protocol `e27157fe`, injector and hash `fabe7f98`, checker frozen at `574ffe34`, read
`013bd88e`. One read, by `tools/provenance_score.py heldout` on a clean tree; the manifest matched
the registered hash and regenerates from the revealed seed with the same hash. Not in section 5's
list of things seen: the one-paragraph index summaries of two held-out notes (`dd8-offaxis`,
`dd3-selfcal-loop`) were on screen with the rest of `README.md`'s "Start here". Archives:
[heldout.json](results/provenance-check/heldout.json),
[heldout-manifest.json](results/provenance-check/heldout-manifest.json),
[dev.json](results/provenance-check/dev.json) (tuned),
[heldout-posthoc.json](results/provenance-check/heldout-posthoc.json) (A2).

**Outcome by the frozen rule: not useful.** Recall and false alarms both fail; time is met.

| | Bar | Held-out (one read) | Development (tuned, 3 seeds) |
| --- | --- | --- | --- |
| Value errors found (W, O, S, D) | misses ≤ 2 | **11 of 41** (0.27) | 38 of 124 (0.31) |
| False alarms per note, mean (max) | ≤ 1.0 | **2.6** (21) | 0.40 (2) |
| Slowest check | ≤ 10 s | 1.2 s | 0.5 s |
| Uncited share of numbers with ≥ 3 digits | reported | 0.40 | 0.56 |

Held-out notes: `b1-2-identifiability`, `c6w-polwire`, `clean-major-cycles`, `dd3-selfcal-loop`,
`dd8-offaxis`, `e2-acceptance`, `flagging-balanced`, `flagging-next-imaging-verification`,
`floor-4`, `ts-v-62`. 50 defects: W 10, O 10, U 9, S 10, D 11 (one D substituted for U).

| Class | Held-out | Development | Why |
| --- | --- | --- | --- |
| S, sign flipped | 9 of 10 | 28 of 30 | the negative of an archived value is a strong signal |
| D, digit changed | 2 of 11 | 10 of 37 | flagged only for ≥ 6 significant digits; shorter numbers are one digit away from some leaf too often |
| W, two cells exchanged | 0 of 10 | 0 of 27 | both values still occur in the archives |
| O, number from another arm | 0 of 10 | 0 of 30 | the value occurs in the archives by construction |
| U, unit dropped (outside the bar) | 0 of 9 | 0 of 26 | no value changes |

Secondary, as registered: 3 significant digits 8 of 29, ≥ 4 digits 3 of 12; without
`chance_cited` defects 11 of 37.

**False alarms.** 26 flags on the ten clean held-out copies, none on the injected copies beyond
them; 21 are in `e2-acceptance.md` (1,838 lines, 54 archives), six notes have none. The
development notes did not predict this: their maximum was 2 (largest archive set 34 files).

**The session's reading of every clean-copy flag (not blind): 30 flags on the 20 notes (26
held-out, 4 development); no flagged number is wrong.**

- 18 sign flags are coincidences: the negative of an unrelated number is some leaf (`Python 3.14`
  against a spectral index of −3.14, `599 s` against a bias of −599, `150 GB`, an elevation of
  17.6° against a parallactic angle of −17.64°, a summed wall of 28.4 s against a `dq_exact` of
  −28.38, ranges such as `Δp −0.12 to −1.55`).
- 2 sign flags hit the right leaf in the other pair order: `dd8-offaxis.md` lines 344 and 346
  give R2H − RH-MF (−25.9) and R2H − RH-DI (−2.17), the archive stores `RH-MF - R2H` and
  `RH-DI - R2H`. Both agree with the note's own table (1.55 − 27.4, 1.55 − 3.72).
- 10 digit flags: 9 are the checker's own defect (A2), 1 a block identifier one digit from a
  timestamp.
- Found by reading round the two `dd8-offaxis.md` flags, **not flagged**: line 343 gives
  "RH-L2000 against RH-MF" as −1,497 ± 1,502, the archive's `RH-MF - RH-L2000`, where the table
  and the order of lines 344 and 346 give +1,497 (1,525 − 27.4). A probable sign slip, without
  effect on the reading ("no difference"); the note does not define the order, so undecided. Not
  edited here.

So the count of wrong numbers among flagged ones is 0 in 20 notes, from a checker that sees a
quarter of planted value errors: it bounds nothing.

**A2, 2026-12-05, post hoc (after the read).** The digit rule tried a leading zero, so `1,000,000`
was flagged as a miscopy of an archived 0. Fixed in the shipped checker. On the same held-out
copies the fixed checker reads 11 of 41 and 2.0 false alarms per note (max 15): still not useful.
The frozen read stands. On the development copies the fixed checker reads 37 of 124 at 0.1.

### What the result says

- Re-reading by occurrence is too weak a convention. A number "cited" because its value occurs
  somewhere in up to 54 archives is not tied to a place, so exchanged numbers and numbers from
  another arm (half of the value errors planted) cannot be seen, and short numbers match by
  chance. The rules that use place (line, row and column agreement) recover 9 of 27 swaps and 4
  of 30 other-arm numbers on the development notes at 4.1 false alarms per note; every rule
  together finds 65 of 124 at 11.6 ([dev-rules.json](results/provenance-check/dev-rules.json),
  tuned, with the A2 fix). Few table cells are archived at all (in one development table 2 of 18
  cells occur in the archives, one of them by chance).
- Zhou's 47 of 65 passing (72 %) is matched here: 30 of 41 planted value errors pass (73 %).
- What would close it is binding, not a better guess: tables written from the archive by a
  script (number and key together), or an explicit key beside the number. Not built, not tested.

### What ships

`tools/provenance_check.py NOTE.md`: the archives a note links, how many of its numbers occur in
them, and `sign` and long-number `digit` flags labelled as not validated; `--all` adds the noisy
rules (11.6 false alarms per note on the development notes). `tests/test_provenance_check.py` runs on a note built inside the test. Not in
`tools/check_all.py`. No new dependency.

## For the coordinator

- Outcome not useful by the frozen rule; nothing joins the check. Merging the tool as a report is
  optional (the rule allows it); the note and archives are the result either way.
- Owner decisions: (1) keep `tools/provenance_check.py` as a report or drop it; (2) whether to
  scope a binding convention (tables generated from archives), a new proposal, not a retune of
  this one.
- The blind manual audit was not done (no auditor); the planted-defect design replaced it.
- `dd8-offaxis.md` line 343: probable sign slip (−1,497 where the table gives +1,497), reading
  unaffected; left for the coordinator.
- The stub [provenance-checked-handbacks.md](proposals/provenance-checked-handbacks.md) carries
  the outcome in its status line.
