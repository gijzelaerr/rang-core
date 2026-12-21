# CASA 5.8 (stimela_casa_1.7.1.sif): CARACal 1.2.2's flag_spw step as its default config gives it.
import sys

vis = sys.argv[-1]
flagdata(  # noqa: F821  (CASA task in the casa -c namespace)
    vis=vis,
    mode="manual",
    spw="*:856~880MHz , *:1658~1800MHz, *:1419.8~1421.3MHz",
    flagbackup=False,
)
