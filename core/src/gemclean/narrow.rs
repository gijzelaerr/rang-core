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

use super::scratch::{Kept, TempFile};
use rayon::prelude::*;
use std::sync::Arc;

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
/// from, (a model) as the values that are not `+0.0`, or in a temporary
/// file.
#[derive(Clone)]
pub(crate) enum Image {
    Wide(Vec<f64>),
    Narrow(Vec<f32>),
    /// `values[j]` at pixel `pixels[j]` (each pixel once), `+0.0` elsewhere.
    Sparse {
        len: usize,
        pixels: Vec<usize>,
        values: Vec<f64>,
    },
    /// `len` values at `offset` of `file` ([`Image::filed`]): `f32` when
    /// `single`, else `f64`. The file lives as long as an image names it.
    Filed {
        file: Arc<TempFile>,
        offset: u64,
        len: usize,
        single: bool,
    },
}

/// An image's values while they are read ([`Image::values`]).
pub(crate) enum Values<'a> {
    Wide(Kept<'a, f64>),
    Narrow(Kept<'a, f32>),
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

    /// `v` in the smallest of the three forms in memory: sparse when at most
    /// one value in four is not `+0.0` (a model image), else as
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

    /// A dense image moved to `file`, as its bytes, and read from there;
    /// a sparse or filed image as it is.
    pub(crate) fn filed(self, file: &Arc<TempFile>) -> Result<Image, String> {
        let (offset, len, single) = match &self {
            Image::Wide(v) => (file.append_plain(v)?, v.len(), false),
            Image::Narrow(v) => (file.append_plain(v)?, v.len(), true),
            _ => return Ok(self),
        };
        Ok(Image::Filed {
            file: Arc::clone(file),
            offset,
            len,
            single,
        })
    }

    /// A filed image read back into memory; any other as it is.
    pub(crate) fn resident(self) -> Result<Image, String> {
        match self {
            Image::Filed {
                file,
                offset,
                len,
                single: true,
            } => Ok(Image::Narrow(file.read_plain(offset, len)?)),
            Image::Filed {
                file,
                offset,
                len,
                single: false,
            } => Ok(Image::Wide(file.read_plain(offset, len)?)),
            other => Ok(other),
        }
    }

    pub(crate) fn len(&self) -> usize {
        match self {
            Image::Wide(v) => v.len(),
            Image::Narrow(v) => v.len(),
            Image::Sparse { len, .. } | Image::Filed { len, .. } => *len,
        }
    }

    #[cfg(test)]
    pub(crate) fn is_narrow(&self) -> bool {
        matches!(self, Image::Narrow(_))
    }

    /// Value `i` of an image held dense in memory (a beam's exterior).
    #[inline]
    pub(crate) fn get(&self, i: usize) -> f64 {
        match self {
            Image::Wide(v) => v[i],
            Image::Narrow(v) => v[i] as f64,
            _ => unreachable!("read through Image::values"),
        }
    }

    /// The values as a gather table (a beam's exterior, dense in memory).
    pub(crate) fn table(&self) -> Table<'_> {
        match self {
            Image::Wide(v) => Table::Wide(v),
            Image::Narrow(v) => Table::Narrow(v),
            _ => unreachable!("a beam's exterior is dense and in memory"),
        }
    }

    /// The values for reading, at the width they are stored in.
    pub(crate) fn values(&self) -> Result<Values<'_>, String> {
        Ok(match self {
            Image::Wide(v) => Values::Wide(Kept::Borrowed(v)),
            Image::Narrow(v) => Values::Narrow(Kept::Borrowed(v)),
            Image::Sparse {
                len,
                pixels,
                values,
            } => {
                let mut out = vec![0.0; *len];
                for (&p, &v) in pixels.iter().zip(values) {
                    out[p] = v;
                }
                Values::Wide(Kept::Read(out))
            }
            Image::Filed {
                file,
                offset,
                len,
                single: true,
            } => Values::Narrow(Kept::Read(file.read_plain(*offset, *len)?)),
            Image::Filed {
                file,
                offset,
                len,
                single: false,
            } => Values::Wide(Kept::Read(file.read_plain(*offset, *len)?)),
        })
    }

    /// A contiguous band of a dense residual. With `-reorder` each worker
    /// reads only its band, through its own file handle.
    pub(super) fn band(&self, start: usize, len: usize) -> Result<Values<'_>, String> {
        let range = start..start + len;
        Ok(match self {
            Image::Wide(v) => Values::Wide(Kept::Borrowed(&v[range])),
            Image::Narrow(v) => Values::Narrow(Kept::Borrowed(&v[range])),
            Image::Filed {
                file,
                offset,
                single,
                ..
            } => {
                if *single {
                    let mut v = vec![0.0_f32; len];
                    file.read_at_into(offset + 4 * start as u64, &mut v)?;
                    Values::Narrow(Kept::Read(v))
                } else {
                    let mut v = vec![0.0_f64; len];
                    file.read_at_into(offset + 8 * start as u64, &mut v)?;
                    Values::Wide(Kept::Read(v))
                }
            }
            Image::Sparse { .. } => unreachable!("only models are sparse"),
        })
    }

    /// The values as `f64`.
    pub(crate) fn to_vec(&self) -> Result<Vec<f64>, String> {
        Ok(match self.values()? {
            Values::Wide(Kept::Read(v)) => v,
            Values::Wide(v) => v.to_vec(),
            Values::Narrow(v) => v.par_iter().map(|&x| x as f64).collect(),
        })
    }

    /// The values as `f64`, borrowed when they are stored so.
    pub(crate) fn dense(&self) -> Result<std::borrow::Cow<'_, [f64]>, String> {
        Ok(match self {
            Image::Wide(v) => std::borrow::Cow::Borrowed(v),
            other => std::borrow::Cow::Owned(other.to_vec()?),
        })
    }

    /// The values as `f64`, without a copy when they are stored so.
    pub(crate) fn into_vec(self) -> Result<Vec<f64>, String> {
        match self {
            Image::Wide(v) => Ok(v),
            other => other.to_vec(),
        }
    }

    /// Bytes held in memory.
    pub(crate) fn bytes(&self) -> usize {
        match self {
            Image::Wide(v) => super::memory::bytes_of(v),
            Image::Narrow(v) => super::memory::bytes_of(v),
            Image::Sparse { pixels, values, .. } => {
                super::memory::bytes_of(pixels) + super::memory::bytes_of(values)
            }
            Image::Filed { .. } => 0,
        }
    }

    /// `out[i] = self[i] − c[i]`. An image in a file is read a block at a
    /// time into each thread's own buffer.
    pub(crate) fn minus_into(&self, c: &[f64], out: &mut [f64]) -> Result<(), String> {
        /// Values per block: 128 KiB of `f32`.
        const BLOCK: usize = 1 << 15;
        if let Image::Filed {
            file,
            offset,
            single,
            ..
        } = self
        {
            return out
                .par_chunks_mut(BLOCK)
                .zip(c.par_chunks(BLOCK))
                .enumerate()
                .try_for_each_init(
                    || (Vec::<f32>::new(), Vec::<f64>::new()),
                    |(narrow, wide), (i, (w, c))| {
                        let at = (i * BLOCK) as u64;
                        if *single {
                            narrow.resize(w.len(), 0.0);
                            file.read_at_into(offset + 4 * at, narrow)?;
                            for ((w, r), c) in w.iter_mut().zip(narrow.iter()).zip(c) {
                                *w = *r as f64 - c;
                            }
                        } else {
                            wide.resize(w.len(), 0.0);
                            file.read_at_into(offset + 8 * at, wide)?;
                            for ((w, r), c) in w.iter_mut().zip(wide.iter()).zip(c) {
                                *w = r - c;
                            }
                        }
                        Ok(())
                    },
                );
        }
        match self.values()? {
            Values::Wide(r) => out
                .par_iter_mut()
                .zip(r.par_iter())
                .zip(c.par_iter())
                .for_each(|((w, r), c)| *w = r - c),
            Values::Narrow(r) => out
                .par_iter_mut()
                .zip(r.par_iter())
                .zip(c.par_iter())
                .for_each(|((w, r), c)| *w = *r as f64 - c),
        }
        Ok(())
    }
}

/// `Σ_k a_k x_k` per pixel, added in the order of `images`: per pixel
/// `((0 + a_0 x_0) + a_1 x_1) + …`, one image at a time.
pub(crate) fn integrate(images: &[Image], a: &[f64]) -> Result<Vec<f64>, String> {
    let mut out = vec![0.0; images[0].len()];
    for (img, &ak) in images.iter().zip(a) {
        match img.values()? {
            Values::Wide(v) => out
                .par_iter_mut()
                .zip(v.par_iter())
                .for_each(|(s, &x)| *s += ak * x),
            Values::Narrow(v) => out
                .par_iter_mut()
                .zip(v.par_iter())
                .for_each(|(s, &x)| *s += ak * x as f64),
        }
    }
    Ok(out)
}

/// `Σ_k w_k x_k / Σ_k w_k` per pixel, added in the order of `images`: the
/// arithmetic of the writer's weighted mean of `f64` images.
pub(crate) fn weighted_mean(images: &[&Image], weights: &[f64]) -> Result<Vec<f64>, String> {
    let sum: f64 = weights.iter().sum();
    let mut out = vec![0.0; images[0].len()];
    for (img, &w) in images.iter().zip(weights) {
        match img.values()? {
            Values::Wide(v) => {
                for (o, v) in out.iter_mut().zip(v.iter()) {
                    *o += v * w;
                }
            }
            Values::Narrow(v) => {
                for (o, &v) in out.iter_mut().zip(v.iter()) {
                    *o += v as f64 * w;
                }
            }
        }
    }
    for o in &mut out {
        *o /= sum;
    }
    Ok(out)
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

    fn same(a: &[f64], b: &[f64]) -> bool {
        a.len() == b.len() && a.iter().zip(b).all(|(x, y)| x.to_bits() == y.to_bits())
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
        assert!(same(&img.to_vec().unwrap(), &x));
        assert!((0..x.len()).all(|i| img.get(i).to_bits() == x[i].to_bits()));
        let made = Image::from_fn(x.len(), true, |i| x[i]);
        assert!(same(&made.into_vec().unwrap(), &x));
    }

    #[test]
    fn one_double_value_keeps_the_image_wide() {
        let mut x = values(5, 70_000, true);
        x[69_999] = 0.1;
        let img = Image::from_vec(x.clone());
        assert!(matches!(img, Image::Wide(_)));
        assert!(same(&img.into_vec().unwrap(), &x));
        assert!(!fits_f32(1e300));
        assert!(!fits_f32(0.1));
        assert!(fits_f32(0.5) && fits_f32(-0.0) && fits_f32(f64::NEG_INFINITY));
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
        assert!(same(&sparse.to_vec().unwrap(), &model));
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
        let got = weighted_mean(&images.iter().collect::<Vec<_>>(), &w).unwrap();
        assert!(same(&got, &want));
        let wide: Vec<Image> = images
            .iter()
            .map(|i| Image::Wide(i.to_vec().unwrap()))
            .collect();
        assert!(same(
            &integrate(&images, &w).unwrap(),
            &integrate(&wide, &w).unwrap()
        ));
    }

    /// The integrated image and the resync's difference have the bits of the
    /// `f64` loops they replace, from memory and from a temporary file.
    #[test]
    fn narrow_and_filed_arithmetic_has_the_wide_bits() {
        // Over three of `minus_into`'s blocks, and not a multiple of one.
        let len = 100_003;
        let wide: Vec<Vec<f64>> = (0..5).map(|k| values(11 + k, len, k != 3)).collect();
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
        assert_eq!(narrow.iter().filter(|i| i.is_narrow()).count(), 4);
        let path = super::super::scratch::temp_path(
            Some(&std::env::temp_dir()),
            "narrow-test",
            "residual",
        );
        let file = Arc::new(TempFile::create(path.clone()).unwrap());
        let filed: Vec<Image> = narrow
            .iter()
            .map(|i| i.clone().filed(&file).unwrap())
            .collect();
        assert!(filed.iter().all(|i| i.bytes() == 0 && i.len() == len));
        let c = values(99, len, false);
        for images in [&narrow, &filed] {
            assert!(same(&integrate(images, &a).unwrap(), &want));
            for (img, w) in images.iter().zip(&wide) {
                let mut got = vec![0.0; len];
                img.minus_into(&c, &mut got).unwrap();
                assert!(
                    got.iter()
                        .zip(w.iter().zip(&c))
                        .all(|(g, (r, c))| g.to_bits() == (r - c).to_bits())
                );
                assert!(same(&img.to_vec().unwrap(), w));
                assert!(same(&img.dense().unwrap(), w));
            }
        }
        let back: Vec<Image> = filed.into_iter().map(|i| i.resident().unwrap()).collect();
        assert_eq!(back.iter().filter(|i| i.is_narrow()).count(), 4);
        assert!(
            back.iter()
                .zip(&wide)
                .all(|(i, w)| same(&i.to_vec().unwrap(), w))
        );
        drop(file);
        assert!(!path.exists());
    }
}
