# SPDX-License-Identifier: MIT
"""CASA's tasks under CASA's keyword names (research/v8-open-casa.md, section 6).

Each function takes the keyword names and defaults of the CASA 6.7 task of the
same name, so a CASA script's call reads unchanged. A keyword snelkat does not
implement yet is refused with a `ValueError` naming it, never ignored.
`docs/casa-users.md` maps each task and keyword.

Tasks so far: `listobs` (research/v8a-listobs.md), `flagdata`
(research/v8b-flagdata.md).
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

__all__ = ["Unsupported", "flagdata", "listobs"]


class Unsupported(ValueError):
    """A CASA keyword value snelkat does not implement yet."""


def _refuse(task, given, defaults):
    bad = [k for k, v in defaults.items() if given[k] != v]
    if bad:
        names = ", ".join(f"{k}={given[k]!r}" for k in bad)
        raise Unsupported(
            f"{task}: {names} not supported yet (snelkat supports the defaults "
            f"for these keywords; docs/casa-users.md)"
        )


def listobs(
    vis,
    selectdata=True,
    spw="",
    field="",
    antenna="",
    uvrange="",
    timerange="",
    correlation="",
    scan="",
    intent="",
    feed="",
    array="",
    observation="",
    verbose=True,
    listfile="",
    listunfl=False,
    cachesize=50,
    overwrite=False,
):
    """Summarise the Measurement Set `vis` as CASA's `listobs` does.

    Returns CASA's record (`BeginTime`, `EndTime` in MJD days,
    `IntegrationTime` in s, `nfields`, `numrecords`, `field_N`, `scan_N`)
    plus snelkat's additions (`observation`, `spectral_windows`, `sources`,
    `antennas`, `fields_extra`, `states`). Prints the report, or writes it
    to `listfile` (refused if it exists, unless `overwrite`). Selections,
    `verbose=False` and `listunfl=True` are refused; `selectdata` and
    `cachesize` have no effect.
    """
    given = {
        "spw": spw,
        "field": field,
        "antenna": antenna,
        "uvrange": uvrange,
        "timerange": timerange,
        "correlation": correlation,
        "scan": scan,
        "intent": intent,
        "feed": feed,
        "array": array,
        "observation": observation,
        "verbose": verbose,
        "listunfl": listunfl,
    }
    defaults = {k: "" for k in given} | {"verbose": True, "listunfl": False}
    _refuse("listobs", given, defaults)
    from .. import listobs as _listobs

    record = _listobs.summary(vis)
    report = _listobs.text(record, str(vis))
    if listfile:
        out = Path(listfile)
        if out.exists() and not overwrite:
            raise FileExistsError(f"listobs: {out} exists (overwrite=True replaces it)")
        out.write_text(report, encoding="utf-8", newline="\n")
    else:
        print(report, end="")
    return record


# -- flagdata (research/v8b-flagdata.md) -----------------------------------------

_FLAGDATA_REFUSED = {
    # keyword: the only value snelkat accepts
    "inpfile": "", "reason": "any", "tbuff": 0.0, "intent": "", "feed": "",
    "channelavg": False, "chanbin": 1, "timeavg": False, "timebin": "0s",
    "addantenna": "", "winsize": 3, "timedev": "", "freqdev": "",
    "timedevscale": 5.0, "freqdevscale": 5.0, "spectralmax": 1000000.0,
    "spectralmin": 0.0, "antint_ref_antenna": "", "minchanfrac": 0.6,
    "action": "apply", "display": "", "savepars": False, "cmdreason": "",
    "outfile": "", "writeflags": True, "fieldcnt": False,
    "minrel": 0.0, "maxrel": 1.0, "minabs": 0, "maxabs": -1,
}  # fmt: skip
_FLAGDATA_MODES = ("manual", "clip", "quack", "shadow", "elevation", "tfcrop", "extend",
                   "unflag", "summary")  # fmt: skip


def flagdata(
    vis,
    mode="manual",
    autocorr=False,
    inpfile="",
    reason="any",
    tbuff=0.0,
    spw="",
    field="",
    antenna="",
    uvrange="",
    timerange="",
    correlation="",
    scan="",
    intent="",
    array="",
    observation="",
    feed="",
    clipminmax=(),
    datacolumn="DATA",
    clipoutside=True,
    channelavg=False,
    chanbin=1,
    timeavg=False,
    timebin="0s",
    clipzeros=False,
    quackinterval=1.0,
    quackmode="beg",
    quackincrement=False,
    tolerance=0.0,
    addantenna="",
    lowerlimit=0.0,
    upperlimit=90.0,
    ntime="scan",
    combinescans=False,
    timecutoff=4.0,
    freqcutoff=3.0,
    timefit="line",
    freqfit="poly",
    maxnpieces=7,
    flagdimension="freqtime",
    usewindowstats="none",
    halfwin=1,
    extendflags=True,
    winsize=3,
    timedev="",
    freqdev="",
    timedevscale=5.0,
    freqdevscale=5.0,
    spectralmax=1000000.0,
    spectralmin=0.0,
    antint_ref_antenna="",
    minchanfrac=0.6,
    verbose=False,
    extendpols=True,
    growtime=50.0,
    growfreq=50.0,
    growaround=False,
    flagneartime=False,
    flagnearfreq=False,
    minrel=0.0,
    maxrel=1.0,
    minabs=0,
    maxabs=-1,
    spwchan=False,
    spwcorr=False,
    basecnt=False,
    fieldcnt=False,
    name="Summary",
    action="apply",
    display="",
    formats="png",
    savepars=False,
    cmdreason="",
    outfile="",
    overwrite=True,
    writeflags=True,
    flagbackup=True,
):
    """CASA's `flagdata` on the Measurement Set (or, for `clip` on `CPARAM`,
    `FPARAM` or `SNR`, the calibration table) `vis`, under CASA's keyword names and defaults.

    Modes: `manual`, `clip`, `quack`, `shadow`, `elevation`, `tfcrop`,
    `extend`, `unflag`, `summary` (research/v8b-flagdata.md). Returns CASA's
    summary dictionary for `summary`, else snelkat's write record (rows and
    cells selected, flags before and after, FLAG's SHA-256). Every keyword
    value snelkat does not implement is refused before anything is written.
    `flagbackup=True` saves CASA's flag version `flagdata_<n>` before
    writing; with `False` snelkat still saves the flags it first found, once,
    as `snel_original` (snelkat never writes FLAG without a backup);
    `verbose`, `formats` and `overwrite` have no effect.
    """
    kw = {k: v for k, v in locals().items() if k != "vis"}
    from .. import flagdata as _fd

    given_all, kind, sel_kw, params = _flagdata_checked(vis, kw)
    if kind == "caltable":
        return _fd.clip_caltable(
            vis, list(clipminmax), clipoutside, clipzeros, **params
        ).as_dict()
    if mode == "summary":
        return _fd.summary(vis, sel_kw, spwchan=spwchan, spwcorr=spwcorr, basecnt=basecnt,
                           name=name)  # fmt: skip
    # flagbackup=True saves CASA's numbered version before this call; with
    # False snelkat still keeps the flags it first found (`snel_original`).
    backup = (
        _fd.next_backup_name(vis) if flagbackup else _fd.core_writeback.DEFAULT_BACKUP
    )
    return _write_with_receipt(
        vis,
        mode,
        given_all,
        lambda: _fd.run(vis, mode, sel_kw, params, flag_backup=backup),
    )


def _flagdata_defaults():
    import inspect

    return {k: p.default for k, p in inspect.signature(flagdata).parameters.items()
            if k != "vis"}  # fmt: skip


def flagdata_step(vis, **keywords):
    """(mode, selection keywords, mode parameters) of one writing `flagdata`
    call on the Measurement Set `vis`, checked as `flagdata` checks it
    (TypeError for an unknown keyword, Unsupported for a value snelkat does not
    implement): the flag stage's `flag.pre` (issue #201) runs them in its own
    write-back session (`snel.flagdata.prepare`, `apply`). Refuses
    `summary`, calibration tables and `flagbackup` (the stage saves its own
    flag version)."""
    defaults = _flagdata_defaults()
    unknown = sorted(set(keywords) - set(defaults))
    if unknown:
        raise TypeError(f"flagdata: unknown keyword {', '.join(unknown)}")
    if keywords.get("flagbackup"):
        raise Unsupported("flagdata: flagbackup in flag.pre (the flag stage saves "
                          "its own flag version)")  # fmt: skip
    kw = {**defaults, "flagbackup": False, **keywords}
    _, kind, sel_kw, params = _flagdata_checked(vis, kw)
    if kind == "caltable" or kw["mode"] == "summary":
        raise Unsupported(f"flagdata: mode={kw['mode']!r} on {vis} in flag.pre "
                          "(writing modes on the Measurement Set only)")  # fmt: skip
    return kw["mode"], sel_kw, params


def _flagdata_checked(vis, kw):
    """`flagdata`'s checks on its keywords `kw` (every one, defaults
    included): (keywords given, "caltable" or "ms", selection, parameters)."""
    from .. import flagdata as _fd

    defaults = _flagdata_defaults()
    k = SimpleNamespace(**kw)
    mode = k.mode
    given_all = {n: v for n, v in kw.items() if n in defaults and v != defaults[n]}
    given = {n: given_all.get(n, defaults[n]) for n in _FLAGDATA_REFUSED}
    _refuse("flagdata", given, _FLAGDATA_REFUSED)
    if mode not in _FLAGDATA_MODES:
        raise Unsupported(f"flagdata: mode={mode!r} not supported yet "
                          f"(snelkat supports {', '.join(_FLAGDATA_MODES)})")  # fmt: skip
    if k.autocorr not in (True, False) or not isinstance(k.autocorr, bool):
        raise Unsupported(f"flagdata: autocorr={k.autocorr!r}")
    if mode != "manual" and k.autocorr:
        raise Unsupported(
            f"flagdata: autocorr=True with mode={mode!r} not supported "
            "(CASA ignores autocorr outside mode='manual'; use antenna='*&&&' "
            "to select autocorrelations)"
        )
    vis = Path(vis)
    cal_col = _fd.caltable_param_column(vis)
    dc = str(k.datacolumn).upper()
    if cal_col is None and dc in ("CPARAM", "FPARAM", "SNR"):
        raise Unsupported(
            f"flagdata: datacolumn={k.datacolumn!r} needs a calibration table"
        )
    if cal_col is None and dc not in _fd.DATACOLUMNS:
        raise Unsupported(
            f"flagdata: datacolumn={k.datacolumn!r} not supported yet "
            "(DATA, CORRECTED, MODEL, RESIDUAL, RESIDUAL_DATA; CPARAM, FPARAM, "
            "SNR for clip on a calibration table)"
        )
    if mode == "tfcrop":
        from .. import tfcrop as _tfcrop

        if not _tfcrop.ENABLED:
            raise Unsupported(
                "flagdata: mode='tfcrop' is not at parity with CASA yet "
                "(research/v8b-flagdata.md section 9.3); use snel flag "
                "(the Tricolour port) or CASA"
            )
        for key, val, ok in (("timefit", k.timefit, ("line", "poly")),
                             ("freqfit", k.freqfit, ("line", "poly")),
                             ("flagdimension", k.flagdimension, ("freq", "time", "freqtime", "timefreq")),
                             ("usewindowstats", k.usewindowstats, ("none", "sum", "std", "both"))):  # fmt: skip
            if val not in ok:
                raise Unsupported(f"flagdata: {key}={val!r} (one of {ok})")
        if not 1 <= int(k.maxnpieces) <= 9 or not 1 <= int(k.halfwin) <= 3:
            raise Unsupported("flagdata: maxnpieces in 1-9 and halfwin in 1-3")
    if mode == "quack" and k.quackmode not in ("beg", "endb", "tail", "end"):
        raise Unsupported(f"flagdata: quackmode={k.quackmode!r}")
    sel_kw = {"field": k.field, "spw": k.spw, "antenna": k.antenna,
              "timerange": k.timerange, "correlation": k.correlation, "scan": k.scan,
              "uvrange": k.uvrange, "observation": k.observation, "array": k.array}  # fmt: skip
    if mode == "manual":
        sel_kw["autocorr"] = bool(k.autocorr)
    if cal_col is not None:
        # Issue #584: CASA's FlagCalTableHandler reads FPARAM and SNR as the
        # real part of a complex cube, and FlagAgentBase clips them on REAL
        # (ABS and other complex operators fall back to REAL with a warning);
        # CPARAM is clipped on ABS (casatools FlagAgentBase.cc,
        # FlagCalTableHandler.cc).
        ok = (cal_col, "SNR") if cal_col == "CPARAM" else ("FPARAM", "SNR")
        if mode != "clip" or dc not in ok:
            raise Unsupported(
                f"flagdata: on this calibration table only mode='clip' with "
                f"datacolumn in {ok} is supported yet (CASA also accepts "
                "tfcrop and rflag)"
            )
        float_col = dc in ("FPARAM", "SNR")
        if k.flagbackup:
            raise Unsupported("flagdata: flagbackup=True on a calibration table is not "
                              "supported yet (pass flagbackup=False)")  # fmt: skip
        allowed = ("", "ABS_ALL", "REAL_ALL") if float_col else ("", "ABS_ALL")
        if (
            any(v for n, v in sel_kw.items() if n != "correlation")
            or k.correlation not in allowed
        ):
            raise Unsupported("flagdata: selections on a calibration table are not "
                              "supported yet")  # fmt: skip
        return given_all, "caltable", sel_kw, {
            "column": dc, "operator": "REAL" if float_col else "ABS"}  # fmt: skip
    # datacolumn has no effect on manual flags, as in CASA
    params = {
        "clipminmax": list(k.clipminmax), "clipoutside": k.clipoutside,
        "clipzeros": k.clipzeros, "datacolumn": dc, "quackinterval": k.quackinterval,
        "quackmode": k.quackmode, "quackincrement": k.quackincrement,
        "tolerance": k.tolerance, "lowerlimit": k.lowerlimit,
        "upperlimit": k.upperlimit, "ntime": k.ntime, "combinescans": k.combinescans,
        "timecutoff": k.timecutoff, "freqcutoff": k.freqcutoff, "timefit": k.timefit,
        "freqfit": k.freqfit, "maxnpieces": k.maxnpieces,
        "flagdimension": k.flagdimension, "usewindowstats": k.usewindowstats,
        "halfwin": k.halfwin, "extendflags": k.extendflags, "extendpols": k.extendpols,
        "growtime": k.growtime, "growfreq": k.growfreq, "growaround": k.growaround,
        "flagneartime": k.flagneartime, "flagnearfreq": k.flagnearfreq,
    }  # fmt: skip
    return given_all, "ms", sel_kw, params


def _write_with_receipt(vis, mode, keywords, call):
    """Run a writing call and write its receipt beside `vis`:
    `<vis>.flagdata-<mode>-<UTC>.snel-receipt.json` (the inputs' listing
    hashes before, the flags and flag versions after, the record)."""
    from datetime import datetime, timezone

    from ..core_cli import Receipt

    vis = Path(vis)
    when = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    command = ["snel.tasks.flagdata", f"vis={vis}"] + [
        f"{k}={v!r}" for k, v in sorted(keywords.items())
    ]
    receipt = Receipt(command, "flagdata", mode, [str(vis), f"{vis}.flagversions"], [])
    path = vis.parent / f"{vis.name}.flagdata-{mode}-{when}.snel-receipt.json"
    try:
        record = call().as_dict()
    except BaseException as exc:
        receipt.write(path, f"exception: {type(exc).__name__}")
        raise
    receipt.write(path, 0, verdict=record)
    return record
