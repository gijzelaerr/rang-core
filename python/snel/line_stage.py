# SPDX-License-Identifier: MIT
"""The line stage of `snel run` (issue #218): CARACal 1.2.2's line
worker in snelkat's own steps (research/spectral-line-scope.md section 2a,
research/l1-line-gate.md). `run.stages` runs it only when listed.

In order, on the run's MS and then on the regridded one:

1. `transfer_model` (L4): model images predicted into MODEL_DATA at the
   native channels, when `line.transfer_model.name` is set;
2. `subtract_model` (L5): CORRECTED_DATA -= MODEL_DATA (skipped when the
   column already records a subtraction, so a rerun does not subtract
   twice);
3. `uvlin` (L7): a uv polynomial continuum per row and correlation
   (skipped when already recorded);
4. `doppler` (L6): a new MS `<run>/line/<ms name>.mst` in the frame, on
   CARACal's common grid (`changrid: auto`) or an explicit one;
5. `cube` (L8, L9, L10): gemclean channel by channel in batches into
   `<run>/line/cube_<j>/`, assembled into `<line_name>_<j>.image.fits`;
   the first run with gemclean's auto-mask, each later one with a
   smooth+clip mask of the previous cube, until the cube's rms fell by
   `mask_converge` or less (CARACal's wscl_sofia loop);
6. `imcontsub` (L12) and `qa` (L13) on the last cube.

`from_caracal` maps a CARACal line section onto the `line` keys, or
refuses it by CARACal key name; `snel line caracal FILE` prints both.
"""

import hashlib
import json
from pathlib import Path

import numpy as np


class LineStageError(Exception):
    pass


def _image_data_column(ms):
    """`CORRECTED_DATA` when `ms` has it, else `DATA`, matching `gemclean`'s
    own default (`core/src/gemclean/cli.rs`) and CARACal 1.2.2's line worker."""
    from . import core_ms

    with core_ms.open_table(ms) as t:
        if "CORRECTED_DATA" not in t.columns:
            core_ms.check_fallback(t, "CORRECTED_DATA")
        return "CORRECTED_DATA" if "CORRECTED_DATA" in t.columns else "DATA"


def gemclean_args(cube, field_id, data_column=None):
    """The gemclean options of `line.cube` (everything but the channels,
    name and mask, which `line_image.run` sets)."""
    nx, ny = cube["npix"]
    args = [
        "-size", nx, ny,
        "-scale", f"{cube['cell']}asec",
        "-padding", cube["padding"],
        "-niter", cube["niter"],
        "-gain", cube["gain"],
        "-mgain", cube["mgain"],
        "-auto-threshold", cube["auto_threshold"],
        "-pol", "I",
        "-field", field_id,
        "-no-update-model-required",
    ]  # fmt: skip
    if data_column is not None:
        args += ["-data-column", data_column]
    if cube["weight"] == "briggs":
        args += ["-weight", "briggs", cube["robust"]]
    else:
        args += ["-weight", cube["weight"]]
    if cube["taper"] > 0:
        args += ["-taper-gaussian", f"{cube['taper']}asec"]
    if cube["multiscale"]:
        args += ["-multiscale", "-multiscale-scale-bias", cube["multiscale_bias"]]
        if cube["multiscale_scales"]:
            args += [
                "-multiscale-scales",
                ",".join(str(int(s)) for s in cube["multiscale_scales"]),
            ]
    return [str(a) for a in args] + [str(a) for a in cube["extra_args"]]


_FITS_RAW_DTYPES = {8: ">u1", 16: ">i2", 32: ">i4", 64: ">i8", -32: ">f4", -64: ">f8"}
_RMS_LEAF_ELEMS = 1 << 20  # 8 MiB float64 leaves (>= 128, divisible by 8)


def _iter_fits_chunks(path, step_elems=1 << 20):
    """Return `(total_elems, make_iter)` yielding flat 1-D chunks of up to
    `step_elems` voxels from the primary HDU of `path`."""
    from astropy.io import fits

    with open(path, "rb") as fh:
        h = fits.Header.fromfile(fh)
        offset = fh.tell()
    bitpix = int(h.get("BITPIX", 0))
    naxis = int(h.get("NAXIS", 0))
    if (
        bitpix not in _FITS_RAW_DTYPES
        or h.get("BSCALE", 1) != 1
        or h.get("BZERO", 0) != 0
    ):
        with fits.open(path, memmap=False) as hdul:
            arr = np.asarray(hdul[0].data).ravel()

        def make_fallback():
            for lo in range(0, arr.size, step_elems):
                yield arr[lo : lo + step_elems]

        return int(arr.size), make_fallback
    total = 1 if naxis > 0 else 0
    for ax in range(1, naxis + 1):
        total *= int(h[f"NAXIS{ax}"])
    dt = np.dtype(_FITS_RAW_DTYPES[bitpix])

    def make_iter():
        with open(path, "rb") as fh:
            fh.seek(offset)
            rem = total
            while rem > 0:
                take = min(rem, step_elems)
                raw = fh.read(take * dt.itemsize)
                yield np.frombuffer(raw, dtype=dt)
                rem -= take

    return total, make_iter


def _count_kept(make_data, make_mask):
    """Count finite (and unmasked) voxels without float64 promotion."""
    total = 0
    it_d = make_data()
    it_m = make_mask() if make_mask is not None else None
    try:
        if it_m is None:
            for d in it_d:
                total += int(np.count_nonzero(np.isfinite(d)))
        else:
            for d, m in zip(it_d, it_m):
                total += int(np.count_nonzero((m == 0) & np.isfinite(d)))
    finally:
        it_d.close()
        if it_m is not None:
            it_m.close()
    return total


def _iter_kept_squares(make_data, make_mask):
    """Yield 1-D float64 arrays of `x**2` for finite (and unmasked) voxels,
    always closing underlying file iterators on exit."""
    it_d = make_data()
    it_m = make_mask() if make_mask is not None else None
    try:
        if it_m is None:
            for d in it_d:
                keep = np.isfinite(d)
                if keep.all():
                    v = np.array(d, dtype=np.float64, copy=True)
                    np.square(v, out=v)
                    yield v
                elif keep.any():
                    v = np.asarray(d[keep], dtype=np.float64)
                    np.square(v, out=v)
                    yield v
        else:
            for d, m in zip(it_d, it_m):
                keep = (m == 0) & np.isfinite(d)
                if keep.all():
                    v = np.array(d, dtype=np.float64, copy=True)
                    np.square(v, out=v)
                    yield v
                elif keep.any():
                    v = np.asarray(d[keep], dtype=np.float64)
                    np.square(v, out=v)
                    yield v
    finally:
        it_d.close()
        if it_m is not None:
            it_m.close()


def cube_rms(path, mask=None):
    """sqrt(mean x²) over the finite voxels of the FITS cube `path`
    (outside `mask`, a cube of the same shape, when given), streamed in
    bounded memory while matching NumPy's float64 pairwise-sum tree bit for
    bit."""
    step = 1 << 20
    n_data, make_data = _iter_fits_chunks(path, step)
    make_mask = None
    if mask is not None:
        n_mask, make_mask = _iter_fits_chunks(mask, step)
        if n_mask != n_data:
            raise ValueError(
                f"cannot reshape array of size {n_mask} into cube of size {n_data}"
            )
    if n_data == 0:
        return float("nan")

    # Small cubes (`n_data <= _RMS_LEAF_ELEMS`) always fit in a single leaf pass.
    if n_data <= _RMS_LEAF_ELEMS:
        parts = list(_iter_kept_squares(make_data, make_mask))
        if not parts:
            return float("nan")
        flat = parts[0] if len(parts) == 1 else np.concatenate(parts)
        return float(np.sqrt(flat.mean()))

    n_kept = _count_kept(make_data, make_mask)
    if n_kept == 0:
        return float("nan")

    stream = _iter_kept_squares(make_data, make_mask)
    leaf_buf = np.empty(min(n_kept, _RMS_LEAF_ELEMS), np.float64)
    stash = [np.empty(0, np.float64), 0]  # [current chunk, offset]

    def pull(m):
        cur, off = stash
        avail = cur.size - off
        if avail >= m:
            stash[1] = off + m
            return cur[off : off + m]
        out = leaf_buf[:m]
        pos = 0
        while pos < m:
            cur, off = stash
            avail = cur.size - off
            if avail == 0:
                cur = next(stream)
                off = 0
                avail = cur.size
            take = min(m - pos, avail)
            out[pos : pos + take] = cur[off : off + take]
            pos += take
            stash[0], stash[1] = cur, off + take
        return out

    def pairwise_tree(n):
        if n <= _RMS_LEAF_ELEMS:
            return float(pull(n).sum())
        mid = (n // 2) - ((n // 2) % 8)
        return pairwise_tree(mid) + pairwise_tree(n - mid)

    try:
        return float(np.sqrt(pairwise_tree(n_kept) / n_kept))
    finally:
        stream.close()


def _channels(cube, nchan):
    first = int(cube["firstchan"])
    count = int(cube["nchans"]) or nchan - first
    if not 0 <= first < nchan or first + count > nchan or count < 1:
        raise LineStageError(
            f"line.cube: channels {first}~{first + count - 1}; the MS has 0~{nchan - 1}"
        )
    return first, first + count


def _transfer_signature(name, field, tm, core_pipeline):
    from . import core_model

    paths = core_model.model_paths(name, tm["channels_out"])
    payload = {
        "name": str(name),
        "field": int(field),
        "channels_out": int(tm["channels_out"]),
        "spectral_pol": tm["spectral_pol"],
        "files": [[Path(p).name, core_pipeline._input_digest(Path(p))] for p in paths],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _check_recorded_subtractions(ms, cfg, tm_sig, line):
    sub_state = line.subtraction_state(ms, keyword=line.KEYWORD)
    fit_state = line.subtraction_state(ms, keyword=line.CONTSUB_KEYWORD)
    if sub_state is not None and sub_state.get("state") == "subtracted":
        if not cfg["subtract_model"]:
            raise LineStageError(
                f"CORRECTED_DATA already has {sub_state.get('model', 'MODEL_DATA')} "
                f"subtracted ({line.KEYWORD}), so line.subtract_model: false cannot "
                "run on it; add it back with snel line subtract --add or "
                "regenerate CORRECTED_DATA (snel apply)"
            )
        if sub_state.get("transfer", "") != tm_sig:
            raise LineStageError(
                f"CORRECTED_DATA already has a different transfer_model subtracted "
                f"({line.KEYWORD}); add the previous model back with snel line "
                "subtract --add or regenerate CORRECTED_DATA (snel apply)"
            )
    if fit_state is not None and fit_state.get("state") == "subtracted":
        uvlin = cfg["uvlin"]
        if not uvlin["enable"]:
            raise LineStageError(
                f"CORRECTED_DATA already has a uv continuum fit subtracted "
                f"({line.CONTSUB_KEYWORD}), so line.uvlin.enable: false cannot run on "
                "it; regenerate CORRECTED_DATA (snel apply) first"
            )
        want = {
            "order": int(uvlin["fitorder"]),
            "fitspw": str(uvlin["fitspw"] or ""),
            "exclude": "",
        }
        if {k: fit_state.get(k) for k in want} != want:
            raise LineStageError(
                f"CORRECTED_DATA already has {line.CONTSUB_KEYWORD} (order "
                f"{fit_state.get('order')}, fitspw {fit_state.get('fitspw')!r}), "
                f"which differs from line.uvlin (fitorder {want['order']}, fitspw "
                f"{want['fitspw']!r}); regenerate CORRECTED_DATA (snel apply) "
                "before rerunning line"
            )
    return sub_state, fit_state


def stage_line(ctx):
    from . import (
        core_pipeline,
        line,
        line_cube,
        line_image,
        line_mask,
        line_regrid,
        line_transfer,
    )

    config, ms, run = ctx["config"], Path(ctx["ms"]), ctx["run"]
    log = ctx.get("log") or print
    cfg = config["line"]
    fields = core_pipeline.resolve_fields(
        cfg["field"], config, ctx["info"], "line.field"
    )
    if len(fields) != 1:
        raise core_pipeline.StageFailed(
            f"line.field: one field, not {len(fields)} ({fields})"
        )
    field = int(fields[0])
    try:
        rest_hz, kind = line_regrid._quantity(cfg["restfreq"])
    except line_regrid.RegridError as exc:
        raise core_pipeline.StageFailed(f"line.restfreq: {exc}") from None
    if kind != "freq":
        raise core_pipeline.StageFailed("line.restfreq: a frequency, such as 1.42GHz")
    summary = {"field_id": field, "steps": []}

    def step(name, record):
        summary["steps"].append(name)
        summary[name] = record
        log(f"snel: line: {name} done")

    try:
        tm = cfg["transfer_model"]
        tm_name = (
            core_pipeline._resolve_path(tm["name"], ctx["config_path"])
            if tm["name"]
            else None
        )
        tm_sig = (
            _transfer_signature(tm_name, field, tm, core_pipeline)
            if tm_name is not None
            else ""
        )
        sub_state, fit_state = _check_recorded_subtractions(ms, cfg, tm_sig, line)
        out_dir = run.stage_dir("line", fresh=True)
        dop = cfg["doppler"]
        uvlin = cfg["uvlin"]
        if not dop["one_pass"] and fit_state is None:
            restored = core_pipeline.restore_before(ms, ctx["entry"])
            if restored:
                summary["restored_before"] = restored
        if tm_name is not None:
            if (
                not dop["one_pass"]
                and sub_state is not None
                and sub_state.get("state") == "subtracted"
            ):
                step("transfer_model", {"skipped": "already subtracted"})
            else:
                step(
                    "transfer_model",
                    line_transfer.transfer(
                        ms,
                        tm_name,
                        field,
                        channels_out=tm["channels_out"],
                        spectral_pol=tm["spectral_pol"],
                    ),
                )
        prepare = None
        if dop["one_pass"]:
            if not dop["enable"]:
                raise LineStageError(
                    "line.doppler.one_pass needs line.doppler.enable: the "
                    "subtractions are done as the regrid reads the MS"
                )
            # Issue #221: L5 and L7 as the regrid reads each chunk; only the
            # regridded MS is written and the input MS is left as it is.
            prepare, done = line.one_pass(
                ms,
                subtract=cfg["subtract_model"],
                uvlin=(
                    {"fitspw": uvlin["fitspw"], "order": uvlin["fitorder"]}
                    if uvlin["enable"]
                    else None
                ),
            )
            for name, record in done.items():
                step(name, record)
        elif cfg["subtract_model"]:
            if sub_state is not None and sub_state.get("state") == "subtracted":
                step("subtract_model", {"skipped": "already subtracted"})
            else:
                meta = {"transfer": tm_sig} if tm_sig else None
                step("subtract_model", line.subtract_model(ms, meta=meta))
        if uvlin["enable"] and prepare is None:
            if fit_state is not None and fit_state.get("state") == "subtracted":
                step("uvlin", {"skipped": "already subtracted"})
            else:
                version = (
                    ctx["entry"].get("flag_version") if fit_state is not None else None
                ) or core_pipeline.stage_version(ctx, "line")
                step(
                    "uvlin",
                    line.uv_contsub(
                        ms,
                        fitspw=uvlin["fitspw"] or None,
                        order=uvlin["fitorder"],
                        flag_backup=version,
                    ),
                )
        image_ms = ms
        if dop["enable"]:
            frame = dop["frame"].upper()
            if dop["changrid"] == "auto":
                nchan, start, width = line_regrid.common_grid(ms, frame, [field])
            else:
                parts = [p.strip() for p in dop["changrid"].split(",")]
                if len(parts) != 3:
                    raise LineStageError(
                        "line.doppler.changrid: auto or 'nchan,start,width'"
                    )
                nchan, start, width = parts
            image_ms = out_dir / (ms.name + ".mst")
            step(
                "doppler",
                line_regrid.regrid(
                    ms,
                    image_ms,
                    frame=frame,
                    nchan=nchan,
                    start=start,
                    width=width,
                    restfreq_hz=rest_hz,
                    interpolation=dop["interpolation"],
                    overwrite=True,
                    prepare=prepare,
                ),
            )
        cube = cfg["cube"]
        if cube["enable"]:
            step(
                "cube",
                _cube_loop(
                    image_ms,
                    field,
                    cfg,
                    rest_hz,
                    out_dir,
                    log,
                    line_cube,
                    line_image,
                    line_mask,
                ),
            )
            final = Path(summary["cube"]["final"])
            if cfg["imcontsub"]["enable"]:
                from . import line_imcontsub

                ic = cfg["imcontsub"]
                mask = summary["cube"].get("final_mask")
                done = line_imcontsub.subtract(
                    final,
                    mask=mask,
                    order=ic["order"],
                    segments_kms=ic["segments"],
                    fit_tol=ic["fit_tol"],
                    overwrite=True,
                    blank_noise=ic["blank_noise"],
                )
                step("imcontsub", done)
                for warning in line_imcontsub.warnings(done):
                    log(f"snel: {warning}")
            if cfg["qa"]:
                from . import line_qa

                out = final.with_name(final.stem + "-qa.json")
                record = line_qa.write(final, out, image_ms, field=field)
                step("qa", {"path": str(out), **record["summary"]})
    except (
        LineStageError,
        line.LineError,
        line_regrid.RegridError,
        line_image.LineImageError,
        line_mask.MaskError,
        line_transfer.TransferError,
    ) as exc:
        raise core_pipeline.StageFailed(f"line: {exc}") from None
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=1, default=str) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    summary["image_ms"] = str(image_ms)
    return summary


def _cube_loop(ms, field, cfg, rest_hz, out_dir, log, line_cube, line_image, line_mask):
    cube, mcfg = cfg["cube"], cfg["mask"]
    channels = _channels(cube, line_image.ms_channels(ms))
    data_column = (
        None if "-data-column" in cube["extra_args"] else _image_data_column(ms)
    )
    args = gemclean_args(cube, field, data_column=data_column)
    runs, rms, mask = [], [], None
    iterations = max(1, int(cube["mask_iterations"]))
    specsys = line_cube.specsys_of_ms(ms)
    final = final_mask = None
    for j in range(iterations):
        name = out_dir / f"cube_{j}" / cfg["line_name"]
        extra = list(args)
        if mask is None:
            extra += ["-auto-mask", str(cube["auto_mask"])]
        line_image.run(
            ms, name, extra, channels=channels, batch=int(cube["batch"]), mask=mask,
            log=lambda text: log(f"snel: line: {text}"),
        )  # fmt: skip
        path = out_dir / f"{cfg['line_name']}_{j}.image.fits"
        line_cube.assemble(
            line_cube.channel_files(name, "image"), path, specsys=specsys,
            restfreq_hz=rest_hz, velocity=False, drop_stokes=cube["drop_stokes"],
            overwrite=True,
        )  # fmt: skip
        rms.append(cube_rms(path))
        runs.append({"cube": str(path), "rms": rms[-1], "mask": mask and str(mask)})
        final, final_mask = path, mask
        if len(rms) > 1 and (
            not np.isfinite(rms[-1])
            or rms[-1] == 0.0
            or rms[-2] / rms[-1] <= cube["mask_converge"]
        ):
            break
        if j + 1 < iterations:
            mask = out_dir / f"{cfg['line_name']}_{j}.mask.fits"
            line_mask.make(
                path, mask, kernels_xy=mcfg["kernels_xy"], kernels_z=mcfg["kernels_z"],
                threshold=mcfg["threshold"], statistic=mcfg["statistic"],
                flux_range=mcfg["flux_range"], scale_noise=mcfg["scale_noise"],
                radius=(mcfg["radius_z"], mcfg["radius_xy"], mcfg["radius_xy"]),
                min_xy=mcfg["min_xy"], min_z=mcfg["min_z"], overwrite=True,
                boxcar_f64=mcfg["boxcar_f64"],
            )  # fmt: skip
    record = {
        "channels": list(channels),
        "runs": runs,
        "final": str(final),
        "final_mask": final_mask and str(final_mask),
    }
    if cube["velocity"]:
        vel = final.with_name(final.stem + "-vrad.fits")
        line_cube.assemble(
            line_cube.channel_files(out_dir / f"cube_{len(runs) - 1}" / cfg["line_name"], "image"),
            vel, specsys=specsys, restfreq_hz=rest_hz, velocity=True,
            drop_stokes=cube["drop_stokes"], overwrite=True,
        )  # fmt: skip
        record["velocity_cube"] = str(vel)
    return record


# -- CARACal 1.2.2's line section --------------------------------------------------

# CARACal key (dotted, under `line`) -> snelkat key (dotted, under `line`), for
# values that carry over as they are.
SAME = {
    "line_name": "line_name",
    "restfreq": "restfreq",
    "subtractmodelcol.enable": "subtract_model",
    "mstransform.uvlin.enable": "uvlin.enable",
    "mstransform.uvlin.fitorder": "uvlin.fitorder",
    "mstransform.uvlin.fitspw": "uvlin.fitspw",
    "mstransform.doppler.enable": "doppler.enable",
    "mstransform.doppler.changrid": "doppler.changrid",
    "make_cube.enable": "cube.enable",
    "make_cube.firstchan": "cube.firstchan",
    "make_cube.nchans": "cube.nchans",
    "make_cube.padding": "cube.padding",
    "make_cube.weight": "cube.weight",
    "make_cube.robust": "cube.robust",
    "make_cube.taper": "cube.taper",
    "make_cube.niter": "cube.niter",
    "make_cube.gain": "cube.gain",
    "make_cube.wscl_mgain": "cube.mgain",
    "make_cube.wscl_auto_mask": "cube.auto_mask",
    "make_cube.wscl_auto_thr": "cube.auto_threshold",
    "make_cube.wscl_multiscale": "cube.multiscale",
    "make_cube.wscl_multiscale_bias": "cube.multiscale_bias",
    "make_cube.wscl_sofia_niter": "cube.mask_iterations",
    "make_cube.wscl_sofia_converge": "cube.mask_converge",
    "remove_stokes_axis.enable": "cube.drop_stokes",
    "freq_to_vel.enable": "cube.velocity",
    "imcontsub.enable": "imcontsub.enable",
    "imcontsub.order": "imcontsub.order",
    "imcontsub.segments": "imcontsub.segments",
    "imcontsub.cont_fit_tol": "imcontsub.fit_tol",
    "sofia2_settings.scfind.kernelsXY": "mask.kernels_xy",
    "sofia2_settings.scfind.kernelsZ": "mask.kernels_z",
    "sofia2_settings.scfind.threshold": "mask.threshold",
    "sofia2_settings.scfind.statistic": "mask.statistic",
    "sofia2_settings.scfind.fluxRange": "mask.flux_range",
    "sofia2_settings.linker.radiusXY": "mask.radius_xy",
    "sofia2_settings.linker.radiusZ": "mask.radius_z",
    "sofia2_settings.linker.minSizeXY": "mask.min_xy",
    "sofia2_settings.linker.minSizeZ": "mask.min_z",
    "predict_noise.enable": "qa",
}

# CARACal keys snelkat accepts at the given values only (CARACal's default
# first), with what snelkat does instead.
FIXED = {
    "enable": ((True, False), "the line stage runs when run.stages lists it"),
    "mstransform.enable": ((True, False), "off turns uvlin and doppler off"),
    "label_in": (("corr",), "the run's MS"),
    "ncpu": ((0,), "snelkat uses every core (data.threads)"),
    "rewind_flags.enable": ((True,), "snelkat restores the stage's flags on a rerun"),
    "rewind_flags.mode": (("reset_worker",), "per stage, as reset_worker"),
    "rewind_flags.version": (("auto",), ""),
    "rewind_flags.mstransform_version": (("auto",), ""),
    "overwrite_flagvers": ((False,), ""),
    "subtractmodelcol.force": ((False,), "a second subtraction is skipped"),
    "addmodelcol.enable": ((False,), "use snel line subtract --add"),
    "addmodelcol.force": ((False,), ""),
    "mstransform.col": (("corrected",), "CORRECTED_DATA (else DATA) into DATA"),
    "mstransform.doppler.telescope": (("meerkat",), "ANTENNA positions are read"),
    "mstransform.doppler.mode": (("frequency",), "the grid is in frequency"),
    "mstransform.doppler.veltype": (("radio",), ""),
    "mstransform.uvlin.exclude_known_sources": ((False,), "give uvlin.fitspw"),
    "mstransform.obsinfo": ((True, False), "snel listobs"),
    "flag_mst_errors.enable": ((False,), "issue #196: flag.line_safe"),
    "flag_u_zeros.enable": ((False,), "issue #198"),
    "sunblocker.enable": ((False,), "not ported (L18)"),
    "make_cube.image_with": (("wsclean",), "gemclean, WSClean's options"),
    "make_cube.use_mstransform": ((True,), "the regridded MS when doppler is on"),
    "make_cube.stokes": (("I",), "Stokes I"),
    "make_cube.spwid": ((0,), "one spectral window"),
    "make_cube.binchans": ((1,), "no channel binning"),
    "make_cube.wscl_onlypsf": ((False,), ""),
    "make_cube.wscl_removeintermediate": ((False, True), "the channel files stay"),
    "make_cube.wscl_user_clean_mask": (("",), "snel line image --mask"),
    "make_cube.wscl_make_cube": ((True,), ""),
    "make_cube.wscl_noupdatemod": ((True,), "MODEL_DATA is not written"),
    "make_cube.wscl_nrdeconvsubimg": ((1,), ""),
    "make_cube.wscl_beam": (([0, 0, 0], "0, 0, 0"), "per-plane beams in BEAMS"),
    "make_cube.casa_thr": (("10mJy",), "CASA imaging is not used"),
    "make_cube.casa_port2fits": ((False,), ""),
    "pb_cube.enable": ((False,), "not yet (L11)"),
    "imcontsub.overwrite": ((False, True), "the stage overwrites its outputs"),
    "imcontsub.label_out": (("",), ""),
    "imcontsub.input_cube": (("",), "the cube loop's last cube"),
    "imcontsub.mask_image": (("",), "the cube loop's last mask"),
    "imcontsub.rest_freq": ((1420.4057,), "line.restfreq"),
    "imcontsub.sigma_clip": ((5,), "the line mask comes from the cube loop"),
    "imcontsub.ra_chunks": ((4,), ""),
    "imcontsub.ncpus": ((4,), ""),
    "do_sourcefinding": ((False,), "snel line sofia"),
    "sofia2_settings.scaleNoise.enable": ((True,), "mask.scale_noise"),
    "sofia2_settings.scaleNoise.statistic": (("mad",), ""),
    "sofia2_settings.scaleNoise.fluxRange": (("negative",), ""),
    "sofia2_settings.scfind.enable": ((True,), ""),
    "sofia2_settings.linker.enable": ((True,), ""),
    "sofia2_settings.linker.maxSizeXY": ((0,), ""),
    "sofia2_settings.linker.maxSizeZ": ((0,), ""),
    "sofia2_settings.reliability.enable": ((False,), ""),
    "sofia2_settings.dilation.enable": ((False,), ""),
    "sharpener.enable": ((False,), "not ported (L18)"),
    "report": ((False,), "snelkat writes receipts"),
    "cabs": (("", []), "snelkat runs no containers"),
    "freq_to_vel.reverse": ((False,), "a velocity cube is written beside the FREQ one"),
}


def _flatten(node, prefix=""):
    out = {}
    for k, v in node.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(_flatten(v, key + "."))
        else:
            out[key] = v
    return out


def _same_value(a, b):
    if isinstance(a, (list, tuple)) or isinstance(b, (list, tuple)):

        def norm(x):
            if isinstance(x, str):
                x = [p for p in x.replace("[", "").replace("]", "").split(",")]
            elif not isinstance(x, (list, tuple)):
                x = [x]
            return [float(p) for p in x]

        try:
            return norm(a) == norm(b)
        except (TypeError, ValueError):
            return False
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().lower() == b.strip().lower()
    return a == b


def from_caracal(section):
    """(snelkat `line` keys, refusals) for a CARACal 1.2.2 `line` section (a
    dict): every key set is mapped, accepted at a value snelkat shares, or
    refused by its CARACal name with the reason."""
    flat = _flatten(section)
    out, refused = {}, []

    def put(dotted, value):
        node = out
        *path, last = dotted.split(".")
        for p in path:
            node = node.setdefault(p, {})
        node[last] = value

    for key, value in flat.items():
        if key in ("imcontsub.order", "imcontsub.segments") and isinstance(value, list):
            if len(value) != 1:
                refused.append(
                    f"line.{key}: {value!r}; snelkat fits one order and one segment "
                    "length (one imcontsub iteration)"
                )
                continue
            value = value[0]
        if key in SAME:
            put(SAME[key], value)
        elif key == "mstransform.doppler.frame":
            put("doppler.frame", str(value).lower())
        elif key == "make_cube.npix":
            v = value if isinstance(value, list) else [value]
            put("cube.npix", [int(v[0]), int(v[-1])])
        elif key == "make_cube.cell":
            put("cube.cell", float(value))
        elif key == "make_cube.wscl_multiscale_scales":
            text = str(value).strip()
            put(
                "cube.multiscale_scales",
                [int(s) for s in text.split(",") if s.strip()] if text else [],
            )
        elif key == "sofia2_settings.scaleNoise.mode":
            if str(value) != "spectral":
                refused.append(f"line.{key}: {value!r}; snelkat scales spectrally only")
        elif key == "sofia2_settings.scaleNoise.scfind" or key.startswith(
            ("sofia2_settings.scaleNoise.window", "sofia2_settings.scaleNoise.interp")
        ):
            continue  # spectral scaling uses whole planes
        elif key in FIXED:
            allowed, why = FIXED[key]
            if not any(_same_value(value, a) for a in allowed):
                refused.append(
                    f"line.{key}: {value!r} is not supported"
                    + (f" ({why})" if why else "")
                )
        elif key.startswith(
            ("predict_noise.", "pb_cube.", "flag_u_zeros.", "sunblocker.",
             "sharpener.", "flag_mst_errors.", "sofia2_settings.",
             "mstransform.uvlin.known_sources")
        ):  # fmt: skip
            continue  # options of a step that is off or mapped as a whole
        else:
            refused.append(f"line.{key}: unknown to snelkat's line stage")
    if flat.get("mstransform.enable") is False:
        put("uvlin.enable", False)
        put("doppler.enable", False)
    return out, refused


def caracal_command(path):
    """`snel line caracal FILE`: the `line` section of a CARACal
    configuration as snelkat keys, and the refusals."""
    import yaml

    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    section = raw.get("line", raw)
    if not isinstance(section, dict):
        raise LineStageError(f"{path}: no line section")
    mapped, refused = from_caracal(section)
    return {"line": mapped, "refused": refused}
