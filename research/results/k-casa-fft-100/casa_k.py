# SPDX-License-Identifier: MIT
"""Issue #100: CASA 6.7.6.14 gaincal K. python casa_k.py MS TABLE FIELD SOLINT REFANT"""

import sys

from casatasks import gaincal

ms, out, field, solint, refant = sys.argv[1:6]
gaincal(
    vis=ms, caltable=out, field=field, gaintype="K", solint=solint, refant=refant,
    minsnr=3, minblperant=4,
)  # fmt: skip
