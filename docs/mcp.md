# The MCP server

`snel mcp` serves snelkat's tools to an agent (Claude, Codex or any
[Model Context Protocol](https://modelcontextprotocol.io) client) over stdio.
The agent calls typed tools and gets JSON back instead of parsing the command
line's output. Scope and design: {gh}`research/mcp-server.md`. The server adds
no numerics of its own: every tool calls a path the command line already uses
and that is already gated (`listobs` against CASA, `run` and the flag backups
by W1 and W2, `gemclean` by G2-G9).

## Install and start

```sh
pip install 'snelkat[mcp]'      # the official MCP Python SDK, 2.x, from PyPI
snel mcp                     # read-only tools
snel mcp --allow-write       # also run and gemclean, each confirmed
snel mcp --root /data/ms     # refuse any path argument outside /data/ms
```

A client starts the server itself. For Claude Code, from the directory with the
data:

```sh
claude mcp add snelkat -- snel mcp --root .
```

Any client's configuration takes the same command, for example:

```json
{"mcpServers": {"snelkat": {"command": "snel", "args": ["mcp", "--root", "/data/ms"]}}}
```

The server writes nothing to stdout except the protocol; its own messages go to
stderr. There is no network transport.

## Tools

Read tools change no file. They are always present and carry the MCP
annotation `readOnlyHint`.

| Tool | Arguments | Returns |
| --- | --- | --- |
| `listobs` | `ms`, `text` | CASA `listobs`'s record from snel's reader (0 differences against CASA 6.7.6, {gh}`research/v8a-listobs.md`); `text` adds the report |
| `config_defaults` | | every configuration key with its default, as YAML |
| `config_check` | `config`, `ms`, `stages`, `all_stages` | `snel config check`: valid or not, every error and refusal, warnings for data outside the tested scope |
| `run_status` | `run_dir` or `ms` | `state.json` per stage (status, times, flag backup, error), the MS's flag versions, the receipt count, the jobs started through the server |
| `receipts` | `path`, `full` | the receipts of a run directory (command, stage, exit, wall time, commit), or one receipt |
| `job_log` | `job`, `lines` | the end of a job's log and its state |
| `fits_header` | `path`, `hdu` | the header cards (at most 2,000) |
| `fits_stats` | `path`, `hdu`, `plane` | shape, min, max, mean, std, RMS, median, NaN count, the peak, its pixel and sky position |
| `gemclean_options` | | the gemclean options the `gemclean` tool accepts, each with its number of values, and gemclean's usage text |
| `qa` | `image`, `catalogues`, `residual`, `sources`, `radius_arcsec`, `alpha`, `freq_hz`, `matches` | `snel qa` without its JSON file: rms, peak, dynamic range, source count, and per catalogue (RACS, NVSS, SUMSS files) the matched count, offsets and flux ratio |

Write tools exist only with `--allow-write` and carry `destructiveHint`:

| Tool | Arguments | Runs |
| --- | --- | --- |
| `run` | `config`, `ms`, `run_dir`, `force`, `confirm`, `wait_seconds` | `snel run CONFIG MS` |
| `gemclean` | `ms`, `name`, `options`, `confirm`, `wait_seconds` | `gemclean OPTIONS -name NAME MS`; options from an allowlist of gemclean's own |

The `gemclean` tool accepts both `-fast-subminor` and `-no-fast-subminor`.
It follows the same [Högbom defaults](howto/image-your-ms.md) as the CLI.
Use `-auto-mask-nmiter` to set the masked cycle limit independently.

## MSv4 stores

Wherever a tool takes `ms`, an MSv4 store (a zarr directory, `snel.msv4.is_store`)
is taken exactly where the command line takes one (issue 472):
`config_check`, `run_status` and `run` (flag, calibrate, apply and image only,
as `snel run` refuses the rest; flags saved by `snel.msv4_flags`, in
`<store>.flagversions/`), and `gemclean`, which reads a store but writes
nothing into it: it needs `-no-update-model-required`, and `-predict` is
refused. `listobs` refuses a store (snelkat's listobs reads Measurement Sets
only). An image prefix inside a store is refused, as one inside a table is.
`run` and `gemclean` on a store need the extra `snelkat[msv4]`.

## Confirmation

A write tool called without `confirm` writes nothing. It runs the preflight
(for `run`, `config check` against the MS) and returns the plan: the command,
the stages, whether and what it writes into the MS, the flag versions it will
save first, and a token. The agent shows the plan to the user; once they
agree, it calls the tool again with `confirm=<token>`.

The token is single-use, expires after 15 minutes and is bound to the
arguments, the configuration file's content and the MS's files: an edit to
either between the two calls refuses it. Tokens die with the server process.

## Flag backups

No tool writes an MS without a flag-version backup. Before `run` starts, the
server saves `snel_original` (if the MS has none), and the pipeline saves
`snel_<stage>_<UTC time>` before each stage writes FLAG, as the command does.
`gemclean` writes MODEL_DATA after imaging by default (or with `-predict`);
then the server saves `snel_original` and `snel_mcp_gemclean_<UTC time>`
first. With `-no-update-model-required` gemclean leaves the MS alone and no
version is saved. Visibility columns are not backed up: work on a copy of the
MS unless you mean to change it. Restore flags with
`snel.formats.flagversions.restore` or CASA's `flagmanager` ({doc}`howto/flag`).

## Jobs

A run can take hours, longer than a client waits for one call. A confirmed
write returns at once (or after `wait_seconds`, at most 600) with a job file:
`<run-dir>/mcp/jobs/<id>.json` for `run`, `<name>.mcp-jobs/<id>.json` for
`gemclean`, with the log beside it. The job runs detached from the server, so
it finishes even if the client disconnects. `run_status` lists the run
directory's jobs (`starting`, `running`, `done`, `failed`, or `lost` when the
runner died without an exit code); `job_log` reads the log. The command line's
receipts are written as usual.

## Limits

- stdio only; no HTTP transport, resources or prompts.
- `--root` checks the path arguments, the MS a run directory's `state.json`
  names (outside the roots: `run_status` leaves out the flag versions and
  says why) and the log a job file names; a configuration can still name a
  strategy or mask file outside the roots.
- `gemclean` refuses an image prefix inside a Measurement Set., and a
  `-model-column` whose name does not start with `MODEL` (visibility
  columns are not backed up).
- No tools for `flag`, `calibrate`, `apply` or `selfcal` alone: `run` with
  `run.stages` covers them.
- snelkat is a tested research demonstrator, not an operational calibrator
  ({doc}`limits`).

With an agent: {doc}`agents/use-the-mcp-server`.

## The agent benchmark

`tools/agent_bench.py` (in a checkout; design, tasks and limits in
{gh}`research/agent-benchmark.md`) gives an agent small tasks on seeded
Measurement Sets and scores the result at the bound of one of snelkat's frozen
gates: describe an MS, say whether a configuration will run, flag, predict a
model, image a point source, calibrate and apply. It makes no claim about
snelkat or about any agent.

```sh
python tools/agent_bench.py list
python tools/agent_bench.py reference all --seed 0 --work DIR     # snelkat's scripted solution
python tools/agent_bench.py run AB-04 --seed 3 --work DIR --budget 900 --agent 'CMD'
python tools/agent_bench.py score DIR/AB-04-s3                    # score what is there
python tools/agent_bench.py summary DIR
```

`run` writes `DIR/<task>-s<seed>/workspace/` (the inputs and `TASK.md`, the
instruction) and beside it `mcp.json`, an MCP client configuration that starts
`snel mcp --root <workspace>` (with `--allow-write` for the tasks that
write). It then runs `CMD` in the workspace, kills it at the budget (a run
past its budget fails), waits for jobs the agent started, and scores. The
agent needs file tools of its own as well: snelkat's server writes no
`answer.json` and edits no configuration. `CMD` is any command line that starts an agent with a prompt and an
MCP configuration; these placeholders are filled in:

| Placeholder | Is |
| --- | --- |
| `{instruction}` | the path of `TASK.md` |
| `{mcp_config}` | the path of `mcp.json` (`{"mcpServers": {"snelkat": ...}}`, the form most clients read) |
| `{workspace}` | the workspace directory (also the working directory) |
| `{budget}` | the wall-time budget in seconds |

For a client that takes a prompt and an MCP configuration file on its command
line the command has this shape (check the client's own options; none was run
for this page; quote the placeholders, since they are paths):

```sh
--agent 'my-agent --print "Follow the instructions in TASK.md" --mcp-config "{mcp_config}"'
```

A client that reads its MCP servers from its own settings file instead needs a
small wrapper script that copies `mcp.json`'s one server entry there. The
runner calls no model itself.

Scoring needs no agent and no MCP SDK: `score` on a run directory, or
`score --task ID --seed N --workspace PATH` on any directory holding a task's
outputs, rebuilds the input and the expected values from the seed and writes
every check with its measured value and bound (`score.json`). A write task's
`TASK.md` carries the operator's standing consent to plans that write inside
that workspace only; outside the benchmark the rule of
{doc}`agents/use-the-mcp-server` holds: the user confirms each plan.
