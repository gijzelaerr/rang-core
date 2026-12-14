// SPDX-License-Identifier: MIT
//! SIGPROC filterbank reader, product B0 of the beamformed time-series scope
//! (`research/bf-timeseries-scope.md`, section 3; issue #19).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! The layout was written from memory of the SIGPROC format and the keyword
//! set cross-checked against sigpyproc 2.0.0's `SIGPROC_SCHEMA` (no code
//! copied); the parity run is `tools/oracles/bf/`. The header is a sequence of keywords, each an int32
//! little-endian length followed by that many bytes of ASCII, between
//! `HEADER_START` and `HEADER_END`. A keyword's value follows it with a type
//! fixed by the keyword (int32, float64, a length-prefixed string, or one
//! byte for `signed`). Unknown keywords are refused, because their size is
//! not known. The data follow the header: samples in time order, each sample
//! `nifs` IFs of `nchans` channels, channel fastest, little-endian.
//!
//! Supported `nbits`: 8 (unsigned, or signed when `signed` is 1), 16
//! (unsigned) and 32 (IEEE float). 1, 2 and 4 bits are refused for now: their
//! bit order within a byte differs between writers and is not yet checked
//! against an oracle. Values are returned as `f32`, which holds every 8- and
//! 16-bit value exactly.
//!
//! `nsamples` is always computed from the file size (data bytes divided by
//! the bytes per sample); a trailing partial sample is reported, not read.
//! The header's own `nsamples`, when present, is returned unchanged among the
//! entries.

use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

/// A header value.
#[derive(Clone, Debug, PartialEq)]
pub enum Value {
    Int(i64),
    Float(f64),
    Str(String),
}

/// The parsed header.
#[derive(Clone, Debug, PartialEq)]
pub struct Header {
    /// Keyword and value, in file order (repeated `fchannel` entries kept).
    pub entries: Vec<(String, Value)>,
    /// Bytes from the start of the file to the first data byte.
    pub header_bytes: u64,
    pub nbits: u32,
    pub nchans: u64,
    pub nifs: u64,
    pub signed: bool,
}

impl Header {
    /// The first value of `key`, if any.
    pub fn get(&self, key: &str) -> Option<&Value> {
        self.entries.iter().find(|(k, _)| k == key).map(|(_, v)| v)
    }

    /// Bytes per time sample (all IFs and channels).
    pub fn bytes_per_sample(&self) -> u64 {
        self.nchans * self.nifs * u64::from(self.nbits) / 8
    }
}

#[derive(Clone, Copy)]
enum Kind {
    Int,
    Float,
    Str,
    Byte,
    Flag,
}

fn kind(key: &str) -> Option<Kind> {
    Some(match key {
        "telescope_id" | "machine_id" | "data_type" | "barycentric" | "pulsarcentric" | "nbits"
        | "nsamples" | "nchans" | "nifs" | "nbeams" | "ibeam" => Kind::Int,
        "tstart" | "tsamp" | "fch1" | "foff" | "refdm" | "az_start" | "za_start" | "src_raj"
        | "src_dej" | "period" | "fchannel" => Kind::Float,
        "source_name" | "rawdatafile" => Kind::Str,
        "signed" => Kind::Byte,
        "FREQUENCY_START" | "FREQUENCY_END" => Kind::Flag,
        _ => return None,
    })
}

/// Longest keyword or string value accepted; guards against reading a file
/// that is not a filterbank as one.
const MAX_STR: usize = 4096;

struct Cursor<'a> {
    buf: &'a [u8],
    pos: usize,
}

impl Cursor<'_> {
    fn take(&mut self, n: usize) -> Result<&[u8], String> {
        if self.buf.len() - self.pos < n {
            return Err(format!("header truncated at byte {}", self.pos));
        }
        let s = &self.buf[self.pos..self.pos + n];
        self.pos += n;
        Ok(s)
    }

    fn i32(&mut self) -> Result<i32, String> {
        let b = self.take(4)?;
        Ok(i32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }

    fn f64(&mut self) -> Result<f64, String> {
        let b = self.take(8)?;
        let mut a = [0u8; 8];
        a.copy_from_slice(b);
        Ok(f64::from_le_bytes(a))
    }

    fn string(&mut self) -> Result<String, String> {
        let at = self.pos;
        let n = self.i32()?;
        if n <= 0 || n as usize > MAX_STR {
            return Err(format!("bad string length {n} at byte {at}"));
        }
        let b = self.take(n as usize)?;
        String::from_utf8(b.to_vec()).map_err(|_| format!("string at byte {at} is not text"))
    }
}

/// Parse the header at the start of `buf`.
pub fn parse_header(buf: &[u8]) -> Result<Header, String> {
    let mut c = Cursor { buf, pos: 0 };
    let first = c
        .string()
        .map_err(|e| format!("not a SIGPROC filterbank: {e}"))?;
    if first != "HEADER_START" {
        return Err("not a SIGPROC filterbank: no HEADER_START".into());
    }
    let mut entries = Vec::new();
    loop {
        let at = c.pos;
        let key = c.string()?;
        if key == "HEADER_END" {
            break;
        }
        let value = match kind(&key) {
            Some(Kind::Int) => Value::Int(i64::from(c.i32()?)),
            Some(Kind::Float) => Value::Float(c.f64()?),
            Some(Kind::Str) => Value::Str(c.string()?),
            Some(Kind::Byte) => Value::Int(i64::from(c.take(1)?[0] as i8)),
            Some(Kind::Flag) => continue,
            None => return Err(format!("unknown header keyword {key:?} at byte {at}")),
        };
        entries.push((key, value));
    }
    let int = |k: &str| match entries.iter().find(|(key, _)| key == k) {
        Some((_, Value::Int(v))) => Some(*v),
        _ => None,
    };
    let nbits = int("nbits").ok_or("header has no nbits")?;
    let nchans = int("nchans").ok_or("header has no nchans")?;
    let nifs = int("nifs").unwrap_or(1);
    match nbits {
        8 | 16 | 32 => {}
        1 | 2 | 4 => return Err(format!("nbits {nbits} is not supported yet (8, 16, 32)")),
        _ => return Err(format!("bad nbits {nbits}")),
    }
    if nchans <= 0 || nifs <= 0 {
        return Err(format!("bad nchans {nchans} or nifs {nifs}"));
    }
    let signed = int("signed").unwrap_or(0) != 0;
    if signed && nbits != 8 {
        return Err(format!("signed data with nbits {nbits} is not supported"));
    }
    Ok(Header {
        entries,
        header_bytes: c.pos as u64,
        nbits: nbits as u32,
        nchans: nchans as u64,
        nifs: nifs as u64,
        signed,
    })
}

/// Unpack little-endian samples of `nbits` to `f32`.
pub fn unpack(data: &[u8], nbits: u32, signed: bool) -> Result<Vec<f32>, String> {
    Ok(match (nbits, signed) {
        (8, false) => data.iter().map(|&b| f32::from(b)).collect(),
        (8, true) => data.iter().map(|&b| f32::from(b as i8)).collect(),
        (16, false) => data
            .as_chunks::<2>()
            .0
            .iter()
            .map(|b| f32::from(u16::from_le_bytes([b[0], b[1]])))
            .collect(),
        (32, false) => data
            .as_chunks::<4>()
            .0
            .iter()
            .map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]]))
            .collect(),
        _ => return Err(format!("cannot unpack nbits {nbits} signed {signed}")),
    })
}

/// Header bytes read at most; a header longer than this is refused.
const MAX_HEADER: u64 = 1 << 20;

/// The header of the file at `path`, the number of whole samples in the
/// file and the bytes of a trailing partial sample.
pub fn read_header(path: &Path) -> Result<(Header, u64, u64), String> {
    let mut f = File::open(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let size = f.metadata().map_err(|e| e.to_string())?.len();
    let mut buf = Vec::new();
    f.by_ref()
        .take(MAX_HEADER.min(size))
        .read_to_end(&mut buf)
        .map_err(|e| e.to_string())?;
    let h = parse_header(&buf)?;
    let data = size - h.header_bytes;
    let bps = h.bytes_per_sample();
    Ok((h, data / bps, data % bps))
}

/// Read `count` samples from sample `start` (fewer at the end of the file):
/// the header, the samples read and the values, `(samples, nifs, nchans)`
/// row-major.
pub fn read(
    path: &Path,
    start: u64,
    count: Option<u64>,
) -> Result<(Header, u64, Vec<f32>), String> {
    let (h, nsamples, _) = read_header(path)?;
    if start > nsamples {
        return Err(format!("start {start} beyond the {nsamples} samples"));
    }
    let n = count.unwrap_or(nsamples - start).min(nsamples - start);
    let bps = h.bytes_per_sample();
    let mut f = File::open(path).map_err(|e| e.to_string())?;
    f.seek(SeekFrom::Start(h.header_bytes + start * bps))
        .map_err(|e| e.to_string())?;
    let mut raw = vec![0u8; (n * bps) as usize];
    f.read_exact(&mut raw).map_err(|e| e.to_string())?;
    let values = unpack(&raw, h.nbits, h.signed)?;
    Ok((h, n, values))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn s(out: &mut Vec<u8>, t: &str) {
        out.extend((t.len() as i32).to_le_bytes());
        out.extend(t.as_bytes());
    }

    fn header(nbits: i32, signed: Option<u8>, extra: &str) -> Vec<u8> {
        let mut b = Vec::new();
        s(&mut b, "HEADER_START");
        s(&mut b, "source_name");
        s(&mut b, "SIM");
        for (k, v) in [
            ("nchans", 3),
            ("nifs", 1),
            ("nbits", nbits),
            ("telescope_id", 64),
        ] {
            s(&mut b, k);
            b.extend(v.to_le_bytes());
        }
        for (k, v) in [
            ("fch1", 1711.58),
            ("foff", -0.8359375),
            ("tsamp", 3.0624e-4),
        ] {
            s(&mut b, k);
            b.extend(f64::to_le_bytes(v));
        }
        if let Some(v) = signed {
            s(&mut b, "signed");
            b.push(v);
        }
        if !extra.is_empty() {
            s(&mut b, extra);
        }
        s(&mut b, "HEADER_END");
        b
    }

    #[test]
    fn parses_and_unpacks_8_bit() {
        let mut b = header(8, None, "");
        let hb = b.len() as u64;
        b.extend([0u8, 1, 255, 7, 8, 9, 10]);
        let h = parse_header(&b).unwrap();
        assert_eq!(h.header_bytes, hb);
        assert_eq!((h.nbits, h.nchans, h.nifs, h.signed), (8, 3, 1, false));
        assert_eq!(h.get("source_name"), Some(&Value::Str("SIM".into())));
        assert_eq!(h.get("foff"), Some(&Value::Float(-0.8359375)));
        assert_eq!(h.get("telescope_id"), Some(&Value::Int(64)));
        let v = unpack(&b[hb as usize..hb as usize + 6], 8, false).unwrap();
        assert_eq!(v, vec![0.0, 1.0, 255.0, 7.0, 8.0, 9.0]);
    }

    #[test]
    fn signed_8_bit() {
        let h = parse_header(&header(8, Some(1), "")).unwrap();
        assert!(h.signed);
        assert_eq!(
            unpack(&[0x80, 0xff, 0x7f], 8, true).unwrap(),
            vec![-128.0, -1.0, 127.0]
        );
    }

    #[test]
    fn sixteen_and_thirty_two_bit() {
        assert_eq!(
            unpack(&[0x34, 0x12, 0xff, 0xff], 16, false).unwrap(),
            vec![4660.0, 65535.0]
        );
        let mut b = Vec::new();
        b.extend(1.5f32.to_le_bytes());
        b.extend((-2.25f32).to_le_bytes());
        assert_eq!(unpack(&b, 32, false).unwrap(), vec![1.5, -2.25]);
    }

    #[test]
    fn refusals() {
        assert!(
            parse_header(&header(4, None, ""))
                .unwrap_err()
                .contains("not supported")
        );
        assert!(
            parse_header(&header(8, None, "mystery"))
                .unwrap_err()
                .contains("unknown")
        );
        assert!(
            parse_header(&header(16, Some(1), ""))
                .unwrap_err()
                .contains("signed")
        );
        assert!(
            parse_header(b"\x05\0\0\0hello")
                .unwrap_err()
                .contains("HEADER_START")
        );
        let b = header(8, None, "");
        assert!(
            parse_header(&b[..b.len() - 3])
                .unwrap_err()
                .contains("truncated")
        );
    }

    #[test]
    fn frequency_flags_skipped() {
        let h = parse_header(&header(8, None, "FREQUENCY_START")).unwrap();
        assert!(h.get("FREQUENCY_START").is_none());
    }
}
