---
name: check-and-ci
description: "Check a changed branch on the shared host: tools/check_all.py --quick, push the branch (never force), read the tests CI run with gh (tools/ci_gate.py: hand back only a green head), and leave the oracle and archive gates to one full check. Use before handing back or asking for a merge."
---

Follow the procedure in `docs/agents/check-and-ci.md` in this repository; it is the one
source, and this file only points to it. Read `AGENTS.md` (Part 1) first.
