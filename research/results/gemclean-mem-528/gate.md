| case | MS | size | prec. | threads | M (GiB) | E before | E after | E/M after | E >= M (both arms) | E <= 1.15 M | refused at 8 GiB before / after | E after, refit | phase after |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | ---: | --- |
| F1 | held out | 4096² | f64 | 8 | 7.5298 | 7.8775 | 7.8774 | 1.046 | yes | yes | no / no | 7.8709 | psf 2n |
| F2 | held out | 2048² | f64 | 8 | 6.6180 | 6.8154 | 6.8155 | 1.030 | yes | yes | no / no | 6.8139 | psf 2n |
| F3 | held out | 4096² | f32 | 8 | 5.3134 | 6.8098 | 6.8094 | 1.282 | yes | no | no / no | 5.5904 | major and minor cycles |
| F4 | held out | 2048² | f32 | 8 | 4.7649 | 5.2064 | 4.9078 | 1.030 | yes | yes | no / no | 4.9078 | read and weights |
| V1 | base | 4096² | f64 | 8 | 10.6231 | 11.0654 | 11.0639 | 1.041 | yes | yes | yes / yes | 10.9320 | major and minor cycles |
| V2 | base | 2048² | f64 | 8 | 8.3362 | 8.6153 | 8.6157 | 1.034 | yes | yes | yes / yes | 8.5827 | major and minor cycles |
| V3 | held out | 3072² | f64 | 8 | 6.6560 | 6.9091 | 6.9091 | 1.038 | yes | yes | no / no | 6.9055 | psf 2n |
| V4 | base | 4096² | f32 | 8 | 7.5962 | 9.1443 | 9.1436 | 1.204 | yes | no | yes / yes | 7.8046 | major and minor cycles |
| V5 | held out | 3072² | f32 | 8 | 5.1339 | 6.0596 | 5.4047 | 1.053 | yes | yes | no / no | 5.3576 | psf 2n |
| F1j16 | held out | 4096² | f64 | 16 | 7.5533 | 8.0082 | 8.0072 | 1.060 | yes | yes | yes / yes | 8.0007 | psf 2n |
