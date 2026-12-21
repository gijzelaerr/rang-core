// SPDX-License-Identifier: MIT
//! Environment variables under their names of before 2026-12-21, when snelkat
//! was called rang: `SNEL_X`, else `RANG_X` with one warning per variable.
//! From Python `snel.legacy` has already done this; the `gemclean` binary and
//! the Rust tests read the variables without it.

use std::collections::BTreeSet;
use std::env::VarError;
use std::ffi::OsString;
use std::sync::Mutex;

static WARNED: Mutex<BTreeSet<String>> = Mutex::new(BTreeSet::new());

/// `name` as the project's previous name spelled it.
fn old_name(name: &str) -> Option<String> {
    name.strip_prefix("SNEL_")
        .map(|rest| format!("RANG_{rest}"))
}

/// The value of `name` from `get`, else of its old name.
fn lookup(name: &str, get: impl Fn(&str) -> Option<OsString>) -> (Option<OsString>, bool) {
    if let Some(value) = get(name) {
        return (Some(value), false);
    }
    let value = old_name(name).and_then(|old| get(&old));
    let old = value.is_some();
    (value, old)
}

/// `std::env::var_os`, reading the old name when `name` is unset.
pub fn var_os(name: &str) -> Option<OsString> {
    let (value, old) = lookup(name, |n| std::env::var_os(n));
    if old
        && WARNED
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .insert(name.to_string())
    {
        eprintln!(
            "warning: {} is now {name}; the old name stops working after 0.7.0",
            old_name(name).unwrap_or_default()
        );
    }
    value
}

/// `std::env::var`, reading the old name when `name` is unset.
pub fn var(name: &str) -> Result<String, VarError> {
    var_os(name)
        .ok_or(VarError::NotPresent)?
        .into_string()
        .map_err(VarError::NotUnicode)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_new_name_wins_and_the_old_one_is_read() {
        let both = |n: &str| Some(OsString::from(n));
        assert_eq!(lookup("SNEL_X", both), (Some("SNEL_X".into()), false));
        let old = |n: &str| (n == "RANG_X").then(|| OsString::from("v"));
        assert_eq!(lookup("SNEL_X", old), (Some("v".into()), true));
        assert_eq!(lookup("SNEL_Y", old), (None, false));
        assert_eq!(lookup("OTHER", old), (None, false));
    }
}
