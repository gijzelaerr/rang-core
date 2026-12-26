# SPDX-License-Identifier: MIT
"""The `gemclean` command of the wheel (task G8, research/g8-wheel.md).

    gemclean [options] <ms>         the console script
    python -m snel.gemclean ...     the same

GeMClean's command line (`snelkat_core::gemclean::cli`, the code of the source
build's `gemclean` binary) runs inside the extension `snel._core`: the same
options, output, files and exit codes (0, 2 on an error, 101 on a panic).
SIGINT (and SIGBREAK on Windows) take their default action first, so Ctrl-C
ends the run at once, as it ends the binary; Python would otherwise hold the
signal until the imager returns.

When the input is an MSv4 store (`snel.msv4.is_store`; research/msv4-image.md)
GeMClean reads it through `snel.msv4.ImageSource`: the store's rows in the
store's order, through the same Stokes and weight code as an MS. The store
is read, never written (`-predict` and the model update are refused). A
last line gives the time spent reading the store.
"""

import signal
import sys
from pathlib import Path


def _store_source(args):
    """The `ImageSource` of the store the last argument names, or None when
    it is not a store; exits 2, as gemclean does, when the store is refused."""
    if not args:
        return None
    from snel import msv4

    if not msv4.is_store(args[-1]):
        return None
    try:
        return msv4.ImageSource(args[-1])
    except (ValueError, KeyError, OSError, ImportError) as exc:
        print(f"gemclean: {args[-1]}: {exc}", file=sys.stderr)
        raise SystemExit(2) from None


def require_complete(args):
    """Raise `core_writeback.IncompleteColumn` when the column or the weights
    that `gemclean` would image with `args` were left partly written by a
    `snel` step (for the `-field` and `-scans` it images)."""
    from snel import core_ms, core_writeback

    args = [str(a) for a in args]
    if "-predict" in args:
        return
    # Several Measurement Sets are imaged together (issue #135).
    marked = [
        a
        for a in args
        if (Path(a) / "table.dat").is_file()
        and core_writeback.incomplete_columns(core_writeback.read_journal(a))
    ]

    def value(flag, default):
        at = [i for i, a in enumerate(args[:-1]) if a == flag]
        return args[at[-1] + 1] if at else default

    for ms in marked:
        with core_ms.open_table(ms) as t:
            columns = t.colnames()
        corrected = "CORRECTED_DATA" if "CORRECTED_DATA" in columns else "DATA"
        names = [value("-data-column", corrected)]
        if "-unit-weights" not in args:
            names += [c for c in ("WEIGHT", "WEIGHT_SPECTRUM") if c in columns]
        want = {"fields": [int(value("-field", 0))]}
        scans = value("-scans", None)
        if scans is not None:
            want["scans"] = [int(s) for s in scans.split(",")]
        core_writeback.require_complete(
            ms, names, lambda e, want=want: core_writeback._overlap(e, want)
        )


def main(argv=None):
    """Run gemclean with `argv` (default `sys.argv[1:]`); returns its exit code."""
    for name in ("SIGINT", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.SIG_DFL)
    from snel import _core

    args = sys.argv[1:] if argv is None else [str(a) for a in argv]
    source = _store_source(args)
    if source is None:
        try:
            require_complete(args)
        except ValueError:
            pass  # a number gemclean itself refuses
        except OSError as exc:
            print(f"gemclean: {exc}", file=sys.stderr)
            return 2
    sys.stdout.flush()
    sys.stderr.flush()
    if source is None:
        return _core.gemclean_main(args)
    code = _core.gemclean_main_source(args, source)
    print(
        f"store reads: {source.calls} calls, {source.decoded} chunks decoded, "
        f"{source.seconds:.3f} s",
        flush=True,
    )
    return code


if __name__ == "__main__":
    sys.exit(main())
