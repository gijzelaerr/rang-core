# SPDX-License-Identifier: MIT
"""B0 oracle, step 1 (research/bf-timeseries-scope.md, section 10): write
SIGPROC filterbanks with sigpyproc's own header encoder and read them back
with sigpyproc's parser and FilReader. Runs in an isolated venv holding
sigpyproc 2.0.0 (public PyPI), not in snelkat's environment:

    uv venv -p 3.12 <venv>; uv pip install -p <venv> sigpyproc==2.0.0
    <venv>/python -I tools/oracles/bf/sigpyproc_dump.py <outdir>

Writes per case `<case>.fil`, `<case>.header.json` (sigpyproc's parsed
header) and `<case>.npy` (sigpyproc's data, (nsamples, nchans) float32),
plus `manifest.json`. `compare_filterbank.py` reads the same files with snelkat.
"""

import json
import sys
from pathlib import Path

import numpy as np
import sigpyproc
from sigpyproc.io import sigproc
from sigpyproc.readers import FilReader

SEED = 20261205


def _case(nbits, dtype, foff, nchans, nsamples, **extra):
    return {
        "nbits": nbits,
        "dtype": dtype,
        "foff": foff,
        "nchans": nchans,
        "nsamples": nsamples,
    } | extra


CASES = {
    "u8_neg_foff": _case(8, np.uint8, -0.8359375, 1024, 600),
    "u8_pos_foff": _case(8, np.uint8, 0.8359375, 64, 257),
    "i8_signed": _case(8, np.int8, -0.8359375, 64, 129, signed=1),
    "u16": _case(16, np.uint16, -0.208984375, 4096, 33),
    "f32": _case(32, np.float32, -0.8359375, 256, 100),
}


def header(case):
    h = {
        "telescope_id": 64,
        "machine_id": 0,
        "data_type": 1,
        "source_name": "SIM-B0",
        "src_raj": 123456.7,
        "src_dej": -301234.5,
        "tstart": 60650.5,
        "tsamp": 3.0624e-4,
        "nbits": case["nbits"],
        "fch1": 1711.58203125 if case["foff"] < 0 else 856.0,
        "foff": case["foff"],
        "nchans": case["nchans"],
        "nifs": 1,
    }
    if "signed" in case:
        h["signed"] = case["signed"]
    return h


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    manifest = {"sigpyproc": sigpyproc.__version__, "seed": SEED, "cases": {}}
    for name, case in CASES.items():
        shape = (case["nsamples"], case["nchans"])
        if case["dtype"] is np.float32:
            data = rng.normal(size=shape).astype(np.float32)
        else:
            info = np.iinfo(case["dtype"])
            data = rng.integers(info.min, info.max, size=shape, endpoint=True).astype(
                case["dtype"]
            )
        path = out / f"{name}.fil"
        path.write_bytes(
            sigproc.encode_header(header(case))
            + data.astype(data.dtype.newbyteorder("<")).tobytes()
        )
        parsed = sigproc.parse_header(path)
        block = FilReader(path).read_block(0, case["nsamples"])
        got = np.asarray(block.data).T.astype(np.float32)  # (nsamples, nchans)
        np.save(out / f"{name}.npy", got)
        (out / f"{name}.header.json").write_text(
            json.dumps(parsed, indent=1, default=str)
        )
        manifest["cases"][name] = {
            "nbits": case["nbits"],
            "written_equals_read": bool(np.array_equal(got, data.astype(np.float32))),
            "sigpyproc_dtype": str(np.asarray(block.data).dtype),
        }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
