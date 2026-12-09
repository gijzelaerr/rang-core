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
| 2b applycal vs rang (in place) | 1,515,550,411 cells, 0 over class C (max 10.41 eps), flags 0 differ | class C | met |
| 2c | astropy WCS | valid | met |
| 3a | 46 of 2,176,892,928 cells differ (45 rang only, 1 Tricolour only) | 0 cells, or the chunk-edge rule | **not met** |
| 3b K | median 0.00193 ns, p95 0.00928 ns (n 114) | <= 0.01, <= 0.03 ns | met |
| 3b KCROSS | max 0.000164 ns (n 57) | <= 0.02 ns | met |
| 3b Xf | median 0.0765 deg, p95 0.244 deg (n 3683) | <= 0.5, <= 2 deg | met |
| 3b Df | median 0.00031, p95 0.000692 (n 23417896) | <= 1e-3, <= 5e-3 | met |
| 3b Gpol | median 0.00123 deg (n 570) | <= 0.1 deg | met |
| 3b fcal K G B composite | median 2.3e-06, p95 0.000402 (n 65,372,160, flags 0 differ) | median 7e-4, p95 3e-3 | met |
| 3b gcal K F B composite | median 2.31e-05, p95 0.000403 (n 719,093,760, flags 0 differ) | median 7e-4, p95 3e-3 | met |
| 3c dirty L-inf / peak | 0.000535 | <= 1e-6 | **not met** |
| 3c compact (inner 0.4 deg) | n 156, median 1.0001, robust scatter 0.56 % | within 0.5 %, <= 1 % | met |
| Secondary | 8 bins scored; max \|dI\| 0.001 %, max \|dp\| 0.000 point, max \|dchi\| 0.021 deg | I 1 %, \|dp\| 0.1 point, \|dchi\| 1 deg | met |
| 3C 138 parity | 8 bins scored; max \|dI\| 0.016 %, max \|dp\| 0.001 point, max \|dchi\| 0.004 deg | \|dp\| 0.1 point, \|dchi\| 0.5 deg | met |
| Target compact (inner 0.4 deg) | n 156, median 1.0000, robust scatter 0.48 % | within 1 %, <= 1.5 % | met |
| Target noise, dynamic range | rms 1.001 x, peak/rms 0.999 x | <= 1.2 x; >= 0.8 x | met |
| Self-calibration rms | after/before 0.780 | <= 1.02 | met |
| Self-calibration gains vs QuartiCal (averaged form, labelled) | Sp: median 2.1e-17, p95 1.8e-16; Sa: median 4.6e-13, p95 9.9e-08 | class B (7e-4, 3e-3) | met |
| Primary model row | max 4.59e-08 of the peak (2000 rows x 4096 ch x 4 corr) | <= 1e-5 | met |
| 3C 138 model row (reported) | max 0 of the peak (2000 rows) | <= 1e-5 | met |
