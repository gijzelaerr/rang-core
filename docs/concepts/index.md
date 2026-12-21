# Concepts

snelkat follows one chain from raw visibilities to a decision. Each stage is a
Rust kernel behind a thin Python wrapper, in the extension `snel._core`
({doc}`../installation`), and each was validated against an archived run of the upstream tool it replaces
before it was used for anything else.

| Stage | Wrapper | Ported from or checked against |
| --- | --- | --- |
| Read a Measurement Set | `snel.core_ms` (`snel.core_ms_write` writes) | python-casacore 3.8.1, column for column |
| Read zarr, fetch by HTTP range | `snel.core_zarr`, `snel.core_fetch` | numcodecs/blosc; the archived whole-tile fetch |
| Solve gains | `snel.core_workflow`, `snel.core` | QuartiCal 0.2.7 `complex` |
| Gain total variation (TV) | `snel.core_policy`, `snel.notebook.gains` | the frozen `flagging` module |
| Flag with SumThreshold | `snel.core_flag` | Tricolour 0.2.1, flag for flag |
| Imaging weights, Stokes I | `snel.core_weights` | WSClean 3.6, bit-identical |
| Grid and image | `snel.core_grid`, `snel.core_wgridder` | WSClean 3.6 w-stacking; ducc0 0.42 wgridder |
| Replay the imaging track | `snel.core_imaging` | the archived WSClean run |

```{toctree}
:maxdepth: 1

ingest
gains
flagging
imaging
```

The {doc}`tutorials <../tutorials/index>` walk through the same chain on real
data, and the {doc}`command line <../cli>` replays the archived campaigns.
