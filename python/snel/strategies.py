# SPDX-License-Identifier: MIT
"""Named Tricolour strategies for `flag.strategy` and an A term's `strategy`
(issue #197): `tricolour:default`, shipped, and `caracal:<name>`, fetched
once from CARACal and checked by SHA-256.

Tricolour 0.2.1's own `conf/default.yaml` is BSD-3-Clause (its wheel's
`LICENSE`, research/core-d-tricolour.md section 1) and ships in
`snel/data/tricolour-default.yaml` beside the static masks. CARACal's
strategies are GPL-2.0 and stay out of the wheel (docs/licence.md): a
`caracal:` name downloads the file at the pinned CARACal commit into a
cache (`SNEL_STRATEGY_CACHE`, default `~/.cache/snel/strategies`) the first
time and refuses any file whose SHA-256 is not the one recorded here (from
research/results/caracal-strategies.json). The file is then read as if its
path had been given, so the flags are byte-identical to the same file given
by path."""

from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path

from . import legacy

DATA = Path(__file__).resolve().parent / "data"
CARACAL_REVISION = "8f7bb363876f5f0daecbf2167c36bb597c7e5160"
CARACAL_URL = (
    "https://raw.githubusercontent.com/caracal-pipeline/caracal/"
    f"{CARACAL_REVISION}/caracal/data/meerkat_files/{{file}}"
)
# name: (file, SHA-256, bytes)
CARACAL = {
    "calibrator_firstpass": (
        "mk_rfi_flagging_calibrator_fields_firstpass.yaml",
        "ce9ac66aba75c62e778eabbc951e8f9760447f7824f8fd37b26b91974ec71774",
        3568,
    ),
    "calibrator_secondpass": (
        "mk_rfi_flagging_calibrator_fields_secondpass.yaml",
        "a8bd986814d70a18c84c3c7a2d0b6097c124c848a31d6fcb78f00dd1ce616ccf",
        3058,
    ),
    "target_firstpass": (
        "mk_rfi_flagging_target_fields_firstpass.yaml",
        "f9d4881baf51aa551808b862ab321080b6517d13a068fd42d86e09100b666807",
        3577,
    ),
}
SHIPPED = {"tricolour:default": DATA / "tricolour-default.yaml"}
NAMES = (*SHIPPED, *(f"caracal:{n}" for n in CARACAL))
SHIPPED_SHA256 = {
    "tricolour:default": "d02b6ca53a3121e013db67a2258c3a52225936505c5878f991d4147a75c426dd"
}

# The channel width the known strategies were written for (issue #203): a
# strategy's `windows_freq`, `spike_width_freq` and the like count channels,
# so its windows are as wide in MHz as the data's channels make them. Tricolour's
# default and CARACal's MeerKAT files are tuned on MeerKAT 4k L-band data,
# 856 MHz / 4096 channels (research/cal-avg-flag.md section 2: on 8x averaged
# calibrators every window is 8x wider in MHz, the dominant cause of 96-97 %
# flagged).
MEERKAT_4K_L_HZ = 856e6 / 4096
WRITTEN_FOR_HZ = {name: MEERKAT_4K_L_HZ for name in NAMES}
_WRITTEN_FOR_BY_SHA256 = {
    **{SHIPPED_SHA256[n]: MEERKAT_4K_L_HZ for n in SHIPPED},
    **{sha: MEERKAT_4K_L_HZ for _, sha, _ in CARACAL.values()},
}


def is_name(value):
    """True for a `tricolour:` or `caracal:` strategy name (a path never
    starts with either: a drive letter is one character)."""
    return isinstance(value, str) and value.startswith(("tricolour:", "caracal:"))


def cache_dir():
    root = os.environ.get("SNEL_STRATEGY_CACHE")
    if root:
        base = Path(root).expanduser()
    else:
        cache = Path.home() / ".cache"
        base = legacy.existing(cache / "snel/strategies", cache / "rang/strategies")
    return base / f"caracal-{CARACAL_REVISION[:8]}"


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def path(value, fetch=True):
    """The file of a strategy name: the shipped copy, or the cached CARACal
    file (downloaded and checked when `fetch` and not cached yet). Raises
    ValueError for an unknown name, a missing file without `fetch`, a failed
    download or a file whose SHA-256 is not the recorded one."""
    if value in SHIPPED:
        return SHIPPED[value]
    name = value.removeprefix("caracal:")
    if not value.startswith("caracal:") or name not in CARACAL:
        raise ValueError(
            f"unknown strategy name {value!r} (known: {', '.join(NAMES)}; or give a "
            "path to a Tricolour strategy YAML)"
        )
    file, want, _ = CARACAL[name]
    out = cache_dir() / file
    if out.is_file():
        got = _sha256(out.read_bytes())
        if got == want:
            return out
        raise ValueError(
            f"{value}: the cached {out} has SHA-256 {got}, not CARACal "
            f"{CARACAL_REVISION[:8]}'s {want}; delete it to fetch it again"
        )
    if not fetch:
        raise ValueError(f"{value}: not fetched yet ({out})")
    url = CARACAL_URL.format(file=file)
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
    except OSError as exc:
        raise ValueError(
            f"{value}: cannot fetch {url} ({exc}); download it yourself and give its "
            "path instead"
        ) from exc
    got = _sha256(data)
    if got != want:
        raise ValueError(f"{value}: {url} has SHA-256 {got}, not {want}; not used")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + f".{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, out)
    return out


def written_for(value, file=None):
    """(channel width in Hz, label) a strategy was written for, or (None,
    None) when snelkat does not know it (issue #203). A name gives its own; a
    path is known when its bytes are one of the known files (a copy of
    Tricolour's default or of a CARACal file); any other file, an edited copy
    included, is unknown, so nothing is assumed about it."""
    if is_name(value):
        width = WRITTEN_FOR_HZ.get(value)
        return (width, value) if width else (None, None)
    if file is None:
        return None, None
    try:
        data = Path(file).read_bytes()
    except OSError:
        return None, None
    sha = _sha256(data.removeprefix(b"\xef\xbb\xbf"))
    width = _WRITTEN_FOR_BY_SHA256.get(sha)
    if width is None:
        return None, None
    name = (
        [n for n, h in SHIPPED_SHA256.items() if h == sha]
        + [f"caracal:{n}" for n, (_, h, _) in CARACAL.items() if h == sha]
    )[0]
    return width, f"{value} (a copy of {name})"
