
## dev-cal

| stage | v050 s (n, min-max) | main s (n, min-max) | main/v050 | main vs v050 r1 |
| --- | --- | --- | --- | --- |
| calibrate | 1648.6 (2, 1646-1651) | 1657.6 (2, 1655-1660) | 1.01 | equal |
| total | 1648.6 (2, 1646-1651) | 1657.6 (2, 1655-1660) | 1.01 |  |

Same-build repeats against their own r1:
- v050 r2: calibrate equal
- main r2: calibrate equal

First-run data products that differ from v0.5.0 r1:

Peak RSS (GB, r1): v050 calibrate 5.43; main calibrate 5.42

Commits: v050 v0.5.0, main v0.5.0-376-g87d9c828

## dev-img-3k

| stage | v050 s (n, min-max) | main s (n, min-max) | main/v050 | main vs v050 r1 | single s (n, min-max) | single/v050 | single vs v050 r1 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| image | 2141.6 (2, 2131-2152) | 1327.6 (2, 1322-1333) | 0.62 | 27 data + 3 JSON differ | 1105.3 (1, 1105-1105) | 0.52 | 45 data + 3 JSON differ |
| total | 2141.6 (2, 2131-2152) | 1327.6 (2, 1322-1333) | 0.62 |  | 1105.3 (1, 1105-1105) | 0.52 |  |

Same-build repeats against their own r1:
- v050 r2: image equal
- main r2: image 1 JSON differ

First-run data products that differ from v0.5.0 r1:
- main image: ILTJ153010/image-0000-image.fits, ILTJ153010/image-0000-model.fits, ILTJ153010/image-0000-residual.fits, ILTJ153010/image-0001-image.fits, ILTJ153010/image-0001-model.fits, ILTJ153010/image-0001-residual.fits, ILTJ153010/image-0002-image.fits, ILTJ153010/image-0002-model.fits, ILTJ153010/image-0002-residual.fits, ILTJ153010/image-0003-image.fits, ILTJ153010/image-0003-model.fits, ILTJ153010/image-0003-residual.fits, ILTJ153010/image-0004-image.fits, ILTJ153010/image-0004-model.fits, ILTJ153010/image-0004-residual.fits, ILTJ153010/image-0005-image.fits, ILTJ153010/image-0005-model.fits, ILTJ153010/image-0005-residual.fits, ILTJ153010/image-0006-image.fits, ILTJ153010/image-0006-model.fits, ILTJ153010/image-0006-residual.fits, ILTJ153010/image-0007-image.fits, ILTJ153010/image-0007-model.fits, ILTJ153010/image-0007-residual.fits, ILTJ153010/image-MFS-image.fits, ILTJ153010/image-MFS-model.fits, ILTJ153010/image-MFS-residual.fits
- single image: ILTJ153010/image-0000-dirty.fits, ILTJ153010/image-0000-image.fits, ILTJ153010/image-0000-model.fits, ILTJ153010/image-0000-psf.fits, ILTJ153010/image-0000-residual.fits, ILTJ153010/image-0001-dirty.fits, ILTJ153010/image-0001-image.fits, ILTJ153010/image-0001-model.fits, ILTJ153010/image-0001-psf.fits, ILTJ153010/image-0001-residual.fits, ILTJ153010/image-0002-dirty.fits, ILTJ153010/image-0002-image.fits, ILTJ153010/image-0002-model.fits, ILTJ153010/image-0002-psf.fits, ILTJ153010/image-0002-residual.fits, ILTJ153010/image-0003-dirty.fits, ILTJ153010/image-0003-image.fits, ILTJ153010/image-0003-model.fits, ILTJ153010/image-0003-psf.fits, ILTJ153010/image-0003-residual.fits, ILTJ153010/image-0004-dirty.fits, ILTJ153010/image-0004-image.fits, ILTJ153010/image-0004-model.fits, ILTJ153010/image-0004-psf.fits, ILTJ153010/image-0004-residual.fits, ILTJ153010/image-0005-dirty.fits, ILTJ153010/image-0005-image.fits, ILTJ153010/image-0005-model.fits, ILTJ153010/image-0005-psf.fits, ILTJ153010/image-0005-residual.fits, ILTJ153010/image-0006-dirty.fits, ILTJ153010/image-0006-image.fits, ILTJ153010/image-0006-model.fits, ILTJ153010/image-0006-psf.fits, ILTJ153010/image-0006-residual.fits, ILTJ153010/image-0007-dirty.fits, ILTJ153010/image-0007-image.fits, ILTJ153010/image-0007-model.fits, ILTJ153010/image-0007-psf.fits, ILTJ153010/image-0007-residual.fits, ILTJ153010/image-MFS-dirty.fits, ILTJ153010/image-MFS-image.fits, ILTJ153010/image-MFS-model.fits, ILTJ153010/image-MFS-psf.fits, ILTJ153010/image-MFS-residual.fits

Peak RSS (GB, r1): v050 image 25.1; main image 21.78; single image 17.78

Commits: v050 v0.5.0, main v0.5.0-376-g87d9c828, single v0.5.0-376-g87d9c828

## dev-smoke

| stage | v050 s (n, min-max) | main s (n, min-max) | main/v050 | main vs v050 r1 | single s (n, min-max) | single/v050 | single vs v050 r1 | resync-off s (n, min-max) | resync-off/v050 | resync-off vs v050 r1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| flag | 113.4 (3, 112-118) | 114.6 (3, 114-115) | 1.01 | equal | 113.9 (1, 114-114) | 1.00 | equal | 113.8 (1, 114-114) | 1.00 | equal |
| calibrate | 220.3 (3, 218-241) | 215.2 (3, 214-225) | 0.98 | equal | 219.4 (1, 219-219) | 1.00 | equal | 213.0 (1, 213-213) | 0.97 | equal |
| apply | 59.0 (3, 59-65) | 58.1 (3, 56-59) | 0.98 | equal | 59.3 (1, 59-59) | 1.01 | equal | 55.5 (1, 56-56) | 0.94 | equal |
| image | 116.8 (3, 114-119) | 72.4 (3, 72-73) | 0.62 | 9 data + 3 JSON differ | 70.4 (1, 70-70) | 0.60 | 15 data + 3 JSON differ | 74.1 (1, 74-74) | 0.63 | 2 JSON differ |
| selfcal | 129.0 (3, 126-134) | 101.7 (3, 101-102) | 0.79 | 27 data + 5 JSON differ | 98.6 (1, 99-99) | 0.76 | 35 data + 5 JSON differ | 103.7 (1, 104-104) | 0.80 | 1 data + 3 JSON differ |
| total | 645.4 (3, 632-667) | 561.6 (3, 559-573) | 0.87 |  | 561.6 (1, 562-562) | 0.87 |  | 560.1 (1, 560-560) | 0.87 |  |

Same-build repeats against their own r1:
- v050 r2: flag equal, calibrate equal, apply equal, image equal, selfcal equal
- v050 r3: flag equal, calibrate equal, apply equal, image equal, selfcal equal
- main r2: flag equal, calibrate equal, apply equal, image 1 JSON differ, selfcal 2 JSON differ
- main r3: flag equal, calibrate equal, apply equal, image 1 JSON differ, selfcal 2 JSON differ

First-run data products that differ from v0.5.0 r1:
- main image: ILTJ153010/image-0000-image.fits, ILTJ153010/image-0000-model.fits, ILTJ153010/image-0000-residual.fits, ILTJ153010/image-0001-image.fits, ILTJ153010/image-0001-model.fits, ILTJ153010/image-0001-residual.fits, ILTJ153010/image-MFS-image.fits, ILTJ153010/image-MFS-model.fits, ILTJ153010/image-MFS-residual.fits
- main selfcal: ILTJ153010/final/image-0000-dirty.fits, ILTJ153010/final/image-0000-image.fits, ILTJ153010/final/image-0000-model.fits, ILTJ153010/final/image-0000-psf.fits, ILTJ153010/final/image-0000-residual.fits, ILTJ153010/final/image-0001-dirty.fits, ILTJ153010/final/image-0001-image.fits, ILTJ153010/final/image-0001-model.fits, ILTJ153010/final/image-0001-psf.fits, ILTJ153010/final/image-0001-residual.fits, ILTJ153010/final/image-MFS-dirty.fits, ILTJ153010/final/image-MFS-image.fits, ILTJ153010/final/image-MFS-model.fits, ILTJ153010/final/image-MFS-psf.fits, ILTJ153010/final/image-MFS-residual.fits, ILTJ153010/round-1/gains.qc/Sp/Sp_0/gains/0.0.0.0.0, ILTJ153010/round-1/image-0000-image.fits, ILTJ153010/round-1/image-0000-model.fits, ILTJ153010/round-1/image-0000-residual.fits, ILTJ153010/round-1/image-0001-image.fits, ILTJ153010/round-1/image-0001-model.fits, ILTJ153010/round-1/image-0001-residual.fits, ILTJ153010/round-1/image-MFS-image.fits, ILTJ153010/round-1/image-MFS-model.fits, ILTJ153010/round-1/image-MFS-residual.fits, ms/table.f17_TSM1, ms/table.f18_TSM1
- single image: ILTJ153010/image-0000-dirty.fits, ILTJ153010/image-0000-image.fits, ILTJ153010/image-0000-model.fits, ILTJ153010/image-0000-psf.fits, ILTJ153010/image-0000-residual.fits, ILTJ153010/image-0001-dirty.fits, ILTJ153010/image-0001-image.fits, ILTJ153010/image-0001-model.fits, ILTJ153010/image-0001-psf.fits, ILTJ153010/image-0001-residual.fits, ILTJ153010/image-MFS-dirty.fits, ILTJ153010/image-MFS-image.fits, ILTJ153010/image-MFS-model.fits, ILTJ153010/image-MFS-psf.fits, ILTJ153010/image-MFS-residual.fits
- single selfcal: ILTJ153010/final/image-0000-dirty.fits, ILTJ153010/final/image-0000-image.fits, ILTJ153010/final/image-0000-model.fits, ILTJ153010/final/image-0000-psf.fits, ILTJ153010/final/image-0000-residual.fits, ILTJ153010/final/image-0001-dirty.fits, ILTJ153010/final/image-0001-image.fits, ILTJ153010/final/image-0001-model.fits, ILTJ153010/final/image-0001-psf.fits, ILTJ153010/final/image-0001-residual.fits, ILTJ153010/final/image-MFS-dirty.fits, ILTJ153010/final/image-MFS-image.fits, ILTJ153010/final/image-MFS-model.fits, ILTJ153010/final/image-MFS-psf.fits, ILTJ153010/final/image-MFS-residual.fits, ILTJ153010/round-1/gains.qc/Sp/Sp_0/gain_flags/0.0.0.0, ILTJ153010/round-1/gains.qc/Sp/Sp_0/gains/0.0.0.0.0, ILTJ153010/round-1/image-0000-dirty.fits, ILTJ153010/round-1/image-0000-image.fits, ILTJ153010/round-1/image-0000-model.fits, ILTJ153010/round-1/image-0000-psf.fits, ILTJ153010/round-1/image-0000-residual.fits, ILTJ153010/round-1/image-0001-dirty.fits, ILTJ153010/round-1/image-0001-image.fits, ILTJ153010/round-1/image-0001-model.fits, ILTJ153010/round-1/image-0001-psf.fits, ILTJ153010/round-1/image-0001-residual.fits, ILTJ153010/round-1/image-MFS-dirty.fits, ILTJ153010/round-1/image-MFS-image.fits, ILTJ153010/round-1/image-MFS-model.fits, ILTJ153010/round-1/image-MFS-psf.fits, ILTJ153010/round-1/image-MFS-residual.fits, ms/table.f13_TSM0, ms/table.f17_TSM1, ms/table.f18_TSM1
- resync-off selfcal: ms/table.f17_TSM1

Peak RSS (GB, r1): v050 flag 2.11, calibrate 4.45, apply 5.47, image 2.27, selfcal 4.23; main flag 2.11, calibrate 4.45, apply 5.47, image 1.92, selfcal 4.24; single flag 2.1, calibrate 4.45, apply 5.49, image 1.69, selfcal 4.24; resync-off flag 2.1, calibrate 4.45, apply 5.49, image 1.88, selfcal 4.24

Commits: v050 v0.5.0, main v0.5.0-376-g87d9c828, single v0.5.0-376-g87d9c828, resync-off v0.5.0-376-g87d9c828
