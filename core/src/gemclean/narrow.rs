// SPDX-License-Identifier: MIT
//! Images kept at the width their values have (research/iquv-mem2.md,
//! issue #32). The single-precision gridder computes a PSF or a residual in
//! `f32` and widens it to `f64`; such an image is held here as its `f32`
//! values and widened again where it is read. Widening `f32` to `f64` is
//! exact, so every value read is the one that was stored, bit for bit, and
//! nothing computed from it changes. An image with any value that does not
//! come back from `f32` with the same bits (`-double`, a PSF from another
//! source) stays `f64`: the choice is made from the values, never from an
//! option.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.

use rayon::prelude::*;

/// Whether `v` comes back from `f32` with the same bits.
#[inline]
pub(crate) fn fits_f32(v: f64) -> bool {
    ((v as f32) as f64).to_bits() == v.to_bits()
}

/// Whether every value of `x` comes back from `f32` with the same bits.
pub(crate) fn all_fit_f32(x: &[f64]) -> bool {
    x.par_chunks(1 << 16)
        .all(|c| c.iter().all(|&v| fits_f32(v)))
}

/// A table of `f64` values, stored as `f64` or as the `f32` they widen from.
#[derive(Clone, Copy)]
pub(crate) enum Table<'a> {
    Wide(&'a [f64]),
    Narrow(&'a [f32]),
}

/// An image of `f64` values, stored as `f64`, as the `f32` they widen
/// from, or (a model) as the values that are not `+0.0`.
#[derive(Clone, Debug)]
pub(crate) enum Image {
    Wide(Vec<f64>),
    Narrow(Vec<f32>),
    /// `values[j]` at pixel `pixels[j]` (each pixel once), `+0.0` elsewhere.
    Sparse {
        len: usize,
        pixels: Vec<usize>,
        values: Vec<f64>,
    },
}

impl Default for Image {
    fn default() -> Image {
        Image::Wide(Vec::new())
    }
}

impl Image {
    /// `v`, narrowed when every value allows it.
    pub(crate) fn from_vec(v: Vec<f64>) -> Image {
        if all_fit_f32(&v) {
            Image::Narrow(v.par_iter().map(|&x| x as f32).collect())
        } else {
            Image::Wide(v)
        }
    }

    /// `v` in the smallest of the three forms: sparse when at most one
    /// value in four is not `+0.0` (a model image), else as
    /// [`Image::from_vec`].
    pub(crate) fn compact(v: Vec<f64>) -> Image {
        let set = v
            .par_chunks(1 << 16)
            .map(|c| c.iter().filter(|x| x.to_bits() != 0).count())
            .sum::<usize>();
        if set * 4 <= v.len() {
            let mut pixels = Vec::with_capacity(set);
            let mut values = Vec::with_capacity(set);
            for (i, &x) in v.iter().enumerate() {
                if x.to_bits() != 0 {
                    pixels.push(i);
                    values.push(x);
                }
            }
            Image::Sparse {
                len: v.len(),
                pixels,
                values,
            }
        } else {
            Image::from_vec(v)
        }
    }

    /// The image `f(i)` for `i < len`, narrowed when `narrow` (the caller
    /// has checked that every `f(i)` fits).
    pub(crate) fn from_fn(len: usize, narrow: bool, f: impl Fn(usize) -> f64 + Sync) -> Image {
        if narrow {
            let mut out = vec![0.0_f32; len];
            out.par_iter_mut()
                .enumerate()
                .for_each(|(i, o)| *o = f(i) as f32);
            Image::Narrow(out)
        } else {
            let mut out = vec![0.0_f64; len];
            out.par_iter_mut().enumerate().for_each(|(i, o)| *o = f(i));
            Image::Wide(out)
        }
    }

    pub(crate) fn len(&self) -> usize {
        match self {
            Image::Wide(v) => v.len(),
            Image::Narrow(v) => v.len(),
            Image::Sparse { len, .. } => *len,
        }
    }

    #[cfg(test)]
    pub(crate) fn is_narrow(&self) -> bool {
        matches!(self, Image::Narrow(_))
    }

    /// Value `i` (of a dense image: a sparse one is read through
    /// [`Image::dense`]).
    #[inline]
    pub(crate) fn get(&self, i: usize) -> f64 {
        match self {
            Image::Wide(v) => v[i],
            Image::Narrow(v) => v[i] as f64,
            Image::Sparse { .. } => unreachable!("a sparse image is read as a whole"),
        }
    }

    /// The values as a gather table (a beam's exterior, never sparse).
    pub(crate) fn table(&self) -> Table<'_> {
        match self {
            Image::Wide(v) => Table::Wide(v),
            Image::Narrow(v) => Table::Narrow(v),
            Image::Sparse { .. } => unreachable!("a sparse image is not a table"),
        }
    }

    /// The values as `f64`.
    pub(crate) fn to_vec(&self) -> Vec<f64> {
        match self {
            Image::Wide(v) => v.clone(),
            Image::Narrow(v) => v.par_iter().map(|&x| x as f64).collect(),
            Image::Sparse {
                len,
                pixels,
                values,
            } => {
                let mut out = vec![0.0; *len];
                for (&p, &v) in pixels.iter().zip(values) {
                    out[p] = v;
                }
                out
            }
        }
    }

    /// The values as `f64`, borrowed when they are stored so.
    pub(crate) fn dense(&self) -> std::borrow::Cow<'_, [f64]> {
        match self {
            Image::Wide(v) => std::borrow::Cow::Borrowed(v),
            other => std::borrow::Cow::Owned(other.to_vec()),
        }
    }

    /// The values as `f64`, without a copy when they are stored so.
    pub(crate) fn into_vec(self) -> Vec<f64> {
        match self {
            Image::Wide(v) => v,
            narrow => narrow.to_vec(),
        }
    }

    /// Bytes held.
    pub(crate) fn bytes(&self) -> usize {
        match self {
            Image::Wide(v) => super::memory::bytes_of(v),
            Image::Narrow(v) => super::memory::bytes_of(v),
            Image::Sparse { pixels, values, .. } => {
                super::memory::bytes_of(pixels) + super::memory::bytes_of(values)
            }
        }
    }

    /// `out[i] = self[i] − c[i]`.
    pub(crate) fn minus_into(&self, c: &[f64], out: &mut [f64]) {
        match self {
            Image::Wide(r) => out
                .par_iter_mut()
                .zip(r)
                .zip(c.par_iter())
                .for_each(|((w, r), c)| *w = r - c),
            Image::Narrow(r) => out
                .par_iter_mut()
                .zip(r)
                .zip(c.par_iter())
                .for_each(|((w, r), c)| *w = *r as f64 - c),
            sparse => Image::Wide(sparse.to_vec()).minus_into(c, out),
        }
    }
}

/// `Σ_k a_k x_k` per pixel, added in the order of `images`.
pub(crate) fn integrate(images: &[Image], a: &[f64]) -> Vec<f64> {
    const CHUNK: usize = 1 << 14;
    if images.iter().any(|i| matches!(i, Image::Sparse { .. })) {
        let dense: Vec<Image> = images.iter().map(|i| Image::Wide(i.to_vec())).collect();
        return integrate(&dense, a);
    }
    let mut out = vec![0.0; images[0].len()];
    out.par_chunks_mut(CHUNK).enumerate().for_each(|(c, o)| {
        let (i0, i1) = (c * CHUNK, c * CHUNK + o.len());
        // Per pixel `((0 + a_0 x_0) + a_1 x_1) + …`, one image at a time.
        for (img, &ak) in images.iter().zip(a) {
            match img {
                Image::Wide(v) => {
                    for (s, &x) in o.iter_mut().zip(&v[i0..i1]) {
                        *s += ak * x;
                    }
                }
                Image::Narrow(v) => {
                    for (s, &x) in o.iter_mut().zip(&v[i0..i1]) {
                        *s += ak * x as f64;
                    }
                }
                Image::Sparse { .. } => unreachable!("made dense by the caller"),
            }
        }
    });
    out
}

/// `Σ_k w_k x_k / Σ_k w_k` per pixel, added in the order of `images`: the
/// arithmetic of the writer's weighted mean of `f64` images.
pub(crate) fn weighted_mean(images: &[&Image], weights: &[f64]) -> Vec<f64> {
    let sum: f64 = weights.iter().sum();
    let mut out = vec![0.0; images[0].len()];
    for (img, &w) in images.iter().zip(weights) {
        for (o, v) in out.iter_mut().zip(img.dense().iter()) {
            *o += v * w;
        }
    }
    for o in &mut out {
        *o /= sum;
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn values(seed: u64, len: usize, single: bool) -> Vec<f64> {
        let mut s = seed;
        (0..len)
            .map(|_| {
                s ^= s << 13;
                s ^= s >> 7;
                s ^= s << 17;
                let v = (s >> 11) as f64 / (1u64 << 53) as f64 - 0.5;
                if single { v as f32 as f64 } else { v }
            })
            .collect()
    }

    #[test]
    fn single_values_are_narrowed_and_come_back() {
        let mut x = values(3, 70_000, true);
        x[5] = -0.0;
        x[6] = f64::INFINITY;
        x[7] = f32::MIN_POSITIVE as f64 / 4.0;
        let img = Image::from_vec(x.clone());
        assert!(img.is_narrow());
        assert_eq!(img.bytes(), 4 * x.len());
        let back = img.to_vec();
        assert!(back.iter().zip(&x).all(|(a, b)| a.to_bits() == b.to_bits()));
        assert!((0..x.len()).all(|i| img.get(i).to_bits() == x[i].to_bits()));
        let made = Image::from_fn(x.len(), true, |i| x[i]);
        assert!(
            made.into_vec()
                .iter()
                .zip(&x)
                .all(|(a, b)| a.to_bits() == b.to_bits())
        );
    }

    #[test]
    fn one_double_value_keeps_the_image_wide() {
        let mut x = values(5, 70_000, true);
        x[69_999] = 0.1;
        let img = Image::from_vec(x.clone());
        assert!(!img.is_narrow());
        assert!(
            img.into_vec()
                .iter()
                .zip(&x)
                .all(|(a, b)| a.to_bits() == b.to_bits())
        );
        assert!(!fits_f32(f64::NAN) || f64::NAN.to_bits() == (f64::NAN as f32 as f64).to_bits());
        assert!(!fits_f32(1e300));
    }

    /// A model comes back from its sparse form bit for bit, `-0.0` included,
    /// and the means of compact images are the means of the `f64` images.
    #[test]
    fn compact_images_come_back_and_average_alike() {
        let len = 10_000;
        let mut model = vec![0.0; len];
        for (j, p) in [3usize, 77, 78, 4096, 9999].into_iter().enumerate() {
            model[p] = 0.1 * (j as f64 + 1.0);
        }
        model[500] = -0.0;
        let sparse = Image::compact(model.clone());
        assert!(matches!(&sparse, Image::Sparse { pixels, .. } if pixels.len() == 6));
        assert!(
            sparse
                .to_vec()
                .iter()
                .zip(&model)
                .all(|(a, b)| a.to_bits() == b.to_bits())
        );
        let single = values(21, len, true);
        let double = values(22, len, false);
        assert!(Image::compact(single.clone()).is_narrow());
        assert!(matches!(Image::compact(double.clone()), Image::Wide(_)));
        let w = [0.2, 0.5, 0.3];
        let mut want = vec![0.0; len];
        for (img, &wk) in [&model, &single, &double].into_iter().zip(&w) {
            for (o, v) in want.iter_mut().zip(img) {
                *o += v * wk;
            }
        }
        let sum: f64 = w.iter().sum();
        for o in &mut want {
            *o /= sum;
        }
        let images = [sparse, Image::compact(single), Image::compact(double)];
        let got = weighted_mean(&images.iter().collect::<Vec<_>>(), &w);
        assert!(
            got.iter()
                .zip(&want)
                .all(|(a, b)| a.to_bits() == b.to_bits())
        );
        let a = [0.2, 0.5, 0.3];
        let wide: Vec<Image> = images.iter().map(|i| Image::Wide(i.to_vec())).collect();
        let (x, y) = (integrate(&images, &a), integrate(&wide, &a));
        assert!(x.iter().zip(&y).all(|(a, b)| a.to_bits() == b.to_bits()));
    }

    /// The integrated image and the resync's difference have the bits of the
    /// `f64` loops they replace.
    #[test]
    fn narrow_arithmetic_has_the_wide_bits() {
        let len = 40_000;
        let wide: Vec<Vec<f64>> = (0..5).map(|k| values(11 + k, len, true)).collect();
        let a = [0.3, 0.1, 0.25, 0.2, 0.15];
        let mut want = vec![0.0; len];
        for (i, o) in want.iter_mut().enumerate() {
            let mut s = 0.0;
            for (img, &ak) in wide.iter().zip(&a) {
                s += ak * img[i];
            }
            *o = s;
        }
        let narrow: Vec<Image> = wide.iter().map(|v| Image::from_vec(v.clone())).collect();
        assert!(narrow.iter().all(Image::is_narrow));
        let mixed: Vec<Image> = wide
            .iter()
            .enumerate()
            .map(|(k, v)| {
                if k % 2 == 0 {
                    Image::Wide(v.clone())
                } else {
                    Image::from_vec(v.clone())
                }
            })
            .collect();
        for images in [&narrow, &mixed] {
            let got = integrate(images, &a);
            assert!(
                got.iter()
                    .zip(&want)
                    .all(|(x, y)| x.to_bits() == y.to_bits())
            );
        }
        let c = values(99, len, false);
        let mut got = vec![0.0; len];
        narrow[0].minus_into(&c, &mut got);
        assert!(
            got.iter()
                .zip(wide[0].iter().zip(&c))
                .all(|(g, (r, c))| g.to_bits() == (r - c).to_bits())
        );
    }
}
