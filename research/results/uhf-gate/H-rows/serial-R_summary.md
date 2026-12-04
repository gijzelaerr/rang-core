| Gate | Reading | Tolerance | Outcome |
| --- | --- | --- | --- |
| 1 | rc 0, every stage in the receipt | as A0 | **not met** |
| 2a after g2a | FLAG, FLAG_ROW hashes | equal | met |
| 2a after g3a-restore | FLAG, FLAG_ROW hashes | equal | met |
| 2a after final-restore | FLAG, FLAG_ROW hashes | equal | met |
| 2b casacore | exit 0 | exit 0 | met |
| 2b casa-ro | exit 0 | exit 0 | met |
| 2b wsclean | exit 0 | exit 0 | met |
| 2b daskms | exit 0 | exit 0 | met |
| 2b applycal vs rang (in place) | 5,958,884,289 cells, 1 over class C (max 11.44 eps), flags 0 differ | class C | **not met** |
| 2c | astropy WCS | valid | met |
| 3a | 0 of 8,533,155,840 cells differ (0 rang only, 0 Tricolour only) | 0 cells, or the chunk-edge rule | met |
| 3b K | median 0.0119 ns, p95 0.0426 ns (n 240) | <= 0.01, <= 0.03 ns | **not met** |
| 3b KCROSS | max 0.0128 ns (n 120) | <= 0.02 ns | met |
| 3b Xf | median 0.695 deg, p95 5.33 deg (n 3605) | <= 0.5, <= 2 deg | **not met** |
| 3b Df | median 0.000228, p95 0.000773 (n 23301432) | <= 1e-3, <= 5e-3 | met |
| 3b Gpol | median 0.0586 deg (n 1192) | <= 0.1 deg | met |
| 3b fcal K G B composite | median 0.00507, p95 0.0929 (n 275,496,960, flags 0 differ) | median 7e-4, p95 3e-3 | **not met** |
| 3b gcal K F B composite | median 0.00634, p95 0.0922 (n 2,957,967,360, flags 0 differ) | median 7e-4, p95 3e-3 | **not met** |
| 3c dirty L-inf / peak | 0.000355 | <= 1e-6 | **not met** |
| 3c compact (inner 1.0 deg) | n 398, median 0.9993, robust scatter 1.23 % | within 0.5 %, <= 1 % | **not met** |
| Secondary | 5 bins scored; max \|dI\| 2.909 %, max \|dp\| 0.036 point, max \|dchi\| 3.146 deg | I 1 %, \|dp\| 0.1 point, \|dchi\| 1 deg | **not met** |
| 3C 286 parity | 5 bins scored; max \|dI\| 0.483 %, max \|dp\| 0.038 point, max \|dchi\| 0.769 deg | \|dp\| 0.1 point, \|dchi\| 0.5 deg | **not met** |
| J0408-6545 flux transfer | 5 bins scored; max \|dI\| 0.424 % | I within 1 % | met |
| Target compact (inner 1.0 deg) | n 397, median 0.9941, robust scatter 2.13 % | within 1 %, <= 1.5 % | **not met** |
| Target noise, dynamic range | rms 0.952 x, peak/rms 1.046 x | <= 1.2 x; >= 0.8 x | met |
| Self-calibration rms | after/before 0.910 | <= 1.02 | met |
| Self-calibration gains vs QuartiCal (averaged form, labelled) | Sp: median 7.1e-15, p95 1.3e-09; Sa: median 1.4e-08, p95 6.9e-08 | class B (7e-4, 3e-3) | met |
| Model row | max 3.27e-08 of the peak (2000 rows x 4096 ch x 4 corr) | <= 1e-5 | met |
| J0408-6545 leakage | Q rang 0.277 % / CASA 0.268 %, U rang 0.255 % / CASA 0.264 %, V rang 0.239 % / CASA 0.237 % | each <= 0.5 %, rang <= 1.2 x CASA | met |
