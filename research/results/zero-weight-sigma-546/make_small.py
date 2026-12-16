import numpy as np, shutil
from casatasks import split
from casatools import table

tb = table()
shutil.rmtree("s.ms", ignore_errors=True)
split(
    vis="/home/user/r541/H4.ms",
    outputvis="s.ms",
    datacolumn="data",
    timerange="2026/01/01/00:00:00~2400/01/01/00:00:00",
    antenna="0~3&",
    keepflags=True,
    scan="",
    spw="0",
)
tb.open("s.ms", nomodify=False)
print(tb.nrows(), tb.getcol("TIME")[[0, -1]])
