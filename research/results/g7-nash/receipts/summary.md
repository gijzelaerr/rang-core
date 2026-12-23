| arm | -j | runs | wall s, median (range) | CPU s (measure.py), median | CPU/wall | peak RSS GB, median (range) | major cycles | neighbour cores, mean (max p95) |
| --- | ---: | ---: | --- | ---: | ---: | --- | --- | --- |
| GC | 16 | 3 | 174.1 (174.0-174.5) | 2216 | 12.73 | 13.13 (13.12-13.13) | 3 | 0.23 (0.40) |
| GD | 16 | 3 | 260.0 (259.8-262.0) | 3416 | 13.14 | 18.37 (18.36-18.37) | 3 | 0.26 (0.41) |
| WM | 16 | 3 | 278.9 (277.0-278.9) | 1621 | 5.81 | 7.77 (7.77-7.78) | 5 | 0.28 (0.68) |
| WN | 16 | 3 | 388.4 (385.8-389.4) | 3436 | 8.85 | 8.35 (8.35-8.38) | 5 | 0.27 (0.58) |
| GC | 1 | 3 | 2143.3 (2141.7-2145.4) | 2076 | 0.97 | 12.87 (12.87-12.87) | 3 | 0.22 (0.34) |
| GD | 1 | 1 | 3226.7 (3226.7-3226.7) | 3127 | 0.97 | 18.27 (18.27-18.27) | 3 | 0.22 (0.34) |
| WM | 1 | 3 | 1630.6 (1627.7-1640.2) | 1576 | 0.97 | 7.75 (7.75-7.75) | 5 | 0.23 (0.35) |
| WN | 1 | 1 | 3215.9 (3215.9-3215.9) | 3115 | 0.97 | 8.33 (8.33-8.33) | 5 | 0.22 (0.34) |

| pair | -j | wall W/G [range] | wording | CPU W/G [range] | peak RSS W/G [range] |
| --- | ---: | --- | --- | --- | --- |
| WN/GD | 16 | 1.494 [1.472, 1.499] | GeMClean faster | 1.006 [0.989, 1.009] | 0.454 [0.454, 0.456] |
| WN/GD | 1 | 0.997 [0.997, 0.997] | WSClean faster | 0.996 [0.996, 0.996] | 0.456 [0.456, 0.456] |
| WM/GC | 16 | 1.602 [1.588, 1.603] | GeMClean faster | 0.731 [0.725, 0.733] | 0.592 [0.592, 0.593] |
| WM/GC | 1 | 0.761 [0.759, 0.766] | WSClean faster | 0.759 [0.758, 0.765] | 0.602 [0.602, 0.602] |

Phases, medians (s):
- GC-j16: read 2.18, weights 6.63, psf 39.46, initial_dirty 19.08, major 72.9, minor 2.74, resync 14.07, clean 109.7, restore_write 3.09, wall 173.04, major_cycles 3, components 58301, gridder_single ['true'], wgridder_accuracy 0.0001, peak_memory_bytes 13125488640
- GD-j16: read 2.17, weights 6.63, psf 68.42, initial_dirty 28.6, major 120.12, minor 2.74, resync 14.57, clean 166.91, restore_write 3.09, wall 258.76, major_cycles 3, components 58335, gridder_single ['false'], wgridder_accuracy 1e-06, peak_memory_bytes 18364411904
- WM-j16: inversion 148.33, prediction 69.22, deconvolution 42.03, major_cycles 5, loaded_in_memory ['true']
- WN-j16: inversion 214.71, prediction 110.49, deconvolution 42.82, major_cycles 5, loaded_in_memory ['true']
- GC-j1: read 17.33, weights 28.53, psf 517.79, initial_dirty 217.58, major 1093.7, minor 2.89, resync 184.14, clean 1499.39, restore_write 6.62, wall 2142.56, major_cycles 3, components 58301, gridder_single ['true'], wgridder_accuracy 0.0001, peak_memory_bytes 12871008256
- GD-j1: read 17.34, weights 28.51, psf 774.32, initial_dirty 320.11, major 1823.28, minor 2.85, resync 181.04, clean 2328.33, restore_write 6.67, wall 3226.06, major_cycles 3, components 58335, gridder_single ['false'], wgridder_accuracy 1e-06, peak_memory_bytes 18270343168
- WM-j1: inversion 880.69, prediction 666.67, deconvolution 62.1, major_cycles 5, loaded_in_memory ['true']
- WN-j1: inversion 1824.99, prediction 1308.57, deconvolution 62.75, major_cycles 5, loaded_in_memory ['true']
