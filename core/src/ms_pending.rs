// SPDX-License-Identifier: MIT
//! SNEL_PENDING v1, a UTF-8 JSON string in the public keywords of MAIN.
//! The fields below are the wire names.
//! A missing keyword is the only unmarked state. See docs/limits.md.

use std::collections::{HashMap, HashSet};
use std::ops::Range;
use std::path::Path;

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::aipsio::{Record, Value, tp};
use crate::ms::{Cursor, DataType, MsError, Result, resolve_slice};
use crate::ms_desc::TableDat;

pub(crate) const KEY: &str = "SNEL_PENDING";
const LIMIT: usize = 1 << 20;

/// All attempts refer to the same physical rows. row_digest is the 64 lower
/// case hex digits of the SHA-256 of the ordered row identifiers. Readers
/// check its syntax only. Rechecking row identity belongs to recovery.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Pending {
    pub version: u32,
    pub nrows: u64,
    pub row_digest: String,
    pub attempts: Vec<Attempt>,
}

/// An interrupted operation. Overlapping attempts protect the union.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Attempt {
    pub id: String,
    pub operation: String,
    pub columns: Vec<Column>,
}

/// Actual column name (possibly planned), casacore scalar type code and cell
/// shape in storage order: [], [ncorr] or [ncorr,nchan]. Missing axes have
/// extent one. Runs are nonempty, sorted and disjoint within an attempt.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Column {
    pub name: String,
    pub dtype: i32,
    pub shape: Vec<i64>,
    pub runs: Vec<Run>,
}

/// Half-open physical row interval. Optional bitmap bytes select rows,
/// low bit first relative to rows[0], unused high bits zero. Omitted/empty
/// selects all rows. Channels are sorted disjoint triples (first, exclusive
/// end, correlation bits), bit zero for the first correlation.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Run {
    pub rows: [u64; 2],
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub bitmap: Vec<u8>,
    pub channels: Vec<(u32, u32, u64)>,
}

#[derive(Clone, Copy)]
pub enum Rows<'a> {
    Range(u64, u64),
    Scattered(&'a [u64]),
}

fn invalid(reason: impl std::fmt::Display) -> MsError {
    MsError(format!("{KEY}: {reason}"))
}

fn mask(n: u32) -> u64 {
    u64::MAX >> (64 - n)
}

impl Pending {
    pub fn decode(json: &[u8], nrows: u64) -> Result<Self> {
        if json.len() >= LIMIT {
            return Err(invalid("record must be under 1 MiB"));
        }
        let mark: Self = serde_json::from_slice(json).map_err(|e| {
            // A future version may use different required fields.
            #[derive(Deserialize)]
            struct Header {
                version: u32,
            }
            match serde_json::from_slice::<Header>(json) {
                Ok(h) if h.version != 1 => invalid(format!("unknown version {}", h.version)),
                _ => invalid(e),
            }
        })?;
        mark.validate(nrows)?;
        Ok(mark)
    }

    fn validate(&self, nrows: u64) -> Result<()> {
        if self.version != 1 {
            return Err(invalid(format!("unknown version {}", self.version)));
        }
        if self.nrows != nrows {
            return Err(invalid(format!(
                "row count {} differs from table {nrows}",
                self.nrows
            )));
        }
        if self.row_digest.len() != 64
            || !self
                .row_digest
                .bytes()
                .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
        {
            return Err(invalid("expected SHA-256 row_digest"));
        }
        if self.attempts.is_empty() {
            return Err(invalid("no attempts"));
        }
        let mut ids = HashSet::new();
        let mut schema = HashMap::new();
        for a in &self.attempts {
            if a.id.trim().is_empty()
                || !ids.insert(&a.id)
                || a.operation.trim().is_empty()
                || a.columns.is_empty()
            {
                return Err(invalid(
                    "empty or duplicate attempt, missing operation or columns",
                ));
            }
            let mut names = HashSet::new();
            for c in &a.columns {
                let spec = (c.dtype, &c.shape);
                if c.name.trim().is_empty()
                    || !names.insert(&c.name)
                    || schema.insert(&c.name, spec).is_some_and(|old| old != spec)
                {
                    return Err(invalid(format!(
                        "empty, duplicate or inconsistent column {}",
                        c.name
                    )));
                }
                DataType::from_code(c.dtype).map_err(invalid)?;
                if c.shape.len() > 2
                    || c.shape
                        .iter()
                        .any(|&s| !(1..=i64::from(u32::MAX)).contains(&s))
                    || c.shape.first().is_some_and(|&s| s > 64)
                {
                    return Err(invalid(format!("{}: invalid shape", c.name)));
                }
                if c.runs.is_empty() {
                    return Err(invalid(format!("{}: no pending runs", c.name)));
                }
                c.validate_runs(nrows, &c.runs)?;
            }
        }
        Ok(())
    }

    /// Compare known schema metadata. New columns can be absent and the
    /// shape of a variable cell need not be stored in table.dat.
    pub(crate) fn check_schema(
        &self,
        name: &str,
        dtype: i32,
        array: bool,
        ndim: i32,
        shape: &[i64],
    ) -> Result<()> {
        if let Some(c) = self.column(name)
            && (dtype != c.dtype
                || array == c.shape.is_empty()
                || (ndim > 0 && ndim as usize != c.shape.len())
                || (!shape.is_empty() && shape != c.shape))
        {
            return Err(invalid(format!(
                "{name}: expected type {} shape {:?}, table has type {dtype} shape {shape:?}",
                c.dtype, c.shape
            )));
        }
        Ok(())
    }

    pub fn column(&self, name: &str) -> Option<&Column> {
        self.attempts
            .iter()
            .flat_map(|a| &a.columns)
            .find(|c| c.name == name)
    }

    /// Refuse the first physical intersection, even for unordered rows.
    /// A list of columns is checked one name at a time, before any default.
    pub fn check(
        &self,
        path: &Path,
        name: &str,
        rows: Rows<'_>,
        slice: Option<&[(i64, i64)]>,
    ) -> Result<()> {
        let mut first = None;
        for a in &self.attempts {
            if let Some(c) = a.columns.iter().find(|c| c.name == name)
                && let Some(hit) = c.intersection(rows, slice)?
                && first.is_none_or(|(old, _)| hit < old)
            {
                first = Some((hit, a));
            }
        }
        if let Some(((row, lo, hi), a)) = first {
            let (what, hint) = match a.operation.split_once(" | ") {
                Some((kind, command)) if kind.starts_with("model ") => (
                    "model write", format!("rerun `{command}` with the original inputs"),
                ),
                _ if a.operation == "apply" => ("apply",
                    "run `snel apply … --run-dir run` to restore the flags and weights and apply again from DATA".into()),
                _ => (a.operation.as_str(), "rerun the original command from clean inputs".into()),
            };
            return Err(MsError(format!(
                "{}: {KEY}: {what} to {name} was interrupted at row {row}, channels [{lo},{hi}), attempt {}. To repair, {hint}.",
                path.display(),
                a.id
            )));
        }
        Ok(())
    }

    /// Exact subtraction, across every attempt. Remove the keyword if
    /// attempts is empty afterwards. Never coarsen a repair before subtracting.
    pub fn subtract(&mut self, name: &str, repaired: &[Run]) -> Result<()> {
        let Some(column) = self.column(name) else {
            return Ok(());
        };
        column.validate_runs(self.nrows, repaired)?;
        for a in &mut self.attempts {
            if let Some(c) = a.columns.iter_mut().find(|c| c.name == name) {
                c.runs = difference(&c.runs, repaired);
            }
            a.columns.retain(|c| !c.runs.is_empty());
        }
        self.attempts.retain(|a| !a.columns.is_empty());
        Ok(())
    }

    /// A model initialization can only zero remaining defaults. Do not widen
    /// an earlier attempt across cells that another command already repaired.
    pub(crate) fn encode_exact(&self) -> Result<String> {
        self.validate(self.nrows)?;
        let value = serde_json::to_string(self).map_err(invalid)?;
        if value.len() >= LIMIT {
            return Err(invalid("exact repair record must be under 1 MiB"));
        }
        Ok(value)
    }

    /// Produce bounded JSON, only *adding* cells under size pressure.
    /// First bridge gaps between like runs. Then widen to a bounding
    /// rectangle, finally entire columns. Fail if metadata alone is too big.
    pub fn encode_coarsened(mut self) -> Result<String> {
        self.validate(self.nrows)?;
        let mut buf = vec![0; LIMIT - 1];
        for step in 0..=3 {
            for c in self.attempts.iter_mut().flat_map(|a| &mut a.columns) {
                match step {
                    0 => (),
                    1 => {
                        for r in &mut c.runs {
                            r.bitmap.clear();
                        }
                        c.runs.dedup_by(|next, prev| {
                            if prev.channels != next.channels {
                                return false;
                            }
                            prev.rows[1] = next.rows[1];
                            true
                        });
                    }
                    2 => {
                        let mut lo = u32::MAX;
                        let mut hi = 0;
                        let mut bits = 0;
                        for &(l, h, m) in c.runs.iter().flat_map(|r| &r.channels) {
                            lo = lo.min(l);
                            hi = hi.max(h);
                            bits |= m;
                        }
                        c.runs = vec![Run {
                            rows: [c.runs[0].rows[0], c.runs.last().unwrap().rows[1]],
                            channels: vec![(lo, hi, bits)],
                            bitmap: vec![],
                        }];
                    }
                    _ => {
                        c.runs[0].rows = [0, self.nrows];
                        c.runs[0].channels = vec![(0, c.nchan(), mask(c.ncorr()))];
                    }
                }
            }
            let mut sink = &mut buf[..];
            match serde_json::to_writer(&mut sink, &self) {
                Ok(()) => {
                    let size = LIMIT - 1 - sink.len();
                    buf.truncate(size);
                    return String::from_utf8(buf).map_err(invalid);
                }
                Err(e) if e.is_io() => continue,
                Err(e) => return Err(invalid(e)),
            }
        }
        Err(invalid("even whole columns exceed the size bound"))
    }
}

impl Column {
    fn nchan(&self) -> u32 {
        self.shape.get(1).copied().unwrap_or(1) as u32
    }
    fn ncorr(&self) -> u32 {
        self.shape.first().copied().unwrap_or(1) as u32
    }

    fn validate_runs(&self, nrows: u64, runs: &[Run]) -> Result<()> {
        let mut end = 0;
        for r in runs {
            let [a, b] = r.rows;
            if a < end || a >= b || b > nrows {
                return Err(invalid(format!(
                    "{}: unsorted, overlapping or invalid rows [{a},{b})",
                    self.name
                )));
            }
            end = b;
            if let Some(&last) = r.bitmap.last() {
                let n = b - a;
                if r.bitmap.len() as u64 != n.div_ceil(8)
                    || (!n.is_multiple_of(8) && last >> (n % 8) != 0)
                    || r.bitmap.iter().all(|&x| x == 0)
                {
                    return Err(invalid(format!("{}: invalid row bitmap", self.name)));
                }
            }
            if r.channels.is_empty() {
                return Err(invalid("empty channels"));
            }
            let mut stop = 0;
            for &(l, h, m) in &r.channels {
                if l < stop || l >= h || h > self.nchan() || m == 0 || m & !mask(self.ncorr()) != 0
                {
                    return Err(invalid(format!(
                        "{}: invalid channel range or correlation mask [{l},{h})/{m}",
                        self.name
                    )));
                }
                stop = h;
            }
        }
        Ok(())
    }

    fn intersection(
        &self,
        rows: Rows<'_>,
        slice: Option<&[(i64, i64)]>,
    ) -> Result<Option<(u64, u32, u32)>> {
        let (mut chan, mut bits) = (0..self.nchan(), mask(self.ncorr()));
        if let Some(slice) = slice {
            let axes = resolve_slice(slice, &self.shape)?;
            let (i, n) = axes[0];
            bits = mask(n as u32) << i;
            if let Some(&(j, len)) = axes.get(1) {
                chan = j as u32..(j + len) as u32;
            }
        }
        let channels = |r: &Run| {
            r.channels.iter().find_map(|&(l, h, m)| {
                let (a, b) = (l.max(chan.start), h.min(chan.end));
                (a < b && bits & m != 0).then_some((a, b))
            })
        };
        match rows {
            Rows::Range(start, end) => {
                let at = self.runs.partition_point(|r| r.rows[1] <= start);
                for r in &self.runs[at..] {
                    if r.rows[0] >= end {
                        break;
                    }
                    if let Some((l, h)) = channels(r)
                        && let Some(row) = r.first(start..end)
                    {
                        return Ok(Some((row, l, h)));
                    }
                }
                Ok(None)
            }
            Rows::Scattered(rows) => {
                let mut first = None;
                for &row in rows {
                    if first.is_some_and(|(old, _, _)| old <= row) {
                        continue;
                    }
                    let i = self.runs.partition_point(|r| r.rows[1] <= row);
                    if let Some(r) = self.runs.get(i)
                        && row >= r.rows[0]
                        && r.selected(row)
                        && let Some((l, h)) = channels(r)
                    {
                        first = Some((row, l, h));
                    }
                }
                Ok(first)
            }
        }
    }
}

impl Run {
    pub(crate) fn selected(&self, row: u64) -> bool {
        let i = row - self.rows[0];
        self.bitmap.is_empty() || (self.bitmap[(i / 8) as usize] >> (i % 8)) & 1 != 0
    }

    fn first(&self, range: Range<u64>) -> Option<u64> {
        let mut rows = self.rows[0].max(range.start)..self.rows[1].min(range.end);
        rows.find(|&i| self.selected(i))
    }
}

/// Expand only bitmap runs into contiguous spans. Dense intervals cost
/// constant space and time even if they cover billions of rows.
fn spans(runs: &[Run]) -> impl Iterator<Item = (Range<u64>, &Run)> {
    runs.iter().flat_map(|r| {
        let [mut at, end] = r.rows;
        std::iter::from_fn(move || {
            let start = r.first(at..end)?;
            at = if r.bitmap.is_empty() {
                end
            } else {
                (start..end).find(|&i| !r.selected(i)).unwrap_or(end)
            };
            Some((start..at, r))
        })
    })
}

/// Sweep the two sorted lists along rows, then along channels. A repaired
/// mask is applied only in the intersection of both intervals.
fn difference(pending: &[Run], repaired: &[Run]) -> Vec<Run> {
    let mut out: Vec<Run> = Vec::new();
    let mut emit = |rows: Range<u64>, channels: &[(u32, u32, u64)]| {
        if rows.is_empty() || channels.is_empty() {
            return;
        }
        if let Some(last) = out.last_mut()
            && last.rows[1] == rows.start
            && last.channels == channels
        {
            last.rows[1] = rows.end;
        } else {
            out.push(Run {
                rows: [rows.start, rows.end],
                channels: channels.to_vec(),
                bitmap: vec![],
            });
        }
    };
    let mut fixes = spans(repaired).peekable();
    for (rows, p) in spans(pending) {
        let mut start = rows.start;
        while let Some((range, fix)) = fixes.peek() {
            if range.start >= rows.end {
                break;
            }
            if range.end <= start {
                fixes.next();
                continue;
            }
            emit(start..range.start, &p.channels);
            let mut left = Vec::new();
            let mut j = 0;
            for &(mut lo, hi, bits) in &p.channels {
                while let Some(&(a, b, clear)) = fix.channels.get(j) {
                    if a >= hi {
                        break;
                    }
                    if b <= lo {
                        j += 1;
                        continue;
                    }
                    if lo < a {
                        left.push((lo, a, bits));
                    }
                    if bits & !clear != 0 {
                        left.push((lo.max(a), hi.min(b), bits & !clear));
                    }
                    lo = hi.min(b);
                    if lo == hi {
                        break;
                    }
                    j += 1;
                }
                if lo < hi {
                    left.push((lo, hi, bits));
                }
            }
            let end = rows.end.min(range.end);
            emit(start.max(range.start)..end, &left);
            start = end;
            if end == rows.end {
                break;
            }
            fixes.next();
        }
        emit(start..rows.end, &p.channels);
    }
    out
}

/// Hash physical row identifiers in the order specified in docs/limits.md.
/// The native reader and writer both require a little-endian host.
fn row_digest(table: &crate::ms::Table) -> Result<String> {
    const NAMES: [&str; 10] = [
        "TIME",
        "ANTENNA1",
        "ANTENNA2",
        "FIELD_ID",
        "DATA_DESC_ID",
        "SCAN_NUMBER",
        "ARRAY_ID",
        "OBSERVATION_ID",
        "FEED1",
        "FEED2",
    ];
    let mut hash = Sha256::new();
    for start in (0..table.nrows).step_by(65536) {
        let n = (table.nrows - start).min(65536);
        let mut rows = vec![0; n as usize * 44];
        let mut offset = 0;
        for name in NAMES {
            let data = table.read_column(name, start, n)?;
            let (ty, width) = if name == "TIME" {
                (DataType::Double, 8)
            } else {
                (DataType::Int, 4)
            };
            if data.dtype != Some(ty) || data.bytes.len() != n as usize * width {
                return Err(invalid(format!("invalid row identifier {name}")));
            }
            for (r, x) in rows
                .as_chunks_mut::<44>()
                .0
                .iter_mut()
                .zip(data.bytes.chunks_exact(width))
            {
                r[offset..offset + width].copy_from_slice(x);
            }
            offset += width;
        }
        hash.update(rows);
    }
    Ok(format!("{:x}", hash.finalize()))
}

/// One band and one hand mask per model selection. Compact fragmented
/// selections without expanding a row list into millions of Run objects.
fn model_runs(rows: &[u64], mapped: &[usize], hands: u64) -> Vec<Run> {
    if rows.is_empty() {
        return vec![];
    }
    let mut channels: Vec<(u32, u32, u64)> = Vec::new();
    for &c in mapped {
        let c = c as u32;
        if let Some(last) = channels.last_mut()
            && last.1 == c
        {
            last.1 += 1;
        } else {
            channels.push((c, c + 1, hands));
        }
    }
    let (lo, hi) = (rows[0], rows[rows.len() - 1] + 1);
    let mut bitmap = Vec::new();
    if hi - lo != rows.len() as u64 {
        bitmap.resize((hi - lo).div_ceil(8) as usize, 0);
        for &r in rows {
            bitmap[((r - lo) / 8) as usize] |= 1 << ((r - lo) % 8);
        }
    }
    vec![Run {
        rows: [lo, hi],
        bitmap,
        channels,
    }]
}

pub(crate) struct ModelMarks {
    pub begin: Option<String>,
    pub finish: Option<String>,
    /// On a retry of a fresh column only these still-pending cells need
    /// initialization. Never zero a cell repaired by a later selection.
    pub defaults: Vec<Run>,
}

impl ModelMarks {
    #[allow(clippy::too_many_arguments)]
    pub fn prepare(
        table: &crate::ms::Table,
        id: &str,
        command: &str,
        name: &str,
        [ncorr, nchan]: [i64; 2],
        rows: &[u64],
        mapped: &[usize],
        added: bool,
    ) -> Result<Self> {
        let nrows = table.nrows;
        if !(1..=64).contains(&ncorr) || !(1..=i64::from(u32::MAX)).contains(&nchan) {
            return Err(invalid("invalid model dimensions"));
        }
        let digest = row_digest(table)?;
        let mut old = table.pending().cloned().unwrap_or_else(|| Pending {
            version: 1,
            nrows,
            row_digest: digest.clone(),
            attempts: vec![],
        });
        if old.row_digest != digest {
            return Err(invalid(
                "ordered row identifiers changed since the interrupted write",
            ));
        }
        let hands = mask(ncorr as u32);
        let mut col = Column {
            name: name.into(),
            dtype: DataType::Complex.code(),
            shape: vec![ncorr, nchan],
            runs: model_runs(rows, mapped, hands),
        };
        // The digest identifies the exact selection even if the published
        // refusal mask needs padding. Only identical plans may drop padding.
        let key = format!(
            "{:x}",
            Sha256::digest(serde_json::to_vec(&col).map_err(invalid)?)
        );
        let init = format!("model init {key} | ");
        let patch = format!("model update {key} | ");
        let defaults = old
            .attempts
            .iter()
            .find(|a| a.operation.starts_with(&init))
            .and_then(|a| a.columns.iter().find(|c| c.name == name))
            .map_or_else(Vec::new, |c| c.runs.clone());
        // Defaults cover a new column but never repair an unrelated
        // prediction that stopped before its own column add.
        let selected = col.runs.clone();
        if added {
            col.runs = vec![Run {
                rows: [0, nrows],
                bitmap: vec![],
                channels: vec![(0, nchan as u32, hands)],
            }];
        }
        if col.runs.is_empty() && defaults.is_empty() {
            return Ok(Self {
                begin: None,
                finish: None,
                defaults,
            });
        }
        let mut begin = old.clone();
        if col.runs.is_empty() {
            col.runs.clone_from(&defaults);
        }
        begin.attempts.push(Attempt {
            id: id.into(),
            operation: format!("{}{command}", if added { &init } else { &patch }),
            columns: vec![col],
        });
        // Only pad this attempt. A previous initialization may already have
        // holes from successful partial repairs.
        let begin = begin.encode_exact().or_else(|_| {
            if let Some(a) = begin.attempts.last_mut()
                && a.id == id
            {
                for r in &mut a.columns[0].runs {
                    r.bitmap.clear();
                }
            }
            begin.encode_exact()
        })?;
        old.attempts.retain(|a| {
            !(a.columns.len() == 1
                && a.columns[0].name == name
                && (a.operation.starts_with(&init) || a.operation.starts_with(&patch)))
        });
        old.subtract(name, &selected)?;
        let finish = (!old.attempts.is_empty())
            .then(|| old.encode_exact())
            .transpose()?;
        Ok(Self {
            begin: Some(begin),
            finish,
            defaults,
        })
    }
}

/// Leave unrelated keyword formats on the old skip path. Only a complete
/// public keyword object containing the name can have a match. Parse the
/// actual field descriptor, never treat a substring as a mark.
pub(crate) fn read_keywords(c: &mut Cursor<'_>, nrows: u64) -> Result<Option<Pending>> {
    let start = c.pos;
    c.skip_object().map_err(invalid)?;
    let raw = c
        .bytes
        .get(start..c.pos)
        .ok_or_else(|| invalid("truncated keyword record"))?;
    if !raw.windows(KEY.len()).any(|w| w == KEY.as_bytes()) {
        return Ok(None);
    }
    let record = Record::read(&mut Cursor::new(raw, true)).map_err(invalid)?;
    from_keywords(&record, nrows)
}

fn from_keywords(record: &Record, nrows: u64) -> Result<Option<Pending>> {
    let Some(i) = record.field(KEY) else {
        return Ok(None);
    };
    if record.desc.fields[i].dtype != tp::STRING
        || record.desc.fields[i + 1..].iter().any(|f| f.name == KEY)
    {
        return Err(invalid("expected a single string keyword"));
    }
    let Value::Raw(raw) = &record.values[i] else {
        return Err(invalid("expected a string"));
    };
    let json = raw.get(4..).ok_or_else(|| invalid("truncated string"))?;
    Pending::decode(json, nrows).map(Some)
}

/// Cell readers that already parsed table.dat do not need to open the
/// whole MS (not all of their storage managers support Table::open).
pub(crate) fn from_dat(dat: &TableDat, nrows: u64) -> Result<Option<Pending>> {
    let pending = from_keywords(&dat.keywords, nrows)?;
    if let Some(p) = &pending {
        for (c, b) in dat.columns.iter().zip(&dat.bindings) {
            let shape = b
                .shape
                .as_ref()
                .and_then(Option::as_deref)
                .or(c.shape.as_deref())
                .unwrap_or_default();
            p.check_schema(&c.name, c.dtype, c.is_array(), c.ndim, shape)?;
        }
    }
    Ok(pending)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mark(nrows: u64, runs: Vec<Run>) -> Pending {
        Pending {
            version: 1,
            nrows,
            row_digest: "0".repeat(64),
            attempts: vec![Attempt {
                id: "A7".into(),
                operation: "apply".into(),
                columns: vec![Column {
                    name: "DATA".into(),
                    dtype: 9,
                    shape: vec![4, 8],
                    runs,
                }],
            }],
        }
    }

    type Cell = (u64, u32, u32);

    fn cells(runs: &[Run]) -> HashSet<Cell> {
        let mut set = HashSet::new();
        for r in runs {
            for i in r.rows[0]..r.rows[1] {
                let at = (i - r.rows[0]) as usize;
                if !r.bitmap.is_empty() && r.bitmap[at / 8] & (1 << (at % 8)) == 0 {
                    continue;
                }
                for &(l, h, m) in &r.channels {
                    for j in l..h {
                        for k in 0..4 {
                            if m & (1 << k) != 0 {
                                set.insert((i, j, k));
                            }
                        }
                    }
                }
            }
        }
        set
    }

    fn runs(random: &mut impl FnMut(u64) -> u64) -> Vec<Run> {
        let mut out = vec![];
        let mut i = random(3);
        while i < 16 {
            let n = (1 + random(8)).min(16 - i);
            let bitmap = if random(2) == 0 {
                vec![]
            } else {
                vec![(1 + random((1 << n) - 1)) as u8]
            };
            let mut channels = Vec::new();
            let mut lo = random(3);
            while lo < 8 {
                let hi = (lo + 1 + random(5)).min(8);
                channels.push((lo as u32, hi as u32, 1 + random(15)));
                lo = hi + random(3);
            }
            out.push(Run {
                rows: [i, i + n],
                bitmap,
                channels,
            });
            i += n + random(4);
        }
        out
    }

    #[test]
    fn exact_intersection_and_subtraction_against_individual_cells() {
        let mut seed = 682_u64;
        let mut random = |n| {
            seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
            (seed >> 32) % n
        };
        for _ in 0..1000 {
            let mut p = mark(16, runs(&mut random));
            p.validate(16).unwrap();
            let c = p.column("DATA").unwrap();
            let before = cells(&c.runs);
            let start = random(16);
            let end = start + random(17 - start);
            let scatter = (0..random(20)).map(|_| random(16)).collect::<Vec<_>>();
            let i = random(4) as i64;
            let j = random(8) as i64;
            let ni = 1 + random(4 - i as u64) as i64;
            let nj = 1 + random(8 - j as u64) as i64;
            for rows in [Rows::Range(start, end), Rows::Scattered(&scatter)] {
                let expected = before
                    .iter()
                    .filter(|&&(r, ch, k)| {
                        let take = match rows {
                            Rows::Range(a, b) => (a..b).contains(&r),
                            Rows::Scattered(s) => s.contains(&r),
                        };
                        take && (i..i + ni).contains(&i64::from(k))
                            && (j..j + nj).contains(&i64::from(ch))
                    })
                    .map(|&(r, ch, _)| (r, ch))
                    .min();
                assert_eq!(
                    c.intersection(rows, Some(&[(i, ni), (j, nj)]))
                        .unwrap()
                        .map(|(r, l, _)| (r, l)),
                    expected
                );
            }
            let repaired = runs(&mut random);
            let expected: HashSet<_> = before.difference(&cells(&repaired)).copied().collect();
            p.subtract("DATA", &repaired).unwrap();
            let left = p.column("DATA").map(|c| cells(&c.runs)).unwrap_or_default();
            assert_eq!(left, expected);
            if !left.is_empty() {
                p.validate(16).unwrap();
            }
        }
    }

    #[test]
    fn million_fragmented_rows_only_grow() {
        let n = 1_000_000;
        let runs = (0..n)
            .map(|i| Run {
                rows: [i, i + 1],
                bitmap: vec![],
                channels: vec![(i as u32 % 8, i as u32 % 8 + 1, 1 << (i % 4))],
            })
            .collect();
        let text = mark(n, runs).encode_coarsened().unwrap();
        assert!(text.len() < LIMIT);
        let p = Pending::decode(text.as_bytes(), n).unwrap();
        let c = p.column("DATA").unwrap();
        for i in 0..n {
            let j = i as u32 % 8;
            assert!(c.runs.iter().any(|r| {
                r.rows[0] <= i
                    && i < r.rows[1]
                    && r.selected(i)
                    && r.channels
                        .iter()
                        .any(|&(l, h, m)| l <= j && j < h && m & (1 << (i % 4)) != 0)
            }));
        }
        eprintln!(
            "fragmented mark: {} bytes, {} runs",
            text.len(),
            c.runs.len()
        );
    }

    #[test]
    fn sparse_repairs_and_independent_attempts() {
        let run = Run {
            rows: [0, 10],
            channels: vec![(0, 8, 15)],
            bitmap: vec![0x12, 3],
        };
        let mut p = mark(10, vec![run.clone()]);
        let mut b = mark(10, vec![run.clone()]).attempts.pop().unwrap();
        b.id = "A8".into();
        p.attempts.push(b);
        p.subtract("FLAG", std::slice::from_ref(&run)).unwrap();
        p.subtract(
            "DATA",
            &[Run {
                rows: [0, 10],
                bitmap: vec![],
                channels: vec![(0, 4, 15)],
            }],
        )
        .unwrap();
        assert_eq!(p.attempts.len(), 2);
        for a in &p.attempts {
            assert_eq!(
                a.columns[0].intersection(Rows::Range(0, 10), None).unwrap(),
                Some((1, 4, 8))
            );
        }
        p.subtract("DATA", &[run]).unwrap();
        assert!(p.attempts.is_empty());
    }
}
