Measured growth F1 -> F1j16: 3.01 MiB per thread above 8.

| case | prec. | threads | M (GiB) | E/M shipped | E/M refit only | E/M thread term only | E/M proposed | E proposed (GiB) | refused at 8 GiB, shipped / proposed |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| F1 | f64 | 8 | 7.5298 | 1.046 | 1.045 | 1.046 | 1.045 | 7.8709 | no/no |
| F2 | f64 | 8 | 6.6180 | 1.030 | 1.030 | 1.030 | 1.030 | 6.8139 | no/no |
| F3 | f32 | 8 | 5.3134 | 1.282 | 1.052 | 1.282 | 1.052 | 5.5904 | no/no |
| F4 | f32 | 8 | 4.7649 | 1.030 | 1.030 | 1.030 | 1.030 | 4.9078 | no/no |
| V1 | f64 | 8 | 10.6231 | 1.041 | 1.029 | 1.041 | 1.029 | 10.9320 | yes/yes |
| V2 | f64 | 8 | 8.3362 | 1.034 | 1.030 | 1.034 | 1.030 | 8.5827 | yes/yes |
| V3 | f64 | 8 | 6.6560 | 1.038 | 1.037 | 1.038 | 1.037 | 6.9055 | no/no |
| V4 | f32 | 8 | 7.5962 | 1.204 | 1.027 | 1.204 | 1.027 | 7.8046 | yes/no |
| V5 | f32 | 8 | 5.1339 | 1.053 | 1.044 | 1.053 | 1.044 | 5.3576 | no/no |
| F1j16 | f64 | 16 | 7.5533 | 1.060 | 1.059 | 1.052 | 1.051 | 7.9382 | yes/no |

Gate Q per arm (E >= M everywhere, E <= 1.15 M everywhere):
- shipped: yes, NO
- refit only: yes, yes
- thread term only: yes, NO
- proposed: yes, yes
