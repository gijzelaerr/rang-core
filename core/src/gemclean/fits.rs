// SPDX-License-Identifier: MIT
//! A minimal FITS writer (and reader, for tests) for gemclean's images.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! One primary HDU: 80-character header cards in 2880-byte blocks, then the
//! pixels big-endian (`BITPIX` −32 or −64), zero-padded to a block. The
//! image has four axes (`RA---SIN`, `DEC--SIN`, `FREQ`, `STOKES`) as
//! WSClean writes them, with the WCS of `snel.core_grid.wcs_header`. Pixel
//! order follows WSClean's FITS files: the data are `[y][x]`, and FITS
//! pixel `(x, y)` is the gridder's pixel `x * n + y` with `flip_v` and
//! `flip_w` set (`research/clean-certified-imaging.md` §3).

use std::io::Write;
use std::path::Path;

/// A header value.
#[derive(Clone, Debug, PartialEq)]
pub enum Value {
    Logical(bool),
    Int(i64),
    Float(f64),
    Str(String),
}

/// Header cards as read: keyword and raw value text.
pub type RawCards = Vec<(String, String)>;

/// One header card: keyword, value and an optional comment.
pub type Card = (String, Value, String);

pub fn card(key: &str, value: Value, comment: &str) -> Card {
    (key.to_string(), value, comment.to_string())
}

fn format_card(key: &str, value: &Value, comment: &str) -> Result<String, String> {
    if key.len() > 8
        || !key
            .bytes()
            .all(|b| b.is_ascii_uppercase() || b.is_ascii_digit() || b == b'-' || b == b'_')
    {
        return Err(format!("invalid FITS keyword {key:?}"));
    }
    let v = match value {
        Value::Logical(b) => format!("{:>20}", if *b { "T" } else { "F" }),
        Value::Int(i) => format!("{i:>20}"),
        Value::Float(f) => {
            if !f.is_finite() {
                return Err(format!("{key}: a FITS value must be finite"));
            }
            format!("{:>20}", format!("{f:.15E}"))
        }
        Value::Str(s) => {
            if !s.is_ascii() {
                return Err(format!("{key}: FITS strings are ASCII"));
            }
            let quoted = s.replace('\'', "''");
            format!("'{quoted:<8}'")
        }
    };
    let mut text = format!("{key:<8}= {v}");
    if !comment.is_empty() {
        text.push_str(" / ");
        text.push_str(comment);
    }
    if !text.is_ascii() {
        return Err(format!("{key}: FITS comments are ASCII"));
    }
    text.truncate(80);
    Ok(format!("{text:<80}"))
}

/// Write `data` (`height` rows of `width`, FITS order `[y][x]`) as a
/// four-axis image with the given extra cards. `bitpix` is −32 or −64.
pub fn write(
    path: &Path,
    width: usize,
    height: usize,
    data: &[f64],
    bitpix: i32,
    cards: &[Card],
) -> Result<(), String> {
    write_image(path, width, height, data, bitpix, cards, false)
}

/// Write a square gridder image directly into the FITS byte buffer.
pub(super) fn write_grid(
    path: &Path,
    n: usize,
    grid: &[f64],
    bitpix: i32,
    cards: &[Card],
) -> Result<(), String> {
    write_image(path, n, n, grid, bitpix, cards, true)
}

fn write_image(
    path: &Path,
    width: usize,
    height: usize,
    data: &[f64],
    bitpix: i32,
    cards: &[Card],
    transpose: bool,
) -> Result<(), String> {
    if data.len() != width * height {
        return Err("data must be width × height".into());
    }
    if bitpix != -32 && bitpix != -64 {
        return Err("BITPIX must be -32 or -64".into());
    }
    let mut header = String::new();
    let mut put = |key: &str, value: Value, comment: &str| -> Result<(), String> {
        header.push_str(&format_card(key, &value, comment)?);
        Ok(())
    };
    put("SIMPLE", Value::Logical(true), "conforms to FITS")?;
    put("BITPIX", Value::Int(bitpix as i64), "IEEE floating point")?;
    put("NAXIS", Value::Int(4), "")?;
    put("NAXIS1", Value::Int(width as i64), "")?;
    put("NAXIS2", Value::Int(height as i64), "")?;
    put("NAXIS3", Value::Int(1), "")?;
    put("NAXIS4", Value::Int(1), "")?;
    put("EXTEND", Value::Logical(true), "")?;
    // One card per key (issue #525): a later card of a key replaces the
    // earlier one in its place; HISTORY and COMMENT cards all stay.
    let mut kept: Vec<&Card> = Vec::with_capacity(cards.len());
    for card in cards {
        let repeatable = matches!(card.0.as_str(), "HISTORY" | "COMMENT" | "");
        match kept.iter().position(|k| !repeatable && k.0 == card.0) {
            Some(i) => kept[i] = card,
            None => kept.push(card),
        }
    }
    for (k, v, c) in kept {
        put(k, v.clone(), c)?;
    }
    header.push_str(&format!("{:<80}", "END"));
    while !header.len().is_multiple_of(2880) {
        header.push(' ');
    }
    let elem = if bitpix == -32 { 4usize } else { 8usize };
    let payload = data.len() * elem;
    let padded = payload.div_ceil(2880) * 2880;
    let mut bytes = header.into_bytes();
    bytes.reserve(padded);
    if transpose {
        let start = bytes.len();
        bytes.resize(start + payload, 0);
        let out = &mut bytes[start..];
        if bitpix == -32 {
            transpose_grid(width, data, out.as_chunks_mut::<4>().0, |v| {
                (v as f32).to_be_bytes()
            });
        } else {
            transpose_grid(width, data, out.as_chunks_mut::<8>().0, f64::to_be_bytes);
        }
    } else if bitpix == -32 {
        for &v in data {
            bytes.extend_from_slice(&(v as f32).to_be_bytes());
        }
    } else {
        for &v in data {
            bytes.extend_from_slice(&v.to_be_bytes());
        }
    }
    bytes.resize(bytes.len() + (padded - payload), 0);
    let mut file = std::fs::File::create(path).map_err(|e| format!("{}: {e}", path.display()))?;
    file.write_all(&bytes)
        .map_err(|e| format!("{}: {e}", path.display()))
}

/// Write `planes` (each `height` rows of `width`, FITS order) as a
/// three-axis image of unsigned bytes (BITPIX 8) with the given cards.
pub fn write_planes_u8(
    path: &Path,
    width: usize,
    height: usize,
    planes: &[Vec<u8>],
    cards: &[Card],
) -> Result<(), String> {
    if planes.iter().any(|p| p.len() != width * height) {
        return Err("every plane must be width × height".into());
    }
    let mut header = String::new();
    let mut put = |key: &str, value: Value, comment: &str| -> Result<(), String> {
        header.push_str(&format_card(key, &value, comment)?);
        Ok(())
    };
    put("SIMPLE", Value::Logical(true), "conforms to FITS")?;
    put("BITPIX", Value::Int(8), "unsigned bytes")?;
    put("NAXIS", Value::Int(3), "")?;
    put("NAXIS1", Value::Int(width as i64), "")?;
    put("NAXIS2", Value::Int(height as i64), "")?;
    put("NAXIS3", Value::Int(planes.len() as i64), "")?;
    for (k, v, c) in cards {
        put(k, v.clone(), c)?;
    }
    header.push_str(&format!("{:<80}", "END"));
    while !header.len().is_multiple_of(2880) {
        header.push(' ');
    }
    let mut bytes = header.into_bytes();
    for p in planes {
        bytes.extend_from_slice(p);
    }
    while !bytes.len().is_multiple_of(2880) {
        bytes.push(0);
    }
    std::fs::write(path, &bytes).map_err(|e| format!("{}: {e}", path.display()))
}

/// Read a file written by [`write_planes_u8`]: the cards, the width, the
/// height and the planes.
#[allow(clippy::type_complexity)]
pub fn read_planes_u8(path: &Path) -> Result<(RawCards, usize, usize, Vec<Vec<u8>>), String> {
    let at = |e: String| format!("{}: {e}", path.display());
    let bytes = std::fs::read(path).map_err(|e| at(e.to_string()))?;
    let mut cards = Vec::new();
    let mut pos = 0;
    loop {
        if pos + 80 > bytes.len() {
            return Err(at("no END card".into()));
        }
        let text: String = bytes[pos..pos + 80]
            .iter()
            .map(|&b| if b.is_ascii() { b as char } else { '?' })
            .collect();
        pos += 80;
        let key = text[..8].trim().to_string();
        if key == "END" {
            break;
        }
        if &text[8..10] == "= " {
            let rest = &text[10..];
            let value = if rest.trim_start().starts_with('\'') {
                let start = rest.find('\'').unwrap() + 1;
                let end = rest[start..].find('\'').map_or(rest.len(), |e| start + e);
                rest[start..end].trim_end().to_string()
            } else {
                rest.split('/').next().unwrap_or("").trim().to_string()
            };
            cards.push((key, value));
        }
    }
    let get = |k: &str| -> Result<usize, String> {
        cards
            .iter()
            .find(|(key, _)| key == k)
            .ok_or(at(format!("{k} missing")))?
            .1
            .parse()
            .map_err(|_| at(format!("{k} is not a count")))
    };
    if get("BITPIX")? != 8 || get("NAXIS")? != 3 {
        return Err(at("BITPIX 8 with three axes is needed".into()));
    }
    let (width, height, count) = (get("NAXIS1")?, get("NAXIS2")?, get("NAXIS3")?);
    let start = pos.div_ceil(2880) * 2880;
    let size = width * height;
    let raw = bytes
        .get(start..start + size * count)
        .ok_or(at("truncated data".into()))?;
    let planes = raw.chunks_exact(size.max(1)).map(<[u8]>::to_vec).collect();
    Ok((cards, width, height, planes))
}

/// Read a file written by [`write`]: the header cards as `(key, raw value
/// text)` and the pixels as `f64` in FITS order.
pub fn read(path: &Path) -> Result<(RawCards, Vec<f64>), String> {
    let bytes = std::fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut cards = Vec::new();
    let mut pos = 0;
    loop {
        if pos + 80 > bytes.len() {
            return Err("no END card".into());
        }
        // FITS headers are ASCII; a stray byte becomes '?' so the card stays
        // 80 one-byte characters and the slices below cannot split one
        // (a lossy UTF-8 decode made them panic; research/correctness-audit-2026-11-13.md).
        let text: String = bytes[pos..pos + 80]
            .iter()
            .map(|&b| if b.is_ascii() { b as char } else { '?' })
            .collect();
        pos += 80;
        let key = text[..8].trim().to_string();
        if key == "END" {
            break;
        }
        if text.len() > 10 && &text[8..10] == "= " {
            let rest = &text[10..];
            let value = if rest.trim_start().starts_with('\'') {
                let start = rest.find('\'').unwrap() + 1;
                let end = rest[start..].find('\'').map_or(rest.len(), |e| start + e);
                rest[start..end].trim_end().to_string()
            } else {
                rest.split('/').next().unwrap_or("").trim().to_string()
            };
            cards.push((key, value));
        }
    }
    let data_start = pos.div_ceil(2880) * 2880;
    let get = |k: &str| -> Result<i64, String> {
        cards
            .iter()
            .find(|(key, _)| key == k)
            .ok_or(format!("{k} missing"))?
            .1
            .parse()
            .map_err(|e| format!("{k}: {e}"))
    };
    let bitpix = get("BITPIX")?;
    if bitpix != -32 && bitpix != -64 {
        return Err(format!(
            "{}: BITPIX {bitpix} is not supported (expected -32 or -64)",
            path.display()
        ));
    }
    let naxis = get("NAXIS")?;
    if naxis < 2 {
        return Err(format!("{}: NAXIS {naxis} is below 2", path.display()));
    }
    let (w, h) = (get("NAXIS1")?, get("NAXIS2")?);
    let count = usize::try_from(w)
        .ok()
        .and_then(|wu| usize::try_from(h).ok().and_then(|hu| wu.checked_mul(hu)))
        .ok_or_else(|| format!("{}: invalid axis dimensions ({w} × {h})", path.display()))?;
    let size = if bitpix == -32 { 4usize } else { 8usize };
    let end = count
        .checked_mul(size)
        .and_then(|len| data_start.checked_add(len))
        .ok_or("image dimensions overflow")?;
    let raw = bytes.get(data_start..end).ok_or("truncated data")?;
    let data = raw
        .chunks_exact(size)
        .map(|c| {
            if size == 4 {
                f32::from_be_bytes(c.try_into().unwrap()) as f64
            } else {
                f64::from_be_bytes(c.try_into().unwrap())
            }
        })
        .collect();
    Ok((cards, data))
}

/// FITS order of a square gridder image: `fits[y * n + x] = grid[x * n + y]`.
pub fn gridder_to_fits(n: usize, grid: &[f64]) -> Vec<f64> {
    let mut out = vec![0.0; n * n];
    transpose_grid(n, grid, &mut out, |v| v);
    out
}

/// Apply the output conversion in the tiled transpose so the writer needs
/// no second pass over a temporary f64 image.
fn transpose_grid<T>(n: usize, grid: &[f64], out: &mut [T], encode: impl Fn(f64) -> T) {
    const TILE: usize = 32;
    for y0 in (0..n).step_by(TILE) {
        let y1 = (y0 + TILE).min(n);
        for x0 in (0..n).step_by(TILE) {
            let x1 = (x0 + TILE).min(n);
            for y in y0..y1 {
                let dst = &mut out[y * n + x0..y * n + x1];
                for (dx, x) in (x0..x1).enumerate() {
                    dst[dx] = encode(grid[x * n + y]);
                }
            }
        }
    }
}

/// The WCS cards of `snel.core_grid.wcs_header`: a SIN image of `n × n`
/// pixels of `scale` radians at the phase centre `(ra, dec)` (radians), the
/// frequency axis spanning the channel edges.
pub fn wcs_cards(ra: f64, dec: f64, n: usize, scale: f64, freq: &[f64]) -> Vec<Card> {
    let step = if freq.len() > 1 {
        freq[1] - freq[0]
    } else {
        0.0
    };
    let low = freq.first().copied().unwrap_or(0.0) - step / 2.0;
    let high = freq.last().copied().unwrap_or(0.0) + step / 2.0;
    wcs_cards_band(ra, dec, n, scale, low, high)
}

/// `DATE-OBS` of a casacore time (MJD seconds, UTC) as WSClean writes it:
/// `YYYY-MM-DDThh:mm:ss.s`, cut (not rounded) to a tenth of a second.
pub fn date_obs(mjd_seconds: f64) -> String {
    let tenths = (mjd_seconds * 10.0).floor() as i64;
    let (days, rest) = (tenths.div_euclid(864_000), tenths.rem_euclid(864_000));
    // Days since 1970-01-01 to a proleptic Gregorian date (H. Hinnant's
    // `civil_from_days`); MJD 40587 is 1970-01-01.
    let z = days - 40_587 + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = yoe + era * 400 + i64::from(month <= 2);
    let (h, m, s) = (rest / 36_000, rest / 600 % 60, rest % 600);
    format!(
        "{year:04}-{month:02}-{day:02}T{h:02}:{m:02}:{:02}.{}",
        s / 10,
        s % 10
    )
}

/// The middle of the band [`wcs_cards`] writes for `freq` (`CRVAL3`).
pub fn band_centre(freq: &[f64]) -> f64 {
    (freq.first().copied().unwrap_or(0.0) + freq.last().copied().unwrap_or(0.0)) / 2.0
}

/// [`wcs_cards`] of the band from `low` to `high` Hz: `CRVAL3` its middle,
/// `CDELT3` its width, as WSClean writes an output channel and the MFS image.
pub fn wcs_cards_band(ra: f64, dec: f64, n: usize, scale: f64, low: f64, high: f64) -> Vec<Card> {
    let mut ra_deg = ra.to_degrees();
    if ra_deg > 180.0 {
        ra_deg -= 360.0;
    }
    let deg = scale.to_degrees();
    let crpix = (n / 2 + 1) as f64;
    vec![
        card("BSCALE", Value::Float(1.0), ""),
        card("BZERO", Value::Float(0.0), ""),
        card(
            "BUNIT",
            Value::Str("JY/BEAM".into()),
            "Units are in Jansky per beam",
        ),
        card("BTYPE", Value::Str("Intensity".into()), ""),
        card("EQUINOX", Value::Float(2000.0), "J2000"),
        card("LONPOLE", Value::Float(180.0), ""),
        card(
            "CTYPE1",
            Value::Str("RA---SIN".into()),
            "Right ascension angle cosine",
        ),
        card("CRPIX1", Value::Float(crpix), ""),
        card("CRVAL1", Value::Float(ra_deg), ""),
        card("CDELT1", Value::Float(-deg), ""),
        card("CUNIT1", Value::Str("deg".into()), ""),
        card(
            "CTYPE2",
            Value::Str("DEC--SIN".into()),
            "Declination angle cosine",
        ),
        card("CRPIX2", Value::Float(crpix), ""),
        card("CRVAL2", Value::Float(dec.to_degrees()), ""),
        card("CDELT2", Value::Float(deg), ""),
        card("CUNIT2", Value::Str("deg".into()), ""),
        card("CTYPE3", Value::Str("FREQ".into()), "Central frequency"),
        card("CRPIX3", Value::Float(1.0), ""),
        card("CRVAL3", Value::Float((low + high) / 2.0), ""),
        card("CDELT3", Value::Float(high - low), ""),
        card("CUNIT3", Value::Str("Hz".into()), ""),
        card("CTYPE4", Value::Str("STOKES".into()), ""),
        card("CRPIX4", Value::Float(1.0), ""),
        card("CRVAL4", Value::Float(1.0), ""),
        card("CDELT4", Value::Float(1.0), ""),
        card("CUNIT4", Value::Str("".into()), ""),
        card("SPECSYS", Value::Str("TOPOCENT".into()), ""),
    ]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn grid_writer_matches_separate_transpose_and_encoding() {
        let dir = std::env::temp_dir().join(format!("gemclean-grid-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let reference = dir.join("reference.fits");
        let direct = dir.join("direct.fits");
        for n in [1, 31, 32, 33, 79] {
            let mut grid: Vec<f64> = (0..n * n).map(|i| (i as f64 - 12.0) / 7.0).collect();
            for (v, special) in grid.iter_mut().zip([
                -0.0,
                f64::INFINITY,
                f64::NEG_INFINITY,
                f64::from_bits(0x7ff8_1234_5678_9abc),
                f64::from_bits(1),
                f64::MAX,
            ]) {
                *v = special;
            }
            let fits: Vec<_> = (0..n * n).map(|i| grid[(i % n) * n + i / n]).collect();
            let transposed = gridder_to_fits(n, &grid);
            for (x, y) in transposed.iter().zip(&fits) {
                assert_eq!(x.to_bits(), y.to_bits());
            }
            let cards = wcs_cards(1.0, -0.5, n, 1e-5, &[1e9]);
            for bitpix in [-32, -64] {
                write(&reference, n, n, &fits, bitpix, &cards).unwrap();
                write_grid(&direct, n, &grid, bitpix, &cards).unwrap();
                assert_eq!(
                    std::fs::read(&direct).unwrap(),
                    std::fs::read(&reference).unwrap()
                );
            }
        }
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_later_card_of_a_key_replaces_the_earlier_in_place() {
        // Issue #525: SPECSYS from the MS replaces the WCS cards' TOPOCENT.
        let dir = std::env::temp_dir().join(format!("gemclean-dedup-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let n = 2;
        let mut cards = wcs_cards_band(1.0, -0.5, n, 1e-5, 1e9, 1e9);
        let at = cards.iter().position(|c| c.0 == "SPECSYS").unwrap();
        let plain = dir.join("plain.fits");
        write(&plain, n, n, &[0.0; 4], -32, &cards).unwrap();
        cards.push(card("SPECSYS", Value::Str("TOPOCENT".into()), ""));
        cards.push(card("HISTORY", Value::Str("a".into()), ""));
        cards.push(card("HISTORY", Value::Str("b".into()), ""));
        let same = dir.join("same.fits");
        write(&same, n, n, &[0.0; 4], -32, &cards).unwrap();
        // The header's cards, up to END.
        let header = |bytes: &[u8]| -> Vec<String> {
            bytes
                .chunks(80)
                .map(|c| String::from_utf8_lossy(c).into_owned())
                .take_while(|c| !c.starts_with("END "))
                .collect()
        };
        let a = header(&std::fs::read(&plain).unwrap());
        let b = header(&std::fs::read(&same).unwrap());
        assert_eq!(b.iter().filter(|c| c.starts_with("HISTORY")).count(), 2);
        let b: Vec<String> = b
            .into_iter()
            .filter(|c| !c.starts_with("HISTORY"))
            .collect();
        assert!(a == b, "a repeated SPECSYS TOPOCENT changed the header");
        cards.push(card("SPECSYS", Value::Str("BARYCENT".into()), ""));
        let bary = dir.join("bary.fits");
        write(&bary, n, n, &[0.0; 4], -32, &cards).unwrap();
        let c = std::fs::read(&bary).unwrap();
        let found: Vec<usize> = c
            .chunks(80)
            .enumerate()
            .filter(|(_, k)| k.starts_with(b"SPECSYS"))
            .map(|(i, _)| i)
            .collect();
        assert_eq!(found, vec![at + 8]); // after the 8 fixed cards
        assert!(
            String::from_utf8_lossy(&c[found[0] * 80..found[0] * 80 + 80]).contains("BARYCENT")
        );
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn round_trip_header_blocks_and_orientation() {
        let dir = std::env::temp_dir().join(format!("gemclean-fits-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let n = 6;
        // A gridder image with one off-centre pixel at (x = 4, y = 1).
        let mut grid = vec![0.0; n * n];
        grid[4 * n + 1] = 3.0;
        let fits = gridder_to_fits(n, &grid);
        assert_eq!(fits[n + 4], 3.0);
        let scale = (8.0 / 3600.0_f64).to_radians();
        let mut cards = wcs_cards(5.1461782, -1.11199581, n, scale, &[1e9, 1.1e9]);
        cards.push(card("BMAJ", Value::Float(0.01), ""));
        cards.push(card("ORIGIN", Value::Str("gemclean test".into()), ""));
        for bitpix in [-32, -64] {
            let path = dir.join(format!("t{}.fits", -bitpix));
            write(&path, n, n, &fits, bitpix, &cards).unwrap();
            let len = std::fs::metadata(&path).unwrap().len();
            assert_eq!(len % 2880, 0);
            let (back_cards, back) = read(&path).unwrap();
            assert_eq!(back[n + 4], 3.0);
            assert_eq!(back.iter().filter(|&&v| v != 0.0).count(), 1);
            let get = |k: &str| {
                back_cards
                    .iter()
                    .find(|(key, _)| key == k)
                    .unwrap()
                    .1
                    .clone()
            };
            assert_eq!(get("CTYPE1"), "RA---SIN");
            assert_eq!(get("CRPIX1").parse::<f64>().unwrap(), 4.0);
            assert!((get("CRVAL1").parse::<f64>().unwrap() + 65.1457083333333).abs() < 1e-6);
            assert!((get("CRVAL2").parse::<f64>().unwrap() + 63.7126666666667).abs() < 1e-6);
            assert_eq!(get("ORIGIN"), "gemclean test");
            assert!((get("CDELT2").parse::<f64>().unwrap() - 8.0 / 3600.0).abs() < 1e-15);
            assert_eq!(get("NAXIS"), "4");
        }
        std::fs::remove_dir_all(&dir).unwrap();
        assert!(format_card("lower", &Value::Int(1), "").is_err());
    }

    #[test]
    fn date_obs_as_wsclean_writes_it() {
        // The WSClean 3.7 header of a simulation starting at MJD 61100 + 8 s.
        assert_eq!(date_obs(61_100.0 * 86_400.0 + 8.0), "2026-03-01T00:00:08.0");
        assert_eq!(date_obs(51_544.5 * 86_400.0), "2000-01-01T12:00:00.0");
        assert_eq!(
            date_obs(40_587.0 * 86_400.0 + 0.04),
            "1970-01-01T00:00:00.0"
        );
        assert_eq!(
            date_obs(40_587.0 * 86_400.0 - 0.04),
            "1969-12-31T23:59:59.9"
        );
        assert_eq!(
            date_obs(58_178.0 * 86_400.0 - 0.06),
            "2018-02-28T23:59:59.9"
        );
        assert_eq!(
            date_obs(58_543.0 * 86_400.0 + 3_723.46),
            "2019-03-01T01:02:03.4"
        );
        // dev-smoke's first TIME; WSClean 3.7 wrote this DATE-OBS for its field 3.
        assert_eq!(date_obs(5_259_135_141.025_141), "2025-07-13T14:52:21.0");
    }

    /// Byte offset of the card whose key is `key`.
    fn card_offset(bytes: &[u8], key: &str) -> usize {
        (0..bytes.len() / 80)
            .map(|c| c * 80)
            .find(|&o| bytes[o..o + 8].starts_with(key.as_bytes()))
            .unwrap()
    }

    #[test]
    fn a_non_ascii_header_byte_does_not_panic() {
        // Correctness audit 2026-11-13: a lossy UTF-8 decode made `text[..8]`
        // and `text[8..10]` split a character and panic.
        let dir = std::env::temp_dir().join(format!("gemclean-fits-utf8-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("t.fits");
        let n = 4;
        let mut cards = wcs_cards(1.0, -0.5, n, 1e-5, &[1e9]);
        cards.push(card("ORIGIN", Value::Str("x".into()), ""));
        write(&path, n, n, &[1.0; 16], -32, &cards).unwrap();
        let mut bytes = std::fs::read(&path).unwrap();
        let at = card_offset(&bytes, "ORIGIN");
        // 0xC3 in the key and at the value indicator.
        bytes[at + 1] = 0xC3;
        bytes[at + 8] = 0xC3;
        std::fs::write(&path, &bytes).unwrap();
        let (back_cards, back) = read(&path).unwrap();
        assert_eq!(back, vec![1.0; 16]);
        assert!(back_cards.iter().all(|(k, _)| k != "ORIGIN"));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn read_refuses_non_float_bitpix_and_bad_axes() {
        let dir = std::env::temp_dir().join(format!("gemclean-fits-575-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("t.fits");
        let cards = wcs_cards(1.0, -0.5, 4, 1e-5, &[1e9]);
        write(&path, 4, 4, &[1.0; 16], -64, &cards).unwrap();
        let orig = std::fs::read(&path).unwrap();

        let mut int64_bytes = orig.clone();
        let at_bp = card_offset(&int64_bytes, "BITPIX");
        int64_bytes[at_bp..at_bp + 80]
            .copy_from_slice(format!("{:<8}= {:>20}{:<50}", "BITPIX", 64, "").as_bytes());
        std::fs::write(&path, &int64_bytes).unwrap();
        assert!(read(&path).unwrap_err().contains("BITPIX 64"));

        let mut neg_axis = orig;
        let at_n1 = card_offset(&neg_axis, "NAXIS1");
        neg_axis[at_n1..at_n1 + 80]
            .copy_from_slice(format!("{:<8}= {:>20}{:<50}", "NAXIS1", -4, "").as_bytes());
        std::fs::write(&path, &neg_axis).unwrap();
        assert!(read(&path).unwrap_err().contains("invalid axis dimensions"));

        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn tiled_gridder_to_fits_matches_naive_transpose_across_tile_boundaries() {
        for n in [0usize, 1, 31, 32, 33, 64, 97] {
            let grid: Vec<f64> = (0..n * n)
                .map(|i| f64::from_bits(0x3ff0_0000_0000_0000 + i as u64))
                .collect();
            let got = gridder_to_fits(n, &grid);
            let mut want = vec![0.0; n * n];
            for y in 0..n {
                for x in 0..n {
                    want[y * n + x] = grid[x * n + y];
                }
            }
            let got_bits: Vec<u64> = got.iter().map(|v| v.to_bits()).collect();
            let want_bits: Vec<u64> = want.iter().map(|v| v.to_bits()).collect();
            assert_eq!(got_bits, want_bits, "n = {n}");
        }
    }
}
