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
| 2b applycal vs rang (in place) | 3,155,369,699 cells, 0 over class C (max 8.45 eps), flags 0 differ | class C | met |
| 2c | astropy WCS | valid | met |
| 3a | 460 of 4,326,469,632 cells differ (2 rang only, 458 Tricolour only) | 0 cells, or the chunk-edge rule | **not met** |
| 3b K | median 0.00113 ns, p95 0.00318 ns (n 116) | <= 0.01, <= 0.03 ns | met |
| 3b KCROSS | max 8.47e-05 ns (n 58) | <= 0.02 ns | met |
| 3b Xf | median 0.0698 deg, p95 0.509 deg (n 3683) | <= 0.5, <= 2 deg | met |
| 3b Df | median 0.000367, p95 0.000833 (n 23297732) | <= 1e-3, <= 5e-3 | met |
| 3b Gpol | median 0.00113 deg (n 1160) | <= 0.1 deg | met |
| 3b fcal K G B composite | median 2.16e-06, p95 0.000341 (n 135,413,760, flags 0 differ) | median 7e-4, p95 3e-3 | met |
| 3b gcal K F B composite | median 5.27e-05, p95 0.000355 (n 582,279,168, flags 0 differ) | median 7e-4, p95 3e-3 | met |
| 3c dirty L-inf / peak | 0.000641 | <= 1e-6 | **not met** |
| 3c compact (inner 0.4 deg) | n 237, median 0.9995, robust scatter 0.53 % | within 0.5 %, <= 1 % | met |
| Secondary | 8 bins scored; max \|dI\| 0.003 %, max \|dp\| 0.003 point, max \|dchi\| 0.663 deg | I 1 %, \|dp\| 0.1 point, \|dchi\| 1 deg | met |
| 3C 286 parity | 8 bins scored; max \|dI\| 0.001 %, max \|dp\| 0.018 point, max \|dchi\| 0.055 deg | \|dp\| 0.1 point, \|dchi\| 0.5 deg | met |
| Target compact (inner 0.4 deg) | n 237, median 1.0001, robust scatter 0.63 % | within 1 %, <= 1.5 % | met |
| Target noise, dynamic range | rms 1.000 x, peak/rms 1.000 x | <= 1.2 x; >= 0.8 x | met |
| Self-calibration rms | after/before 0.910 | <= 1.02 | met |
| Self-calibration gains vs QuartiCal (averaged form, labelled) | Sp: median 1.2e-10, p95 2.3e-09; Sa: median 1.1e-16, p95 4.4e-16 | class B (7e-4, 3e-3) | met |
| Primary model row | max 9.74e-08 of the peak (2000 rows x 4096 ch x 4 corr) | <= 1e-5 | met |
| 3C 286 model row | max 6.29e-11 of the peak (2000 rows) | <= 1e-5 | met |
