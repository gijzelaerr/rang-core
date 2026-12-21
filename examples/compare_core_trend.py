"""Compare a trend result on the core mirror with the archive (research/core-phase3-trend.md).

Usage:
    python examples/compare_core_trend.py <trend result.json> <archive.json> <receipt.json> [--posthoc-slope-scale]
"""

# Thin wrapper (task P9, research/p9-cli.md): the rules, output, receipt
# and exit status live in snel.core_compare ("trend"); also
# `snel research trend compare ...`.

import sys

from snel.core_compare import main

if __name__ == "__main__":
    sys.exit(main("trend"))
