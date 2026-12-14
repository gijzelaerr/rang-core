# Determinism matrix, more configurations (issue #434)

`research/determinism-matrix.md` section 11. One table per overlay of
`tools/determinism/`, from `python tools/determinism_matrix.py report OUT`
on a run root made with

    python tools/determinism_matrix.py generate OUT --workers 2
    python tools/determinism_matrix.py base OUT --config tools/determinism/<overlay>.yaml
    python tools/determinism_matrix.py run OUT t1-p1-r2 t4-p1 t8-p1 t16-p1 t1-p1-c480 t4-p2-c480 t16-p2-c480
    python tools/determinism_matrix.py report OUT

on a 4-core cloud container (Linux, glibc 2.39), main 79332e5c, 2026-12-14.
Every cell is identical.
