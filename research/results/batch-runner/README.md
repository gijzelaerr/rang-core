# batch-runner: validation of `tools/batch_run.py` (2026-12-12)

Archive of [batch-run.md](../../batch-run.md) section 7. Host glacier, shared 4-slot holds; one
simulated observation (a1-mid, seed 1, truth-calibrated target), the image stage only.

- `set.yaml`, `list.yaml`: the entry and the three stand-in options (K1, I1, I4 of
  `eval-ladder.md`).
- `run1-batch.json`: defaults, `all`, the bisect's halves and each culprit, the rest. Its
  `hashes` are of the first hashing (whole run directory), replaced before run 4.
- `run5-batch.json`: a second `defaults` against run 4 (`--previous`): no drift, 0 of 28 files.
- `run6-batch.json`: `defaults` with `image.mgain: 0.7` against run 4: 28 of 28 files differ.
- `image-terms.json`: `tools/image_terms.py` on run 1's images (K1, I1, I4 against defaults,
  radii 12 25 10 29 arcmin).
