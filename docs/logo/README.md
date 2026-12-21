# snelkat logo

The mark is an interferogram: a round aperture filled with fringe bands that
fade toward the rim, and one point, the source the interferometer recovers.
The wordmark reads `snelkat`, a fringe, `core`: its hyphen is a single fringe.

Colours: ink `#10131a`, white, amber `#e8a33d`. Nothing else.

| File | Use |
| --- | --- |
| `logo.svg` | the mark, 512 px, for pages and large placements |
| `icon.svg` | coarser fringes for app icons and avatars, 16 to 256 px |
| `icon-mono.svg` | monochrome icon for favicons and print |
| `wordmark.svg`, `wordmark-on-dark.svg` | the name alone |
| `lockup.svg`, `lockup-on-dark.svg` | mark plus name, for the README and the docs header |

The wordmark uses Inter (fallbacks Helvetica Neue, Segoe UI, Arial); convert
to outlines before placing it where fonts cannot be relied on.

PNG and ICO renders of the text-free marks are committed beside them:
`logo-{128,256,512}.png`, `icon-{16,32,48,64,128,180,256}.png`,
`icon-mono-{16,32,48}.png` and `favicon.ico` (16, 32, 48 and 64 px, from
`icon.svg`). `python docs/logo/render.py` remakes them with resvg-py and
Pillow (public PyPI, no system libraries; task D1). The wordmark and lockups
are not rasterised, because a renderer without Inter substitutes another font
silently; the documentation site uses those SVGs directly.
