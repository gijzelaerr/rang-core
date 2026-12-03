# SPDX-License-Identifier: MIT
"""S-band gate: download the held-out scans' MVF chunks again (research/sband-gate.md,
section 2 and the run log's "Held-out source missing").

    python sg_refetch.py list   DEST CBID SCAN [SCAN ...]
    python sg_refetch.py fetch  DEST CBID SCAN [SCAN ...] --links LINKFILE
    python sg_refetch.py verify DEST CBID

uhf-s-fetch's `uhfs_fetch.py` does the download, unchanged. This wrapper adds:
- `list`: the selection from the local RDB alone (no token, no network), each
  chunk name looked up in the manifest of the first fetch on nash (2026-11-26/27,
  DEST/nash-manifests/<cbid>-chunks-sha256.txt, with its fetch.json);
- `fetch`: 4 connections and --max-mbps at most (40). The run ends at once (no retry) on
  401, 403 or a redirect (exit 4: the link needs the owner), and on a 404 for a
  chunk the first fetch had (exit 5: the data may be archived). Each response's
  Content-Length and ETag go to <cbid>-receipts/store-sizes.jsonl (no URL);
- `verify`: every selected file is read as bytes for its size and SHA-256 and
  compared with the store's Content-Length and with the first fetch's SHA-256;
  writes manifest.txt (`sha256  bytes  bucket/name`) and verify.json.
No chunk is ever decoded. On Windows run it with the working directory on DEST's
drive: katdal cannot open a file URL with a drive letter, so it gets a path
without one.
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "uhf-s-fetch" / "scripts"))
import uhfs_fetch

MIN_FREE_GB = 610  # D: keeps 150 GB, F8 needs 400, and this download is about 52
WORKERS = "4"


def first_fetch(dest, cbid):
    lines = (dest / "nash-manifests" / f"{cbid}-chunks-sha256.txt").read_text()
    sha = dict(reversed(ln.split("  ", 1)) for ln in lines.splitlines() if ln)
    info = json.loads((dest / "nash-manifests" / f"{cbid}-fetch.json").read_text())
    return sha, info


def check_rdb(dest, cbid, info):
    rdb = dest / cbid / info["rdb"]
    if uhfs_fetch.sha256_file(rdb) != info["rdb_sha256"]:
        raise SystemExit("the RDB differs from the first fetch's")
    return rdb


def listing(dest, cbid, scans):
    import katdal

    sha, info = first_fetch(dest, cbid)
    rdb = check_rdb(dest, cbid, info)
    d = katdal.open("/" + rdb.relative_to(rdb.anchor).as_posix())
    names = uhfs_fetch.mvf_download_module().chunk_names
    chunks, rows = set(), []
    for scan in scans:
        d.select()
        d.select(scans=[scan])
        state = [s for _, s, _ in d.scans()]
        d.select()
        d.select(scans=[scan])
        new = {
            f"{b}/{f}" for b, fs in names(d.source.data, d.vis.keep).items() for f in fs
        }
        chunks |= new
        rows.append(
            {
                "scan": scan,
                "state": state,
                "dumps": int(d.shape[0]),
                "targets": [d.catalogue.targets[i].name for i in d.target_indices],
                "chunks": len(new),
            }
        )
    lost = sorted(chunks & set(info["lost"]))
    unknown = sorted(chunks - set(sha) - set(info["lost"]))
    out = {
        "cbid": cbid,
        "katdal": katdal.__version__,
        "scans": rows,
        "chunks": len(chunks),
        "in_first_fetch": len(chunks & set(sha)),
        "lost_in_first_fetch": lost,
        "unknown": unknown,
    }
    rec = dest / f"{cbid}-receipts"
    rec.mkdir(exist_ok=True)
    (rec / "selection.json").write_text(json.dumps(out, indent=1) + "\n")
    (rec / "selected-chunks.txt").write_text("\n".join(sorted(chunks)) + "\n")
    print(json.dumps(out, indent=1))
    return 1 if unknown else 0


def fetch(dest, cbid, scans, links, max_mbps):
    import katdal

    if shutil.disk_usage(dest).free < MIN_FREE_GB * 1e9 and not any(
        dest.glob("*-sdp-l0")
    ):
        raise SystemExit(f"under {MIN_FREE_GB} GB free")
    known, info = first_fetch(dest, cbid)
    check_rdb(dest, cbid, info)
    sizes = dest / f"{cbid}-receipts" / "store-sizes.jsonl"
    lock = threading.Lock()

    def stop(code, why):
        print(f"STOP {code}: {why}", flush=True)
        os._exit(code)

    class Session(uhfs_fetch.requests.Session):
        def get(self, url, **kw):
            r = super().get(url, allow_redirects=False, **kw)
            name = urlparse(url).path.lstrip("/")
            if r.status_code in (401, 403) or 300 <= r.status_code < 400:
                stop(4, f"HTTP {r.status_code} on {name}")
            if r.status_code == 404 and name in known:
                stop(5, f"HTTP 404 on {name}, which the first fetch had")
            if r.status_code == 200:
                rec = {
                    "chunk": name,
                    "bytes": int(r.headers.get("Content-Length", -1)),
                    "etag": r.headers.get("ETag", "").strip('"'),
                }
                with lock, open(sizes, "a") as f:
                    f.write(json.dumps(rec) + "\n")
            return r

    uhfs_fetch.requests.Session = Session
    real_open = katdal.open

    def drive_less(url, **kw):
        drive = dest.resolve().drive
        if drive:
            head, _, query = url.partition("?")
            head = head.replace("\\", "/").replace(f"/{drive}/", "/", 1)
            url = f"{head}?{query}"
        return real_open(url, **kw)

    katdal.open = drive_less
    return uhfs_fetch.main(
        [str(links), str(dest), "--cbid", cbid, "--scans", *map(str, scans)]
        + ["--workers", WORKERS, "--max-mbps", str(max_mbps)]
    )


def verify(dest, cbid):
    known, info = first_fetch(dest, cbid)
    check_rdb(dest, cbid, info)
    rec = dest / f"{cbid}-receipts"
    store = {}
    for ln in (rec / "store-sizes.jsonl").read_text().splitlines():
        r = json.loads(ln)
        store[r["chunk"]] = r
    out, bad, missing, total, md5_ok, md5_n = [], [], [], 0, 0, 0
    for name in (rec / "selected-chunks.txt").read_text().split():
        p = dest / name
        if not p.exists():
            missing.append(name)
            continue
        h, m, n = hashlib.sha256(), hashlib.md5(usedforsecurity=False), 0
        with open(p, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
                m.update(block)
                n += len(block)
        s = store.get(name, {})
        if len(s.get("etag", "")) == 32:  # a plain (not multipart) object's MD5
            md5_n += 1
            md5_ok += m.hexdigest() == s["etag"]
        if n != s.get("bytes") or h.hexdigest() != known.get(name):
            bad.append(name)
        total += n
        out.append(f"{h.hexdigest()}  {n}  {name}")
    text = "\n".join(out) + "\n"
    (rec / "manifest.txt").write_bytes(text.encode())
    res = {
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cbid": cbid,
        "files": len(out),
        "bytes": total,
        "size_or_sha256_differs": bad,
        "missing": missing,
        "missing_also_lost_in_first_fetch": sorted(set(missing) & set(info["lost"])),
        "etag_is_md5": md5_n,
        "etag_md5_equal": md5_ok,
        "manifest_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "rdb_sha256": info["rdb_sha256"],
    }
    (rec / "verify.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
    return int(bool(bad or set(missing) - set(info["lost"]) or md5_ok != md5_n))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=["list", "fetch", "verify"])
    p.add_argument("dest", type=Path)
    p.add_argument("cbid")
    p.add_argument("scans", type=int, nargs="*")
    p.add_argument("--links", type=Path)
    p.add_argument("--max-mbps", type=float, default=40.0)
    a = p.parse_args()
    dest = a.dest.resolve()
    if a.what == "list":
        return listing(dest, a.cbid, a.scans)
    if a.what == "fetch":
        return fetch(dest, a.cbid, a.scans, a.links, a.max_mbps)
    return verify(dest, a.cbid)


if __name__ == "__main__":
    sys.exit(main())
