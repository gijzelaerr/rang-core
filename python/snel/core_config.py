# SPDX-License-Identifier: GPL-3.0-or-later
"""The configuration of `snel flag | calibrate | apply | image | selfcal |
run` (task W2, research/w2-commands.md).

One YAML file, schema `snel-config`, version 1. Every key has a default,
written here once (`SCHEMA`) and printed, with its comment, by
`snel config defaults`. `validate` reports every problem at once, in
two classes:

- **schema errors**: an unknown key, a wrong type, a value outside its
  choices, a missing required key or a wrong version;
- **not yet implemented**: a value the schema can express, such as the
  self-calibration terms of research/c1-calibration-chain.md, that snelkat
  cannot run yet. Each refusal names the finish-plan task that will add it.

Since task C2e (research/c2e-calibrate.md) calibrate runs CARACal's K, G,
B, A and F terms in C1's order through `snel.cal_chain.run`, and apply
applies their CASA tables through `snel.applycal`. Since task C6w
(research/c6w-polwire.md) the polcal section's Gpol, KCROSS, Xf and Df
(CARACal's strategy 1, `snel.cal_pol`) run there too, and apply corrects
by the parallactic angle (`apply.parang`). Since task C5
(research/c5-selfcal.md) selfcal runs CARACal's rounds with the Sp, Sa and
Sd terms (`snel.cal_selfcal`), one term per round.

Refusals are computed only for the stages that will run, so a configuration
of the whole C1 chain parses today and states what is missing.
"""

import copy
import hashlib
import itertools
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from . import legacy

SCHEMA_NAME = "snel-config"
VERSION = 1
STAGES = ("flag", "calibrate", "apply", "image", "selfcal", "line")
# The stages `run.stages` runs by default and that carry `learned`; `line`
# (issue #218) runs only when listed.
CHAIN_STAGES = STAGES[:5]
ROLES = ("fcal", "bpcal", "gcal", "xcal", "target")

# The finish-plan task that adds each not-yet-implemented feature
# (research/finish-plan.md; C1's steps in research/c1-calibration-chain.md, 6).
TASKS = {
    "C7a": "polarised calibrator models (polindex, polangle, rotmeas; Q, U, V)",
    "DL": "learned stages in snelkat (research/dl-plan.md; the contract is "
    "research/dl1-contract.md, the first tenant F5, issue #40)",
}

TERM_TYPES = (
    "complex",
    "K",
    "G",
    "B",
    "A",
    "F",
    "Gpol",
    "KCROSS",
    "Xf",
    "Df",
    "Sd",
    "Sp",
    "Sa",
)
# CASA-style terms run by calibrate since task C2e (`snel.cal_chain.run`).
CASA_TERMS = ("K", "G", "B", "A", "F")
# The polarisation terms of the polcal section, since task C6w (`snel.cal_pol`
# through `snel.cal_chain.run`; CARACal's strategy 1).
POL_TERMS = ("Gpol", "KCROSS", "Xf", "Df")
CHAIN_TERMS = CASA_TERMS + POL_TERMS
# Term types the schema expresses and a later task adds (none since C5).
TERM_TASKS = {}
# Self-calibration terms (task C5, `snel.cal_selfcal`): CARACal's
# GainDiagPhase (Sp), GainDiag (Sa) and Fslope (Sd); complex is refused.
SELFCAL_TYPES = ("Sd", "Sp", "Sa", "complex")
SELFCAL_RUN = ("Sd", "Sp", "Sa")
CALIBRATE_SECTIONS = ("primary", "secondary", "polcal")


class ConfigError(ValueError):
    """A configuration that cannot run: every schema error and refusal, and
    (from `config check`, issue #324) what its input files and the MS
    refuse (`problems`, messages) and a `not checked` line for what needs
    these fixed first."""

    def __init__(self, errors, refusals=(), source=None, problems=(), skipped=None):
        self.errors = list(errors)
        self.refusals = list(refusals)
        self.source = source
        self.problems = list(problems)
        self.skipped = skipped
        super().__init__(self.report())

    def report(self):
        where = f"{self.source}: " if self.source else ""
        lines = []
        if self.errors:
            lines.append(f"{where}{len(self.errors)} configuration error(s):")
            lines += [f"  {path}: {text}" for path, text in self.errors]
        if self.refusals:
            lines.append(f"{where}not implemented yet ({len(self.refusals)}):")
            lines += [
                f"  {r.path}: {r.text} (task {r.task}: {TASKS[r.task]})"
                for r in self.refusals
            ]
        if self.problems:
            lines.append(f"{where}refused for the input files or the MS:")
            lines += [f"  {line}" for p in self.problems for line in p.splitlines()]
        if self.skipped:
            lines.append(f"not checked: {self.skipped}")
        return "\n".join(lines)


@dataclass(frozen=True)
class Refusal:
    path: str
    task: str
    text: str


@dataclass(frozen=True)
class Key:
    """One configuration key: its default, kind and comment."""

    default: object
    kind: str
    doc: str
    choices: tuple = ()
    required: bool = False


def _k(default, kind, doc, choices=(), required=False):
    return Key(default, kind, doc, tuple(choices), required)


FIELD_DOC = "FIELD names or ids"
# The schema, section by section, in the order `defaults` prints it.
SCHEMA = {
    "schema": _k(SCHEMA_NAME, "const", "always snel-config"),
    "version": _k(
        VERSION,
        "version",
        "required: the schema version; this snelkat reads 1",
        required=True,
    ),
    "fields": {
        "fcal": _k([], "fields", f"flux calibrators: {FIELD_DOC}"),
        "bpcal": _k(
            [], "fields", f"bandpass calibrators (empty: the fcal fields): {FIELD_DOC}"
        ),
        "gcal": _k([], "fields", f"gain (secondary) calibrators: {FIELD_DOC}"),
        "xcal": _k([], "fields", f"polarisation-angle calibrators: {FIELD_DOC}"),
        "target": _k([], "fields", f"targets: {FIELD_DOC}"),
    },
    "data": {
        "weights": _k(
            "as_is",
            "choice",
            "as_is: WEIGHT_SPECTRUM, else WEIGHT per channel; uniform: 1 (CARACal's "
            "prep.specweights), used in memory by calibrate",
            ("as_is", "uniform"),
        ),
        "write_weights": _k(
            False,
            "bool",
            "true (needs weights: uniform): the apply stage first writes WEIGHT, SIGMA "
            "and WEIGHT_SPECTRUM = 1 (and SIGMA_SPECTRUM if present) on every row, as "
            "CASA initweights(wtmode='ones', dowtsp=True) and CARACal's "
            "prep.specweights: uniform, so tools reading the MS later see the weights "
            "snelkat used; the original weights are kept as weight version "
            "snel_original (snel weightversions; issue #536) (issue #48, "
            "research/calwt-48.md)",
        ),
        "scans": _k([], "ints", "SCAN_NUMBERs to use (empty: every scan)"),
        "memory_limit_gb": _k(
            8.0,
            "memory",
            "peak resident memory a stage may use, GiB; flag, calibrate and apply "
            "chunk by time and row to stay within it (research/w3-chunking.md); "
            "gemclean (image, selfcal) refuses when its estimate is above it "
            "(research/gemclean-memlimit.md); auto: the smallest of the heavy-lock "
            "booking, the cgroup limit, the Slurm job's memory and 80 % of the "
            "memory available (issue #251)",
        ),
        "chunk_rows": _k(
            None,
            "int?",
            "a cap on the rows of every chunk (null: what memory_limit_gb allows); "
            "a solve chunk still holds one solution interval",
        ),
        "executor": _k(
            "local",
            "choice",
            "where chunk tasks run: local, this machine (research/chunk-task-api.md); "
            "spool, workers on any nodes serving data.spool "
            "(research/multinode-executor.md); dask, Dask workers through "
            "distributed, an optional dependency (research/multinode-4.md)",
            ("local", "spool", "dask"),
        ),
        "spool": _k(
            None,
            "str?",
            "executor spool: an absolute directory on a filesystem every worker "
            "mounts; start workers with python -m snel.core_spool worker DIR",
        ),
        "spool_wait_s": _k(
            600.0,
            "float",
            "executor spool: seconds to wait with no live worker before failing",
        ),
        "dask_address": _k(
            None,
            "str?",
            "executor dask: the scheduler of workers you started (tcp://host:8786; "
            "null: start the cluster data.dask_cluster names)",
        ),
        "dask_cluster": _k(
            "local",
            "choice",
            "executor dask without dask_address: local, data.processes worker "
            "processes on this machine; slurm or pbs, one dask-jobqueue job per "
            "worker (docs/howto/cluster.md)",
            ("local", "slurm", "pbs"),
        ),
        "dask_threads": _k(
            None,
            "int?",
            "executor dask: the rayon threads (cores) of each worker, which runs "
            "one Dask thread; needed for slurm and pbs (null with local: data.threads "
            "shared out among the workers)",
        ),
        "dask_memory_gb": _k(
            None,
            "float?",
            "dask_cluster slurm or pbs: memory of each worker job, GB (null: "
            "memory_limit_gb / processes + 2)",
        ),
        "dask_walltime": _k(
            "04:00:00", "str", "dask_cluster slurm or pbs: each worker job's walltime"
        ),
        "dask_queue": _k(
            None, "str?", "dask_cluster slurm or pbs: the partition or queue"
        ),
        "dask_account": _k(
            None, "str?", "dask_cluster slurm or pbs: the account or project"
        ),
        "dask_directives": _k(
            [],
            "strs",
            "dask_cluster slurm or pbs: more #SBATCH or #PBS header lines, as given",
        ),
        "dask_prologue": _k(
            [],
            "strs",
            "dask_cluster slurm or pbs: shell lines run before the worker starts "
            "(module load, source of a venv)",
        ),
        "dask_interface": _k(
            None,
            "str?",
            "dask_cluster slurm or pbs: the network interface workers and the "
            "scheduler use (such as ib0)",
        ),
        "dask_wait_s": _k(
            600.0,
            "float",
            "executor dask: seconds to wait for a first worker before failing",
        ),
        "processes": _k(
            1,
            "processes",
            "processes for the chunk tasks of flag, the complex solve and complex "
            "apply (1: in this process; executor spool: the workers planned for; "
            "executor dask: the workers planned for, and started by a local, slurm "
            "or pbs cluster); "
            "each plans its chunks under memory_limit_gb / processes; results do "
            "not depend on it; auto (executor local): the booked or job cores / 4, "
            "at most one per 2 GiB of memory_limit_gb (issue #289)",
        ),
        "threads": _k(
            None,
            "int?",
            "the rayon threads the processes share when processes > 1 (null: "
            "RAYON_NUM_THREADS, which tools/heavy_lock.py run sets to the hold's "
            "slots, else the CPU count)",
        ),
    },
    "flag": {
        "flagger": _k(
            "tricolour",
            "choice",
            "the Tricolour 0.2.1 port (research/core-d-tricolour.md)",
            ("tricolour",),
        ),
        "strategy": _k(
            None,
            "strategy",
            "required: a Tricolour strategy YAML, such as CARACal's "
            "mk_rfi_flagging_calibrator_fields_firstpass.yaml (relative to this file), "
            "or a name: tricolour:default (shipped), caracal:calibrator_firstpass, "
            "caracal:calibrator_secondpass, caracal:target_firstpass (fetched once, "
            "SHA-256 checked; issue #197), or a map from roles, calibrators or FIELD "
            "names to one of those each, such as {calibrators: cal.yaml, target: "
            "tricolour:default} (issue #199)",
        ),
        "fields": _k(["all"], "fields", f"fields to flag: all, roles or {FIELD_DOC}"),
        "pre": _k(
            [],
            "flagdata_steps",
            "flagdata calls run in order before the strategy, in the stage's write-back "
            "session and flag version (issue #201), such as [{mode: shadow}, {mode: quack, "
            "quackinterval: 8}]: CASA's keywords, as snel flagdata takes them, on "
            "their own selection (not flag.fields)",
        ),
        "column": _k("DATA", "column", "the visibilities flagged"),
        "static_masks": _k(
            "tricolour",
            "choice",
            "tricolour: the two masks shipped with Tricolour 0.2.1; none",
            ("tricolour", "none"),
        ),
        "write": _k(
            "replace",
            "choice",
            "replace: FLAG becomes the strategy's flags, as Tricolour writes them; "
            "or: OR with the flags already there",
            ("replace", "or"),
        ),
        "known_rfi": _k(
            "none",
            "choice",
            "a known-RFI preset OR-ed into FLAG before the strategy (issue #59, "
            "research/solver-flags.md 3.3): none; meerkat_l: MeerKAT L band, three "
            "ranges on all baselines and 15 satellite and transmitter bands below "
            "600 m (oxkat's lists, snel.meerkat.KNOWN_RFI_L); meerkat_uhf: MeerKAT "
            "UHF band, the static masks' site lines (GSM-900, aviation, DME) on "
            "every baseline (issue #182); meerkat_s: MeerKAT S band, the Globalstar "
            "band 2483.5-2495.0 MHz (SARAO's S-band page) on every baseline "
            "(issue #183)",
            ("none", "meerkat_l", "meerkat_uhf", "meerkat_s"),
        ),
        "calibrator_model": {
            "mode": _k(
                "none",
                "choice",
                "none; smooth: on the calibrator fields (fcal, bpcal, gcal, xcal), "
                "the strategy flags the visibilities minus a per-baseline smooth "
                "model a(t) S(f) (research/cal-avg-flag.md), so that the "
                "uncalibrated band shape does not exceed noise-relative thresholds; "
                "experimental: measured no pass (loses antenna-local RFI; with a "
                "strategy whose windows are not scaled for averaging it flags more "
                "than native)",
                ("none", "smooth"),
            ),
            "width_mhz": _k(
                16.0,
                "float",
                "smooth: the running-median width of S(f) in MHz; features "
                "narrower than half of it stay out of the model",
            ),
        },
        "line_safe": {
            "protect": _k(
                [],
                "strs",
                "spectral line (#196, research/l1-line-gate.md): channel ranges, "
                "CASA-style (`1419.8~1421.3MHz`, `100~200`), where the strategy may "
                "not change a flag; after it, a row and correlation with more than "
                "growfreq % of the other channels flagged is flagged across them",
            ),
            "growfreq": _k(
                50.0,
                "float",
                "protect: the per cent of unprotected channels flagged above which "
                "the protected channels of that row and correlation are flagged "
                "(CASA flagdata extend's growfreq)",
            ),
            "galactic_hi": _k(
                "none",
                "choice",
                "none; calibrators: flag the channels overlapping 1419.8-1421.3 MHz "
                "on the calibrator fields (fcal, bpcal, gcal, xcal) before the "
                "strategy, so that the bandpass does not see Galactic HI "
                "(unmeasured at full size)",
                ("none", "calibrators"),
            ),
        },
        "residual": {
            "mode": _k(
                "off",
                "choice",
                "residual flagging inside calibrate, then a re-solve (issue #51, "
                "research/flag-residual.md): off; calibrators: the calibrator fields "
                "against their per-scan median",
                ("off", "calibrators"),
            ),
            "method": _k(
                "rang",
                "choice",
                "snelkat: antenna-factorised noise, persistence and guard; quartical: "
                "QuartiCal 0.2.7's mad_flags on the same residual",
                ("rang", "quartical"),
            ),
            "sigma": _k(5.0, "float", "cell threshold (quartical: threshold_bl)"),
            "global_sigma": _k(10.0, "float", "quartical only: threshold_global"),
            "persist": _k(
                3.0,
                "float",
                "snelkat only: a baseline's channel or dump whose mean z^2 exceeds this "
                "times the block's median",
            ),
            "guard": _k(
                0.8,
                "float",
                "snelkat only: no calibrator baseline is pushed past this flagged fraction",
            ),
            "tripwire": _k(
                0.05,
                "float",
                "fail the stage when the flagged fraction of the K, G, B, Gsec or F "
                "solutions rises by more than this in the re-solve",
            ),
        },
    },
    "calibrate": {
        "solver_flags": {
            "mode": _k(
                "off",
                "choice",
                "residual flags at the gain solve (issue #58, research/solver-flags.md): "
                "after each G or B solve, flags on the residual d - g_p m g_q^* per "
                "solution interval, then a re-solve; off; quartical: QuartiCal 0.2.7's "
                "mad_flags rule; snelkat: antenna-factorised noise and persistence",
                ("off", "quartical", "rang"),
            ),
            "terms": _k(
                ["G", "B"],
                "strs",
                "the terms flagged: a type, G (every G term, such as G and Gsec) or B, "
                "or the name of a G or B term, such as Gsec",
            ),
            "rounds": _k(
                2, "int", "flag passes, each followed by a re-solve of the term"
            ),
            "sigma": _k(5.0, "float", "cell threshold (QuartiCal: threshold_bl)"),
            "global_sigma": _k(10.0, "float", "quartical only: threshold_global"),
            "persist": _k(
                3.0,
                "float",
                "snelkat only: a baseline's channel or dump whose mean z^2 exceeds this "
                "times the interval's median",
            ),
            "guard": _k(
                0.8,
                "float",
                "no baseline is pushed past this flagged fraction within a solution "
                "interval (1: off)",
            ),
            "min_cells": _k(
                8,
                "int",
                "a baseline with fewer unflagged cells in an interval gets none",
            ),
            "tripwire": _k(
                0.05,
                "float",
                "fail the stage when a term's flagged-solution fraction rises by more "
                "than this between its first solve and its last re-solve",
            ),
        },
        "model": {
            "source": _k(
                "unity",
                "choice",
                "unity: a 1 Jy point at the phase centre; column: an existing column; "
                "setjy, manual, lsm: written to MODEL_DATA on the primary fields "
                "(snel.calmodels), then solved against",
                ("unity", "column", "setjy", "manual", "lsm"),
            ),
            "column": _k("MODEL_DATA", "column", "the model column for source: column"),
            "standard": _k(
                None,
                "str?",
                "setjy flux standard: Stevens-Reynolds 2016 (SR2016, the default), "
                "Perley-Butler 2010 (PB2010), Perley-Butler 2017 (PB2017), Baars, "
                "CARACal 2016 (caracal); for a manual model use source: manual",
            ),
            "extrapolate": _k(
                False,
                "bool",
                "setjy: evaluate the standard's polynomial outside its valid "
                "frequency range (warned, and recorded in the calibrate receipt); "
                "false refuses channels outside it",
            ),
            "flux_jy": _k(
                None, "floats?", "manual: Stokes I, Q, U, V in Jy at reffreq_hz"
            ),
            "spix": _k(None, "floats?", "manual: spectral index coefficients (log10)"),
            "reffreq_hz": _k(None, "float?", "manual: the reference frequency"),
            "polindex": _k(None, "floats?", "manual: fractional polarisation"),
            "polangle": _k(None, "floats?", "manual: polarisation angle, radians"),
            "rotmeas": _k(None, "float?", "manual: rotation measure, rad m^-2"),
            "lsm": _k(
                None, "path?", "a Tigger .lsm sky model, such as pks1934-638.lsm"
            ),
        },
        "refant": _k(
            None,
            "refant",
            "reference antenna: a name, an id, a list, auto (CARACal's choice) or "
            "auto-quality (by the calibrators' flags and amplitudes, issue #96); "
            "null: auto, or antenna 0 when no antenna qualifies (task E2)",
        ),
        "refantmode": _k(
            "flex",
            "choice",
            "flex or strict, as CASA; for K, flex also falls back along the refant list (issue #53)",
            ("flex", "strict"),
        ),
        "refant_maxdist": _k(
            1000.0,
            "float",
            "refant auto: metres from the array centre at most (CARACal's maxdist)",
        ),
        "refant_minbase": _k(
            150.0,
            "float",
            "refant auto: metres to every other antenna at least (CARACal's minbase)",
        ),
        "uvrange": _k(
            "", "str", "baselines used by G, B, F and polcal solves, such as >150"
        ),
        "minsnr": _k(None, "float?", "solutions below this SNR are flagged (CASA: 3)"),
        "minblperant": _k(None, "int?", "baselines per antenna needed (CASA: 4)"),
        "average_time": _k(
            False,
            "bool",
            "K, G, B, F, Gpol, KCROSS, Xf and Df solve on data and model averaged "
            "in time within each solution interval (CASA's pre-averaging: weighted "
            "means after the pre-applies and P, weight the sum, per baseline, "
            "channel and correlation; Gpol, KCROSS, Xf and Df with P never across "
            "scans or more than 5 deg of parallactic angle); false: every row "
            "solved (task E2)",
        ),
        "average_freq": _k(
            False,
            "bool",
            "G, F and Gpol solve on data and model averaged over the window's "
            "channels (CASA's G-type estimator: weighted means after the "
            "pre-applies and P, per row and correlation); false: every channel "
            "a sample of one frequency bin (task E2)",
        ),
        "casa_phase_weights": _k(
            False,
            "bool",
            "calmode p solves (Gpol, and G with calmode p) use CASA's phase-only "
            "datum: data divided by the model per channel with weight w|M|^2, "
            "averaged, then normalised to unit amplitude with the weight times "
            "the amplitude squared; needs average_freq; false: QuartiCal's "
            "phase kernel weighting (task A3, research/e2b-misses.md 9.26)",
        ),
        "phase_least_squares": _k(
            False,
            "bool",
            "calmode p solves (Gpol, and G with calmode p) minimise the weighted "
            "least-squares cost, as DDECal's phase-only modes: the CASA datum "
            "with weight |sum w V conj(M)| instead of its square; needs "
            "average_freq, excludes casa_phase_weights; unmeasured at full size "
            "(issue #428, research/phase-lsq-428.md)",
        ),
        "xf_calwt": _k(
            True,
            "bool",
            "Xf solves weight each cell as CASA's calwt scales it by the "
            "pre-applied tables: times F(p) F(q), F the antenna's channel mean "
            "of |J|^2 per hand (|G|^2 times the mean |B|^2), as CASA 6.7.6.14's "
            "polcal does (default since issue #458); false: 1/SIGMA^2 unscaled, "
            "the numbers before 0.7.0 (research/xf-gap.md, research/xf-calwt-458.md)",
        ),
        "k_calwt": _k(
            False,
            "bool",
            "K solves (not KCROSS) weight each cell as CASA's calwt scales it by the "
            "pre-applied tables that correct the data: times F(p) F(q), F per "
            "antenna and hand the product of CASA's calcWtScale per table "
            "(|B|^2's channel mean, the tables that correct a K solve's data being B only); false: unscaled "
            "(research/calwt-terms.md)",
        ),
        "g_calwt": _k(
            False,
            "bool",
            "G solves (calmode ap or p; not F) weight each cell as CASA's calwt scales it by the "
            "pre-applied tables that correct the data: times F(p) F(q), F per "
            "antenna and hand the product of CASA's calcWtScale per table "
            "(|B|^2's channel mean of a pre-applied B (K scales by 1)); false: unscaled "
            "(research/calwt-terms.md)",
        ),
        "gpol_calwt": _k(
            False,
            "bool",
            "Gpol solves weight each cell as CASA's calwt scales it by the "
            "pre-applied tables that correct the data: times F(p) F(q), F per "
            "antenna and hand the product of CASA's calcWtScale per table "
            "(|B|^2's channel mean of a pre-applied B (G, K scale by 1)); false: unscaled "
            "(research/calwt-terms.md)",
        ),
        "kcross_calwt": _k(
            False,
            "bool",
            "KCROSS solves weight each cell as CASA's calwt scales it by the "
            "pre-applied tables that correct the data: times F(p) F(q), F per "
            "antenna and hand the product of CASA's calcWtScale per table "
            "(|B|^2's channel mean of a pre-applied B); false: unscaled "
            "(research/calwt-terms.md)",
        ),
        "df_calwt": _k(
            False,
            "bool",
            "Df solves weight each cell as CASA's calwt scales it by the "
            "pre-applied tables that correct the data: times F(p) F(q), F per "
            "antenna and hand the product of CASA's calcWtScale per table "
            "(|G|^2 times |B|^2's channel mean); false: unscaled "
            "(research/calwt-terms.md)",
        ),
        "k_error": _k(
            "diagonal",
            "str",
            "the delay error of delay_and_offset K solves (PARAMERR): diagonal, "
            "each antenna's own block of the Hessian with the noise the weights "
            "give (low by 1.2-2x, more where a pre-applied bandpass left the "
            "weights wrong); sandwich, the whole interval's Hessian with every "
            "antenna's covariance and the residuals' sandwich, referenced to the "
            "interval's refant, which matches the delays' scatter over noise draws "
            "(issue #101, docs/limits.md)",
            ("diagonal", "sandwich"),
        ),
        "k_zero_start": _k(
            False,
            "bool",
            "K solves also run from zero delays and keep, per solution interval, "
            "the run with the lower weighted residual; guards against the FFT "
            "start (refant baselines only) landing on a sidelobe of a sparsely "
            "sampled interval; false: the FFT start alone (research/"
            "calchain-floor.md section 12)",
        ),
        "bandpass_model_divided": _k(
            False,
            "bool",
            "B solves divide the pre-applied data by the model (which the K and "
            "G pre-applies corrupt) before averaging, with weight w|M|^2 and "
            "model 1, as CASA's divideCorrByModel; matters with average_time "
            "and K or G varying inside the B interval; false: data and model "
            "averaged separately (task e2a-3b-diag, research/e2a-3b-diag.md)",
        ),
        "primary": {
            "field": _k(["fcal"], "fields", "fields of the primary solves"),
            "terms": _k([{"type": "complex"}], "terms", "terms solved in order"),
        },
        "secondary": {
            "field": _k(["gcal"], "fields", "fields of the secondary solves"),
            "terms": _k([], "terms", "terms solved in order, such as G, A, F"),
        },
        "polcal": {
            "field": _k(["xcal"], "fields", "fields of the polarisation solves"),
            "terms": _k([], "terms", "Gpol, KCROSS, Xf on xcal; Df with field: fcal"),
            "model": {
                "source": _k(
                    "nrao",
                    "choice",
                    "the model Gpol, KCROSS and Xf solve against: nrao, Perley and "
                    "Butler (2017)'s Stokes I with CARACal's nrao_xcal.yml polarisation "
                    "(3C286, 3C138; snel.calmodels.NRAO_XCAL) written "
                    "to MODEL_DATA on their fields; pb2013, the same Stokes I "
                    "with Perley and Butler (2013)'s polarisation, "
                    "for 3C286 at 1.45-3.75 GHz (S band; snel.calmodels.PB2013_XCAL); "
                    "column: an existing column",
                    ("nrao", "pb2013", "column"),
                ),
                "name": _k(
                    None,
                    "str?",
                    "nrao: 3C286, 3C138 or an alias such as J1331+3030; pb2013: "
                    "3C286 or an alias (null: the field's name)",
                ),
                "column": _k("MODEL_DATA", "column", "the model column for column"),
            },
            "frame": _k(
                "casa",
                "choice",
                "the parallactic-angle frame (snel.cal_pol; C6's provisional owner "
                "decision 1): casa, CASA's parang=True; snelkat, geodetic and ICRS north",
                ("casa", "rang"),
            ),
            "feed_angle_rotation": _k(
                None,
                "float?",
                "degrees: the RECEPTOR_ANGLE of both receptors of every antenna used "
                "for P, in memory (CARACal writes it into FEED; MeerKAT: -90); null: "
                "FEED's",
            ),
            "extendflags": _k(
                False,
                "bool",
                "CASA flagdata mode=extend with CARACal's settings on the Gpol, "
                "KCROSS and Xf fields, then the Df fields, before the polcal solves",
            ),
        },
    },
    "apply": {
        "column": _k("CORRECTED_DATA", "column", "the column written"),
        "applymode": _k(
            "calflag", "choice", "as CASA applycal", ("calflag", "calflagstrict")
        ),
        "calwt": _k(
            False,
            "bool",
            "scale the weights by the gains (CASA: G, T and B only; no effect on "
            "complex)",
        ),
        "parang": _k(
            False,
            "bool",
            "correct by the parallactic angle after the tables, in "
            "calibrate.polcal.frame (needed when Gpol, KCROSS, Xf or Df are applied)",
        ),
        "parang_flags": _k(
            "spread",
            "choice",
            "P's flags: spread, CASA's (a cell with any correlation flagged after "
            "the tables is flagged in all four); none, the tables' flags only",
            ("spread", "none"),
        ),
        "targets": _k(
            [],
            "targets",
            "what is applied to which fields (empty: every complex term to the "
            "fields it was solved on)",
        ),
        "target_flag": {
            "strategy": _k(
                None,
                "str?",
                "issue #184: a Tricolour strategy (a name such as tricolour:default "
                "or caracal:<name>, or a path relative to this file) run on the "
                "corrected data of target_flag.fields after the tables, its flags "
                "OR'd into FLAG in apply's write-back session (CARACal's flag worker "
                "on the corrected target); null: no pass",
            ),
            "fields": _k(
                ["target"],
                "fields",
                f"target_flag: fields to flag: roles or {FIELD_DOC}",
            ),
            "subtract_model": _k(
                False,
                "bool",
                "target_flag: flag apply.column - MODEL_DATA (the residual) rather "
                "than apply.column",
            ),
        },
        "reweight": {
            "mode": _k(
                "off",
                "learned_mode",
                "empirical weights after apply (issue #55, research/apply-reweight.md): "
                "off; stokes_v, from V = (XY - YX)/2i of the corrected data (linear "
                "feeds, empty V sky); stokes_v_diff, from adjacent dumps' V "
                "differences, which cancel slowly varying V (issue #417, unmeasured "
                "on real data); residual, from CORRECTED_DATA - MODEL_DATA, as "
                "CASA statwt(datacolumn='residual')",
                ("off", "residual", "stokes_v", "stokes_v_diff"),
            ),
            "chanbin": _k(16, "int", "reweight: channels per block"),
            "timebin": _k(
                "scan",
                "str",
                "reweight: scan (one block per scan) or seconds, such as 120s",
            ),
            "statistic": _k(
                "clipped",
                "choice",
                "reweight: mad, (1.4826 MAD)^2, robust; classic, CASA statwt's variance; "
                "clipped, a 3-sigma clipped variance, robust and as efficient as classic "
                "(issue #48, research/weights-48.md)",
                ("classic", "mad", "clipped"),
            ),
            "minsamp": _k(
                200,
                "int",
                "reweight: valid samples a block needs, else it is filled or 0",
            ),
            "smooth": _k(
                5,
                "int",
                "reweight: running median over channel blocks that fills short blocks, "
                "then the baseline's median (0: none, short blocks get weight 0)",
            ),
            "fill": _k(
                True,
                "bool",
                "reweight: fill blocks still short after smooth from the same baseline "
                "pooled over the field's scans, then the scan's median over baselines "
                "(issue #48); false: they get weight 0, as statwt",
            ),
        },
    },
    "image": {
        "imager": _k("gemclean", "choice", "the imager", ("gemclean",)),
        "gemclean": _k(
            "auto",
            "str",
            "the gemclean to run; auto: the installed extension's "
            "(python -m snel.gemclean), else the path of a gemclean binary",
        ),
        "fields": _k(["target"], "fields", "one image per field"),
        "column": _k(
            "auto",
            "column",
            "auto: CORRECTED_DATA once this run's apply has finished, else DATA",
        ),
        "name": _k("image", "str", "the file prefix in <run>/image/<field>/"),
        "size": _k(None, "size", "required: width and height in pixels, even"),
        "scale": _k(
            None,
            "angle",
            "required: pixel size with a unit (mas, asec, amin, deg), such as 2asec",
        ),
        "weight": _k(
            "briggs",
            "choice",
            "natural, uniform or briggs",
            ("natural", "uniform", "briggs"),
        ),
        "robust": _k(0.0, "float", "Briggs robustness"),
        "niter": _k(1000000, "int", "maximum number of components"),
        "auto_threshold": _k(
            3.0, "float?", "stop at this many robust sigma of the residual"
        ),
        "threshold": _k(None, "float?", "stop at this many Jy"),
        "gain": _k(None, "float?", "loop gain (null: gemclean's 0.1)"),
        "mgain": _k(
            None, "float?", "major-cycle gain (null: gemclean's measured rule)"
        ),
        "nmiter": _k(None, "int?", "maximum major cycles (null: gemclean's 20)"),
        "threads": _k(
            None,
            "int?",
            "worker threads (null: gemclean's default, RAYON_NUM_THREADS, which "
            "tools/heavy_lock.py run sets to the hold's slots, else all cores)",
        ),
        "wgridder_accuracy": _k(
            1e-4,
            "float",
            "gridder accuracy (single precision at 1e-5 or coarser; task G7)",
        ),
        "extra_args": _k([], "strs", "more gemclean options, passed as given"),
        "channels_out": _k(1, "int", "output channels"),
        "join_channels": _k(False, "bool", "join the output channels"),
        "fit_spectral_pol": _k(
            None, "int?", "terms of the polynomial fit across joined channels"
        ),
        "average_channels": _k(
            1, "int", "adjacent channels averaged before imaging (snelkat's own)"
        ),
        "average_channels_max_loss": _k(
            None,
            "float?",
            "average fewer channels when the predicted peak loss at the image "
            "half-width is above this fraction (research/gate3c-averaging.md; "
            "null: average_channels as given, with a warning above 1 %)",
        ),
        "auto_mask": _k(
            None,
            "float?",
            "radler's automatic mask at this many sigma (WSClean's -auto-mask; needs mgain)",
        ),
        "abs_auto_mask": _k(
            None, "float?", "the automatic mask at this many Jy (-abs-auto-mask)"
        ),
        "fast_subminor": _k(
            None,
            "bool?",
            "null enables fast Högbom sub-minor loops with the -mgain or "
            "-minor-to-threshold rule, true requires them, false restores the 0.7 defaults",
        ),
        "auto_mask_nmiter": _k(
            None,
            "int?",
            "major cycles after the mask is made (null allows 12 with fast "
            "Högbom sub-minor loops, 2 otherwise)",
        ),
        "fits_mask": _k(
            None,
            "path?",
            "a FITS mask of the image's size, one plane (relative to this file); "
            "with multiscale it confines the component centres, not the scale shapes",
        ),
        "taper_gaussian": _k(
            None,
            "angle_asec?",
            "a Gaussian taper, such as 10asec (a plain number is asec)",
        ),
        "taper_tukey": _k(
            None, "float?", "Tukey transition below maxuv_l, wavelengths"
        ),
        "taper_inner_tukey": _k(
            None, "float?", "Tukey transition above minuv_l, wavelengths"
        ),
        "minuv_l": _k(None, "float?", "shortest uv distance imaged, wavelengths"),
        "maxuv_l": _k(None, "float?", "longest uv distance imaged, wavelengths"),
        "minuvw_m": _k(None, "float?", "shortest baseline |uvw| imaged, metres"),
        "maxuvw_m": _k(None, "float?", "longest baseline |uvw| imaged, metres"),
        "uvrange": _k(
            "",
            "str",
            "refused when set: use minuv_l, maxuv_l, minuvw_m and maxuvw_m",
        ),
        "multiscale": _k(False, "bool", "multiscale CLEAN (WSClean's -multiscale)"),
        "multiscale_scales": _k(
            None, "floats?", "scales in pixels (null: WSClean's automatic scales)"
        ),
        "multiscale_max_scales": _k(
            None, "int?", "at most this many automatic scales (null: all that fit)"
        ),
        "multiscale_scale_bias": _k(
            None, "float?", "bias towards larger scales, lower is stronger (null: 0.6)"
        ),
        "multiscale_shape": _k(
            "tapered-quadratic",
            "choice",
            "the scale shape",
            ("tapered-quadratic", "gaussian"),
        ),
        "multiscale_gain": _k(
            None, "float?", "a sub-minor loop takes its peak down by this (null: 0.2)"
        ),
        "multiscale_fourier_resync": _k(
            None,
            "bool?",
            "the minor loop's resync as one Fourier product per channel: the same image "
            "up to rounding, faster, one more cache (null: on where it applies, else the "
            "per-loop resync; true: refused where it cannot; false: the per-loop resync)",
        ),
        "pol": _k("I", "str", "polarisations, such as I or IQUV"),
        "join_polarizations": _k(False, "bool", "join the polarisations"),
        "write_model": _k(
            False,
            "bool",
            "predict the model images into MODEL_DATA after imaging, as WSClean does "
            "(through write-back; task G6)",
        ),
        "primary_beam": _k(
            "none",
            "choice",
            "none, katbeam or mauch: also write <name>-pb.fits (the Stokes I power "
            "beam, azimuthally averaged) and <name>-image-pb.fits (the restored image "
            "divided by it) per channel and MFS, as WSClean's -apply-primary-beam "
            "(issue #166; Stokes I only; S band has no katbeam model)",
            ("none", "katbeam", "mauch"),
        ),
        "primary_beam_limit": _k(
            0.005,
            "float",
            "image-pb pixels where the beam is below this are blank (WSClean's "
            "-primary-beam-limit)",
        ),
        "alpha_pb": _k(
            False,
            "bool",
            "also write <name>-alpha-pb.fits and <name>-alpha-pb-error.fits: the "
            "spectral index fitted per pixel over the beam-corrected channel images "
            "(issue #167; needs primary_beam and two or more output channels)",
        ),
        "alpha_snr": _k(
            10.0,
            "float",
            "alpha_pb pixels need the MFS image at least this many times its "
            "residual rms",
        ),
    },
    "selfcal": {
        "rounds": _k(
            2,
            "int",
            "calibration rounds (CARACal's cal_niter): each images, predicts the "
            "model, solves and applies; a final image follows",
        ),
        "terms": _k(
            [{"type": "Sp"}, {"type": "Sa"}],
            "terms",
            "one term per round, the last repeating (CARACal's gain_matrix_type): "
            "phase then amplitude (owner decision 1 of C1); Sd is CARACal's Fslope; "
            "a term's own minuvw_m and gain_clip replace the stage's for its rounds",
        ),
        "input_column": _k(
            "CORRECTED_1GC",
            "column",
            "the 1GC-corrected data solved; CORRECTED_1GC is copied from "
            "apply.column after this run's apply",
        ),
        "model_column": _k(
            "MODEL_DATA",
            "column",
            "the model of each round's image, solved against when write_model is true",
        ),
        "write_model": _k(
            False,
            "bool",
            "predict each round's model into model_column and solve against the "
            "column; false: predicted in memory inside the solve, the same "
            "solutions, model_column not written (P9, research/p9-selfcal-io.md)",
        ),
        "apply_in_imager": _k(
            False,
            "bool",
            "rounds before the last write FLAG only, not output_column; the next "
            "round's image reads input_column with the round's gains applied by "
            "GeMClean's reader, the same values (P9 apply half, "
            "research/p9-selfcal-io.md section 6); false: every round writes "
            "output_column",
        ),
        "output_column": _k("CORRECTED_DATA", "column", "the column written"),
        "refant": _k(
            None,
            "refant",
            "reference antenna (null: calibrate.refant); auto: the first of "
            "CARACal's choice",
        ),
        "average_time": _k(
            False,
            "bool",
            "Sp and Sa solve on data and model averaged in time within each "
            "solution interval (calibrate.average_time's estimator; CubiCal "
            "solves every sample); false: every row solved (task E2)",
        ),
        "gain_clip": _k(
            [0.5, 2.0],
            "floats",
            "gain amplitudes kept, [low, high] (CARACal's cal_gain_cliplow and "
            "cliphigh); [] for none",
        ),
        "minuvw_m": _k(
            0.0, "float", "baselines shorter than this (metres) are not solved"
        ),
        # Task C5b (research/c5b-selfcal-masks.md): CARACal's per-image lists,
        # indexed by image (1 to rounds + 1, the final image last), the last
        # entry repeating; empty lists leave the image section as it is.
        "clean_cutoff": _k(
            [],
            "floats",
            "per image, the auto_threshold (sigma) of image 1, 2, ..., the final "
            "image, the last repeating (CARACal's clean_cutoff); []: image.auto_threshold",
        ),
        "cleanmask_method": _k(
            [],
            "strs",
            "per image, the mask: wsclean (gemclean's -auto-mask at cleanmask_thr), "
            "breizorro (snel.mask on the image before, above "
            "cleanmask_thr times its noise map; for image 1 the image stage's "
            "image of the same run), "
            "none, or a FITS mask path (relative to this file; {field} is the "
            "field name); the last "
            "repeating (CARACal's cleanmask_method); []: image's mask settings",
        ),
        "cleanmask_thr": _k(
            [],
            "floats",
            "per image, the automatic mask's sigma where cleanmask_method is wsclean "
            "and the mask threshold where it is breizorro (there 6.5 when not given), "
            "the last repeating (CARACal's cleanmask_thr)",
        ),
        # Issue #551 (research/shallow-mask-551.md): a shallow clean without
        # the breizorro mask first, then the deep clean inside it.
        "cleanmask_shallow": _k(
            [],
            "floats",
            "per image, where cleanmask_method is breizorro: clean to this many "
            "sigma without the mask first (gemclean -auto-mask with "
            "-fits-mask-after-auto), then inside the automatic mask or the "
            "breizorro mask; the last repeating; []: the breizorro mask from the "
            "first component",
        ),
        "cleanmask_boxsize": _k(
            50, "int", "breizorro masks: the side of the noise map's box in pixels"
        ),
        "cleanmask_dilate": _k(
            0,
            "int",
            "breizorro masks: grow the mask by a disc of this radius in pixels",
        ),
        "cleanmask_fill_holes": _k(
            False, "bool", "breizorro masks: fill the closed holes of the mask"
        ),
        # research/selfcal-madflags.md: CARACal's madmax (CubiCal flag_madmax)
        # as QuartiCal's mad_flags, one pass after each Sd solve. Issue #436
        # (owner 2026-12-10, research/flux-gap-65-repeat.md): on by default
        # when every term is Sd, CARACal's Fslope selfcal.
        "solver_flags": {
            "mode": _k(
                "auto",
                "choice",
                "residual flags after each selfcal solve (research/selfcal-madflags.md, "
                "CARACal's madmax): quartical: QuartiCal 0.2.7's mad_flags rule "
                "on d - g_p m g_q^* per solution interval, OR-ed into FLAG before the "
                "apply, one pass and no re-solve, Sd terms only; auto (default): "
                "quartical when every term is Sd (CARACal's Fslope), off otherwise; "
                "off: no pass",
                ("auto", "off", "quartical"),
            ),
            "sigma": _k(10.0, "float", "cell threshold (QuartiCal: threshold_bl)"),
            "global_sigma": _k(
                10.0, "float", "global threshold (QuartiCal: threshold_global)"
            ),
        },
    },
    # Issue #218 (research/spectral-line-scope.md section 2a): the line stage,
    # CARACal 1.2.2's line worker in snelkat's steps; `snel line caracal`
    # maps a CARACal line section onto these keys or refuses by key name.
    "line": {
        "field": _k(["target"], "fields", f"the line field: target or {FIELD_DOC}"),
        "line_name": _k("HI", "str", "a name for the cubes (CARACal line_name)"),
        "restfreq": _k(
            "1.420405752GHz", "str", "the rest frequency (velocity axis, BEAMS)"
        ),
        "transfer_model": {
            "name": _k(
                None,
                "path?",
                "model images NAME-model.fits or NAME-000k-model.fits of the "
                "continuum (selfcal on an averaged copy), predicted into MODEL_DATA "
                "at the native channels first (L4); null: MODEL_DATA as it is",
            ),
            "channels_out": _k(1, "int", "the model images' channel count"),
            "spectral_pol": _k(
                None,
                "int?",
                "a per-pixel polynomial of this degree in frequency (null: each "
                "channel takes its group's image, as WSClean -predict)",
            ),
        },
        "subtract_model": _k(
            True,
            "bool",
            "CORRECTED_DATA -= MODEL_DATA first (L5, CARACal subtractmodelcol); a "
            "second subtraction is skipped",
        ),
        "uvlin": {
            "enable": _k(True, "bool", "subtract a uv polynomial continuum (L7)"),
            "fitorder": _k(1, "int", "its order"),
            "fitspw": _k(
                "",
                "str",
                "the line-free channels it is fitted on, CASA-style; empty: all",
            ),
        },
        "doppler": {
            "enable": _k(True, "bool", "regrid to a new MS in `frame` (L6)"),
            "frame": _k("bary", "choice", "the output frame", ("bary", "lsrk", "topo")),
            "changrid": _k(
                "auto",
                "str",
                "auto: the grid every row covers (CARACal's rule); or "
                "'nchan,start,width' with units (Hz or km/s)",
            ),
            "interpolation": _k(
                "nearest",
                "choice",
                "nearest (CARACal's) or linear in frequency",
                ("nearest", "linear"),
            ),
            "one_pass": _k(
                False,
                "bool",
                "subtract the model and the uv continuum as the regrid reads each "
                "chunk, writing only the regridded MS and leaving the input MS as "
                "it is (issue #221; the same output MS as the steps one by one)",
            ),
        },
        "cube": {
            "enable": _k(True, "bool", "image a cube channel by channel (L8, L10)"),
            "firstchan": _k(0, "int", "the first channel imaged"),
            "nchans": _k(0, "int", "channels imaged; 0: all from firstchan"),
            "npix": _k([900, 900], "size", "image size in pixels"),
            "cell": _k(2.0, "float", "pixel size in arcsec"),
            "padding": _k(1.2, "float", "gemclean -padding"),
            "weight": _k(
                "briggs",
                "choice",
                "visibility weighting",
                ("briggs", "natural", "uniform"),
            ),
            "robust": _k(0.0, "float", "briggs robustness"),
            "taper": _k(0.0, "float", "Gaussian taper FWHM in arcsec; 0: none"),
            "niter": _k(1000000, "int", "clean iterations per channel"),
            "gain": _k(0.1, "float", "minor-cycle gain"),
            "mgain": _k(1.0, "float", "major-cycle gain"),
            "auto_mask": _k(10.0, "float", "gemclean -auto-mask (sigma)"),
            "auto_threshold": _k(0.5, "float", "gemclean -auto-threshold (sigma)"),
            "multiscale": _k(False, "bool", "multiscale clean"),
            "multiscale_scales": _k([], "ints", "scales in pixels; empty: automatic"),
            "multiscale_bias": _k(0.6, "float", "gemclean -multiscale-scale-bias"),
            "batch": _k(16, "int", "channels per gemclean process (memory)"),
            "mask_iterations": _k(
                2,
                "int",
                "imaging runs: the first with the auto-mask, each later one with a "
                "smooth+clip mask of the previous cube (L9; CARACal wscl_sofia_niter)",
            ),
            "mask_converge": _k(
                1.1,
                "float",
                "stop when the cube's rms fell by this factor or less since the "
                "previous run (CARACal wscl_sofia_converge)",
            ),
            "velocity": _k(False, "bool", "a radio-velocity axis (freq_to_vel)"),
            "drop_stokes": _k(False, "bool", "no Stokes axis (remove_stokes_axis)"),
            "extra_args": _k(
                [],
                "strs",
                "more gemclean options, e.g. [-no-fast-subminor] for the 0.7 Högbom defaults",
            ),
        },
        "mask": {
            "kernels_xy": _k([0.0, 3.0, 6.0], "floats", "Gaussian FWHM in pixels"),
            "kernels_z": _k([0, 3, 7, 15], "ints", "boxcar widths in channels"),
            "threshold": _k(4.0, "float", "in sigma"),
            "statistic": _k("mad", "choice", "the noise estimator", ("mad", "std")),
            "flux_range": _k(
                "negative",
                "choice",
                "the voxels the noise is measured on",
                ("negative", "positive", "full"),
            ),
            "scale_noise": _k(
                "spectral",
                "choice",
                "each channel by its own noise",
                ("spectral", "none"),
            ),
            "radius_xy": _k(3, "int", "linker merge radius, pixels"),
            "radius_z": _k(3, "int", "linker merge radius, channels"),
            "min_xy": _k(2, "int", "linker minimum size, pixels"),
            "min_z": _k(2, "int", "linker minimum size, channels"),
            "boxcar_f64": _k(
                False, "bool", "boxcar running sums in float64 (line-precision-547)"
            ),
        },
        "imcontsub": {
            "enable": _k(False, "bool", "image-plane continuum subtraction (L12)"),
            "order": _k(3, "int", "B-spline order"),
            "segments": _k(1000.0, "float", "knot spacing in km/s"),
            "fit_tol": _k(0.0, "float", "per cent of masked channels allowed"),
            "blank_noise": _k(
                0.0,
                "float",
                "make a spectrum NaN when its continuum under the mask is noisier "
                "than this many times the channel noise (0: keep all; #670)",
            ),
        },
        "qa": _k(True, "bool", "per-channel noise and flags as JSON (L13)"),
    },
    "average": {
        # research/flag-then-average-399.md: `snel run` flags the MS at
        # its own resolution, averages it into `out`, and runs the stages
        # after flag on `out` (#399). Off (chanbin 1, timebin 0) by default.
        "chanbin": _k(1, "int", "channels averaged after flag (1: no averaging)"),
        "timebin": _k(
            0.0, "float", "seconds averaged after flag, within scans (0: none)"
        ),
        "out": _k(
            None,
            "path?",
            "the averaged MS (default <ms stem>-avg<chanbin>[t<timebin>].ms beside the MS)",
        ),
    },
    "run": {
        # Owner decision E5-28 (research/e5-prereview.md): the chain, so that
        # `snel run` never images uncalibrated DATA by default; without
        # selfcal since issue #362 (owner decision 2026-12-14): the first run
        # gives the 1GC image in minutes, and selfcal is named when wanted.
        "stages": _k(
            [s for s in CHAIN_STAGES if s != "selfcal"],
            "stages",
            "stages of snel run, executed in the order flag, calibrate, apply, "
            "image, selfcal, line (default without selfcal: add it to self-calibrate; "
            "line only when listed)",
        ),
    },
}

# The swap contract of learned stages (task DL1, research/dl1-contract.md): the
# same `learned` key in every stage section, `off` by default; `off` leaves the
# stage hash and the receipts unchanged (stage_hash, snel.learned.hash_part).
LEARNED_KEYS = {
    "mode": _k(
        "off",
        "learned_mode",
        "off, or a learned mode (propose is the documented default when learning is "
        "on; replace only for products labelled approximate)",
        ("off", "propose", "settings", "replace"),
    ),
    "weights": _k(None, "path?", "the ONNX weights file of the learned mode"),
    "force": _k(
        False,
        "bool",
        "run a mode whose gates the weights file has not passed, or outside its "
        "envelope (experiments only; recorded in the receipt)",
    ),
}
for _stage in CHAIN_STAGES:
    SCHEMA[_stage]["learned"] = LEARNED_KEYS
del _stage

# Keys of a calibration term (each refers to research/c1-calibration-chain.md,
# 1.3). `None` means the term type's own default.
TERM_KEYS = {
    "type": _k(None, "choice", "the term", TERM_TYPES, required=True),
    "name": _k(None, "str?", "the table name (default: the type)"),
    "field": _k(None, "fields?", "fields solved (default: the section's)"),
    "solint": _k("inf", "solint", "inf, int, N integrations, or Ns (CASA seconds)"),
    "freqint": _k("inf", "solint", "complex, Sp, Sa: inf or N channels per solution"),
    "combine": _k(
        "",
        "str",
        "CASA combine, such as scan (Xf at solint inf: scan unless given, as "
        "CASA polcal and CARACal; combine: '' solves per scan)",
    ),
    "scan": _k(
        None,
        "scansel?",
        "the scans the term solves on, CASA's gaincal scan: 21, 17,21~23 or a "
        "list (default every scan)",
    ),
    "timerange": _k(
        None,
        "timerange?",
        "the times the term solves on, CASA's gaincal timerange, such as "
        "2026/03/01/20:10:00~20:40:00 or 20:10:00+00:30:00 (default all)",
    ),
    "calmode": _k(None, "choice?", "ap, p or a", ("ap", "p", "a")),
    "refant": _k(None, "refant", "overrides calibrate.refant"),
    "refantmode": _k(None, "choice?", "flex or strict", ("flex", "strict")),
    "uvrange": _k(None, "str?", "overrides calibrate.uvrange"),
    "minsnr": _k(None, "float?", "overrides calibrate.minsnr"),
    "minblperant": _k(None, "int?", "overrides calibrate.minblperant"),
    "preapply": _k([], "strs", "terms applied while solving, by name"),
    "interp": _k(
        [],
        "strs",
        "per pre-applied term: linear, nearest, linearvalid or nearestvalid "
        "(optionally <time>,<freq>); A: one, for every table it applies "
        "(default: the one mode of every table pre-applied in the section "
        "before it, else linear)",
    ),
    "gainfield": _k([], "strs", "per pre-applied term: a field, nearest or empty"),
    "fillgaps": _k(None, "int?", "B: channels bridged (CARACal: 70)"),
    "solnorm": _k(None, "bool?", "B: normalise"),
    "smodel": _k(None, "floats?", "F: a point model, such as [1, 0, 0, 0]"),
    "parang": _k(
        None, "bool?", "apply the parallactic angle while solving (default true)"
    ),
    "preavg": _k(None, "float?", "Xf, Df: pre-averaging in seconds (not ported)"),
    "clip": _k(
        None,
        "floats?",
        "Df: amplitude range kept, [-a, a] (default CARACal's [-0.6, 0.6]; [] for "
        "none)",
    ),
    "estimator": _k(
        None,
        "choice?",
        "KCROSS: casa (CASA's FFT and parabola, the default) or refined (then "
        "Newton steps, which remove the parabola's bias); K: casa, CASA's FFT "
        "and parabola on the refant's baselines for CASA's K table (issue "
        "#100; unset: snelkat's delay and offset fit)",
        ("casa", "refined"),
    ),
    "branch": _k(
        None,
        "choice?",
        "Xf: casa (each channel's closed-form 180-degree branch, the default; "
        "channels on the other branch from their neighbours are warned) or "
        "continuous (those channels moved to the branch that continues their "
        "neighbours, for a smooth instrumental cross-hand phase; issue #527)",
        ("casa", "continuous"),
    ),
    "poltype": _k(
        None,
        "choice?",
        "Xf: Xfparang+QU (CASA's: the cross-hand phase and the calibrator's "
        "fractional Q, U from its parallactic-angle coverage, for a calibrator "
        "of unknown polarisation); Df: Dflls (CASA's, written as DfLLS and "
        "applied by its full inverse). Unset: Xf, Df (issue #97)",
        ("Xf", "Xfparang+QU", "Df", "Dflls"),
    ),
    "reference": _k(
        None,
        "choice?",
        "Df with poltype Dflls: none solves the leakages with no reference "
        "antenna (CARACal's refant=''; a polarised calibrator only). Unset: the "
        "refant (issue #97)",
        ("refant", "none"),
    ),
    "exact": _k(
        None,
        "bool?",
        "Df with poltype Dflls: true solves against the full Jones product "
        "D_p M D_q^H instead of CASA's linear model (3 fixed-point steps; "
        "matters only on a polarised calibrator; experimental, unmeasured on "
        "real data; issue #418)",
    ),
    "qu_from": _k(
        None,
        "str?",
        "Gpol, Df: the name of an earlier Xf term with poltype Xfparang+QU; the "
        "solve's model is then the point model [1, Q, U, 0] with that term's "
        "fitted Q, U (CARACal's smodel S2; issue #97)",
    ),
    "min_data_fraction": _k(
        None,
        "float?",
        "Df: flag channels whose unflagged cross-hand fraction is below this "
        "(snelkat's rule, CASA has none; default off)",
    ),
    "skip_filled_b": _k(
        None,
        "bool?",
        "Xf, Df: flag the solutions in channels where a pre-applied B is "
        "interpolated, not solved (gap-filled); KCROSS: leave those channels "
        "out of the delay fit (issue #92; default off)",
    ),
    "strategy": _k(None, "path?", "A: a Tricolour strategy for the corrected data"),
    "minuvw_m": _k(
        None,
        "float?",
        "Sd, Sp, Sa: overrides selfcal.minuvw_m for this term (issue #126)",
    ),
    "gain_clip": _k(
        None,
        "floats?",
        "Sd, Sp, Sa: overrides selfcal.gain_clip for this term, [low, high] or [] "
        "(issue #126)",
    ),
    "solver_step": _k(
        None,
        "choice?",
        "Sp: least_squares takes the least-squares Gauss-Newton phase step; "
        "QuartiCal's (quartical, the default) shrinks with the visibilities' "
        "signal-to-noise and stops unconverged on noisy data (issue #533)",
        ("quartical", "least_squares"),
    ),
    "start": _k(
        None,
        "choice?",
        "Sd: offset starts each offset from its refant baselines at zero delay; "
        "phase from a phase-only least-squares solve over all baselines; zero "
        "(the default) starts offsets and delays at zero, from which an offset "
        "beyond +-90 degrees can send the delay to the first sidelobe, "
        "1.43/bandwidth (issue #535, experimental)",
        ("zero", "offset", "phase"),
    ),
    "max_iterations": _k(50, "int", "complex, Sp, Sa: solver iterations"),
    "stop_criterion": _k(1e-7, "float", "complex, Sp, Sa: convergence criterion"),
    "stop_fraction": _k(0.99, "float", "complex, Sp, Sa: fraction converged to stop"),
}
_CASA = {
    "type",
    "name",
    "field",
    "solint",
    "combine",
    "scan",
    "timerange",
    "refant",
    "refantmode",
    "uvrange",
    "minsnr",
    "minblperant",
    "preapply",
    "interp",
    "gainfield",
}
# Term keys left out of the resolved term when not given (issue #74), so a
# configuration without them hashes as before (`stage_hash`).
ABSENT_TERM_KEYS = frozenset(
    {
        "scan", "timerange", "skip_filled_b", "minuvw_m", "gain_clip", "branch",
        "poltype", "reference", "qu_from", "exact", "solver_step", "start",
    }
)  # fmt: skip
# Issue #75 (research/cal-select.md): Xf at solint inf combines scans unless
# `combine` is given (CASA polcal, CARACal). KCROSS stays per scan (CASA
# gaincal, CARACal; c6w-polwire decision 4).
COMBINE_SCAN_DEFAULT = ("Xf",)
_SOLVER = {"freqint", "max_iterations", "stop_criterion", "stop_fraction"}
ALLOWED_TERM_KEYS = {
    "complex": _CASA | _SOLVER,
    "K": _CASA | {"estimator"},
    "G": _CASA | {"calmode"},
    "B": _CASA | {"fillgaps", "solnorm"},
    "A": {"type", "name", "field", "strategy", "interp"},
    "F": _CASA | {"calmode", "smodel"},
    "Gpol": _CASA | {"calmode", "parang", "qu_from"},
    "KCROSS": _CASA | {"parang", "estimator", "skip_filled_b"},
    "Xf": _CASA | {"parang", "preavg", "skip_filled_b", "branch", "poltype"},
    "Df": _CASA
    | {
        "parang",
        "preavg",
        "clip",
        "min_data_fraction",
        "skip_filled_b",
        "poltype",
        "reference",
        "qu_from",
        "exact",
    },
    "Sd": {
        "type",
        "name",
        "solint",
        "max_iterations",
        "stop_criterion",
        "stop_fraction",
        "minuvw_m",
        "gain_clip",
        "start",
    },
    "Sp": {"type", "name", "solint", "minuvw_m", "gain_clip", "solver_step"} | _SOLVER,
    "Sa": {"type", "name", "solint", "minuvw_m", "gain_clip"} | _SOLVER,
}
TARGET_KEYS = {
    "field": _k(None, "fields", "fields corrected", required=True),
    "tables": _k(None, "strs", "terms applied, by name, in order", required=True),
    "gainfield": _k([], "strs", "per table: a field, nearest or empty"),
    "interp": _k(
        [],
        "strs",
        "per table: linear, nearest, linearvalid or nearestvalid "
        "(optionally <time>,<freq>)",
    ),
}

# The configuration sections each stage depends on: a finished stage is
# skipped only while the hash of these is unchanged.
STAGE_SECTIONS = {
    "flag": ("fields", "data", "flag"),
    "calibrate": ("fields", "data", "calibrate"),
    "apply": ("fields", "data", "calibrate", "apply"),
    "image": ("fields", "data", "image"),
    "selfcal": ("fields", "data", "image", "selfcal"),
    "line": ("fields", "data", "line"),
}


# -- reading -------------------------------------------------------------------


def _yaml():
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - a dependency of snelkat
        raise ConfigError([("", "PyYAML is needed to read a configuration")]) from exc
    return yaml


def load(path):
    """The YAML of `path` as a mapping (schema errors raise ConfigError)."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ConfigError([("", f"cannot read {path}: {exc}")], source=path) from exc
    return loads(text, source=path)


def _unique_key_loader(yaml):
    """A SafeLoader that refuses a key repeated in one mapping: PyYAML keeps
    the last silently, so a second `image:` block would drop the first (E5-40,
    research/e5-prereview.md)."""

    class Loader(yaml.SafeLoader):
        pass

    def mapping(loader, node, deep=False):
        seen = {}
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                continue  # `<<: *anchor` keys may be overridden by design
            key = loader.construct_object(key_node, deep=deep)
            try:
                hash(key)
            except TypeError:
                continue  # SafeLoader reports an unhashable key itself
            if key in seen:
                raise ConfigError(
                    [
                        (
                            str(key),
                            (
                                f"repeated on line {key_node.start_mark.line + 1} "
                                f"(first on line {seen[key] + 1}); YAML would keep "
                                "only the last"
                            ),
                        )
                    ]
                )
            seen[key] = key_node.start_mark.line
        return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)

    Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    return Loader


def loads(text, source=None):
    yaml = _yaml()
    try:
        raw = yaml.load(text, Loader=_unique_key_loader(yaml))
    except ConfigError as exc:
        raise ConfigError(exc.errors, source=source) from None
    except yaml.YAMLError as exc:
        raise ConfigError([("", f"not valid YAML: {exc}")], source=source) from exc
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError([("", "the configuration must be a mapping")], source=source)
    return raw


# -- schema --------------------------------------------------------------------

_SECONDS = re.compile(r"^\d+(\.\d*)?s$")


# gemclean's angle units (core/src/gemclean/cli.rs, parse_angle), in degrees
ANGLE_UNITS = {
    "mas": 1 / 3_600_000,
    "masec": 1 / 3_600_000,
    "asec": 1 / 3600,
    "arcsec": 1 / 3600,
    "amin": 1 / 60,
    "arcmin": 1 / 60,
    "deg": 1.0,
}


def _bare_number(text):
    try:
        value = float(text.strip())
    except ValueError:
        return False
    return math.isfinite(value) and "_" not in text


def parse_angle(text, plain="deg"):
    """An angle as gemclean reads it, in radians: a number with the longest
    matching unit suffix; a plain number is in `plain` (deg for -scale, asec
    for -taper-gaussian). Raises ValueError, as gemclean refuses."""
    text = str(text)
    if _bare_number(text):
        return math.radians(float(text.strip()) * ANGLE_UNITS[plain])
    suffix = max((u for u in ANGLE_UNITS if text.endswith(u)), key=len, default=None)
    number = text[: len(text) - len(suffix)] if suffix else text
    if "_" in number:  # Python's float reads 1_000; Rust's f64 does not
        raise ValueError(f"cannot read the angle {text!r}")
    try:
        value = float(number.strip())
    except ValueError:
        raise ValueError(f"cannot read the angle {text!r}") from None
    if not math.isfinite(value):
        raise ValueError(f"cannot read the angle {text!r}")
    return math.radians(value * ANGLE_UNITS[suffix or "deg"])


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return (isinstance(v, (int, float))) and not isinstance(v, bool)


# PyYAML reads 1e-7 (no dot) as a string; such a string is taken as the number.
_FLOAT_TEXT = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)[eE][-+]?\d+$")


def _number(v):
    if isinstance(v, str) and _FLOAT_TEXT.match(v.strip()):
        return float(v)
    return v


def _check(path, key, value, errors):
    """Check one value against its Key; returns the value to keep. A refused
    value is replaced by the key's default, so the rest of the resolution
    never meets it and the user gets the error report, not a traceback (E5,
    research/e5-prereview.md)."""
    n = len(errors)
    kept = _check_value(path, key, value, errors)
    if len(errors) == n:
        return kept
    default = copy.deepcopy(key.default)
    if key.kind.rstrip("?") in ("terms", "targets"):
        return _check_value(path, key, default, [])
    return default


def _check_value(path, key, value, errors):
    kind = key.kind
    optional = kind.endswith("?")
    base = kind.rstrip("?")
    if base in ("float", "floats"):
        value = (
            [_number(v) for v in value] if isinstance(value, list) else _number(value)
        )
    if base == "choice" and value is False and "off" in (key.choices or ()):
        # YAML 1.1 reads an unquoted `off` as false (flag.residual.mode).
        value = "off"
    if value is None:
        if optional or key.default is None:
            return None
        errors.append((path, "must not be null"))
        return value

    def bad(what):
        errors.append((path, f"must be {what}, not {value!r}"))
        return value

    if base == "const":
        if legacy.schema(value) == key.default:
            return key.default  # `rang-config` is read as `snel-config`
        return bad(repr(key.default))
    if base == "version":
        if value != VERSION:
            errors.append(
                (path, f"version {value!r}: this snelkat reads version {VERSION}")
            )
        return value
    if base in ("str", "column", "path"):
        if not isinstance(value, str):
            return bad("a string")
        auto = key.default == "auto" and value == "auto"
        if (
            base == "column"
            and not auto
            and not re.fullmatch(r"[A-Z][A-Z0-9_]*", value)
        ):
            return bad("a column name in capitals, such as DATA")
        return value
    if base == "int":
        return value if _is_int(value) else bad("an integer")
    if base == "float":
        return float(value) if _is_num(value) else bad("a number")
    if base == "bool":
        return value if isinstance(value, bool) else bad("true or false")
    if base == "choice":
        return value if value in key.choices else bad(f"one of {list(key.choices)}")
    if base == "learned_mode":
        # YAML 1.1 reads an unquoted `off` as false.
        value = "off" if value is False else value
        return value if value in key.choices else bad(f"one of {list(key.choices)}")
    if base in ("ints", "strs", "floats"):
        test = {
            "ints": _is_int,
            "strs": lambda v: isinstance(v, str),
            "floats": _is_num,
        }
        if isinstance(value, list) and all(test[base](v) for v in value):
            return [float(v) for v in value] if base == "floats" else list(value)
        return bad(
            {
                "ints": "a list of integers",
                "strs": "a list of strings",
                "floats": "a list of numbers",
            }[base]
        )
    if base in ("angle", "angle_asec"):
        # Read as gemclean reads -scale and -taper-gaussian (issue #328).
        plain = "asec" if base == "angle_asec" else None

        def unitless(number):
            text = f"must have a unit, such as {number}asec, not {value!r}"
            errors.append((path, text + " (gemclean reads a plain number as degrees)"))
            return value

        if isinstance(value, bool):
            return bad("an angle with a unit, such as 1.5asec")
        if _is_num(value):
            if not plain:
                return unitless(value)
            value = str(value)
        if not isinstance(value, str):
            return bad("an angle with a unit, such as 1.5asec")
        try:
            parse_angle(value, plain=plain or "deg")
        except ValueError:
            return bad("an angle with a unit (mas, asec, amin or deg), such as 1.5asec")
        if not plain and _bare_number(value):
            return unitless(value.strip())
        return value
    if base == "processes":
        if value == "auto":
            return value
        return value if _is_int(value) else bad("an integer, or auto")
    if base == "memory":
        if value == "auto":
            return value
        return float(value) if _is_num(value) else bad("a number of GiB, or auto")
    if base == "strategy":
        if isinstance(value, str):
            return value
        if (
            isinstance(value, dict)
            and value
            and all(isinstance(k, str) or _is_int(k) for k in value)
            and all(isinstance(v, str) for v in value.values())
        ):
            # Keys as strings: a FIELD id key `0` is "0", as JSON stores it.
            return {str(k): v for k, v in value.items()}
        return bad(
            "a strategy file, or a map from roles, calibrators or FIELD names "
            "to strategy files"
        )
    if base == "flagdata_steps":
        if isinstance(value, list) and all(
            isinstance(v, dict)
            and isinstance(v.get("mode"), str)
            and all(isinstance(k, str) for k in v)
            for v in value
        ):
            return [dict(v) for v in value]
        return bad("a list of flagdata calls, each a map with a mode")
    if base == "fields":
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            value = [value]
        if isinstance(value, list) and all(
            isinstance(v, str) or _is_int(v) for v in value
        ):
            return list(value)
        return bad("a field name or id, or a list of them")
    if base == "refant":
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            return [value]
        if (
            isinstance(value, list)
            and value
            and all(isinstance(v, str) or _is_int(v) for v in value)
        ):
            return list(value)
        return bad("an antenna name or id, a list of them, or auto")
    if base == "size":
        if (
            isinstance(value, list)
            and len(value) == 2
            and all(_is_int(v) and v > 0 and v % 2 == 0 for v in value)
        ):
            return list(value)
        if _is_int(value) and value > 0 and value % 2 == 0:
            return [value, value]
        return bad("an even pixel count or [width, height]")
    if base == "solint":
        if value in ("inf", "int") or (
            isinstance(value, str) and _SECONDS.match(value)
        ):
            return value
        if _is_int(value) and value > 0:
            return value
        return bad("inf, int, a positive integer or seconds such as 60s")
    if base in ("scansel", "timerange"):
        from . import cal_select

        try:
            if base == "scansel":
                return cal_select.scan_text(value)
            if not isinstance(value, str):
                # YAML 1.1 reads an unquoted 20:10:00 as a number (72600).
                return bad(f"a quoted string ({cal_select.TIME_FORMS})")
            if not value.strip():
                return None
            cal_select.parse_timerange(value)
            return value
        except (TypeError, ValueError) as err:
            errors.append((path, str(err)))
            return value
    if base == "stages":
        if isinstance(value, list) and all(v in STAGES for v in value):
            if len(set(value)) != len(value):
                errors.append((path, "a stage is listed twice"))
            return list(value)
        return bad(f"a list of stages from {list(STAGES)}")
    if base == "terms":
        return _terms(path, value, errors)
    if base == "targets":
        return _targets(path, value, errors)
    raise AssertionError(f"unknown kind {kind}")


def _section(path, spec, raw, errors):
    """Merge `raw` over the defaults of `spec`, checking every key."""
    out = {}
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        errors.append((path or "(top)", "must be a mapping"))
        raw = {}
    for name in raw:
        if name not in spec:
            known = ", ".join(spec)
            errors.append((_join(path, name), f"unknown key (known: {known})"))
    for name, item in spec.items():
        where = _join(path, name)
        if isinstance(item, dict):
            out[name] = _section(where, item, raw.get(name), errors)
            continue
        if name in raw:
            out[name] = _check(where, item, raw[name], errors)
        else:
            if item.required:
                errors.append((where, f"required (default {item.default!r})"))
            out[name] = copy.deepcopy(item.default)
            if item.kind in ("terms", "targets"):
                out[name] = _check(where, item, out[name], errors)
    return out


def _join(path, name):
    return f"{path}.{name}" if path else str(name)


def _terms(path, value, errors):
    if not isinstance(value, list):
        errors.append((path, "must be a list of terms, such as [{type: complex}]"))
        return []
    out = []
    for i, raw in enumerate(value):
        where = f"{path}[{i}]"
        if isinstance(raw, str):
            raw = {"type": raw}
        if not isinstance(raw, dict):
            errors.append((where, "a term is a mapping with a type"))
            continue
        kind = raw.get("type")
        if kind not in TERM_TYPES:
            errors.append(
                (f"{where}.type", f"must be one of {list(TERM_TYPES)}, not {kind!r}")
            )
            continue
        allowed = ALLOWED_TERM_KEYS[kind]
        term = {}
        for name in raw:
            if name not in TERM_KEYS:
                errors.append(
                    (
                        f"{where}.{name}",
                        f"unknown term key; a {kind} term takes "
                        + ", ".join(sorted(allowed, key=list(TERM_KEYS).index)),
                    )
                )
            elif name not in allowed:
                errors.append((f"{where}.{name}", f"not a key of a {kind} term"))
        for name in sorted(allowed, key=list(TERM_KEYS).index):
            key = TERM_KEYS[name]
            if name in raw:
                term[name] = _check(f"{where}.{name}", key, raw[name], errors)
            else:
                term[name] = copy.deepcopy(key.default)
            if name in ABSENT_TERM_KEYS and term[name] is None:
                del term[name]
        if kind == "K":
            # Issue #100: left out when not given (the hash as before), and
            # K has no refined estimator.
            if term.get("estimator") is None:
                term.pop("estimator", None)
            elif term["estimator"] != "casa":
                errors.append((f"{where}.estimator", "K takes casa only"))
        if (
            kind in COMBINE_SCAN_DEFAULT
            and "combine" not in raw
            and term.get("solint") == "inf"
        ):
            term["combine"] = "scan"
        if term.get("name") is None:
            term["name"] = kind
        if kind == "A":
            _a_interp(where, term, errors)
        for name in ("interp", "gainfield"):
            if (
                "preapply" in term
                and term.get(name)
                and len(term[name]) != len(term["preapply"])
            ):
                errors.append((f"{where}.{name}", "needs one entry per preapply entry"))
        out.append(term)
    return out


def _a_interp(where, term, errors):
    """An A term's `interp` (issue #446): one CASA interp string for every
    table the step applies, such as linearvalid or nearestvalid; left out of
    the resolved term when empty, so a configuration without it hashes as
    before (`stage_hash`)."""
    interp = term.get("interp")
    if not interp:
        term.pop("interp", None)
        return
    if len(interp) != 1:
        errors.append(
            (f"{where}.interp", "an A term takes one entry, for every table it applies")
        )
        return
    from . import cal_apply

    try:
        cal_apply.parse_interp(interp[0])
    except ValueError as exc:
        errors.append((f"{where}.interp", str(exc)))


def _targets(path, value, errors):
    if not isinstance(value, list):
        errors.append((path, "must be a list of {field, tables} mappings"))
        return []
    out = []
    for i, raw in enumerate(value):
        where = f"{path}[{i}]"
        if not isinstance(raw, dict):
            errors.append((where, "an apply target is a mapping"))
            continue
        for name in raw:
            if name not in TARGET_KEYS:
                errors.append((f"{where}.{name}", "unknown key"))
        target = {}
        for name, key in TARGET_KEYS.items():
            if name in raw:
                target[name] = _check(f"{where}.{name}", key, raw[name], errors)
            elif key.required:
                errors.append((f"{where}.{name}", "required"))
                target[name] = []
            else:
                target[name] = copy.deepcopy(key.default)
        out.append(target)
    return out


def _selfcal_errors(sc):
    """Schema errors of the selfcal section (task C5)."""
    errors = []
    terms = sc["terms"]
    for i, term in enumerate(terms):
        if term["type"] not in SELFCAL_TYPES:
            errors.append(
                (f"selfcal.terms[{i}].type", f"must be one of {list(SELFCAL_TYPES)}")
            )
        freqint = term.get("freqint", "inf")
        if isinstance(freqint, str) and freqint not in ("inf", "int"):
            errors.append(
                (f"selfcal.terms[{i}].freqint", "inf, int or N channels, not seconds")
            )
    if _is_int(sc["rounds"]):
        if sc["rounds"] < 1:
            errors.append(("selfcal.rounds", "must be at least 1"))
        elif len(terms) > sc["rounds"]:
            errors.append(
                (
                    "selfcal.terms",
                    (
                        f"{len(terms)} terms for {sc['rounds']} rounds: one term per "
                        "round, the last repeating"
                    ),
                )
            )
    if not terms:
        errors.append(("selfcal.terms", "needs at least one term"))
    columns = [sc["input_column"], sc["model_column"], sc["output_column"]]
    if len(set(columns)) != 3:
        errors.append(
            ("selfcal", "input_column, model_column and output_column must differ")
        )
    # input_column DATA is only read; the stage refuses to copy into it.
    for key in ("model_column", "output_column"):
        if sc[key] == "DATA":
            errors.append((f"selfcal.{key}", "DATA is never written"))
    clip = sc["gain_clip"]
    if (
        isinstance(clip, list)
        and clip
        and (len(clip) != 2 or not 0 <= clip[0] < clip[1])
    ):
        errors.append(("selfcal.gain_clip", "[low, high] with 0 <= low < high, or []"))
    for i, term in enumerate(sc.get("terms") or []):  # issue #126: per term
        clip = term.get("gain_clip")
        if (
            isinstance(clip, list)
            and clip
            and (len(clip) != 2 or not 0 <= clip[0] < clip[1])
        ):
            errors.append(
                (
                    f"selfcal.terms[{i}].gain_clip",
                    "[low, high] with 0 <= low < high, or []",
                )
            )
        if (term.get("minuvw_m") or 0) < 0:
            errors.append((f"selfcal.terms[{i}].minuvw_m", "not negative"))
    # Task C5b: the per-image lists (rounds + 1 images).
    for key in (
        "clean_cutoff",
        "cleanmask_method",
        "cleanmask_thr",
        "cleanmask_shallow",
    ):
        values = sc[key]
        if (
            isinstance(values, list)
            and _is_int(sc["rounds"])
            and len(values) > sc["rounds"] + 1
        ):
            errors.append(
                (
                    f"selfcal.{key}",
                    (
                        f"{len(values)} entries for {sc['rounds'] + 1} images "
                        "(rounds + 1, the final image last); the last entry repeats"
                    ),
                )
            )
    for i, method in enumerate(sc["cleanmask_method"] or []):
        if (
            isinstance(method, str)
            and method not in CLEANMASK_METHODS
            and not method.lower().endswith((".fits", ".fit", ".fts"))
        ):
            errors.append(
                (
                    f"selfcal.cleanmask_method[{i}]",
                    (
                        f"one of {list(CLEANMASK_METHODS)} or a FITS mask path "
                        f"(.fits), not {method!r}"
                    ),
                )
            )
    for key in ("clean_cutoff", "cleanmask_thr", "cleanmask_shallow"):
        for i, v in enumerate(sc[key] or []):
            if _is_num(v) and v < 0:
                errors.append((f"selfcal.{key}[{i}]", "must not be negative"))
    return errors


# CARACal's cleanmask_method values (workers/selfcal_worker.py, `image`); a
# FITS path stands for its mask-prefix form. sofia is refused; breizorro is
# snel.mask on the image before (research/breizorro-mask.md).
CLEANMASK_METHODS = ("wsclean", "none", "sofia", "breizorro")


def selfcal_image_index(values, k):
    """The entry of a per-image list for image `k` (1-based; the final image
    is rounds + 1), the last repeating, as CARACal's
    `values[num - 1 if len(values) >= num else -1]`; None for an empty list."""
    if not values:
        return None
    return values[k - 1 if len(values) >= k else -1]


def selfcal_image_settings(config, k, field=None):
    """The image section that selfcal's image `k` uses (task C5b): the image
    section with `auto_threshold` from `selfcal.clean_cutoff` and the mask
    (`auto_mask`, `abs_auto_mask`, `fits_mask`) from `selfcal.cleanmask_method`
    and `cleanmask_thr` when those lists are set. `field` (a name) fills
    `{field}` in a FITS mask path. Empty lists return the image section
    unchanged (C5's images)."""
    sc = config["selfcal"]
    img = dict(config["image"])
    cutoff = selfcal_image_index(sc["clean_cutoff"], k)
    if cutoff is not None:
        img["auto_threshold"] = float(cutoff)
    method = selfcal_image_index(sc["cleanmask_method"], k)
    if method is not None:
        img["abs_auto_mask"] = None
        img["auto_mask"] = None
        img["fits_mask"] = None
        if method == "wsclean":
            thr = selfcal_image_index(sc["cleanmask_thr"], k)
            img["auto_mask"] = None if thr is None else float(thr)
        elif method == "breizorro":
            # The stage makes the mask from the image before and sets
            # fits_mask (core_pipeline._selfcal_image).
            shallow = selfcal_image_index(sc.get("cleanmask_shallow") or [], k)
            if shallow is not None:
                img["auto_mask"] = float(shallow)
                img["fits_mask_after_auto"] = True
        elif method not in CLEANMASK_METHODS:
            img["fits_mask"] = (
                method if field is None else method.replace("{field}", field)
            )
    return img


def resolve(raw):
    """(config with every default filled in, [schema errors])."""
    errors = []
    config = _section("", SCHEMA, raw, errors)
    data = config["data"]
    if _is_num(data["memory_limit_gb"]) and not data["memory_limit_gb"] > 0:
        errors.append(("data.memory_limit_gb", "must be above 0"))
    if _is_int(data["chunk_rows"]) and data["chunk_rows"] < 1:
        errors.append(("data.chunk_rows", "must be at least 1"))
    if data["processes"] == "auto" and data["executor"] != "local":
        text = "auto is for executor local; give spool and dask the number of workers"
        errors.append(("data.processes", text))
    if _is_int(data["processes"]) and data["processes"] < 1:
        errors.append(("data.processes", "must be at least 1"))
    if _is_int(data["threads"]) and data["threads"] < 1:
        errors.append(("data.threads", "must be at least 1"))
    if data["executor"] == "spool" and not data["spool"]:
        errors.append(("data.spool", "executor spool needs a directory"))
    if _is_num(data["spool_wait_s"]) and not data["spool_wait_s"] > 0:
        errors.append(("data.spool_wait_s", "must be above 0"))
    if _is_num(data["dask_wait_s"]) and not data["dask_wait_s"] > 0:
        errors.append(("data.dask_wait_s", "must be above 0"))
    if _is_int(data["dask_threads"]) and data["dask_threads"] < 1:
        errors.append(("data.dask_threads", "must be at least 1"))
    if _is_num(data["dask_memory_gb"]) and not data["dask_memory_gb"] > 0:
        errors.append(("data.dask_memory_gb", "must be above 0"))
    if (
        data["executor"] == "dask"
        and not data["dask_address"]
        and data["dask_cluster"] in ("slurm", "pbs")
        and not data["dask_threads"]
    ):
        errors.append(
            ("data.dask_threads", f"dask_cluster {data['dask_cluster']} needs it")
        )
    names = {}
    for section in CALIBRATE_SECTIONS:
        for i, term in enumerate(config["calibrate"][section]["terms"]):
            where = f"calibrate.{section}.terms[{i}]"
            if term["type"] in ("Sd", "Sp", "Sa"):
                errors.append(
                    (f"{where}.type", "self-calibration terms belong in selfcal")
                )
            if term["name"] in names:
                errors.append(
                    (f"{where}.name", f"{term['name']!r} is also {names[term['name']]}")
                )
            names[term["name"]] = where
    errors += _selfcal_errors(config["selfcal"])
    if config["apply"]["column"] == "DATA":
        errors.append(("apply.column", "DATA is never written"))
    # A term list with an error is replaced by its default (`_check`), so
    # its names are gone; the names it was given still count for the
    # references, which would otherwise repeat that one error (issue #327).
    known = set(names)
    for section in CALIBRATE_SECTIONS:
        prefix = f"calibrate.{section}.terms"
        if any(str(path).startswith(prefix) for path, _ in errors):
            known.update(_raw_term_names(raw, section))
    missing = {}
    for section in CALIBRATE_SECTIONS:
        for i, term in enumerate(config["calibrate"][section]["terms"]):
            for j, name in enumerate(term.get("preapply", [])):
                if name not in known:
                    where = f"calibrate.{section}.terms[{i}].preapply[{j}]"
                    missing.setdefault(name, []).append(where)
    for i, target in enumerate(config["apply"]["targets"]):
        for j, name in enumerate(target.get("tables") or []):
            if name not in known:
                missing.setdefault(name, []).append(f"apply.targets[{i}].tables[{j}]")
    for name, where in missing.items():  # one line per missing name
        also = f" (also used in {', '.join(where[1:])})" if len(where) > 1 else ""
        errors.append((where[0], f"no term named {name!r}{also}"))
    return config, errors


def _raw_term_names(raw, section):
    """The names the raw `calibrate.<section>.terms` gives its terms (a
    term's `name`, else its `type`), whatever their other values."""
    cal = raw.get("calibrate") if isinstance(raw, dict) else None
    block = cal.get(section) if isinstance(cal, dict) else None
    terms = block.get("terms") if isinstance(block, dict) else None
    out = set()
    for term in terms if isinstance(terms, list) else []:
        if isinstance(term, str):
            out.add(term)
        elif isinstance(term, dict):
            name = term.get("name")
            if not isinstance(name, str):
                name = term.get("type")
            if isinstance(name, str):
                out.add(name)
    return out


# -- what is not implemented yet --------------------------------------------------


def parse_pol(text):
    """WSClean's `-pol` list as gemclean takes it (task G9,
    research/g9-stokes.md): I, Q, U, V, XX and YY in any case, with `,`, ` `
    or `/` between them, as a sorted list; XY, YX and circular correlations
    are refused."""
    order = ["I", "Q", "U", "V", "XX", "YY"]
    out, i, s = set(), 0, str(text).upper()
    while i < len(s):
        c = s[i]
        if c in ", /":
            if (i > 0 and s[i - 1] in ", /") or i == len(s) - 1:
                raise ValueError(f"pol {text!r}: parse error near separator")
            i += 1
            continue
        if c in "IQUV":
            out.add(c)
            i += 1
        elif c in "XYRL" and i + 1 < len(s) and s[i + 1] in "XYRL":
            pair = s[i : i + 2]
            if pair in ("XX", "YY"):
                out.add(pair)
            elif pair in ("XY", "YX"):
                raise ValueError(
                    f"pol {text!r}: XY and YX (complex images) are not implemented"
                )
            elif set(pair) <= set("RL"):
                raise ValueError(
                    f"pol {text!r}: circular correlations are not implemented"
                )
            else:
                raise ValueError(f"pol {text!r}: parse error near {pair!r}")
            i += 2
        else:
            raise ValueError(f"pol {text!r}: unexpected symbol {c!r}")
    if not out:
        raise ValueError("pol needs at least one polarisation")
    return [p for p in order if p in out]


def refusals(config, stages):
    """[Refusal] for every value the given stages cannot run yet."""
    out = []

    def no(path, task, text):
        out.append(Refusal(path, task, text))

    stages = set(stages)
    if config["data"]["write_weights"] and config["data"]["weights"] != "uniform":
        out.append(
            Refusal(
                "data.write_weights",
                "",
                "needs data.weights: uniform (with as_is a later calibrate would read "
                "the written ones instead of the weights the first run used)",
            )
        )
    img = config["image"]
    for path, args, used in (
        ("image.extra_args", img["extra_args"], {"image", "selfcal"}),
        ("line.cube.extra_args", config["line"]["cube"]["extra_args"], {"line"}),
    ):
        if used & stages and "-minor-psf" in args:
            no(
                path,
                "",
                "gemclean's -minor-psf was removed (research/minor-psf-158.md); "
                "leave it and its value out",
            )
    if "image" in stages and img["primary_beam"] != "none":  # issue #166
        if str(img["pol"]).upper() != "I":
            no("image.primary_beam", "", "Stokes I only (image.pol: I)")
        if not 0.0 < float(img["primary_beam_limit"]) < 1.0:
            no("image.primary_beam_limit", "", "between 0 and 1")
    if "image" in stages and img["alpha_pb"]:  # issue #167
        if img["primary_beam"] == "none":
            no("image.alpha_pb", "", "needs image.primary_beam (katbeam or mauch)")
        if int(img["channels_out"] or 1) < 2:
            no("image.alpha_pb", "", "needs image.channels_out of 2 or more")
        if not float(img["alpha_snr"]) > 0:
            no("image.alpha_snr", "", "must be positive")
    if "flag" in stages and config["flag"]["strategy"] is None:
        out.append(Refusal("flag.strategy", "", "required"))
    if "calibrate" in stages:
        cal = config["calibrate"]
        model = cal["model"]
        _model_refusals(model, cal, no, out)
        _chain_refusals(config, out)
        _solver_flag_refusals(config, no)
        name = cal["polcal"]["model"]["name"]
        if cal["polcal"]["model"]["source"] == "pb2013" and name is not None:
            from . import calmodels

            key = calmodels.NRAO_XCAL_ALIASES.get(name, name)
            if key not in calmodels.PB2013_XCAL:
                out.append(
                    Refusal(
                        "calibrate.polcal.model.name",
                        "",
                        f"no pb2013 model for {name!r}; have "
                        f"{sorted(calmodels.PB2013_XCAL)} and its aliases",
                    )
                )
        if cal["polcal"]["model"]["source"] == "nrao" and name is not None:
            from . import calmodels

            if name not in calmodels.NRAO_XCAL and name not in (
                calmodels.NRAO_XCAL_ALIASES
            ):
                out.append(
                    Refusal(
                        "calibrate.polcal.model.name",
                        "",
                        f"no NRAO model for {name!r}; have "
                        f"{sorted(calmodels.NRAO_XCAL)} and "
                        f"{sorted(calmodels.NRAO_XCAL_ALIASES)}",
                    )
                )
        any_term = False
        for section in CALIBRATE_SECTIONS:
            block = cal[section]
            if (
                section == "polcal"
                and block["extendflags"]
                and not any(
                    t["type"] in ("Gpol", "KCROSS", "Xf") for t in block["terms"]
                )
            ):
                out.append(
                    Refusal(
                        "calibrate.polcal.extendflags",
                        "",
                        "CARACal extends flags only on a polarisation calibrator: "
                        "add a Gpol, KCROSS or Xf term, or set false",
                    )
                )
            for i, term in enumerate(block["terms"]):
                any_term = True
                _term_refusals(f"calibrate.{section}.terms[{i}]", term, cal, no)
        if not any_term:
            out.append(Refusal("calibrate", "", "no term to solve"))
    if "apply" in stages:
        types = {
            term["name"]: term["type"]
            for section in CALIBRATE_SECTIONS
            for term in config["calibrate"][section]["terms"]
        }
        casa = [k for k in types.values() if k in CHAIN_TERMS and k != "A"]
        if casa and not config["apply"]["targets"]:
            out.append(
                Refusal(
                    "apply.targets",
                    "",
                    "required when calibrate solves K, G, B, F or polarisation terms "
                    "(which tables go to which fields, as CARACal's callib)",
                )
            )
        if config["apply"]["parang"] and not config["apply"]["targets"]:
            out.append(
                Refusal(
                    "apply.parang",
                    "",
                    "needs apply.targets: P is applied with the CASA tables of each "
                    "target (snel.applycal)",
                )
            )
        for i, target in enumerate(config["apply"]["targets"]):
            where = f"apply.targets[{i}]"
            kinds = [types.get(name) for name in target["tables"] or []]
            if "complex" in kinds and any(k in CHAIN_TERMS for k in kinds):
                out.append(
                    Refusal(
                        f"{where}.tables",
                        "",
                        "complex and CASA tables (K, G, B, F, Gpol, KCROSS, Xf, Df) "
                        "cannot be applied together",
                    )
                )
            if "complex" in kinds and config["apply"]["parang"]:
                out.append(
                    Refusal(
                        f"{where}.tables",
                        "",
                        "apply.parang with a complex table: P is applied with CASA "
                        "tables only (snel.applycal)",
                    )
                )
            if any(k in POL_TERMS for k in kinds) and not config["apply"]["parang"]:
                out.append(
                    Refusal(
                        f"{where}.tables",
                        "",
                        "polarisation tables are solved with the parallactic angle "
                        "and need apply.parang: true (CARACal's applycal "
                        "parang=True)",
                    )
                )
            for j, name in enumerate(target["tables"] or []):
                kind = types.get(name)
                if kind is None:
                    continue  # a schema error, reported by resolve
                if kind == "A":
                    out.append(
                        Refusal(f"{where}.tables[{j}]", "", "an A step writes no table")
                    )
                    continue
                if kind in TERM_TASKS:
                    no(
                        f"{where}.tables[{j}]",
                        TERM_TASKS[kind],
                        f"applying term {kind}",
                    )
                    continue
                if kind != "complex":
                    continue  # K, G, B, F (C2e) and the pol terms (C6w): applycal
                if j < len(target["interp"]) and target["interp"][j]:
                    out.append(
                        Refusal(
                            f"{where}.interp[{j}]",
                            "",
                            "interp on a complex table: it applies on its own "
                            "solution bins; use a G term to interpolate",
                        )
                    )
    avg = config["average"]  # research/flag-then-average-399.md
    if avg["chanbin"] < 1:
        out.append(Refusal("average.chanbin", "", "must be at least 1"))
    if not avg["timebin"] >= 0:
        out.append(Refusal("average.timebin", "", "must be 0 or more seconds"))
    if "image" in stages or "selfcal" in stages:  # selfcal images too (C5)
        img = config["image"]
        for key in ("channels_out", "average_channels"):
            if img[key] < 1:
                out.append(Refusal(f"image.{key}", "", "must be at least 1"))
        loss = img["average_channels_max_loss"]
        if loss is not None and not 0 < loss < 1:
            out.append(
                Refusal(
                    "image.average_channels_max_loss", "", "must be above 0 and below 1"
                )
            )
        if img["fit_spectral_pol"] is not None and (
            img["fit_spectral_pol"] < 1
            or not img["join_channels"]
            or img["channels_out"] < 2
        ):
            out.append(
                Refusal(
                    "image.fit_spectral_pol",
                    "",
                    "needs at least one term, join_channels and channels_out of 2 or more",
                )
            )
        # Task G4 (research/g4-masks.md).
        if img["uvrange"] != "":
            out.append(
                Refusal(
                    "image.uvrange",
                    "",
                    "a CASA-style range is not read for imaging: use minuv_l, maxuv_l "
                    "(wavelengths), minuvw_m and maxuvw_m (metres)",
                )
            )
        masked = img["auto_mask"] is not None or img["abs_auto_mask"] is not None
        if masked and img["mgain"] is None:
            out.append(
                Refusal(
                    "image.auto_mask",
                    "",
                    "the automatic mask needs mgain (radler's mask stages are defined on "
                    "WSClean's -mgain; gemclean's measured rule has no counterpart)",
                )
            )
        if (
            img["auto_mask"] is not None
            and img["auto_threshold"] is not None
            and img["auto_threshold"] >= img["auto_mask"]
        ):
            out.append(
                Refusal(
                    "image.auto_threshold",
                    "",
                    "must be below auto_mask (WSClean refuses the reverse)",
                )
            )
        for key in (
            "auto_mask",
            "abs_auto_mask",
            "taper_tukey",
            "taper_inner_tukey",
            "minuv_l",
            "maxuv_l",
            "minuvw_m",
            "maxuvw_m",
        ):
            if img[key] is not None and img[key] < 0:
                out.append(Refusal(f"image.{key}", "", "must not be negative"))
        if img["auto_mask_nmiter"] is not None and not masked:
            out.append(Refusal("image.auto_mask_nmiter", "", "needs auto_mask"))
        if (
            img["fast_subminor"] is True
            and _fast_subminor_choice(img)
            and not _fast_subminor_allowed(img)
        ):
            out.append(
                Refusal(
                    "image.fast_subminor",
                    "",
                    "true needs Högbom CLEAN with the -mgain or -minor-to-threshold rule",
                )
            )
        try:
            npol = len(parse_pol(img["pol"]))
        except ValueError:
            npol = 1
        if npol > 1 and (
            img["fits_mask"] is not None or (masked and not img["join_polarizations"])
        ):
            out.append(
                Refusal(
                    "image.fits_mask"
                    if img["fits_mask"] is not None
                    else "image.auto_mask",
                    "",
                    "fits_mask takes one polarisation, auto_mask one or joined "
                    "polarisations (research/g4-masks.md, research/e2b-misses.md, arm A5)",
                )
            )
        try:
            pols = parse_pol(img["pol"])
        except ValueError as e:
            out.append(Refusal("image.pol", "", str(e)))
        else:
            if img["write_model"] and pols != ["I"]:
                out.append(
                    Refusal(
                        "image.write_model",
                        "",
                        "MODEL_DATA is written for Stokes I only; a model of "
                        f"pol: {img['pol']!r} is a follow-up of research/g9-stokes.md, "
                        "not implemented",
                    )
                )
            if img["multiscale"] and len(pols) > 1:
                out.append(
                    Refusal(
                        "image.multiscale",
                        "",
                        "multiscale with several polarisations is a follow-up of "
                        "research/g9-stokes.md, not implemented",
                    )
                )
            if img["join_polarizations"] and len(pols) < 2:
                out.append(
                    Refusal(
                        "image.join_polarizations",
                        "",
                        "needs two or more polarisations in image.pol",
                    )
                )
        if img["multiscale_fourier_resync"] and img["multiscale_shape"] == "gaussian":
            out.append(
                Refusal(
                    "image.multiscale_fourier_resync",
                    "",
                    "true needs multiscale_shape: tapered-quadratic (a Gaussian's box is "
                    "wider than its scale's border); null keeps the per-loop resync",
                )
            )
        if not img["multiscale"]:
            for key in (
                "multiscale_scales",
                "multiscale_max_scales",
                "multiscale_scale_bias",
                "multiscale_gain",
                "multiscale_fourier_resync",
            ):
                if img[key] is not None:
                    out.append(Refusal(f"image.{key}", "", "needs multiscale: true"))
            if img["multiscale_shape"] != "tapered-quadratic":
                out.append(
                    Refusal("image.multiscale_shape", "", "needs multiscale: true")
                )
        for key in ("size", "scale"):
            if img[key] is None:
                out.append(Refusal(f"image.{key}", "", "required"))
    if "selfcal" in stages:
        sc = config["selfcal"]
        if config["image"]["pol"] != "I":
            out.append(
                Refusal(
                    "image.pol",
                    "",
                    "self-calibration predicts a Stokes I model; selfcal with "
                    f"pol: {config['image']['pol']!r} is a follow-up of "
                    "research/g9-stokes.md, not implemented",
                )
            )
        for i, term in enumerate(sc["terms"]):
            if term["type"] not in SELFCAL_RUN:
                out.append(
                    Refusal(
                        f"selfcal.terms[{i}].type",
                        "",
                        "complex (2x2) self-calibration is not implemented; use Sa "
                        "(CARACal's GainDiag) or Sp, Sd",
                    )
                )
        if sc["average_time"] and any(t["type"] == "Sd" for t in sc["terms"]):
            out.append(
                Refusal(
                    "selfcal.average_time",
                    "",
                    "applies to Sp and Sa only; Sd (CARACal's Fslope) solves every "
                    "sample: set false or use Sp and Sa",
                )
            )
        out += _selfcal_image_refusals(config, stages)
        out += _selfcal_flag_refusals(sc)
    if "line" in stages:
        out += _line_refusals(config["line"])
    out += _learned_refusals(config, stages)
    return out


def _line_refusals(line_cfg):
    """Configuration checks for the `line` stage that need no MS (#576)."""
    from . import line_regrid

    out = []
    rest_hz = None
    try:
        rest_hz, kind = line_regrid._quantity(line_cfg["restfreq"])
    except (line_regrid.RegridError, ValueError) as exc:
        out.append(Refusal("line.restfreq", "", str(exc)))
    else:
        if kind != "freq" or not (math.isfinite(rest_hz) and rest_hz > 0):
            out.append(
                Refusal(
                    "line.restfreq",
                    "",
                    "a positive frequency, such as 1.42GHz",
                )
            )
            rest_hz = None
    dop = line_cfg["doppler"]
    if dop["one_pass"] and not dop["enable"]:
        out.append(
            Refusal(
                "line.doppler.one_pass",
                "",
                "one_pass needs line.doppler.enable: the subtractions are done "
                "as the regrid reads the MS",
            )
        )
    if dop["enable"] and dop["changrid"] != "auto":
        parts = [p.strip() for p in dop["changrid"].split(",")]
        if len(parts) != 3:
            out.append(
                Refusal(
                    "line.doppler.changrid",
                    "",
                    f"auto or 'nchan,start,width', not {dop['changrid']!r}",
                )
            )
        else:
            try:
                line_regrid.output_grid(
                    int(parts[0]),
                    parts[1],
                    parts[2],
                    rest_hz or line_regrid.HI_REST_HZ,
                )
            except (line_regrid.RegridError, ValueError) as exc:
                out.append(Refusal("line.doppler.changrid", "", str(exc)))
    if line_cfg["transfer_model"]["channels_out"] < 1:
        out.append(
            Refusal(
                "line.transfer_model.channels_out",
                "",
                "must be at least 1",
            )
        )
    return out


def _solver_flag_refusals(config, no):
    """`calibrate.solver_flags` (issue #58, research/solver-flags.md 3.1)."""
    sf = config["calibrate"]["solver_flags"]
    if sf["mode"] == "off":
        return
    where = "calibrate.solver_flags"
    cal = config["calibrate"]
    names = {
        t.get("name")
        for s in CALIBRATE_SECTIONS
        for t in cal[s]["terms"]
        if t.get("type") in ("G", "B")
    }
    bad = sorted(set(sf["terms"]) - {"G", "B"} - names)
    if bad or not sf["terms"]:
        no(
            f"{where}.terms",
            "#58",
            f"G, B or the name of a G or B term only, not {bad or 'none'}",
        )
    if sf["rounds"] < 1:
        no(f"{where}.rounds", "#58", "at least 1")
    if not 0.0 < sf["guard"] <= 1.0:
        no(f"{where}.guard", "#58", "in (0, 1]")
    if sf["sigma"] <= 0 or sf["global_sigma"] <= 0:
        no(f"{where}.sigma", "#58", "thresholds must be positive")
    if sf["min_cells"] < 0:
        no(f"{where}.min_cells", "#58", "not negative")
    if (
        config["data"].get("processes") != "auto"
        and (config["data"].get("processes") or 1) > 1
    ):  # auto takes 1 with flag.residual on
        no(
            f"{where}.mode",
            "#58",
            "the flag pass writes FLAG from the calibrate process: data.processes 1 only",
        )


def selfcal_solver_flags(sc):
    """`selfcal.solver_flags` with `mode` as it runs (issue #436): `auto`
    becomes `quartical` when every one of `sc["terms"]` is Sd (CARACal's
    Fslope selfcal, the case research/flux-gap-65-repeat.md measured) and
    `off` otherwise; `off` and `quartical` stay as given."""
    sf = dict(sc["solver_flags"])
    if sf["mode"] == "auto":
        sd = bool(sc["terms"]) and all(t["type"] == "Sd" for t in sc["terms"])
        sf["mode"] = "quartical" if sd else "off"
    return sf


def _selfcal_flag_refusals(sc):
    """`selfcal.solver_flags` (research/selfcal-madflags.md): Sd terms only,
    positive thresholds; `auto` as it runs (`selfcal_solver_flags`)."""
    sf = selfcal_solver_flags(sc)
    if sf["mode"] == "off":
        return []
    where = "selfcal.solver_flags"
    out = []
    kinds = sorted({t["type"] for t in sc["terms"]} - {"Sd"})
    if kinds:
        out.append(
            Refusal(
                f"{where}.mode",
                "",
                f"flags after Sd solves only (research/selfcal-madflags.md), not {kinds}",
            )
        )
    if not (sf["sigma"] > 0 and sf["global_sigma"] > 0):
        out.append(Refusal(f"{where}.sigma", "", "thresholds must be positive"))
    return out


def _learned_refusals(config, stages):
    """The learned modes `stages` cannot run (snel.learned.config_refusals):
    no tenant in the pipeline is "not implemented yet" (task DL), anything
    else an error."""
    from . import learned

    out = []
    for path, text in learned.config_refusals(config, sorted(stages)):
        task = "DL" if path.endswith(".mode") and "no learned tenant" in text else ""
        out.append(Refusal(path, task, text))
    return out


def _selfcal_image_refusals(config, stages=()):
    """What selfcal's per-image lists cannot do (task C5b): each image's
    merged settings (`selfcal_image_settings`) meet the image section's mask
    rules (G4); sofia masks are not ported, and a breizorro mask needs an
    image before it: for image 1, the `image` stage's image of the same run
    (issue #127), so `image` is among `stages`. Nothing is checked
    when the lists are empty, so C5's configurations refuse as before."""
    sc = config["selfcal"]
    out = []
    if not (
        sc["clean_cutoff"]
        or sc["cleanmask_method"]
        or sc["cleanmask_thr"]
        or sc["cleanmask_shallow"]
    ):
        return out
    if not _is_int(sc["rounds"]) or sc["rounds"] < 1:
        return out
    for i, method in enumerate(sc["cleanmask_method"]):
        if method == "sofia":
            out.append(
                Refusal(
                    f"selfcal.cleanmask_method[{i}]",
                    "",
                    "sofia masks are not ported (CARACal runs sofia on the "
                    "previous image); use wsclean, breizorro, none or a FITS mask",
                )
            )
    if (
        selfcal_image_index(sc["cleanmask_method"], 1) == "breizorro"
        and "image" not in stages
    ):
        out.append(
            Refusal(
                "selfcal.cleanmask_method[0]",
                "",
                "image 1 has no image before it to make a breizorro mask from "
                "unless the image stage runs before selfcal in the same run (add "
                "image to run.stages); else give it wsclean, none or a FITS mask "
                "(snel mask makes one)",
            )
        )
    if sc["cleanmask_shallow"] and "breizorro" not in sc["cleanmask_method"]:
        out.append(
            Refusal(
                "selfcal.cleanmask_shallow",
                "",
                "read only where cleanmask_method is breizorro",
            )
        )
    if sc["cleanmask_thr"] and not {"wsclean", "breizorro"} & set(
        sc["cleanmask_method"]
    ):
        out.append(
            Refusal(
                "selfcal.cleanmask_thr",
                "",
                "read only where cleanmask_method is wsclean or breizorro",
            )
        )
    seen = set()
    for k in range(1, sc["rounds"] + 2):
        img = selfcal_image_settings(config, k)
        what = "the final image" if k == sc["rounds"] + 1 else f"image {k}"
        method = selfcal_image_index(sc["cleanmask_method"], k)
        problems = []
        if method == "wsclean" and img["auto_mask"] is None:
            problems.append(
                (
                    "selfcal.cleanmask_thr",
                    "cleanmask_method wsclean needs cleanmask_thr",
                )
            )
        masked = img["auto_mask"] is not None or img["abs_auto_mask"] is not None
        if masked and img["mgain"] is None:
            problems.append(
                (
                    "selfcal.cleanmask_method",
                    (
                        "the automatic mask needs image.mgain (radler's mask stages "
                        "are defined on WSClean's -mgain)"
                    ),
                )
            )
        if (
            img["auto_mask"] is not None
            and img["auto_threshold"] is not None
            and img["auto_threshold"] >= img["auto_mask"]
        ):
            problems.append(
                (
                    "selfcal.clean_cutoff",
                    (
                        f"clean_cutoff {img['auto_threshold']:g} must be below the "
                        f"mask's {img['auto_mask']:g} sigma (WSClean refuses the reverse)"
                    ),
                )
            )
        if img["auto_mask_nmiter"] is not None and not masked:
            problems.append(("image.auto_mask_nmiter", "needs an automatic mask"))
        for path, why in problems:
            if (path, why) not in seen:  # one refusal per problem, first image named
                seen.add((path, why))
                out.append(Refusal(path, "", f"{what}: {why}"))
    return out


MODEL_SOURCES = ("setjy", "manual", "lsm")  # written by snel.calmodels (C3a)

# The `calibrate.model` keys each source reads, and the value that counts as
# unset. `column` has a default (MODEL_DATA) rather than null, so only a
# different value is refused when another source would ignore it.
MODEL_SOURCE_KEYS = {
    "setjy": {"standard": None, "extrapolate": False},
    "manual": {
        "flux_jy": None,
        "spix": None,
        "reffreq_hz": None,
        "polindex": None,
        "polangle": None,
        "rotmeas": None,
    },
    "lsm": {"lsm": None},
    "column": {"column": "MODEL_DATA"},
    "unity": {},
}


def _ignored_model_keys(model):
    """[Refusal] for every `calibrate.model` key set that the chosen source
    does not read (such as `standard` with `source: manual`), each naming
    the source that reads it and the keys this source takes."""
    source = model["source"]
    takes = list(MODEL_SOURCE_KEYS.get(source, {}))
    hint = (
        f"source: {source} takes {', '.join(takes)}"
        if takes
        else f"source: {source} takes no other model key"
    )
    out = []
    for owner, keys in MODEL_SOURCE_KEYS.items():
        if owner == source:
            continue
        for key, unset in keys.items():
            if model.get(key, unset) != unset:
                out.append(
                    Refusal(
                        f"calibrate.model.{key}",
                        "",
                        f"only with source: {owner}; source: {source} would ignore "
                        f"it ({hint})",
                    )
                )
    return out


def _model_refusals(model, cal, no, out):
    """What calibrate cannot do yet with `calibrate.model` (task W2b): a
    polarised manual model (I, Q, U, V, polindex, polangle, rotmeas) is
    written as CASA's setjy does (C7a). The model is written on the primary
    fields only; the secondary's K, G and F solve against CASA's unit point
    model (`smodel`) and its flux density comes from fluxscale (task C2e),
    so a complex term on secondary fields with a written model is an
    error."""
    source = model["source"]
    out.extend(_ignored_model_keys(model))
    if source not in MODEL_SOURCES:
        return
    if source == "setjy":
        # Issue #76: the standard the run would refuse (snel.fluxstd.model).
        from . import fluxstd

        standard = model["standard"] or "Stevens-Reynolds 2016"
        if standard not in fluxstd.STANDARD_ALIASES:
            known = ", ".join(sorted(fluxstd.STANDARD_ALIASES))
            hint = (
                "; a manual model is source: manual with flux_jy, reffreq_hz and "
                "spix, not a setjy standard"
                if str(standard).strip().lower() == "manual"
                else ""
            )
            out.append(
                Refusal(
                    "calibrate.model.standard",
                    "",
                    f"unknown setjy standard {standard!r}; known: {known}{hint}",
                )
            )
    if source == "manual":
        flux = model["flux_jy"]
        if not flux:
            out.append(Refusal("calibrate.model.flux_jy", "", "required for manual"))
        elif len(flux) > 4:
            out.append(Refusal("calibrate.model.flux_jy", "", "I or I, Q, U, V"))
        if model["reffreq_hz"] is None:
            out.append(Refusal("calibrate.model.reffreq_hz", "", "required for manual"))
        # The values snel.calmodels.Manual refuses at run time (issue #76).
        elif not (math.isfinite(model["reffreq_hz"]) and model["reffreq_hz"] > 0):
            out.append(Refusal("calibrate.model.reffreq_hz", "", "must be above 0"))
        if flux and not (math.isfinite(flux[0]) and flux[0] > 0):
            out.append(
                Refusal(
                    "calibrate.model.flux_jy",
                    "",
                    "Stokes I (the first value) must be above 0 Jy",
                )
            )
        for key in ("flux_jy", "spix", "polindex", "polangle", "rotmeas"):
            value = model[key]
            values = value if isinstance(value, (list, tuple)) else [value]
            if any(v is not None and not math.isfinite(v) for v in values):
                out.append(Refusal(f"calibrate.model.{key}", "", "must be finite"))
        linear = bool(flux) and any(float(v) != 0 for v in flux[1:3])
        if not linear and (model["polindex"] is None) != (model["polangle"] is None):
            out.append(
                Refusal(
                    "calibrate.model.polindex",
                    "",
                    "polindex and polangle go together (CASA's setjy writes no "
                    "linear polarisation with only one)",
                )
            )
        # CASA's one-term-spix polarised path converts channel 0 to LSRK
        # (c7a-polmodels.md section 9), which needs astropy.
        polarised = (bool(flux) and any(float(v) != 0 for v in flux[1:4])) or (
            model["polindex"] is not None and model["polangle"] is not None
        )
        lengths = [
            len(v) if isinstance(v, (list, tuple)) else int(v is not None)
            for v in (model[k] for k in ("spix", "polindex", "polangle"))
        ]
        if polarised and max(lengths) <= 1:
            import importlib.util

            if importlib.util.find_spec("astropy") is None:
                out.append(
                    Refusal(
                        "calibrate.model.spix",
                        "",
                        "a polarised manual model with one spix term needs astropy "
                        "(pip install 'snelkat[imaging]') for CASA's channel-0 "
                        "LSRK conversion",
                    )
                )
    if source == "lsm" and model["lsm"] is None:
        out.append(Refusal("calibrate.model.lsm", "", "required for lsm"))
    for section in ("secondary", "polcal"):
        if any(t["type"] == "complex" for t in cal[section]["terms"]):
            out.append(
                Refusal(
                    f"calibrate.{section}",
                    "",
                    f"a complex term with model source {source}: the model is "
                    "written on the primary fields only; solve the secondary with "
                    "G and F terms (CASA's unit point model, then fluxscale)",
                )
            )


COMPLEX_HAS_NO = (
    "the complex term solves on fixed bins of integrations and channels "
    "(solint inf, int or N; freqint) without CASA's solve options, so it takes "
    "no {what}; remove it or solve K, G and B terms"
)


def _as_yaml(value):
    """`value` as YAML flow text for a message ([auto], not ['auto'])."""
    text = _yaml().safe_dump(value, default_flow_style=True, width=1 << 16)
    return text.strip().removesuffix("...").strip()


def _term_refusals(where, term, cal, no):
    kind = term["type"]
    if kind in TERM_TASKS:
        no(f"{where}.type", TERM_TASKS[kind], f"term {kind}")
        return
    if kind != "complex":
        return  # K, G, B, A, F and the pol terms: `_chain_refusals`
    errors = []
    if isinstance(term["solint"], str) and term["solint"].endswith("s"):
        errors.append(("solint", f"solint {term['solint']} (CASA's seconds bins)"))
    if term["combine"]:
        errors.append(("combine", f"combine ({_as_yaml(term['combine'])})"))
    for name, default in (
        ("refant", None),
        ("uvrange", ""),
        ("minsnr", None),
        ("minblperant", None),
    ):
        value = term[name] if term[name] is not None else cal[name]
        if value != default and value is not None:
            # Say where the value came from: the term or the calibrate section.
            origin = name if term[name] is not None else f"calibrate.{name}"
            errors.append((name, f"{name} ({origin}: {_as_yaml(value)})"))
    if term["refantmode"] is not None:
        errors.append(("refantmode", "refantmode"))
    for name in ("scan", "timerange"):
        if term.get(name) is not None:
            errors.append((name, f"{name} selection (issue #74)"))
    if term["preapply"]:
        errors.append(("preapply", "tables pre-applied while solving"))
    for name, what in errors:
        no(f"{where}.{name}", "", COMPLEX_HAS_NO.format(what=what))


SOLVED_TERMS = ("K", "G", "B", "F")
# CASA's combine axes the solves take (`snel.cal_gain.solint_bins`).
COMBINE_OK = {"scan", "obs"}


def _chain_refusals(config, out):
    """Errors in a K, G, B, A, F sequence (task C2e, research/c2e-calibrate.md):
    what `snel.cal_chain.run` cannot run as written. None names a task: each
    is a configuration mistake or a choice recorded as an owner decision in
    that note."""
    cal = config["calibrate"]

    def bad(path, text):
        out.append(Refusal(path, "", text))

    if cal.get("average_time") and any(
        t["type"] == "complex" for s in CALIBRATE_SECTIONS for t in cal[s]["terms"]
    ):
        bad(
            "calibrate.average_time",
            "applies to the K, G, B, F, Gpol, KCROSS, Xf and Df solves only; "
            "the complex solve has no time pre-averaging: set false",
        )
    if cal.get("phase_least_squares") and not cal.get("average_freq"):
        bad(
            "calibrate.phase_least_squares",
            "needs calibrate.average_freq: true (the datum is per frequency "
            "bin; research/phase-lsq-428.md)",
        )
    if cal.get("phase_least_squares") and cal.get("casa_phase_weights"):
        bad(
            "calibrate.phase_least_squares",
            "excludes calibrate.casa_phase_weights (two weightings of one datum)",
        )
    if cal.get("casa_phase_weights") and not cal.get("average_freq"):
        bad(
            "calibrate.casa_phase_weights",
            "needs calibrate.average_freq: true (CASA normalises the "
            "frequency-averaged datum; research/e2b-misses.md 9.26)",
        )
    seen = {}  # name -> (section, type), in solve order
    kinds_used = set()
    primary_g = [t["name"] for t in cal["primary"]["terms"] if t["type"] == "G"]
    for section in CALIBRATE_SECTIONS:
        solved_here = False
        for i, term in enumerate(cal[section]["terms"]):
            where = f"calibrate.{section}.terms[{i}]"
            kind = term["type"]
            kinds_used.add(kind)
            if kind not in CHAIN_TERMS:
                seen[term["name"]] = (section, kind)
                continue
            if kind in POL_TERMS:
                if section != "polcal":
                    bad(f"{where}.type", f"a {kind} term belongs in polcal")
                _pol_term_errors(where, term, bad)
            elif section == "polcal":
                bad(f"{where}.type", f"a {kind} term belongs in primary or secondary")
            if kind == "F" and section != "secondary":
                bad(f"{where}.type", "F is solved on the secondary (CARACal's order)")
            if kind == "F" and not primary_g:
                bad(
                    f"{where}.type",
                    "F appends to a copy of the primary's last G: the primary has no "
                    "G term",
                )
            if kind == "A":
                preapplied = any(
                    seen.get(n, ("", ""))[1] in SOLVED_TERMS
                    for t in cal[section]["terms"][:i]
                    for n in t.get("preapply", [])
                )
                if not (solved_here or preapplied):
                    bad(
                        f"{where}.type",
                        "an A step needs a solved or pre-applied table before it "
                        "(CARACal refuses this order)",
                    )
                if term["strategy"] is None and config["flag"]["strategy"] is None:
                    bad(
                        f"{where}.strategy",
                        "required (a Tricolour strategy; flag.strategy is used "
                        "when set)",
                    )
                elif term["strategy"] is None and isinstance(
                    config["flag"]["strategy"], dict
                ):
                    bad(
                        f"{where}.strategy",
                        "required when flag.strategy is a map (issue #199): "
                        "the A term takes one strategy",
                    )
                seen[term["name"]] = (section, kind)
                continue
            solved_here = True
            refant = term["refant"] if term["refant"] is not None else cal["refant"]
            if (
                refant is not None
                and len(refant) > 1
                and any(str(r).lower() == "auto" for r in refant)
            ):
                bad(
                    f"{where}.refant",
                    "auto (CARACal's choice, research/e0-refant-extend.md) stands "
                    "alone, not in a list of antennas",
                )
            if _is_int(term["solint"]):
                bad(
                    f"{where}.solint",
                    "an integer is N integrations, a complex-term interval; CASA "
                    "terms take inf, int or seconds such as 60s",
                )
            combine = {c.strip() for c in str(term["combine"]).split(",") if c.strip()}
            if combine - COMBINE_OK:
                bad(
                    f"{where}.combine",
                    f"combine {sorted(combine - COMBINE_OK)}: one field and one "
                    "window per solve (scan and obs are taken)",
                )
            if term.get("calmode") == "a":
                bad(f"{where}.calmode", "calmode a (amplitude only) is not ported")
            if term.get("solnorm"):
                bad(f"{where}.solnorm", "solnorm true is not ported (CARACal: false)")
            if term["gainfield"] and any(term["gainfield"]):
                bad(
                    f"{where}.gainfield",
                    "pre-applied tables use the rows of the solved field, or of "
                    "every field when the table has none of it; other field maps "
                    "are applied by apply.targets only",
                )
            for j, name in enumerate(term["preapply"]):
                if name not in seen:
                    bad(
                        f"{where}.preapply[{j}]",
                        f"{name!r} is not an earlier term (terms solve in order: "
                        "primary, secondary, polcal)",
                    )
                elif seen[name][1] not in SOLVED_TERMS + POL_TERMS:
                    bad(
                        f"{where}.preapply[{j}]",
                        f"{name!r} is a {seen[name][1]} term; K, G, B, F and "
                        "polarisation tables are pre-applied",
                    )
            seen[term["name"]] = (section, kind)
    if "complex" in kinds_used and kinds_used & set(CHAIN_TERMS):
        bad(
            "calibrate",
            "complex terms and CASA terms (K, G, B, A, F and the polarisation "
            "terms) cannot be mixed in one calibrate",
        )


def _pol_term_errors(where, term, bad):
    """What `snel.cal_pol` cannot run as written in a Gpol, KCROSS, Xf or
    Df term (task C6w, research/c6w-polwire.md)."""
    kind = term["type"]
    if kind == "Gpol" and term.get("calmode") not in (None, "p"):
        bad(
            f"{where}.calmode",
            "Gpol is phase-only (CARACal's gaincal calmode p); use a G term for "
            "amplitudes",
        )
    if kind in ("Xf", "Df") and term.get("parang") is False:
        bad(
            f"{where}.parang",
            "polcal always applies the parallactic angle (CASA's polcal has no "
            "parang argument)",
        )
    poltype = term.get("poltype")
    allowed = {"Xf": ("Xf", "Xfparang+QU"), "Df": ("Df", "Dflls")}.get(kind, ())
    if poltype is not None and poltype not in allowed:
        bad(f"{where}.poltype", f"{kind} takes poltype {' or '.join(allowed)}")
    if term.get("reference") == "none" and poltype != "Dflls":
        bad(
            f"{where}.reference",
            "only Df with poltype Dflls solves with no reference antenna; an "
            "unpolarised calibrator's leakages need one",
        )
    if term.get("exact") and poltype != "Dflls":
        bad(
            f"{where}.exact",
            "only Df with poltype Dflls solves exactly: a Df table is applied by "
            "CASA's linear approximation",
        )
    if poltype == "Xfparang+QU" and term.get("branch") is not None:
        bad(f"{where}.branch", "Xfparang+QU fits its phase per channel; no branch")
    if term.get("preavg") is not None:
        bad(
            f"{where}.preavg",
            "pre-averaging is not ported: snelkat solves the cells, which gives "
            "polcal's answer for a model constant over the interval "
            "(research/c6-polterms.md section 1); leave it out",
        )
    clip = term.get("clip")
    if clip and (len(clip) != 2 or not clip[0] <= 0 < clip[1]):
        bad(
            f"{where}.clip",
            "[low, high] with low <= 0 < high: the leakage amplitude is clipped "
            "at high (CARACal's flagdata clipminmax [-0.6, 0.6])",
        )
    frac = term.get("min_data_fraction")
    if frac is not None and not 0 <= frac <= 1:
        bad(f"{where}.min_data_fraction", "must be between 0 and 1")


def validate(raw, stages, source=None):
    """The resolved configuration, or ConfigError with every schema error
    and every refusal for `stages`."""
    config, errors = resolve(raw)
    refused = [] if errors else refusals(config, stages)
    required = [(r.path, r.text) for r in refused if not r.task]
    refused = [r for r in refused if r.task]
    if errors or required or refused:
        raise ConfigError(errors + required, refused, source=source)
    return config


def validate_file(path, stages):
    return validate(load(path), stages, source=Path(path))


# Keys that set chunk sizes and where chunks run only: results do not depend
# on them (task W3, research/w3-chunking.md; research/chunk-task-api.md), so
# changing them does not make a stage "changed".
RESOURCE_KEYS = {
    "data": (
        "memory_limit_gb",
        "chunk_rows",
        "executor",
        "processes",
        "threads",
        "spool",
        "spool_wait_s",
        "dask_address",
        "dask_cluster",
        "dask_threads",
        "dask_memory_gb",
        "dask_walltime",
        "dask_queue",
        "dask_account",
        "dask_directives",
        "dask_prologue",
        "dask_interface",
        "dask_wait_s",
    )
}


# Keys left out of the stage hash at their default, so that adding them did
# not change the hash of an existing configuration (task E2).
HASH_DEFAULTS = {
    # Issue #166: no primary-beam products at the default leaves image's
    # (and selfcal's) hash.
    # Issue #167: no spectral-index map at the default, likewise.
    "image": {
        "fast_subminor": None,
        "primary_beam": "none",
        "primary_beam_limit": 0.005,
        "alpha_pb": False,
        "alpha_snr": 10.0,
    },
    # Issue #48 (research/calwt-48.md): unit weights written at apply, off by default.
    "data": {"write_weights": False},
    # Issue #59: the known-RFI preset at its default leaves flag's hash.
    # cal-avg-flag: no calibrator model at its default leaves flag's hash.
    "flag": {
        "known_rfi": "none",
        "calibrator_model": {"mode": "none", "width_mhz": 16.0},
        # Issue #201: no flagdata calls before the strategy leaves flag's hash.
        "pre": [],
        # Issue #196: line-safe flagging at its default leaves flag's hash.
        "line_safe": {"protect": [], "growfreq": 50.0, "galactic_hi": "none"},
    },
    "calibrate": {
        # Issue #58: flags at the solve, at their default (off), leave calibrate's hash.
        "solver_flags": {
            "mode": "off",
            "terms": ["G", "B"],
            "rounds": 2,
            "sigma": 5.0,
            "global_sigma": 10.0,
            "persist": 3.0,
            "guard": 0.8,
            "min_cells": 8,
            "tripwire": 0.05,
        },
        "average_time": False,
        "average_freq": False,
        "casa_phase_weights": False,
        "phase_least_squares": False,
        "bandpass_model_divided": False,
        "k_zero_start": False,
        "k_error": "diagonal",
        # Issue #458: on by default since 0.7.0; at the new default the key
        # leaves the hash (BEHAVIOUR_CHANGES marks older calibrate stale).
        "xf_calwt": True,
        "k_calwt": False,
        "g_calwt": False,
        "gpol_calwt": False,
        "kcross_calwt": False,
        "df_calwt": False,
    },
    # P9: the in-memory model at its default leaves selfcal's hash.
    "selfcal": {
        "average_time": False,
        "write_model": False,
        "cleanmask_shallow": [],
        "apply_in_imager": False,
        # research/selfcal-madflags.md: the flag pass off, as it runs
        # (stage_hash resolves `auto`, issue #436).
        "solver_flags": {"mode": "off", "sigma": 10.0, "global_sigma": 10.0},
    },
    # Nested line keys (`line.doppler.one_pass`, `line.mask.boxcar_f64`,
    # `line.imcontsub.blank_noise`) are stripped in `stage_hash` below (#221,
    # #547, #576, #670).
    # Issue #55: the re-weighting stage at its default (off) leaves apply's hash.
    "apply": {
        # Issue #184: no target flag pass leaves apply's hash.
        "target_flag": {
            "strategy": None,
            "fields": ["target"],
            "subtract_model": False,
        },
        "reweight": {
            "mode": "off",
            "chanbin": 16,
            "timebin": "scan",
            "statistic": "clipped",
            "minsamp": 200,
            "smooth": 5,
            "fill": True,
        },
    },
}


# Stages whose outputs a release changed for configurations that did not
# change (its CHANGELOG "Behaviour changes"), by release (issue #272). A
# finished stage made by a version before one of these releases is marked
# stale, so it runs again, when a later version resumes the run with the same
# configuration and input files (an edited stage needs `--force`; unless
# `--keep-stale-code`). Add a row in every release that changes outputs.
BEHAVIOUR_CHANGES = {
    # Component-list model visibilities at rounding level, Df gauge under
    # average_time; multiscale images at rounding level (P2).
    "0.5.0": ("calibrate", "image", "selfcal"),
    # Multiscale f32 minor loop and Fourier resync; selfcal.write_model.
    "0.6.0": ("image", "selfcal"),
    # flag: no change. calibrate: xf_calwt on by default (#458), averaging
    # (#468), zero and small weights (#537, #427), the A step's interp (#493).
    # apply: gainfield digits and repeated names (#585), reweight with
    # non-finite data (#580). image: FITS headers, SPECSYS (#525), non-finite
    # UVW and weights (#381). selfcal: madmax for all-Sd terms (#436), an empty
    # model (#502), small weights (#427), averaging (#468), image's changes.
    "0.7.0": ("calibrate", "apply", "image", "selfcal"),
    # calibrate: Stokes I of the nrao and pb2013 polarisation models (#615).
    # The stages after it go stale when it has run again.
    "0.8.0": ("calibrate",),
}


def _applies_nearest(config):
    targets = config["apply"]["targets"]
    return any(str(g).strip() == "nearest" for t in targets for g in t["gainfield"])


def _absolute_masked_clean(img):
    """GeMClean could stop at the mask level instead of the final threshold
    (#675). The image and cube commands also pass extra_args verbatim."""
    extra = img.get("extra_args", ())
    if img.get("auto_threshold") is not None or "-auto-threshold" in extra:
        return False
    # Without either threshold GeMClean cleans to 0 Jy, also an absolute one.
    return (
        img.get("auto_mask") is not None
        or img.get("abs_auto_mask") is not None
        or "-auto-mask" in extra
        or "-abs-auto-mask" in extra
    )


def _fast_subminor_choice(img):
    """The last explicit switch wins over the image key. None means automatic."""
    for flag in reversed(img.get("extra_args", ())):
        if flag in ("-fast-subminor", "-no-fast-subminor"):
            return flag == "-fast-subminor"
    return img.get("fast_subminor")


def _fast_subminor_allowed(img):
    """Högbom with a peak or threshold rule, in gemclean's parse_args order."""
    extra = img.get("extra_args", ())
    if img.get("multiscale") or "-multiscale" in extra or "-stop-rule" in extra:
        return False
    if "-minor-to-threshold" in extra:
        return True
    if "-mgain-misfit" in extra or "-stale-rule" in extra:
        return False
    return img.get("mgain") is not None or "-mgain" in extra


def _fast_subminor(img):
    """Rerun explicit fast images (#674) and those switching to fast (#541).
    Resume does not open FITS masks to test emptiness."""
    choice = _fast_subminor_choice(img)
    if choice is not None:
        return choice
    extra = img.get("extra_args", ())
    if "-predict" in extra or not _fast_subminor_allowed(img):
        return False
    values = dict(itertools.pairwise(extra))
    return all(
        str(values.get(f"-{key}", img.get(key))) != "0" for key in ("niter", "nmiter")
    )


def _selfcal_masked_clean(config):
    # Each round has its own mask and cutoff, as does the final image.
    return any(
        _absolute_masked_clean(selfcal_image_settings(config, k))
        for k in range(1, config["selfcal"]["rounds"] + 2)
    )


def _line_changed_080(config):
    line = config["line"]
    cube = line["cube"]
    # The first cube has its own auto-mask. The current cube schema always
    # supplies -auto-threshold, even with -threshold in extra_args.
    return cube["enable"] and (
        line["imcontsub"]["enable"]
        or _absolute_masked_clean(cube)
        or _fast_subminor(cube)
    )


# The same for a stage whose outputs changed only with some configurations:
# {release: {stage: test of the resolved configuration}}.
BEHAVIOUR_CHANGES_IF = {
    "0.8.0": {
        # `nearest` with an unwritten PHASE_DIR (#671).
        "apply": _applies_nearest,
        # Automatic masks without an automatic threshold (#675) and
        # explicit or default fast Högbom (#674, #541).
        "image": lambda config: (
            _absolute_masked_clean(config["image"]) or _fast_subminor(config["image"])
        ),
        "selfcal": lambda config: (
            _selfcal_masked_clean(config) or _fast_subminor(config["image"])
        ),
        # imcontsub (#646) or the cube's own CLEAN settings (#674, #675, #541).
        "line": _line_changed_080,
    },
}

# Stages record the version that made them since 0.7.0 (issue #272). One
# without a record was made by this version or an earlier one, so only the
# rows of later releases certainly apply to it.
UNRECORDED_VERSION = "0.6.0"


def _version_tuple(text):
    match = re.match(r"(\d+)\.(\d+)\.(\d+)", str(text or ""))
    return tuple(int(g) for g in match.groups()) if match else None


def _releases_between(made_by, running, table):
    """The releases of `table` after the older and up to the newer of two
    versions, in order; [] when either version is unknown."""
    a, b = _version_tuple(made_by), _version_tuple(running)
    if a is None or b is None or a == b:
        return []
    low, high = min(a, b), max(a, b)
    return [
        version
        for version in sorted(table, key=_version_tuple)
        if low < _version_tuple(version) <= high
    ]


def behaviour_changes(made_by, running, stage):
    """The releases in BEHAVIOUR_CHANGES that changed `stage` between the
    version that made it (`made_by`) and the one `running` now, in either
    direction; [] when either version is unknown."""
    table = BEHAVIOUR_CHANGES
    found = _releases_between(made_by, running, table)
    return [version for version in found if stage in table[version]]


def behaviour_changes_if(made_by, running, stage, config):
    """As `behaviour_changes`, for BEHAVIOUR_CHANGES_IF with the resolved
    `config` that made the stage."""
    table = BEHAVIOUR_CHANGES_IF
    found = _releases_between(made_by, running, table)
    return [v for v in found if stage in table[v] and table[v][stage](config)]


def stage_hash(config, stage):
    """SHA-256 of the sections `stage` depends on (STAGE_SECTIONS), without
    the RESOURCE_KEYS, and without the HASH_DEFAULTS keys (and
    calibrate.model.extrapolate) at their default."""
    return _digest(_hashed_part(config, stage))


# Keys that a release before 0.7.0 added, with a default that stayed in the
# hash: {(section, key): default}. A stage made before them has none.
_KEYS_ADDED = {
    ("image", "average_channels_max_loss"): None,  # 0.5.0
    ("image", "multiscale_fourier_resync"): None,  # 0.6.0
    ("selfcal", "cleanmask_boxsize"): 50,  # 0.6.0
    ("selfcal", "cleanmask_dilate"): 0,  # 0.6.0
    ("selfcal", "cleanmask_fill_holes"): False,  # 0.6.0
}


def stage_hash_matches(config, stage, digest, made_by):
    """Whether `digest` is the hash of the resolved `config` as the release
    `made_by`, which finished the stage, wrote it. A default that a release
    changed is not an edit: for a stage from before 0.7.0 the hashes with the
    old defaults count as well, each over the whole configuration, so that any
    other difference still shows."""
    part = _hashed_part(config, stage)
    if _digest(part) == digest:
        return True
    version = _version_tuple(made_by)
    if version is None or version >= (0, 7, 0):
        return False
    # Each entry: the keys to change together, {(section, key): value or
    # _ABSENT}.
    old = [
        {k: _ABSENT}
        for k, default in _KEYS_ADDED.items()
        if k[0] in part and part[k[0]].get(k[1], _ABSENT) == default
    ]
    if "calibrate" in part:
        # #458: xf_calwt was off, and left the hash when off; now when on.
        on = config["calibrate"]["xf_calwt"]
        old.append({("calibrate", "xf_calwt"): True if on else _ABSENT})
    if "selfcal" in part and config["selfcal"]["solver_flags"] == {
        **HASH_DEFAULTS["selfcal"]["solver_flags"],
        "mode": "auto",
    }:
        # #436: no flag pass before 0.7.0, whose `auto` runs one after Sd.
        old.append({("selfcal", "solver_flags"): _ABSENT})
    for used in itertools.product((False, True), repeat=len(old)):
        trial = {name: dict(section) for name, section in part.items()}
        for (section, key), value in itertools.chain.from_iterable(
            change.items() for change, use in zip(old, used) if use
        ):
            if value is _ABSENT:
                trial[section].pop(key, None)
            else:
                trial[section][key] = value
        if _digest(trial) == digest:
            return True
    return False


_ABSENT = object()


def _digest(part):
    text = json.dumps(part, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _hashed_part(config, stage):
    """The part of `config` that `stage_hash` hashes."""
    part = {}
    for name in STAGE_SECTIONS[stage]:
        section = config[name]
        if name in RESOURCE_KEYS:
            section = {k: v for k, v in section.items() if k not in RESOURCE_KEYS[name]}
        if name == "selfcal" and "solver_flags" in section:
            # Issue #436: the flag pass's mode as it runs, so `auto` hashes
            # as `off` (left out below) where it does not run, and as
            # `quartical` where it does.
            section = {**section, "solver_flags": selfcal_solver_flags(section)}
        if name in HASH_DEFAULTS:
            omit = HASH_DEFAULTS[name]
            section = {
                k: v for k, v in section.items() if not (k in omit and v == omit[k])
            }
        if name in STAGES and "learned" in section:
            from . import learned

            section = dict(section)
            extra = learned.hash_part(section.pop("learned"))
            if extra is not None:
                section["learned"] = extra
        if name == "calibrate" and section.get("model", {}).get("extrapolate") is False:
            # Issue #77: calibrate.model.extrapolate at its default (false)
            # leaves the hash of calibrate and apply as before the key.
            model = {k: v for k, v in section["model"].items() if k != "extrapolate"}
            section = {**section, "model": model}
        if name == "line" and section.get("doppler", {}).get("one_pass") is False:
            # #221, #576: line.doppler.one_pass at its default (false) leaves
            # the line stage's hash as before the key.
            doppler = {k: v for k, v in section["doppler"].items() if k != "one_pass"}
            section = {**section, "doppler": doppler}
        if name == "line" and section.get("mask", {}).get("boxcar_f64") is False:
            # #547: line.mask.boxcar_f64 at its default (false) leaves the
            # line stage's hash as before the key.
            mask = {k: v for k, v in section["mask"].items() if k != "boxcar_f64"}
            section = {**section, "mask": mask}
        if name == "line" and section.get("imcontsub", {}).get("blank_noise") == 0:
            # #670: line.imcontsub.blank_noise at its default (0) leaves the
            # line stage's hash as before the key.
            fit = {k: v for k, v in section["imcontsub"].items() if k != "blank_noise"}
            section = {**section, "imcontsub": fit}
        if name == "flag" and "residual" in section:
            # flag.residual acts inside calibrate (issue #51), not the flag stage.
            section = {k: v for k, v in section.items() if k != "residual"}
        part[name] = section
    residual = (config.get("flag") or {}).get("residual") or {}
    if stage == "calibrate" and residual.get("mode", "off") != "off":
        part["flag.residual"] = residual
    return part


# -- the defaults, written down ----------------------------------------------------


def _flow(value):
    text = json.dumps(value)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        mantissa, e, exponent = repr(value).partition("e")
        return f"{mantissa}.0e{exponent}" if e and "." not in mantissa else repr(value)
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return (
            "["
            + ", ".join(
                "{" + ", ".join(f"{k}: {v}" for k, v in item.items()) + "}"
                for item in value
            )
            + "]"
        )
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.\-/]*", value):
        yaml_words = ("null", "true", "false", "inf", "int", "off", "on", "yes", "no")
        return value if value.lower() not in yaml_words else text
    return text


def defaults_yaml():
    """Every key with its default and comment, as YAML (`snel config
    defaults`)."""
    lines = [
        "# snelkat configuration, every key at its default.",
        "# Required: flag.strategy (for flag), image.size and image.scale (for image).",
    ]

    def emit(spec, indent):
        for name, item in spec.items():
            pad = "  " * indent
            if isinstance(item, dict):
                lines.append(f"{pad}{name}:")
                emit(item, indent + 1)
                continue
            lines.append(f"{pad}{name}: {_flow(item.default)}  # {item.doc}")

    emit(SCHEMA, 0)
    lines.append("# A calibration term (calibrate.*.terms, selfcal.terms):")
    for name, item in TERM_KEYS.items():
        lines.append(f"#   {name}: {_flow(item.default)}  # {item.doc}")
    lines.append("# Term types: " + ", ".join(TERM_TYPES) + ".")
    lines.append(
        "# Implemented: complex, "
        + ", ".join(CASA_TERMS)
        + " (C2e), "
        + ", ".join(POL_TERMS)
        + " (C6w); in selfcal, "
        + ", ".join(SELFCAL_RUN)
        + " (C5)."
    )
    return "\n".join(lines) + "\n"


__all__ = [
    "BEHAVIOUR_CHANGES",
    "BEHAVIOUR_CHANGES_IF",
    "CASA_TERMS",
    "CHAIN_STAGES",
    "CHAIN_TERMS",
    "POL_TERMS",
    "SCHEMA",
    "STAGES",
    "TASKS",
    "TERM_TYPES",
    "UNRECORDED_VERSION",
    "VERSION",
    "ConfigError",
    "Refusal",
    "behaviour_changes",
    "defaults_yaml",
    "load",
    "loads",
    "refusals",
    "resolve",
    "stage_hash",
    "stage_hash_matches",
    "validate",
    "validate_file",
]
