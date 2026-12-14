# SPDX-License-Identifier: MIT
"""`rang-core example NAME DIR`: write a worked example from the package
alone, so the quickstart runs from `pip install rang-core` with no checkout
and no Rust (issue #316; docs audit 2026-11-13, L3 and L4).

    rang-core example ms-to-image DIR [--workers N]

`ms-to-image` writes A1 small (`python -m rang.simtruth_ms generate small`,
research/a1-simtruth.md) into DIR, with the tutorial's `config.yaml` and
`strategy.yaml` beside it, so the next command is
`rang-core run DIR/config.yaml DIR/a1-small.ms`. The two files are package
data (`rang/data/examples/ms-to-image/`), byte copies of
`examples/ms-to-image/` that `tests/test_example_316.py` keeps identical.

DIR may exist; the command refuses (exit 2, nothing written) when a file it
would write is already there.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "examples"

# name: (description, files copied from DATA/name, files the generator writes)
EXAMPLES = {
    "ms-to-image": (
        "A1 small (simulated MeerKAT L band, 41 MB) and the tutorial's YAML",
        ("config.yaml", "strategy.yaml"),
        ("a1-small.ms", "truth.json", "truth.npz", "a1-small.rfi_mask.npz"),
    ),
}


class Refused(Exception):
    """The example would overwrite something."""


def files(name):
    """The package-data files of example NAME, as paths."""
    return [DATA / name / f for f in EXAMPLES[name][1]]


def write(name, out, workers=2, log=print):
    """Write example NAME into OUT; return the paths written (data first)."""
    if name not in EXAMPLES:
        raise Refused(f"unknown example {name!r}; known: {', '.join(EXAMPLES)}")
    out = Path(out)
    _, copied, generated = EXAMPLES[name]
    clash = [p for p in (*copied, *generated) if (out / p).exists()]
    if clash:
        raise Refused(
            f"{out}: {', '.join(clash)} already there; choose an empty directory"
        )
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for src in files(name):
        shutil.copyfile(src, out / src.name)
        written.append(out / src.name)
    if name == "ms-to-image":
        log(f"writing A1 small into {out} ({workers} workers)")
        # Its own process: the generator forks a pool, and a fork from a
        # process that has imported the CLI's threaded libraries can hang.
        subprocess.run(
            [
                sys.executable,
                "-m",
                "rang.simtruth_ms",
                "generate",
                "small",
                str(out),
                "--workers",
                str(workers),
            ],
            check=True,
        )
        written.append(out / "a1-small.ms")
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="rang-core example",
        description="Write a worked example from the package: data and "
        "configuration, ready for `rang-core run`.",
        epilog="examples: " + "; ".join(f"{k}: {v[0]}" for k, v in EXAMPLES.items()),
    )
    parser.add_argument("name", choices=sorted(EXAMPLES), help="the example")
    parser.add_argument("dir", help="where to write it (created if missing)")
    parser.add_argument(
        "--workers", type=int, default=2, help="generator processes (default 2)"
    )
    args = parser.parse_args(argv)
    try:
        written = write(
            args.name,
            args.dir,
            workers=args.workers,
            log=lambda t: print(t, file=sys.stderr, flush=True),
        )
    except Refused as exc:
        print(f"rang-core example: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    except subprocess.CalledProcessError as exc:
        print(
            f"rang-core example: the generator failed (exit {exc.returncode})",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    out = Path(args.dir)
    print(f"wrote {', '.join(p.name for p in written)} in {out}")
    if args.name == "ms-to-image":
        print(
            "next: rang-core config check "
            f"{out / 'config.yaml'} {out / 'a1-small.ms'}\n"
            f"      rang-core run {out / 'config.yaml'} {out / 'a1-small.ms'}"
        )
    return written


if __name__ == "__main__":
    main()
