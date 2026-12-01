| Gate | Reading | Tolerance | Outcome |
| --- | --- | --- | --- |
| 1 | rc 0, every stage in the receipt | as A0 | met |
| 2a after g2a | FLAG, FLAG_ROW hashes | equal | met |
| 2a after g3a-restore | FLAG, FLAG_ROW hashes | equal | met |
| 2a after final-restore | FLAG, FLAG_ROW hashes | equal | met |
| 2b casacore | exit 0 | exit 0 | met |
| 2b casa-ro | exit 0 | exit 0 | met |
| 2b wsclean | exit 0 | exit 0 | met |
| 2b daskms | exit 0 | exit 0 | met |
| 2b applycal vs rang (in place) | 4,005,434,215 cells, 1160050960 over class C (max 29.48 eps), flags 0 differ | class C | **not met** |
| 2c | astropy WCS | valid | met |
| 3a | 0 of 5,887,623,168 cells differ (0 rang only, 0 Tricolour only) | 0 cells, or the chunk-edge rule | met |
| 3b K | median 0.0129 ns, p95 0.042 ns (n 252) | <= 0.01, <= 0.03 ns | **not met** |
| 3b KCROSS | max 0.0185 ns (n 126) | <= 0.02 ns | met |
| 3b Xf | median 0.179 deg, p95 10.7 deg (n 3597) | <= 0.5, <= 2 deg | **not met** |
| 3b Df | median 0.000207, p95 0.000735 (n 24715576) | <= 1e-3, <= 5e-3 | met |
| 3b Gpol | median 0.0769 deg (n 1260) | <= 0.1 deg | met |
| 3b fcal K G B composite | median 0.00615, p95 0.0566 (n 303,980,544, flags 0 differ) | median 7e-4, p95 3e-3 | **not met** |
| 3b gcal K F B composite | median 0.00289, p95 0.0557 (n 959,938,560, flags 0 differ) | median 7e-4, p95 3e-3 | **not met** |
| 3c dirty L-inf / peak | 0.00131 | <= 1e-6 | **not met** |
| 3c compact (inner 1.0 deg) | n 66, median 0.9999, robust scatter 0.71 % | within 0.5 %, <= 1 % | met |
| Secondary | 5 bins scored; max \|dI\| 0.639 %, max \|dp\| 0.011 point, max \|dchi\| 28.691 deg | I 1 %, \|dp\| 0.1 point, \|dchi\| 1 deg | **not met** |
| 3C 286 parity | 5 bins scored; max \|dI\| 0.184 %, max \|dp\| 0.005 point, max \|dchi\| 0.050 deg | \|dp\| 0.1 point, \|dchi\| 0.5 deg | met |
| Target compact (inner 1.0 deg) | n 68, median 1.0006, robust scatter 0.75 % | within 1 %, <= 1.5 % | met |
| Target noise, dynamic range | rms 0.998 x, peak/rms 1.002 x | <= 1.2 x; >= 0.8 x | met |
| Self-calibration rms | after/before 0.953 | <= 1.02 | met |
| Self-calibration gains vs QuartiCal (averaged form, labelled) | Sp: median 1.4e-10, p95 1.3e-08; Sa: median 2.7e-11, p95 8e-08 | class B (7e-4, 3e-3) | met |
| Model row | max 3.26e-08 of the peak (2000 rows x 4096 ch x 4 corr) | <= 1e-5 | met |
