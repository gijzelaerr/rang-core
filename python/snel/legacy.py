# SPDX-License-Identifier: MIT
"""The names of before 2026-12-21, when snelkat was called rang (PyPI
`rang-core`), and how files and settings that carry them are still read.

Everything snelkat writes carries the new name. This module is the one list of
what it reads under the old one:

- schema names (`SCHEMAS`: configuration, run state, receipts, archives,
  learned weights), record keys (`KEYS`), through `modern`;
- the run directory `<ms>.rang-run` (`run_dir`): used when it exists and
  `<ms>.snel-run` does not, so a run started under the old name resumes there;
- the flag and weight versions `rang_original` (`version_alias`): they are the
  original flags and weights of the MS, so no second "original" is saved from
  data that was already changed;
- the write-back journal, the average record and the receipts (`existing`,
  `receipts`);
- the MS keywords that say a model or a continuum fit was subtracted
  (`keyword_names`), so that nothing is subtracted twice;
- `RANG_*` environment variables (`environment`), with a warning, until the
  release after 0.7.0. The shared-host lock's own variables (`LOCK_PREFIXES`)
  keep their names: checkouts of any age share one lock.

tools/rename_to_snelkat.py leaves this file alone. The Rust side is
core/src/legacy.rs.
"""

from __future__ import annotations

import os
import warnings
from pathlib import Path

RUN_SUFFIX, OLD_RUN_SUFFIX = ".snel-run", ".rang-run"
RECEIPT_SUFFIX, OLD_RECEIPT_SUFFIX = ".snel-receipt.json", ".rang-receipt.json"
RECEIPT_SUFFIXES = (RECEIPT_SUFFIX, OLD_RECEIPT_SUFFIX)
ORIGINAL, OLD_ORIGINAL = "snel_original", "rang_original"
OLD_PARTIAL = ".rang-partial"
OLD_AVERAGE_RECORD = "rang-average.json"
OLD_JOURNAL = "rang-writeback.json"
OLD_LEARNED_KEY = "rang.learned"

SCHEMAS = {
    "rang-config": "snel-config",
    "rang.archive": "snel.archive",
    "rang.learned/1": "snel.learned/1",
    "rang.line-qa": "snel.line-qa",
    "rang.mcp-job": "snel.mcp-job",
    "rang.msv4-flag-version": "snel.msv4-flag-version",
    "rang.receipt": "snel.receipt",
    "rang.receipt-index": "snel.receipt-index",
    "rang.replay": "snel.replay",
    "rang.report": "snel.report",
    "rang.run-state": "snel.run-state",
}
KEYS = {
    "rang_core": "snelkat",
    "rang_core_backend": "snelkat_core_backend",
    "rang_core_lib": "snelkat_core_lib",
    "rang_core_library": "snelkat_core_library",
    "rang_environment": "snel_environment",
    "rang_modules_imported": "snel_modules_imported",
    "rang_msv2": "snel_msv2",
    "rang_original_saved_now": "snel_original_saved_now",
    "rang_sim_lib": "snelkat_sim_lib",
}
KEYWORDS = {
    "SNEL_MODEL_SUBTRACTED": "RANG_MODEL_SUBTRACTED",
    "SNEL_UV_CONTSUB": "RANG_UV_CONTSUB",
}
LOCK_PREFIXES = ("RANG_HEAVY", "RANG_CHECKALL_LOCK")


def variable(name):
    """The present name of the environment variable `name`."""
    if name.startswith("RANG_") and not name.startswith(LOCK_PREFIXES):
        return "SNEL_" + name[len("RANG_") :]
    return name


def old_variable(name):
    """The name `name` (`SNEL_*`) had before the rename."""
    return "RANG_" + name[len("SNEL_") :] if name.startswith("SNEL_") else name


def environment(environ=None):
    """Give every `RANG_*` variable its `SNEL_*` name in `environ` (default
    `os.environ`) unless that is set, and warn once with the list. Called when
    the package is imported, before anything reads a variable; the old names
    stay set for child processes. Returns the old names taken over."""
    environ = os.environ if environ is None else environ
    taken = []
    for old in sorted(environ):
        new = variable(old)
        if new != old and new not in environ:
            environ[new] = environ[old]
            taken.append(old)
    if taken:
        warnings.warn(
            f"{', '.join(taken)}: rang is now snelkat; set SNEL_* instead of RANG_* "
            "(the old names stop working after 0.7.0)",
            FutureWarning,
            stacklevel=3,
        )
    return taken


def schema(name):
    """The present name of schema `name`."""
    return SCHEMAS.get(name, name) if isinstance(name, str) else name


def modern(record):
    """`record` (parsed JSON) with the present schema names and keys. A key
    that is there under both names keeps the present one's value."""
    if isinstance(record, list):
        return [modern(v) for v in record]
    if not isinstance(record, dict):
        return record
    out = {}
    for key, value in record.items():
        new = KEYS.get(key, key)
        if new != key and new in record:
            continue
        if new in ("schema", "format"):
            value = schema(value)
        elif new == "snel_environment" and isinstance(value, dict):
            value = {variable(k): v for k, v in value.items()}
        out[new] = modern(value)
    return out


def existing(new, old):
    """The path `new`, or `old` when only that exists."""
    new, old = Path(new), Path(old)
    return old if old.exists() and not new.exists() else new


def run_dir(ms):
    """The default run directory of `ms`: `<ms>.snel-run`, or `<ms>.rang-run`
    when only that exists."""
    ms = Path(ms)
    return existing(
        ms.with_name(ms.name + RUN_SUFFIX), ms.with_name(ms.name + OLD_RUN_SUFFIX)
    )


def receipts(folder, stem="*"):
    """The receipts `<stem>.snel-receipt.json` in `folder`, and those written
    under the old name, sorted by name without the suffix (a pipeline receipt's
    name ends in its time)."""
    found = [
        (path.name[: -len(suffix)], path)
        for suffix in RECEIPT_SUFFIXES
        for path in Path(folder).glob(f"{stem}{suffix}")
    ]
    return [path for _, path in sorted(found)]


def version_alias(name):
    """The other name of the version that holds an MS's original flags or
    weights, or None for any other version."""
    return {ORIGINAL: OLD_ORIGINAL, OLD_ORIGINAL: ORIGINAL}.get(name)


def keyword_names(keyword):
    """The names MS keyword `keyword` may have been written under."""
    return tuple(filter(None, (keyword, KEYWORDS.get(keyword))))
