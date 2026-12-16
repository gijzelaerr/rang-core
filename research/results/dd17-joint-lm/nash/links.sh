#!/usr/bin/env bash
# glacier wrote Windows paths ("D:\rang\outputs\...") into setup.json files; on Linux such a
# string is one relative file name, so link each one (in the cwd $R) to the forward-slash path.
. "$(dirname "$0")/env.sh"
cd $R
grep -rhoE '"(subms|catalogue)": "D:[^"]*"' "$W" --include=setup.json | sed -E 's/^"[a-z]+": "//; s/"$//' | sort -u | while read -r p; do
  w=$(printf '%s' "$p" | sed 's/\\\\/\\/g')          # JSON-escaped -> literal backslashes
  fwd=$(printf '%s' "$w" | tr '\\' '/')
  [ -e "$fwd" ] || { echo "missing target $fwd"; continue; }
  [ -L "$w" ] || ln -s "$R/$fwd" "$w"
  echo "link: $w -> $fwd"
done
