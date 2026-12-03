# SPDX-License-Identifier: MIT
"""Scatter over the seeds of score.py's files (research/selfcal-sensitivity.md):
stat.py FILE.json ARM_REGEX [FILE.json ARM_REGEX ...]"""

import json
import re
import sys
from pathlib import Path

import numpy as np

D = "D:/rang/tmp/20261202-selfcal-sensitivity/"


def st(f, pat):
    r = json.loads(Path(D + f).read_text())["runs"]
    off = r[0]
    x = [a for a in r if re.fullmatch(pat, a["dir"])]
    S = np.array([a["net"] for a in x])
    src = np.array([a["net_source_region"] for a in x])
    print(
        f"{f} {pat}: n {len(x)} S mean {S.mean():.4f} sd {S.std(ddof=1):.4f} range {S.min():.4f}..{S.max():.4f}; off {off['net']:.4f}; src sd {src.std(ddof=1):.4f} ({src.std(ddof=1) / src.mean():.2%}); restored max/sigma {max(a['restored_max_diff_over_sigma'] for a in x):.2e} median {np.median([a['restored_max_diff_over_sigma'] for a in x]):.2e}; |d| out frac {sum(a['diff_absolute_outside'] for a in x) / max(1e-30, sum(a['diff_absolute'] for a in x)):.2f}; |d|/A {np.median([a['diff_absolute'] / a['absolute'] for a in x]):.3f}; comps {min(a['components'] for a in x)}..{max(a['components'] for a in x)}"
    )


for f, pat in zip(sys.argv[1::2], sys.argv[2::2]):
    st(f, pat)
