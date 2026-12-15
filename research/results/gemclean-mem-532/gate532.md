Refit on the held grid_n (larger of each pair, rounded up):

| | k_psf | k_beam | k_clean |
| --- | ---: | ---: | ---: |
| F1-bin (f64) | 8.73 | 69.95 | 177.80 |
| F2-bin (f64) | 10.50 | 74.20 | 181.34 |
| refit f64 | 10.5 | 74.2 | 181.4 |
| F3-bin (f32) | 6.62 | 53.79 | 147.25 |
| F4-bin (f32) | 9.33 | 57.88 | 157.30 |
| refit f32 | 9.4 | 57.9 | 157.3 |

| case | prec. | threads | grid_n counted -> held (MiB) | M (GiB) | E/M shipped | E/M proposed | E/M grid_n held, refit (not applied) | E proposed (GiB) | phase | refused at 8 GiB, shipped / proposed |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| F1 | f64 | 8 | 1582 -> 1582 | 7.5298 | 1.046 | 1.046 | 1.045 | 7.8774 | psf 2n | no / no |
| F2 | f64 | 8 | 1378 -> 689 | 6.6180 | 1.030 | 1.030 | 1.030 | 6.8155 | psf 2n | no / no |
| F3 | f32 | 8 | 1401 -> 701 | 5.3134 | 1.282 | 1.149 | 1.060 | 6.1047 | major and minor cycles | no / no |
| F4 | f32 | 8 | 689 -> 345 | 4.7649 | 1.030 | 1.030 | 1.030 | 4.9078 | read and weights | no / no |
| V1 | f64 | 8 | 1582 -> 1582 | 10.6231 | 1.041 | 1.041 | 1.035 | 11.0639 | major and minor cycles | yes / yes |
| V2 | f64 | 8 | 1378 -> 689 | 8.3362 | 1.034 | 1.028 | 1.027 | 8.5668 | psf 2n | yes / yes |
| V3 | f64 | 8 | 1773 -> 887 (inferred) | 6.6560 | 1.038 | 1.038 | 1.037 | 6.9091 | psf 2n | no / no |
| V4 | f32 | 8 | 1401 -> 701 | 7.5962 | 1.204 | 1.111 | 1.049 | 8.4389 | major and minor cycles | yes / yes |
| V5 | f32 | 8 | 788 -> 394 (inferred) | 5.1339 | 1.053 | 1.053 | 1.044 | 5.4047 | psf 2n | no / no |
| F1j16 | f64 | 16 | 1582 -> 1582 | 7.5533 | 1.060 | 1.060 | 1.059 | 8.0072 | psf 2n | yes / yes |

Gate Q (E >= M everywhere; E <= 1.15 M everywhere):
- shipped: yes, NO
- proposed: yes, yes
- grid_n held, refit: yes, yes
