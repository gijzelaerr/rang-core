# SPDX-License-Identifier: MIT
"""Write a redirect copy of a built Sphinx site.

The documentation moved from https://pythonic.nl/snelkat/ to
https://snelkat.github.io/docs/ (2026-12-21). The old address is the
GitHub Pages site of this repository; docs.yml deploys this tree there so
every old page sends its reader to the same page at the new address.

    python tools/docs_redirects.py docs/_build/html OUT https://snelkat.github.io/docs/

For each HTML file under the built site, OUT gets a file at the same
relative path with a canonical link, a meta refresh and a plain link.
Other files (images, notebooks, CSS) are not copied.
"""

from __future__ import annotations

import argparse
import html
from pathlib import Path

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Moved: snelkat documentation</title>
<link rel="canonical" href="{url}">
<meta http-equiv="refresh" content="0; url={url}">
<meta name="robots" content="noindex">
</head>
<body>
<p>The snelkat documentation has moved to <a href="{url}">{url}</a>.</p>
</body>
</html>
"""


def write_redirects(src: Path, out: Path, base: str) -> int:
    if not base.endswith("/"):
        base += "/"
    count = 0
    for page in sorted(src.rglob("*.html")):
        rel = page.relative_to(src).as_posix()
        target = base + ("" if rel == "index.html" else rel)
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(PAGE.format(url=html.escape(target, quote=True)), encoding="utf-8")
        count += 1
    # Directory URLs such as /interferometer/ resolve to their index.html above.
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("src", type=Path, help="the built Sphinx site")
    parser.add_argument("out", type=Path, help="where to write the redirect tree")
    parser.add_argument("base", help="the new address of the site, ending in /")
    args = parser.parse_args()
    if not (args.src / "index.html").is_file():
        raise SystemExit(f"{args.src} has no index.html: build the site first")
    n = write_redirects(args.src, args.out, args.base)
    print(f"{n} redirect pages in {args.out}")


if __name__ == "__main__":
    main()
