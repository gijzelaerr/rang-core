# SPDX-License-Identifier: MIT
"""The pinpoint side of research/pinpoint-dd.md (frozen at cdc18ecf). Runs in
WSL in pinpoint's own scratch venv (pinpoint ea38297c; not a snelkat dependency):

    pp_wsl.py fit PREFIX REGIONS OUTDIR [TYPES_JSON]   # section 3's fit and type rule
    pp_wsl.py mask MODEL_FITS REGIONS OUT_FITS JSON    # zero the regions in M12
    pp_wsl.py variants FIT_YAML GEOM_FITS CATSEL OUTDIR  # P, Ps (snapped), Pk (pins kept)
    pp_wsl.py export MS OUTDIR COL [COL ...]           # columns' XX as .npy (XX == YY checked)
    pp_wsl.py compare A_YAML B_YAML PIXEL_ARCSEC JSON  # K3's numbers
"""

import copy
import json
import sys
from pathlib import Path

import numpy as np

REF_FREQ = 1043.15e6  # section 6: fluxes at the subset's centre
GAUSS_SIGMA, GAUSS_BEAM = 3.0, 0.25  # section 3's type rule


def _regions(path):
    from pinpoint.regions import load_regions

    src, exc = load_regions(path)
    if exc:
        raise SystemExit("section 3 has no exclusion regions")
    return src


def _fit_one(images, reg, kind):
    from pinpoint.fitting import FitOptions, fit_region

    r = copy.copy(reg)
    r.components = [kind]
    opts = FitOptions(spectral_kind="logpol", nterms=2, per_band_positions=True)
    return fit_region(images, r, (), opts)


def _record(res, beam_maj_as):
    from pinpoint.constants import ARCSEC

    comps = []
    for c in res.components:
        comps.append({
            "type": c.type, "ra_deg": np.rad2deg(c.ra), "dec_deg": np.rad2deg(c.dec),
            "ra_err_arcsec": c.de_err_arcsec, "dec_err_arcsec": c.dn_err_arcsec,
            "maj_arcsec": c.maj / ARCSEC, "min_arcsec": c.min / ARCSEC, "pa_deg": np.rad2deg(c.pa),
            "shape_err": list(c.shape_err), "band_flux": c.band_flux.tolist(),
            "band_flux_err": c.band_flux_err.tolist(), "coeffs": list(c.spectral.spectrum.coeffs),
            "ref_freq": c.spectral.spectrum.ref_freq,
            "flux_ref": float(c.spectral.spectrum(REF_FREQ)),
            "band_offsets_arcsec": None if c.band_offsets_arcsec is None else c.band_offsets_arcsec.tolist(),
            "band_offsets_err": None if c.band_offsets_err is None else c.band_offsets_err.tolist(),
        })  # fmt: skip
    return {"name": res.name, "column": res.column, "chi2_red": res.chi2_red, "npix": res.npix,
            "error_scale": res.error_scale, "skipped": res.skipped_bands,
            "beam_maj_arcsec": beam_maj_as, "components": comps}  # fmt: skip


def fit(prefix, regions, outdir, types_json=None):
    """Section 3: gauss first, point if the size is not significant; with
    TYPES_JSON (K3's refit) the recorded types are used as they are."""
    from pinpoint.constants import ARCSEC
    from pinpoint.images import load_subband_images
    from pinpoint.report import plot_result
    from pinpoint.skymodel import SkyModel

    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    images = load_subband_images(prefix)
    beam = float(np.mean([im.beam[0] for im in images]) / ARCSEC)
    fixed = json.loads(Path(types_json).read_text()) if types_json else None
    srcs, recs = [], []
    for reg in _regions(regions):
        if fixed is not None:
            kind = fixed[reg.name]
            res = _fit_one(images, reg, kind)
            rule = {"fixed_from": str(types_json)}
        else:
            res = _fit_one(images, reg, "gauss")
            c = res.components[0]
            maj, err = c.maj / ARCSEC, c.shape_err[0]
            keep = bool(
                np.isfinite(err)
                and maj >= GAUSS_SIGMA * err
                and maj >= GAUSS_BEAM * beam
            )
            rule = {"gauss_maj_arcsec": maj, "gauss_maj_err": err, "beam_maj_arcsec": beam,
                    "gauss_chi2_red": res.chi2_red, "kept_gauss": keep}  # fmt: skip
            kind = "gauss" if keep else "point"
            if not keep:
                res = _fit_one(images, reg, "point")
        rec = _record(res, beam)
        rec["rule"] = rule
        recs.append(rec)
        try:
            plot_result(res, str(out / "plots"))
        except Exception as e:  # noqa: BLE001  (plots are diagnostics only)
            rec["plot_error"] = repr(e)
        srcs.append(res.to_source())
    SkyModel(srcs, {"images": prefix, "regions": regions}).save(str(out / "fit.yaml"))
    types = {r["name"]: r["components"][0]["type"] for r in recs}
    (out / "types.json").write_text(json.dumps(types, indent=1))
    (out / "fit.json").write_text(json.dumps({"images": [im.path for im in images],
                                              "noise": [im.noise for im in images],
                                              "freqs": [im.freq for im in images],
                                              "beams": [list(im.beam) for im in images],
                                              "regions": recs}, indent=1, default=float))  # fmt: skip
    print(json.dumps(types))


def mask(model_fits, regions, out_fits, out_json):
    import shutil

    from astropy.io import fits
    from pinpoint.images import AstropyGeometry
    from pinpoint.masking import zero_regions_inplace

    shutil.copyfile(model_fits, out_fits)
    rec = {}
    with fits.open(out_fits, mode="update", memmap=False) as hdul:
        geom = AstropyGeometry(hdul[0].header)
        for reg in _regions(regions):
            nz, removed = zero_regions_inplace(hdul[0].data, geom, [reg])
            rec[reg.name] = {"pixels_zeroed": nz, "flux_removed": removed}
        hdul.flush()
    Path(out_json).write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


def variants(fit_yaml, geom_fits, catsel, outdir):
    """P (as fitted), Ps (every component to its nearest pixel centre) and Pk
    (each pin region's flux at 1043.15 MHz scaled to the catalogue's S_app)."""
    from astropy.io import fits
    from pinpoint.images import AstropyGeometry
    from pinpoint.skymodel import SkyModel

    out = Path(outdir)
    m = SkyModel.load(fit_yaml)
    geom = AstropyGeometry(fits.getheader(geom_fits))
    sel = json.loads(Path(catsel).read_text())
    pins = {d["id"]: d["s_app"] for d in sel["directions"][1:]}
    rec = {"snap": {}, "pins_kept": {}}
    ps = copy.deepcopy(m)
    for c in ps.components():
        x, y = geom.world2pix(c.ra, c.dec)
        ra, dec = geom.pix2world(np.round(x), np.round(y))
        rec["snap"][c.name] = {"x": float(x), "y": float(y), "dx": float(np.round(x) - x),
                               "dy": float(np.round(y) - y)}  # fmt: skip
        c.ra, c.dec = float(ra), float(dec)
    pk = copy.deepcopy(m)
    for s in pk.sources:
        if s.name not in pins:
            continue
        tot = sum(float(c.spectrum(REF_FREQ)) for c in s.components)
        k = pins[s.name] / tot
        for c in s.components:
            c.spectrum.coeffs[0] *= k
        rec["pins_kept"][s.name] = {"fitted": tot, "s_app": pins[s.name], "scale": k}
    pc = copy.deepcopy(m)  # amendment A2: the compact pin sources only (d2, d3)
    pc.sources = [s for s in pc.sources if s.column != "MODEL_D1"]
    pcs = copy.deepcopy(ps)  # amendment A3: Pc's snapped control
    pcs.sources = [s for s in pcs.sources if s.column != "MODEL_D1"]
    for name, mod in (("P", m), ("Ps", ps), ("Pk", pk), ("Pc", pc), ("Pcs", pcs)):
        mod.save(str(out / f"{name}.yaml"))
        cols = copy.deepcopy(mod)
        for s in cols.sources:
            s.column = f"PP{name.upper()}_{s.column.split('_')[-1]}"
        cols.save(str(out / f"{name}-cols.yaml"))
    (out / "variants.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


def split(fit_yaml, outdir):
    """Amendment A3: one model and one region per source; the region's radius
    is at least the fitted FWHM major axis (and at least 18 arcsec)."""
    from pinpoint.constants import ARCSEC
    from pinpoint.skymodel import SkyModel

    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    m = SkyModel.load(fit_yaml)
    rec = []
    for i, s in enumerate(m.sources):
        one = SkyModel([copy.deepcopy(s)], m.meta)
        one.save(str(out / f"src{i}.yaml"))
        c = s.components[0]
        rad = max(18.0, c.maj / ARCSEC)
        (out / f"src{i}.reg").write_text(
            "fk5\n"
            f'circle({np.rad2deg(c.ra):.9f},{np.rad2deg(c.dec):.9f},{rad:.3f}") '
            f"# text={{{c.type} col={s.column} name={s.name}}}\n"
        )
        rec.append({"i": i, "name": s.name, "type": c.type, "radius_arcsec": rad})
    (out / "split.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


def export(ms, outdir, cols):
    import casacore.tables as pt

    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    t = pt.table(ms, ack=False)
    np.save(out / "uvw.npy", t.getcol("UVW"))
    rec = {}
    for col in cols:
        v = t.getcol(col)
        rec[col] = {"xx_equals_yy": bool(np.array_equal(v[..., 0], v[..., -1])),
                    "shape": list(v.shape), "max_abs": float(np.abs(v[..., 0]).max())}  # fmt: skip
        np.save(out / f"{col}.npy", np.ascontiguousarray(v[..., 0]))
        del v
    t.close()
    (out / "export.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


def compare(a_yaml, b_yaml, pixel_arcsec, out_json):
    """K3: pinpoint's compare, plus offsets in pixels."""
    from pinpoint.compare import compare_models, format_comparison
    from pinpoint.skymodel import SkyModel

    rows = compare_models(SkyModel.load(a_yaml), SkyModel.load(b_yaml))
    pix = float(pixel_arcsec)
    for r in rows:
        r["dRA_px"] = r["dRA_mas"] / 1e3 / pix
        r["dDec_px"] = r["dDec_mas"] / 1e3 / pix
    Path(out_json).write_text(json.dumps(rows, indent=1))
    print(format_comparison(rows))


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    cmds = {
        "fit": fit,
        "mask": mask,
        "variants": variants,
        "compare": compare,
        "split": split,
    }
    if a and a[0] == "export":
        export(a[1], a[2], a[3:])
    elif a and a[0] in cmds:
        cmds[a[0]](*a[1:])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
