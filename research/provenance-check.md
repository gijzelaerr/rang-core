# Provenance checker for note numbers: frozen protocol

Task provenance-check, branch `provenance-check` from main `5a58f9d5`. Proposal 1 of
[ranking-2026-12-05.md](proposals/ranking-2026-12-05.md), approved by the owner 2026-12-05; freezes
the draft in [provenance-checked-handbacks.md](proposals/provenance-checked-handbacks.md).

**Status at freeze (2026-12-05): proposed; nothing built, drawn, injected or run.** Process tooling:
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
