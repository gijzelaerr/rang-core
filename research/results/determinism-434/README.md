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

Windows (glacier, AMD Ryzen 7 7700X, Windows 11, ucrt 10.0.26100), main 8b1ec134, 2026-12-14,
the same commands in one shared 16-slot heavy-lock hold: every cell identical in all four
overlays (`windows-<overlay>.md`; 157-188 s per overlay). nash dev-smoke at 1, 8 and 16 threads:
[nash-dev-smoke.md](nash-dev-smoke.md).
