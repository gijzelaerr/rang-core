# Host reads for #183 (S-band known RFI) and #399 (ESO 137-006 antennas)

2026-12-15, host nash. Descriptive reads on cuts, no claim and no default change. Run root
`nash:~/rang-data/outputs/20261215-host-183-399` (deleted after archiving). rang built from
origin/main aef31611 (`scripts/build.sh`: release wheel, maturin 1.16.0, Python 3.12 venv with
python-casacore). Every job `nice -n 19 ionice -c3` under a shared `heavy_lock.py` hold. The
source MSs were opened read-only; `find -newer` on a marker made before the first read found no
changed file in either source tree.
The Python scripts in `scripts/` were reformatted with ruff after the run (imports, `with open`);
the logic is the one that ran, and `scripts/table.py` reproduces `meas/table.txt` byte for byte.

## #183: Globalstar (2483.5-2495.0 MHz) on the S-band gate blocks

**Cuts** (`scripts/cut.py`, row-selection deep copy, all 4,096 channels, received FLAG):

| Block | Source MS | Rows | Dumps (8 s) |
| --- | --- | ---: | --- |
| S0 1747682474 (1750.0-2624.8 MHz) | `sband-gate-20261127/1747682474/dev/1747682474-dev.ms` | 74,385 | scan 3 J1311-2216 whole (15) + scan 4 A3528S first 30 |
| S1 1680455600 (1968.8-2843.5 MHz) | `sband-gate-20261127/1680455600/dev/1680455600-dev.ms` | 76,608 | scan 3 J0825-5010 whole (18) + scan 4 NGC2997 first 30 |

**Arms**, each on its own copy of the cut (`scripts/run_arm.sh`, `scripts/S*-{D,P}.yaml`):
**D**, the S-band gate's flag section (CARACal's L-band calibrator first pass, SHA-256
`ce9ac66a…1774`, every field, Tricolour static masks); **P**, D plus `flag.known_rfi: meerkat_s`.

**Measures** (`scripts/measure.py`, cross-correlations only): flagged fraction of all
correlations in the 54 channels that overlap the band against the channels of 2463.5-2483.5 and
2495.0-2515.0 MHz ("neigh"), per baseline-length bin (|UVW|); and, on the parallel hands, the
rms of V(t+1) - V(t) over consecutive dumps of one baseline in one scan where both cells are
unflagged: the median over in-band channels divided by the median over neighbour channels
("dV ratio"; 1.00 = no excess; the difference removes the sky and is not sensitive to the
uncalibrated bandpass over 20 MHz). Full table `meas/table.txt`; per-channel counts in `meas/*.npz`.

Flagged per cent in band / neighbours, and the dV ratio left after D:

| Baseline (m) | S0 received | S0 D | S0 dV ratio after D | S1 received | S1 D | S1 dV ratio after D |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| all | 4.1 / 0.3 | 44.6 / 12.3 | 1.01 | 7.0 / 0.7 | 61.0 / 18.8 | 1.12 |
| 0-200 | 4.6 / 0.2 | 87.5 / 26.2 | **1.30** | 8.2 / 0.7 | 99.3 / 52.3 | 1.06 |
| 200-500 | 5.1 / 0.3 | 72.1 / 22.7 | **1.08** | 9.3 / 1.0 | 89.5 / 29.2 | **1.63** |
| 500-1,000 | 5.0 / 0.4 | 45.4 / 13.6 | 1.02 | 9.6 / 1.1 | 74.9 / 20.9 | **1.37** |
| 1,000-2,000 | 4.0 / 0.4 | 35.6 / 7.3 | 1.00 | 8.3 / 0.9 | 61.4 / 13.6 | **1.11** |
| 2,000-4,000 | 2.5 / 0.1 | 17.2 / 2.3 | 1.00 | 3.2 / 0.2 | 26.2 / 4.5 | 1.01 |
| > 4,000 | 2.2 / 0.1 | 8.5 / 0.3 | 1.00 | 1.0 / 0.1 | 8.0 / 0.8 | 1.02 |

Before flagging, the dV ratio was 1.52 (S0) and 4.77 (S1) on the shortest bin and 0.99-1.02
beyond 4 km.

- **The default misses Globalstar on short baselines.** After D the in-band cells left unflagged
  still carry excess variance out to 500 m on S0 and out to 2 km on S1 (ratio 1.08-1.63). Beyond
  2 km no excess is left on either cut (1.00-1.02), although D flags 8-26 % in band there against
  0.3-4.5 % in the neighbours.
- **P** flags the band on every baseline (100 %; 15.4 M cells added per cut, 54 channels;
  `after_strategy` 0). Whole-cut flagged fraction D -> P: S0 20.10 -> 20.85 %, S1 15.37 ->
  15.88 %. Outside the band P changes the strategy's flags a little: S0 +194,332 cells over 2,233
  channels, S1 -28,544 cells over 1,721 channels; neighbours 12.33 -> 12.00 % and 18.76 -> 18.49 %.
- **Baseline length.** On these cuts a rule on baselines up to about 2 km would remove the
  residual seen here; on > 2 km the band is clean after D. 45 and 48 dumps (6-6.4 min) of two
  epochs are not enough to fix a length: Globalstar's occupancy varies with the constellation's
  passes, and S1's excess reaches 2 km where S0's stops at 500 m. The preset keeps "every
  baseline".
- **Other bands** (5 MHz bins with >= 20 % flagged after D and < 99 % received; band edges are
  received fully flagged; S0's 1790 and 2580 MHz bins are 78 % flagged on receipt and D adds
  nothing): both blocks 2165-2205 MHz (up to 56 % S0, 69 % S1), 2245-2270 MHz (up to 41 % S0,
  34 % S1), 2065-2075 MHz (28 % S0, 34 % S1); S0 only 2105-2130 MHz (96-98 %), 1995-2010 MHz
  (44-73 %), 2225-2240 MHz (25-29 %); S1 only 2010-2015 MHz (55 %, 52 % received). Not identified and not added
  to the preset; the dV read per band is a later step.

## #399: ESO 137-006 antennas (`scripts/eso_ants.py`)

`nash:~/rang-data/outputs/dev-img-eso-src/eso137-lband-B.ms` (dev-img-eso's regenerated source:
`config-B.yaml`, the showcase configuration, i.e. Tricolour on the target only, K1/G1 at `inf`;
8x averaged, 512 channels; scans 9-11). Cross rows only, FLAG or FLAG_ROW:

| Field, scan | Antennas present | Every cell flagged | Flagged fraction |
| --- | ---: | --- | ---: |
| J1939-6342, 9 | 61 | m023 | 58.4 % |
| ESO137-001, 10 (target) | 61 | m023 | 63.2 % |
| J1939-6342, 11 | 61 | m023 | 62.8 % |

61 ANTENNA rows; one antenna (m023, the showcase's dead antenna) fully flagged. This is the
workaround configuration, not #399's flag-native-then-average order: the target's antenna count
with that order needs a host run from `ms1_primary.zarr` / `ms1_target.zarr` (native flagging of
scans 9-11, `build-avg`, then the DI chain with Tricolour on every field and K1/G1 at 60 s), about
2-3 h on nash. Not run.

## Timings (nash, shared)

Build 423 s (8 slots); cuts 81 s and 98 s (1 slot); each arm 450-466 s wall with the copy, flag
339-355 s (6 slots, 24 GB booked, peak RSS 12.0-12.8 GB); measures 53-57 s; ESO read 14 s.
