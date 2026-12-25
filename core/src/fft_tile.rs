// SPDX-License-Identifier: MIT
//! Transpose between adjacent cells of a row and contiguous segments of the
//! column FFT buffers. The strided part of the transpose stays in the tile.

// Assume 64-byte lines and 32 KiB L1D per core on nash (EPYC, 36 cores
// visible). Eight complex f32 cells fill a line. Budget a quarter of L1D
// for the tile, the two sides of the copy and a screen. At complex f64,
// 8 KiB / (4 * 8 * 16 bytes) gives 16 rows. This is per active worker,
// independent of the FFT length. Revisit if less L1D is available per core.
pub(crate) const COLS: usize = 8;
const ROWS: usize = 16;

/// Read each row once, then write consecutive runs down the columns.
#[inline]
pub(crate) fn gather<T: Copy + Default>(
    columns: &mut [T],
    stride: usize,
    width: usize,
    rows: usize,
    mut read: impl FnMut(usize, &mut [T]),
) {
    let mut tile = [[T::default(); COLS]; ROWS];
    for start in (0..rows).step_by(ROWS) {
        let block = &mut tile[..ROWS.min(rows - start)];
        for (r, row) in block.iter_mut().enumerate() {
            read(start + r, &mut row[..width]);
        }
        for c in 0..width {
            let dst = &mut columns[c * stride + start..][..block.len()];
            for (v, row) in dst.iter_mut().zip(block.iter()) {
                *v = row[c];
            }
        }
    }
}

/// Read consecutive runs down the columns, then write each row once.
#[inline]
pub(crate) fn scatter<T: Copy + Default>(
    columns: &[T],
    stride: usize,
    width: usize,
    rows: usize,
    mut write: impl FnMut(usize, &[T]),
) {
    let mut tile = [[T::default(); COLS]; ROWS];
    for start in (0..rows).step_by(ROWS) {
        let block = &mut tile[..ROWS.min(rows - start)];
        for c in 0..width {
            let src = &columns[c * stride + start..][..block.len()];
            for (row, &v) in block.iter_mut().zip(src) {
                row[c] = v;
            }
        }
        for (r, row) in block.iter().enumerate() {
            write(start + r, &row[..width]);
        }
    }
}

#[test]
fn partial_tiles_preserve_bits_and_leave_column_padding_alone() {
    let rows = ROWS + 3;
    let stride = rows + 5;
    let value = |r: usize, c: usize| -((r * COLS + c) as f64); // includes -0
    for width in 1..=COLS {
        let mut columns = vec![f64::INFINITY; stride * COLS];
        gather(&mut columns, stride, width, rows, |r, row| {
            for (c, x) in row.iter_mut().enumerate() {
                *x = value(r, c);
            }
        });
        for (c, column) in columns.chunks_exact(stride).enumerate() {
            for (r, x) in column.iter().enumerate() {
                let expected = if r < rows && c < width {
                    value(r, c)
                } else {
                    f64::INFINITY
                };
                assert_eq!(x.to_bits(), expected.to_bits());
            }
        }
        let mut next = 0;
        scatter(&columns, stride, width, rows, |r, row| {
            assert_eq!((r, row.len()), (next, width));
            for (c, x) in row.iter().enumerate() {
                assert_eq!(x.to_bits(), value(r, c).to_bits());
            }
            next += 1;
        });
        assert_eq!(next, rows);
    }
}
