# API reference

Generated from the docstrings of every public module under `python/snel/`,
imported with the compiled extension `snel._core` present. The wrappers that
reach the core:

| Module | What it wraps |
| --- | --- |
| `snel.core` | the fused residual pass and the full-Jones complex solver |
| `snel.core_ms`, `snel.core_ms_write` | Measurement Set reads and in-place writes |
| `snel.core_zarr`, `snel.core_fetch` | zarr ingest and the HTTP range fetch |
| `snel.core_workflow` | the core-native solve of the flagging workflow |
| `snel.core_flag` | Tricolour's SumThreshold strategies |
| `snel.core_weights` | WSClean imaging weights and Stokes I |
| `snel.core_grid`, `snel.core_wgridder` | the w-stacking gridder and the exact wgridder |
| `snel.core_imaging` | the imaging track replay |
| `snel.core_cli` | the `snel` command line |
| `snel.core_config` | the configuration of the user chain: schema, defaults, refusals |
| `snel.core_pipeline` | the user chain's stages (flag, calibrate, apply, image, selfcal), run directory and resume |
| `snel.core_writeback` | in-place writes to the MS with flag versions and a journal |
| `snel.cal_chain`, `snel.cal_delay`, `snel.cal_gain`, `snel.cal_bandpass`, `snel.cal_fluxscale`, `snel.cal_pol`, `snel.cal_apply`, `snel.cal_selfcal`, `snel.cal_refant` | calibrate's K, G, B, F and polarisation solves, applycal and self-calibration |
| `snel.calmodels` | calibrator models into MODEL_DATA, as CASA's setjy writes them |
| `snel.listobs`, `snel.tasks` | the Measurement Set summary of CASA's `listobs`; CASA's tasks under CASA's keyword names |
| `snel.gemclean` | the `gemclean` console script (GeMClean, the imager) |
| `snel.formats` | the file formats of the tools the core replaces: CASA calibration tables, flag versions, sky models |
| `snel.notebook` | the tutorials' plot, table and steering functions |

What the chain refuses in a configuration is reported by
`snel config check CONFIG --all`, which checks it for every stage (for
one MS: `snel config check CONFIG MS --all`); the data it refuses
are the cases of {gh}`research/w4-unsupported.md`.

The stage drivers (`core_injections`, `core_actions`, `core_prospective`,
`core_signal`, `core_trend`, `core_campaign*`) and the verbatim extracts of
frozen modules (`core_policy`, `core_influence`, `core_trend_run`, ...)
replay archived campaigns; their docstrings name the report that defines
them.

## Quoted constants

The tutorials quote three constants of `snel.notebook`; here they are as the
code holds them.

### `snel.notebook.survey.STATUS`

The identifiability survey's native status codes, per gain bin:

```{include} ../_generated/status.md
```

### `snel.notebook.gains.GAUGE_NOTE`

```{include} ../_generated/gauge_note.md
```

### `snel.notebook.experiment.DECISION_RULE`

```{include} ../_generated/decision_rule.md
```

## Modules

```{eval-rst}
.. autosummary::
   :toctree: generated
   :recursive:

   snelkat
```

## Frozen flagging policy (`snel.core_campaign`)

```{include} ../_generated/flagging_rules.md
```

## B1 rules (`snel.notebook.science`)

```{include} ../_generated/b1_rules.md
```
