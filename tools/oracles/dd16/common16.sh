# SPDX-License-Identifier: MIT
# Shared settings of DD16's WSL steps (research/dd16-real.md, sections 4-5):
# DD4's (QuartiCal 0.2.7 venv, WSClean 3.7 image, the 2880 x 2880 x 3" grid),
# with WSClean at DD16's 6 threads unless DD4_J is set.
export DD4_J=${DD4_J:-6}
source "$(dirname "${BASH_SOURCE[0]}")/../dd4/common4.sh"
