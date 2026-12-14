# K with CASA's FFT estimator, against CASA (issue #100)

`research/k-casa-fft-100.md`. A1 small from `tools/output_hash_gate.py`'s
generator; `casa_k.py MS TABLE FIELD SOLINT REFANT` runs CASA 6.7.6.14's
`gaincal(gaintype='K')` on a copy of the MS rang ran on; `compare.py
CASA_TABLE RANG_TABLE` prints the row comparison. The two configurations are
the cases of the note's table (the second: flags edited first, as the note
says, then `rang-core run` with flag and calibrate, then CASA on a copy).
