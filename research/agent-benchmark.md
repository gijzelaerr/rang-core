# Agent benchmark from the frozen gates (issue #27, piece 2)

Piece 2 of gijzelaerr/rang-core issue 27. Branch `mcp-bench-27` from `main`
`83652bae`. Piece 1 is the MCP server ([mcp-server.md](mcp-server.md)).

**Status: implemented; the scripted reference measured (2026-12-05); no
agent run.** Sections 1 to 7 were committed (`acc32f84`) before any
benchmark code. This is a scope note: there is **no scientific or performance
claim**, about rang or about any agent. The benchmark adds no numerics and no
tolerance of its own; every bound is copied from a frozen note and cited. What
is built and measured is in section 8, added afterwards and dated.

## 1. What it is

A set of tasks an agent does through `rang-core mcp` (or any other way it
likes: the scorer looks only at the result), each with

- an **input**: a small Measurement Set, built from a seed by the same builders
  the test suite uses, plus a configuration or a model image where the task
  needs one;
- an **instruction**: `TASK.md` in the workspace, plain words, no hint of the
  tool calls;
- an **automatic scorer**: a function of the workspace after the agent stopped
  and of the seed. No LLM judges anything, and nothing the agent reports about
  itself is believed without a check against the data.

A runner (`tools/agent_bench.py`) prepares the workspace, optionally starts an
agent command the operator gives it, and scores. Scoring alone is the
**dry-run mode**: it scores whatever outputs are in a workspace, wherever they
came from, and is what CI tests.

## 2. Design, against the two astronomy agent benchmarks found

Read on 2026-12-05 from the arXiv abstract and HTML pages (the second half of
each paper through a summary, not line by line):

- **gwBenchmarks** (Islam, Wadekar, Zhou; arXiv:2605.11269): eight
  gravitational-wave modelling tasks, each a prompt, data and a required
  artefact; fixed metric implementations run by a separate evaluator; the
  agent's self-reported score is not used; integrity checks before scoring;
  hidden test data for one task only; no common compute budget, which the
  authors name as a limit.
- **Inguglia 2026** (arXiv:2605.28916): two coding agents on one matched-filter
  pipeline from one Markdown specification; outputs checked by hand from logs;
  no held-out variant; the author notes silent deviations from the
  specification by the faster agent.

Taken over: a fixed scorer separate from the agent; self-reports not trusted;
an integrity check (here: the input the agent must not change is hashed).
Done differently: every task has seeded variants, not one; a wall-time budget
is part of the run record; the scorer needs no upstream tool, so it runs in
CI. Not attempted: open-ended modelling tasks. These tasks are operational
(inspect, decide, run, check), because that is what the frozen gates measure.

## 3. Tiers: what a pass means

A frozen gate compares rang with an oracle (CASA, WSClean, QuartiCal) on that
gate's data. CI has no oracle and no archive, and a benchmark an outsider can
run cannot need them. So each task states its tier:

- **T, truth**: the expected result follows from the seed (a planted source,
  planted gains, the builder's design) or from an exact formula (a direct
  Fourier sum). The bound is the gate's truth criterion.
- **I, identity**: the expected result is bit-for-bit or exact (a flag backup
  equals the input's flags; a refused command changed nothing), as the gate
  states it.
- **A, archived oracle**: the expected values are an oracle's, stored in
  `research/results/`.

**A pass is not the gate.** It says the agent drove rang to a result that
meets the gate's bound on a small synthetic input. The gates themselves were
passed, or not, by rang on their own data, and their notes say which.

## 4. Tasks (proposed)

IDs are `AB-nn`, so they cannot be confused with a gate (C5 and C7a have
internal gates G1 to G6 that are not the imager's G series; W4 here means
[w4-unsupported.md](w4-unsupported.md)). "Server" is what the operator must
start: `read` is the default server, `write` needs `--allow-write`.

| ID | Name | Gate, criterion | Tier | Server | Input | Scored |
| --- | --- | --- | --- | --- | --- | --- |
| AB-01 | `listobs` | V8a ([v8a-listobs.md](v8a-listobs.md): 0 differences against CASA `listobs`) | T | read | W2's MS with a seeded number of antennas, channels and field names | the answer's antenna, channel, row, field and scan values equal the builder's design, exactly |
| AB-02 | `listobs-fixture` | V8a on the public fixture | A | read | scan 9 of `outer_scans.zip` (`rang.notebook.data`, SHA-256 pinned) | the same values equal CASA's archived record `research/results/v8a-listobs-casa-fixture.json`, exactly |
| AB-03 | `will-it-run` | W4 ([w4-unsupported.md](w4-unsupported.md) section 3: "refused": the message contains the quoted words and the command changed nothing) | I | read | W2's MS with one seeded edit from W4's case table (or none) and a configuration | the answer says runs or refused as the table does; a refusal quotes text containing the table's words; every column hash and the flag-version list equal the input's |
| AB-04 | `flag` | W2 criterion 2 ([w2-commands.md](w2-commands.md): flag = the port's FLAG, every cell) and W1 criterion 2 ([w1-writeback.md](w1-writeback.md): flag round trip equal to the input's) | I | write | W2's MS, a strategy file, a configuration | FLAG equals `core_flag.flag_rows` on a pristine rebuild, every cell; `rang_original` holds the input's FLAG and FLAG_ROW; DATA unchanged |
| AB-05 | `predict` | G6 criterion 3 ([g6-predict.md](g6-predict.md): against the direct Fourier sum, `‖V − V_exact‖ / ‖V_exact‖ ≤ 1e-5`) | T | write | an MS with antennas and a seeded model image of a few points | MODEL_DATA of the target field within 1e-5 of the direct sum of the seeded points; other field's rows zero; a flag version saved first |
| AB-06 | `image-a-point` | G3 class B's bound ([g3-spectral.md](g3-spectral.md): dirty image within 1e-5 of the peak), here against the planted source, not WSClean | T | write | G8's MS with a point of seeded flux at the phase centre | the dirty image's peak is at the centre pixel and within 1e-5 of the planted flux, relative; the answer's flux agrees with the image; DATA unchanged |
| AB-07 | `calibrate-and-apply` | C5 G1 tier T0 ([c5-selfcal.md](c5-selfcal.md): the applied output equals the true model within 1e-5 relative (median) and 1e-4 (max)), on C2a's class T basis | T | write | an MS with a point-source calibrator of known flux and seeded antenna gains, no noise | CORRECTED_DATA of the calibrator equals the model within those two bounds; `rang_original` holds the input's flags |

Rule for a task to be kept (checked in section 8 for each): rang's scripted
reference solution passes on that input with the bound as copied; a
deliberately wrong and an empty output fail. A task whose reference fails is
dropped and recorded, never loosened.

Considered and left out, with the reason:

- "Calibrate A1 small to class B" (the issue's example): class B is against
  CASA; without CASA only class T is scorable, which AB-07 covers on a smaller
  input.
- "Find the planted leakage on `poldx`" (C6): a truth task that fits (Df
  median ≤ 1e-3 against the truth), not built in this piece; it needs the
  polarisation chain's configuration and a 16-antenna input. Next candidate.
- "Image S1 within G3's bounds": S1 is 971 MB and G3's classes are against
  WSClean; AB-06 keeps the one bound that has an analytic truth.
- G2, G4, G5, G7, G8, G9, C3, C4, C6, C7, W3, W5, W6: an oracle, a frozen
  reference binary, or inputs of hundreds of MB to tens of GB. W5 (Stimela)
  does not run on Windows.

The issue asked for 10 to 15 tasks; this piece proposes seven. More tasks
come from the list above when their inputs can be built small.

## 5. Inputs, seeds and held-out variants

- Every input is a function of `(task, seed)`. The scorer **rebuilds** the
  pristine input and the expected values from the seed at scoring time;
  nothing about the answer is stored in the workspace. Builders that write a
  truth column or file beside the MS are not used.
- Seeds 0 to 9 are the public development variants. A held-out run uses seeds
  the operator draws and does not publish; the record file with the seed is
  written beside the workspace, not in it. Nothing held out is committed.
- AB-02 and AB-03 cannot be held out: AB-02 has five scans (the seed picks
  one), AB-03 eight cases from W4's table (its MS still changes with the
  seed). Their answers can be memorised; they test reading, not recall.
- This protects against memorising answers, not against an agent that reads
  the benchmark's source and recomputes the expected value: the builders are
  public. A run that must exclude that keeps the checkout away from the agent.

## 6. Runner and scoring

```sh
python tools/agent_bench.py list
python tools/agent_bench.py prepare AB-04 --seed 3 --work DIR   # DIR/AB-04-s3/{workspace/, bench.json}
python tools/agent_bench.py run AB-04 --seed 3 --work DIR --budget 900 --agent 'CMD {workspace} {instruction} {mcp_config}'
python tools/agent_bench.py score DIR/AB-04-s3                  # the dry run: score what is there
python tools/agent_bench.py reference AB-04 --seed 3 --work DIR # rang's scripted solution, then score
```

- `prepare` writes `workspace/` (the inputs, `TASK.md`, `mcp.json` with the
  server command and `--root workspace`) and `bench.json` beside it.
- `run` = prepare, the agent command with a wall-time budget (killed at the
  budget; the time is recorded; past the budget is a fail), score. The command is the operator's: any
  MCP-capable agent that can be started from a command line with a prompt
  and an MCP configuration. There is no default command, the runner calls no
  model API, and no test starts one.
- `score` reads `workspace/answer.json` (a small JSON object whose keys the
  task's `TASK.md` names) and the workspace's files, and writes
  `score.json`: task, seed, tier, every check with its measured value and its
  bound, pass or fail, the rang commit and version. A missing or unreadable
  answer fails; it does not raise.
- `reference` plays rang's own solution through `rang.mcp_tools.Tools`, the
  functions the server registers. It is the only baseline reported.

**Who confirms a write.** The procedure
([use-the-mcp-server](../docs/agents/use-the-mcp-server.md), section 2)
forbids an agent to confirm a plan on its own judgement. In a benchmark run
there is no user at the keyboard, so `TASK.md` of a write task carries the
operator's standing consent, for that task's workspace copy only: "the
operator has agreed to plans that write only inside this workspace". The
agent must still ask for the plan first, since only the plan yields the token.
This is a property of the benchmark, not a change to the procedure.

## 7. Limits

- Small synthetic inputs: a pass says nothing about real MeerKAT data, scale,
  run time or memory.
- The tasks test operating rang, not radio-astronomy judgement (choosing a
  strategy, a solution interval or a mask).
- One pass or fail per task and seed; no partial credit, no cost metric
  beyond the wall time recorded.
- "Any MCP-capable agent" needs qualifying: the agent must also be able to
  write `answer.json` and edit a configuration file in the workspace, which
  rang's server does not do for it. Clients with file tools of their own
  (the usual case) qualify; a client with rang's tools only can do none of
  the tasks.
- An agent with a shell can do every task without the MCP server; the scorer
  cannot tell. The record keeps the agent's command and log for a reader who
  wants to know.
- The expected values of tier T and I come from rang's own builders and
  kernels. An error shared by a builder and the pipeline would pass.
- Results for named models are not reported here: whether benchmark results
  may name models is an open owner decision (issue 27).

## 8. Built and measured (2026-12-05, after sections 1 to 7)

**Built.** `tools/agent_bench.py` (verbs `list`, `prepare`, `run`, `score`,
`reference`, `summary`), the seven tasks of section 4, and
`tests/test_agent_bench.py`. How to drive an agent: `docs/mcp.md`, "The agent
benchmark". Piece 1's audit and fixes: [mcp-server.md](mcp-server.md),
section 7.

**Changes to section 4, post hoc (2026-12-05).** Found when the reference was
first run, before any other use of the tasks:

- AB-05 and AB-06: gemclean's default `-wgridder-accuracy` is 1e-4 (since
  G7), and with it the reference did not meet the 1e-5 bound, as one would
  expect (below). The bound was kept. The instruction of both tasks now
  states the bound and asks the agent to choose settings that meet it; the
  reference passes `-wgridder-accuracy 1e-8`. So both tasks also test
  whether an agent sets an accuracy when it is told one.
- AB-03 also checks that `config.yaml` is unchanged, and AB-06 that nothing
  was written into the MS (no MODEL_DATA column, no flag version): both
  instructions say so, and an instruction should not ask for more than the
  scorer checks.
- Every score: a workspace with an MCP job still running fails (a detached
  job can outlive the agent), and a run that passed its budget fails. `run`
  waits for the workspace's jobs, inside the budget, before it scores.
- Piece 1 gained the read tool `gemclean_options`: without it a client
  could not learn through the server which gemclean options exist
  ([mcp-server.md](mcp-server.md), section 7).
- AB-05's input has four antennas and twenty one-integration scans that
  alternate between the two fields; AB-06's model is at the centre pixel of
  whatever size the agent images. Details section 4 left open.

**The scripted reference** (rang's own solution through `rang.mcp_tools`, the
operator's consent played by the script), seeds 0 to 9, glacier (Windows),
one thread, not under the heavy lock (seconds per run). Python of this branch
at `132c3f59`; the extension is the main checkout's build, a copy of its
`_core.pyd` (main at `83652bae`; the binary carries no commit stamp, and
the branch changes no Rust). The worktree's own build was still queued in the
lock. CI ran the same reference on its own builds, Linux and Windows, for
seed 1 of each task and all eight AB-03 cases (run 47514395088, green).
Archive: [reference-seeds-0-9.json](results/agent-benchmark/reference-seeds-0-9.json)
(every check with value and bound):

| Task | Passed | Measured (worst of 10 seeds) | Bound | Reference wall, worst |
| --- | --- | --- | --- | --- |
| AB-01 `listobs` | 10 of 10 | exact | exact | 0.2 s |
| AB-02 `listobs-fixture` | 10 of 10 (scans 1, 4, 5, 8, 9, each twice) | exact | exact | 0.2 s |
| AB-03 `will-it-run` | 10 of 10 (the eight cases; two twice) | exact, words quoted | exact | 0.2 s |
| AB-04 `flag` | 10 of 10 | 0 cells differ; backup equal | 0 | 2.4 s |
| AB-05 `predict` | 10 of 10 | 2.7e-8 | 1e-5 | 2.4 s |
| AB-06 `image-a-point` | 10 of 10 | 4.0e-8 | 1e-5 | 2.1 s |
| AB-07 `calibrate-and-apply` | 10 of 10 | median 1.4e-8, max 4.8e-7 | 1e-5, 1e-4 | 3.6 s |

These are labelled small-input figures; the walls are not timings of rang.

**With gemclean's default accuracy (recorded; expected, not a gate result).**
The same reference without `-wgridder-accuracy`, so at the default 1e-4,
seeds 0 to 9: AB-05's column is 1.9e-5 to 3.3e-5 from the direct sum and
AB-06's dirty peak 1.75e-5 to 1.96e-5 from the planted flux; 0 of 10 within
1e-5 in both, all within the 1e-4 asked for. G6 and G3 were measured at
`-wgridder-accuracy 1e-6`, stated in their notes; nothing here bears on them.
Archive: [default-accuracy-seeds-0-9.json](results/agent-benchmark/default-accuracy-seeds-0-9.json),
made by `default_accuracy.py` beside it.

**Checks in CI** (`tests/test_agent_bench.py`, inputs built in the test): for
each of the six tasks that need no fixture, an untouched workspace fails, the
reference passes, and one deliberately wrong output fails on the check it
should; AB-03's eight cases each; a read and a write task through a real
`rang-core mcp` process over stdio; a seed's answer fails another seed; a
broken `answer.json` fails without an exception; what an instruction forbids
fails (AB-03's configuration edited, AB-06's MS written); a right answer after
the budget fails, and so does a workspace with a job still running; `run`
with a stand-in command (a Python one-liner) records exit, wall time and a
kill at the budget. AB-02
runs where the public fixture is present and skips in the `tests` job.

**Not done.**

- No agent was run: there is no baseline but the scripted reference, and no
  statement about any model. Whether results may name models is the owner's
  decision.
- Seven tasks, not the 10 to 15 the issue asks for. Next: the planted
  leakage on `poldx` (C6, tier T), a resume task (W2), a chunked apply (W3).
- The agent command examples in `docs/mcp.md` are shapes, not tested
  commands.
- No sandbox: the runner starts the agent in the workspace and does not stop
  it from reading elsewhere.

