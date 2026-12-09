# SPDX-License-Identifier: MIT
"""Rewrite units of research/mit-rewrite-plan.md (2026-12-09).

Checks that every b-copyleft, c-src and d row of files.csv (and spdx.csv) is in exactly one unit and
prints the unit table and the totals per milestone. python units.py [units.json].
"""

import csv
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3].as_posix()
REG = f"{REPO}/research/results/mit-relicense-audit/files.csv"
SPDX = f"{REPO}/research/results/mit-relicense-audit/spdx.csv"

# id, title, area, effort, files, upstream/licence, specs, alternatives, oracle/validation, deps, notes
U = [
    {
        "id": "M1",
        "title": "casacore table writer (SSM, ISM, MultiFile, tiled, table.dat, caltable write)",
        "area": "area: io",
        "effort": "L",
        "files": [
            "core/src/ms_write.rs",
            "core/src/ism.rs",
            "core/src/multifile.rs",
            "core/src/tiled.rs",
            "core/src/ms_desc.rs",
            "core/src/ms_create.rs",
            "core/src/caltable.rs",
        ],
        "upstream": "casacore 3.8.1 storage managers (SSMBase, SSMStringHandler, StManArrayFile, FilebufIO, BucketCache, TSMCube, IncrementalStMan, MultiFile, TiledStMan, SetupNewTable, ColumnSet); CASA NewCalTable write sequence. LGPL-2.0/2.1-or-later (AUI)",
        "specs": "AIPS++ Note 229 (MS v2 definition); casacore-notes (casacore.github.io/casacore-notes, e.g. the Table system and data-manager notes, to be listed by the spec author); casadocs MS and caltable pages; the bytes casacore writes, read as data from tables made by python-casacore/casacure (black box: write known values, diff the files). Not the casacore doxygen pages (they carry source listings)",
        "alt": "No permissive implementation of the casacore table format is known to this plan (spec author to survey and confirm licences). Alternative output formats already permissive: MSv4 via xradio/zarr (BSD/Apache).",
        "oracle": "casacore 3.8.1 / python-casacore / casacure as black box; the current rang writer run as black box. Gate: every table read back exactly (all values, keywords, shapes) by python-casacore, casacure and CASA 6.7.6 on the e4/e5/e6 fixtures; byte identity with casacore's files (today 20 of 21 frozen cases) is a target, not a gate: the audit found no public document of the ISM bucket split, BucketCache slot history or FilebufIO buffering. Tests: test_core_ms_write.py, test_e4_table_create.py, test_e5_table_writer_rest.py, test_e6_table_writer_final.py, test_t1_casacure_oracle.py",
        "deps": "M2 (shared format spec), M3 (schema strings)",
        "notes": "Owner decision: accept losing byte identity of the written files (exact read-back instead).",
    },
    {
        "id": "M2",
        "title": "casacore table reader and AipsIO",
        "area": "area: io",
        "effort": "L",
        "files": [
            "core/src/ms.rs",
            "core/src/aipsio.rs",
            "python/rang/formats/_aipsio.py",
        ],
        "upstream": "casacore 3.8.1 table format sources (AipsIO.cc, TypeIO.cc, RecordDesc.cc, RecordRep.cc, storage-manager readers). LGPL-2.0-or-later. Class c-src: format, nothing transcribed",
        "specs": "AIPS++ Note 229; casacore-notes; casadocs MS description; tables written by python-casacore/casacure with known content, read as bytes (black box). A format spec note written from these alone",
        "alt": "Same as M1; MSv4 (xradio) for new data paths.",
        "oracle": "Black box: python-casacore reads of the same tables. Gate: byte-identical arrays and keywords on every MS and caltable fixture in tests/data and the dev fixtures; reader timing on a small cut within 10 % of today",
        "deps": "none (first: its spec note is the base of M1)",
        "notes": "",
    },
    {
        "id": "M3",
        "title": "MS v2 and NewCalTable schema strings (data)",
        "area": "area: io",
        "effort": "S",
        "files": ["core/src/ms_schema.rs"],
        "upstream": "column names, comments and keywords from table.dat written by casacore 3.8.1 and CASA 6.7.6. LGPL-2.0-or-later (interface data, class d)",
        "specs": "AIPS++ Note 229 (column names, types, units, required keywords); casadocs caltable description; table.dat files produced by casacore read as data",
        "alt": "Names, types and units are interface facts. Comment prose: regenerate from Note 229's own descriptions or leave empty.",
        "oracle": "Gate: names, types, units, keywords identical; python-casacore, casacure and CASA open every created table; comment strings may differ (byte identity of table.dat given up) unless the owner/expert accepts them as interface data",
        "deps": "owner/expert decision on the interface-data argument",
        "notes": "",
    },
    {
        "id": "M4",
        "title": "ducc0 wgridder (exact gridder/degridder and kernel table)",
        "area": "area: imaging",
        "effort": "L",
        "files": ["core/src/wgridder.rs"],
        "upstream": "ducc0 0.42.0 (42ce8ab5) wgridder_impl.h, gridding_kernel.{h,cc} (KernelDB rows verbatim), gl_integrator.*. GPL-2.0-or-later, no BSD option (only fft.h is BSD-3-Clause OR GPL-2.0-or-later). Max-Planck-Society, M. Reinecke, A. M. W. Yau",
        "specs": "Arras et al. 2021, A&A 646, A58 (wgridder); Barnett, Magland & af Klinteberg 2019, SIAM J. Sci. Comput. 41, C479 (ES kernel); Ye et al. 2022, MNRAS 510, 4110 (w-stacking accuracy); Gauss-Legendre quadrature (textbook). Kernel parameters (beta, e0 per support and oversampling) re-derived by optimising the published error criterion, not copied",
        "alt": "FINUFFT (Apache-2.0) as a permissive reference for the ES kernel and spreading (licence to confirm by the spec author); ducc0's FFT part is BSD-3-Clause.",
        "oracle": "ducc0 0.42.0 (pip) and the current wgridder.rs as black boxes. Gate: df1 criteria 1-3 (agreement with ducc0 to 1e-12-1e-14 of the peak at the same epsilon, adjointness <= 1e-12, thread-independent SHA256); df2a speed within a margin frozen in the unit's note (timing on a small cut). test_kernel_table_is_ducc0s is removed by design. Downstream GeMClean images: tolerance written per fixture (not byte-identical, kernel changes)",
        "deps": "none; M7/M8 rebaseline after it",
        "notes": "Conflicts with #132 (porting more ducc0 code adds GPL lines): do #132 inside this rewrite or after it.",
    },
    {
        "id": "M5",
        "title": "WSClean w-stacking gridder (CPU, WGSL shader, NumPy reference)",
        "area": "area: imaging",
        "effort": "M",
        "files": [
            "core/src/grid.rs",
            "core/src/gpu/shader.rs",
            "python/rang/core_grid.py",
        ],
        "upstream": 'WSClean 3.6-1 wstackinggridder.{cpp,h} ("GPL 3", no or-later), wsmsgridder.cpp, msgridderdata.h. GPL-3.0. A. R. Offringa, ASTRON. fdlibm constants in shader.rs (SunPro, permissive: keep the notice)',
        "specs": "Offringa et al. 2014, MNRAS 444, 606 (w-stacking); Jackson et al. 1991, IEEE TMI 10, 473 and Beatty et al. 2005, IEEE TMI 24, 799 (Kaiser-Bessel gridding); WSClean documentation (wsclean.readthedocs.io)",
        "alt": "Drop or move the path: it is a WSClean-matching replay/oracle path; the production gridder is M4.",
        "oracle": "WSClean 3.7 and the current grid.rs as black boxes. Gate: dirty image and PSF within 6.1e-7 of the peak on the 15 core-c-gridder jobs (run -05 tolerance); GPU equals CPU within the X2 tolerance. core_grid.kernel_reference (a transcription) replaced by a reference from Jackson 1991 or deleted",
        "deps": "M6 (weights feed it)",
        "notes": "Owner decision: rewrite or drop the w-stacking path.",
    },
    {
        "id": "M6",
        "title": "imaging weights and tapers (natural, uniform, Briggs, rank filter)",
        "area": "area: imaging",
        "effort": "M",
        "files": ["core/src/weights.rs", "python/rang/core_weights.py"],
        "upstream": "WSClean 3.6 structures/imageweights.*, 3.7 Set*Taper; schaapcommon reordering.cc; aocommon polarization.h, BandData. GPL-3.0 / GPL-3.0-or-later (ASTRON)",
        "specs": "Briggs 1995, PhD thesis (NMT), robust weighting; WSClean weighting and taper documentation; tapers (Gaussian, Tukey, edge) textbook; wavelength from frequency (c/nu)",
        "alt": "Paper-only algorithm; no library needed.",
        "oracle": "WSClean 3.7 IMAGING_WEIGHT_SPECTRUM and the current weights.rs as black boxes. Gate: bit-identical IMAGING_WEIGHT_SPECTRUM on the 19 core-b-weighting runs and the g4 taper gates; GeMClean G2/G3 identity hashes unchanged",
        "deps": "none",
        "notes": "",
    },
    {
        "id": "M7",
        "title": "GeMClean multiscale CLEAN",
        "area": "area: imaging",
        "effort": "L",
        "files": ["core/src/gemclean/multiscale.rs"],
        "upstream": "radler 76fe4474 multiscale_algorithm.cc, subminor_loop.cc, multiscale_transforms.h (LGPL-3.0-only); WSClean 3.7 / 53e25d59 CalculateMsLimits (GPL-3.0)",
        "specs": "Cornwell 2008, IEEE J. Sel. Top. Signal Process. 2, 793 (multiscale CLEAN); Offringa & Smirnov 2017, MNRAS 471, 301 (WSClean multiscale, scale bias, sub-minor loops); WSClean multiscale documentation; WSClean 3.7 run as black box for scale choice and the shape function",
        "alt": "Paper-only algorithm.",
        "oracle": "WSClean 3.7 and the current multiscale.rs as black boxes. Gate: g5-multiscale gates B and C1 at their frozen tolerances; f32 bit-match of the shape function is not required (tolerance written in the unit's note); dropped-scale rule kept as own code",
        "deps": "M4 (gridder rebaseline), M8 (minor-loop interface)",
        "notes": "radler decision of 2026-11-26 (rewrite later) is closed by this unit.",
    },
    {
        "id": "M8",
        "title": "GeMClean auto-mask state machine and joined-channel/polarisation clean",
        "area": "area: imaging",
        "effort": "M",
        "files": ["core/src/gemclean/mask.rs", "core/src/gemclean/joined.rs"],
        "upstream": "radler 76fe4474 radler.cc Perform, gain_calculations.h, generic_clean.cc, subminor_loop.cc, image_set.cc (LGPL-3.0-only); aocommon image.h MedianAndStdDevFromMAD (GPL-3.0)",
        "specs": "Offringa & Smirnov 2017 section 3 (auto-masking, joined deconvolution); WSClean documentation (auto-masking, -auto-mask-nmiter, joined channels and polarisations); MAD-to-sigma factor 1.4826 (standard statistics); black-box runs of WSClean 3.7 for the continued-loop gain",
        "alt": "Paper-only algorithm.",
        "oracle": "WSClean 3.7 and the current files as black boxes. Gate: g4-masks gates S and M; joined-channel runs within the g3/g6 tolerances; #36 behaviour kept",
        "deps": "none; defines the minor-loop interface M7 uses",
        "notes": "",
    },
    {
        "id": "M9",
        "title": "-pol parser and Stokes formation",
        "area": "area: imaging",
        "effort": "M",
        "files": [
            "core/src/gemclean/stokes.rs",
            "core/src/gemclean/input.rs",
            "core/src/correct.rs",
        ],
        "upstream": "aocommon aa4d6a47 polarization.h ParseList (GPL-3.0); radler image_set.h (LGPL-3.0-only); schaapcommon b553fd25 reordering.cc ExtractData, ExtractWeights, Stokes I rule (GPL-3.0-or-later)",
        "specs": "Hamaker, Bregman & Sault 1996, A&AS 117, 137 (Stokes relations); AIPS++ Note 229 Stokes enumeration; WSClean -pol and -join-polarizations documentation; black-box WSClean runs for the weight rule (min(4 w_XX, 4 w_YY))",
        "alt": "Paper-only.",
        "oracle": "Gate: g9-stokes C, D, E; G2/G3 identity hashes byte-identical; error messages own wording",
        "deps": "M6",
        "notes": "Only stokes_cell (input.rs, ~24 lines) and the Stokes I rule (correct.rs, ~10 lines) are derived in those two files: rewrite the pieces, not the files.",
    },
    {
        "id": "M10",
        "title": "restoring-beam fit",
        "area": "area: imaging",
        "effort": "S",
        "files": ["core/src/gemclean.rs"],
        "upstream": "schaapcommon b553fd25 gaussianfitter.cc Fit2DGaussianCentred (GPL-3.0-or-later); WSClean 3.7 imageoperations.cpp FitBeamSize (GPL-3.0); radler Perform glue (c-src)",
        "specs": "Levenberg-Marquardt (More 1978, Lecture Notes in Math. 630); elliptical Gaussian fit to the PSF main lobe (textbook); WSClean beam-fitting documentation; black-box WSClean BMAJ/BMIN/BPA on fixtures",
        "alt": "Paper-only.",
        "oracle": "Gate: g7-defaults gate B (1e-3 relative in BMAJ/BMIN, 0.1 deg in BPA) against WSClean 3.7",
        "deps": "none",
        "notes": "Only ~65 b-copyleft + ~150 c-src lines of 3,148; the rest of gemclean.rs is own.",
    },
    {
        "id": "M11",
        "title": "GeMClean WSClean conventions (CLI, predict, spectral fit, model rows) restated",
        "area": "area: imaging",
        "effort": "M",
        "files": [
            "core/src/gemclean/cli.rs",
            "core/src/gemclean/predict.rs",
            "core/src/gemclean/spectral.rs",
            "python/rang/core_model.py",
        ],
        "upstream": "WSClean 3.6/3.7 commandline.cpp, wsclean.cpp, settings.cpp, msprovider.cpp FillModelColumn behaviour (GPL-3.0); schaapcommon spectralfitter.cc conventions (GPL-3.0-or-later). Class c-src",
        "specs": "WSClean documentation and wsclean -help output (interface: option names and defaults); WSClean spectral-fitting docs (-fit-spectral-pol, -fit-spectral-log-pol); black-box WSClean runs",
        "alt": "Option names are interface; help text is already own wording.",
        "oracle": "Gate: CLI tests and docs/cli.md unchanged in meaning; g3/g6 predict and spectral gates at their tolerances; MODEL_DATA byte-identical on the predict fixtures",
        "deps": "M9",
        "notes": "Restatement: the spec note lists each convention with its doc sentence; one shared error phrase (cli.rs:383) reworded.",
    },
    {
        "id": "M12",
        "title": "CASA reference-antenna and solve constraints (flex/strict refant, minblperant, minsnr)",
        "area": "area: calibration",
        "effort": "S",
        "files": ["core/src/cal/reference.rs"],
        "upstream": "casa6 9269a52 SolvableVisCal.cc applyRefAnt, verifyConstraints. LGPL-2.0-or-later (AUI)",
        "specs": "casadocs gaincal and bandpass task pages (refant, refantmode, minblperant, minsnr); casadocs 'Synthesis Calibration' chapter; black-box CASA 6.7.6 probes (as V8b did)",
        "alt": "QuartiCal referencing (MIT) already in the core.",
        "oracle": "CASA 6.7.6 and the current reference.rs as black boxes. Gate: c2a class B (products within 4e-6); test_cal_gain.py, test_c2e_calibrate.py; tools/gain_hash_gate.py byte-identical, or a rebaseline with the tolerance written in the pull request",
        "deps": "none",
        "notes": "",
    },
    {
        "id": "M13",
        "title": "CASA bandpass rules and fillgaps",
        "area": "area: calibration",
        "effort": "S",
        "files": ["core/src/cal/bandpass.rs", "python/rang/cal_bandpass.py"],
        "upstream": "casa6 9269a52 StandardVisCal.cc BJones::fillChanGapArray (b), Calibrater::genericGatherAndSolve rules (c-src). LGPL-2.0-or-later",
        "specs": "casadocs bandpass task page (fillgaps: linear interpolation of amplitude and phase; solnorm, bandtype B); CASA probes",
        "alt": "Paper-only.",
        "oracle": "Gate: c2c part 2 (8 of 8 exact) against CASA 6.7.6; gain-hash gate",
        "deps": "M12",
        "notes": "",
    },
    {
        "id": "M14",
        "title": "CASA fluxscale (secondary flux bootstrap and spectral fit)",
        "area": "area: calibration",
        "effort": "M",
        "files": [
            "core/src/cal/fluxscale.rs",
            "python/rang/cal_fluxscale.py",
            "tests/test_cal_fluxscale.py",
        ],
        "upstream": "casa6 9269a52 / 6.7.6.14 SolvableVisCal.cc fluxscale, Calibrater::fluxscale; casacore 3.7.1 LSQFit.cc, median. LGPL-2.0-or-later / GPL-2.0-or-later",
        "specs": "casadocs fluxscale task page; weighted least squares in log S - log nu (textbook); CASA quirks (median rule above 100 values) from black-box probes",
        "alt": "Paper-only.",
        "oracle": "CASA 6.7.6 as black box. Gate: c2d (bit-identical on 10 of 12, fluxd within 3.9e-4). tests/test_cal_fluxscale.py (CASA rules in NumPy) replaced by CASA archive comparisons",
        "deps": "M12",
        "notes": "",
    },
    {
        "id": "M15",
        "title": "CASA gain and delay solve rules (solint, combine, SNR, K)",
        "area": "area: calibration",
        "effort": "M",
        "files": [
            "python/rang/cal_gain.py",
            "python/rang/cal_delay.py",
            "core/src/cal/diag.rs",
            "tests/test_a3_casa_phase_weights.py",
        ],
        "upstream": "casa6 VisEquation collapse2, divideCorrByModel, SolveDataBuffer enforceAPonData, KJones.cc, Calibrater.cc, VisCalSolver2 formSolveSNR. LGPL-2.0-or-later. Class c-src (diag.rs: QuartiCal kernels MIT, only the SNR piece is CASA)",
        "specs": "casadocs gaincal and solve-parameters pages (solint, combine, uvrange, refant, minsnr, gaintype K/G/T); casadocs 'Synthesis Calibration'; CASA probes",
        "alt": "QuartiCal (MIT) semantics for the solver core, already used.",
        "oracle": "Gate: c2a/c2e and c6w at their frozen tolerances; gain-hash gate byte-identical or rebaselined with a written tolerance; test_a3_casa_phase_weights.py transcription replaced by archive comparisons",
        "deps": "M12",
        "notes": "Mostly restatement (derived ~80 lines).",
    },
    {
        "id": "M16",
        "title": "CASA apply and caltable interpolation",
        "area": "area: calibration",
        "effort": "M",
        "files": [
            "core/src/cal/apply.rs",
            "python/rang/applycal.py",
            "python/rang/formats/caltable.py",
        ],
        "upstream": "casa6 RIorAParray trackPhase (b), Jones.cc, VisCal.cc, CTPatchedInterp.cc, CTTimeInterp1.cc, Calibrater.cc, VisJones::updateWt2, calcWtScale; casacore Interpolate1D. LGPL-2.0-or-later / GPL-2.0-or-later",
        "specs": "casadocs applycal task page (interp modes, spwmap, calwt); casadocs 'Synthesis Calibration' (apply, weight calibration); CASA probes",
        "alt": "Paper-only.",
        "oracle": "Gate: c4a/c4b class C and c6 tolerances against CASA 6.7.6; CORRECTED_DATA byte-identical on the apply fixtures where today's are",
        "deps": "M12",
        "notes": "tools/oracles/w3b/angles_memory.py (copy of an old applycal function) is dropped with this unit (M28).",
    },
    {
        "id": "M17",
        "title": "CASA polarisation calibration (KCROSS, Df, Xf) and CASA-frame parallactic angle",
        "area": "area: calibration",
        "effort": "M",
        "files": [
            "core/src/cal/crosshand.rs",
            "core/src/cal/leakage.rs",
            "python/rang/cal_pol.py",
        ],
        "upstream": "casa6 KJones.cc DelayFFT::searchPeak (b fragment), KcrossJones, XJones, DJones guessPar, VisEquation (c-src); casacore measures MCDirection.cc, MeasMath.cc, MeasTable.cc, MSDerivedValues.cc (parallactic_angle_casa, b). LGPL-2.0-or-later",
        "specs": "casadocs polcal task page and the polarisation calibration chapter; Hamaker, Bregman & Sault 1996; IERS Conventions 2010 (Petit & Luzum, IERS TN 36) and the casacore measures notes (casacore-notes) for the APP->TOPO->HADEC route; astropy (BSD-3-Clause) as permissive frame reference",
        "alt": "Frame 'rang' (astropy, BSD) already exists (~7e-6 rad from CASA).",
        "oracle": "Gate: tests/data/pa_casacore.json within 2e-7 rad (e2b 9.13-9.16); c4/c5 polcal tolerances against CASA 6.7.6",
        "deps": "M12, M16",
        "notes": "",
    },
    {
        "id": "M18",
        "title": "setjy manual flux and spectral models",
        "area": "area: calibration",
        "effort": "S",
        "files": ["python/rang/calmodels.py"],
        "upstream": "CASA Imager.cc sjy_setmanualflux (GPL-2.0-or-later); casacore SpectralIndex, SkyCompRep, Flux, Polynomial (LGPL-2.0-or-later); CARACal nrao_xcal.yml values. Class c-src",
        "specs": "Perley & Butler 2013, ApJS 204, 19 and 2017, ApJS 230, 7 (flux scales, coefficients are published facts); casadocs setjy task page (manual mode, spix, reffreq); Reynolds 1994 (PKS B1934-638 model, as used by CARACal; to confirm by spec author)",
        "alt": "Published coefficients; no code needed.",
        "oracle": "Gate: model visibilities byte-identical on the setjy fixtures; CASA 6.7.6 setjy within the c2 tolerances",
        "deps": "none",
        "notes": "",
    },
    {
        "id": "M19",
        "title": "statwt reweighting restated from casadocs",
        "area": "area: calibration",
        "effort": "S",
        "files": ["core/src/reweight.rs", "python/rang/reweight.py"],
        "upstream": "casa6 master StatWtVarianceAndWeightCalculator::computeVariance, StatWtTVI::weight (read 2026-11-21). LGPL-2.0-or-later. Class c-src",
        "specs": "casadocs statwt task page (classic variance (v_r + v_i)/2, divisor N, WEIGHT as median of WEIGHT_SPECTRUM)",
        "alt": "The register estimates ~0 derived lines: restatement only.",
        "oracle": "Gate: WEIGHT and WEIGHT_SPECTRUM byte-identical on the apply-reweight fixtures",
        "deps": "none",
        "notes": "",
    },
    {
        "id": "M20",
        "title": "flagdata extend mode",
        "area": "area: flagging",
        "effort": "S",
        "files": [
            "core/src/flag_extend.rs",
            "python/rang/flag_extend.py",
            "tests/test_e0_refant_extend.py",
        ],
        "upstream": "casa6 9269a52 FlagAgentExtension.cc computeAntennaPairFlags (LGPL-2.1-or-later, AUI and ESO); casacore MSIter, BaseTabIter; CASA FlagDataHandler, FlagMSHandler",
        "specs": "casadocs flagdata task page (mode='extend', extendpols, growtime, growfreq, growaround, flagnearfreq, flagneartime; ntime/combinescans); CASA 6.7.6 probes as V8b did",
        "alt": "Paper-only.",
        "oracle": "Gate: e0 gate 2 (FLAG bit-identical to CASA 6.7.6.14); the casa_cube transcription in test_e0_refant_extend.py replaced by CASA archive comparisons",
        "deps": "none",
        "notes": "",
    },
    {
        "id": "M21",
        "title": "CARACal recipe, defaults and chain order restated",
        "area": "area: calibration",
        "effort": "M",
        "files": [
            "python/rang/core_pipeline.py",
            "python/rang/core_config.py",
            "python/rang/cal_chain.py",
            "python/rang/cal_apply.py",
            "python/rang/cal_selfcal.py",
        ],
        "upstream": "CARACal 8f7bb363 crosscal, polcal and selfcal workers, schema defaults, interpolation table. GPL-2.0 (only/or-later unstated). Class c-src",
        "specs": "caracal.readthedocs.io (worker and parameter reference, defaults); CARACal configuration files as user inputs (interface); published CARACal paper (Jozsa et al. 2020, ASCL/ADASS; to confirm by spec author); black-box CARACal runs already archived",
        "alt": "Recipe order and defaults are facts of a published workflow; keep rang's own decomposition.",
        "oracle": "Gate: c2e, c5, c6w chain tolerances against CARACal as shipped; core_config parse of every config in tests/data and recipes/ byte-identical; stage hashes unchanged",
        "deps": "M15, M16",
        "notes": "Large files, small derived share (~690 lines): rewrite the pieces named in files.csv, then reclassify.",
    },
    {
        "id": "M22",
        "title": "automatic reference antenna (WGS84 and CARACal get_refant)",
        "area": "area: calibration",
        "effort": "S",
        "files": ["python/rang/cal_refant.py"],
        "upstream": "msutils 1.2.0 wgs84_to_ecef (GPL-2.0-or-later up to 3.0.0); CARACal 8f7bb363 get_refant (c-src, GPL-2.0)",
        "specs": "NGA TR8350.2 (WGS84 definition, geodetic to ECEF); caracal.readthedocs.io refant: auto description; black-box CARACal choices on archived runs",
        "alt": "msutils is Apache-2.0 from 3.1.0 (licence to confirm on the 3.1.0 release): a permissive reference exists.",
        "oracle": "Gate: refant tests pick the same antenna as CARACal on every fixture; ECEF within 1e-9 m relative",
        "deps": "none",
        "notes": "",
    },
    {
        "id": "M23",
        "title": "sky-model formats (Tigger lsm.html writer; Tigger, Crystalball, DDFacet, killMS readers)",
        "area": "area: io",
        "effort": "M",
        "files": ["python/rang/formats/sky.py"],
        "upstream": "Tigger ModelClasses.renderAttrMarkup, ModelHTML.save (GPL-2.0-or-later); readers c-src from Tigger, Crystalball 0.4.3, DDFacet 1.0, killMS 3.3.0 (GPL-2.0); two codex-africanus regexes (BSD-3-Clause: keep with notice)",
        "specs": "Sample model files (formats as data); WSClean component-list documentation; LOFAR makesourcedb/BBS sky-model format documentation; Tigger run as black box (read our files, write its own)",
        "alt": "Drop the lsm.html writer and the Crystalball/DDFacet/killMS readers if not needed (owner decision 6 of the audit).",
        "oracle": "Gate: round trip of every sky fixture; Tigger reads rang's lsm.html with the same components; readers give identical component tables on the fixtures",
        "deps": "none",
        "notes": "",
    },
    {
        "id": "M24",
        "title": "killMS and H5parm solution formats",
        "area": "area: io",
        "effort": "S",
        "files": ["python/rang/formats/killms.py", "python/rang/formats/h5parm.py"],
        "upstream": "killMS 3.3.0 kMS.py, MergeSols.py field list (GPL-2.0); losoto 2.7.1 H5parm layout (GPL-3.0-or-later). Class c-src",
        "specs": "de Gasperin et al. 2019, A&A 622, A5 (LoSoTo, H5parm layout); LoSoTo documentation; solution files read as data (h5py dump); killMS files as data",
        "alt": "h5py (BSD-3-Clause) for I/O.",
        "oracle": "Gate: round trip and losoto/killMS read-back of files rang writes; arrays identical on the dfio fixtures",
        "deps": "none",
        "notes": "",
    },
    {
        "id": "M25",
        "title": "EIDOS comparison control in beam_holography.py",
        "area": "area: imaging",
        "effort": "S",
        "files": ["python/rang/beam_holography.py"],
        "upstream": "EIDOS 1.1.2 recon_par (_reconstruct). GPL-3.0",
        "specs": "Asad et al. 2021, MNRAS 502, 2970 (EIDOS, Zernike reconstruction); Zernike polynomials (textbook)",
        "alt": "Drop the control (it compares, users do not need it); also drop eidos from the beam extra.",
        "oracle": "Gate: if rewritten, reconstructed beams within 1e-6 of EIDOS on the holography fixtures; if dropped, the comparison test removed",
        "deps": "none",
        "notes": "Recommended: drop.",
    },
    {
        "id": "M26",
        "title": "breizorro-style clean mask",
        "area": "area: selfcal",
        "effort": "S",
        "files": ["python/rang/mask.py"],
        "upstream": "breizorro 0.2.0 breizorro.py make_noise_map and the mask steps (GPL-3.0, metadata 'GNU GPL v3'); noise map named after DDFacet MakeMask.py",
        "specs": "breizorro README and --help (behaviour); running-minimum / median-absolute-deviation noise maps (standard image statistics); binary morphology (scipy.ndimage docs, BSD); black-box breizorro runs",
        "alt": "scipy.ndimage (BSD-3-Clause) for filters and morphology.",
        "oracle": "Gate: masks identical to breizorro 0.2.0 on the breizorro-mask fixtures (research/breizorro-mask.md), or a written pixel tolerance",
        "deps": "none",
        "notes": "",
    },
    {
        "id": "M27",
        "title": "data facts: MeerKAT RFI lists, antenna positions, observatory table",
        "area": "area: infrastructure",
        "effort": "S",
        "files": ["python/rang/meerkat.py", "docs/_extra/interferometer/index.html"],
        "upstream": "oxkat 421d14c5 config.py L-band RFI lists (GPL-3.0, citing the SARAO MeerKAT Cookbook); simms ad6d0a4a meerkat.itrf.txt and kat7/vla-c/wsrt (GPL-2.0-only); casacore-data 20250826 observatories (licence not checked). meerkat.py's katdal helpers are BSD-3-Clause (keep the notice)",
        "specs": "Frequency allocations of the emitters (ITU Radio Regulations; GNSS interface documents for GPS/GLONASS/Galileo/BeiDou; ADS-B 1090 MHz; GSM/LTE bands), MeerKAT RFI measurements in the literature (spec author to cite); SARAO-published MeerKAT antenna positions (source and licence to confirm); observatory positions from each observatory's own publication or astropy's site registry (licence to confirm)",
        "alt": "Regenerate each list and table from primary sources by a script that records where every number comes from.",
        "oracle": "Gate: each regenerated list compared with the old one, differences listed and justified; flagging stage hashes on the fixtures unchanged or rebaselined with a note; positions within 1 mm of the old file",
        "deps": "none",
        "notes": "Also covers python/rang/data/meerkat.itrf.txt, data/meerkat.itrf.txt (include_str! in gemclean/sim.rs), data/kat7|vla-c|wsrt.itrf.txt, python/rang/data/casacore_observatories.json (no register row: data).",
    },
    {
        "id": "M28",
        "title": "oracle tools transcribing AOFlagger, Tricolour, CARACal, applycal",
        "area": "area: infrastructure",
        "effort": "S",
        "files": [
            "tools/oracles/aoflagger/st_bridge.py",
            "tools/oracles/aoflagger/posthoc/s1_values.py",
            "tools/oracles/aoflagger/tricolour_dump.py",
            "tools/oracles/casa/crosscal.py",
            "tools/oracles/w3b/angles_memory.py",
        ],
        "upstream": "AOFlagger 3.5 SumThresholdMissing (GPL-3.0); Tricolour 0.2.1 (BSD-3-Clause); CARACal 8f7bb363 crosscal_worker calls (GPL-2.0); an old copy of applycal._field_angles (c-src)",
        "specs": "Not shipped in the package. Options: keep as GPL-marked repository tools (their SPDX lines stay), replace with calls to the upstream binaries as black boxes, or delete when their campaigns are closed",
        "alt": "Call AOFlagger/CARACal themselves instead of transcriptions.",
        "oracle": "Gate: the campaigns they serve are closed or reproduce from the replacements",
        "deps": "M16 (angles_memory)",
        "notes": "Not needed for an MIT package; needed for an MIT repository.",
    },
    {
        "id": "M29",
        "title": "relicense step: MIT for the whole package",
        "area": "area: infrastructure",
        "effort": "S",
        "files": [],
        "upstream": "-",
        "specs": "research/mit-relicense-audit.md section 5 step 7",
        "alt": "-",
        "oracle": "Gate: audit re-run (classify.py; every shipped file class a, c or b-permissive); test_spdx_headers.py rule changed so no GPL term is allowed in shipped files; expert review recorded",
        "deps": "every other unit",
        "notes": "LICENSE (MIT text); pyproject.toml license; core/, core/py and root Cargo.toml license fields; CITATION.cff; CONTRIBUTING.md; README; docs/licence.md; THIRD-PARTY-NOTICES.txt (permissive notices kept, GPL ones removed); spdx.py/spdx.csv/files.csv; notebooks, examples and docs without SPDX lines; research/results CARACal YAML copies and data/*.itrf.txt marked GPL or removed.",
    },
]


def load():
    with open(REG, encoding="utf-8") as f:
        reg = {r["path"]: r for r in csv.DictReader(f)}
    with open(SPDX, encoding="utf-8") as f:
        spdx = {r["path"]: r for r in csv.DictReader(f)}
    return reg, spdx


# Owner, 2026-12-09: S/M units that touch no v0.7.0 work moved to v0.9.0 (plan section 9).
MOVED_V090 = {"M5", "M14", "M19", "M20", "M23", "M24", "M25", "M28"}


def main():
    reg, spdx = load()
    nonmit = {p for p, r in reg.items() if r["class"] in ("b-copyleft", "c-src", "d")}
    nonmit |= {p for p, r in spdx.items() if r["class"] in ("b-copyleft", "c-src", "d")}
    assigned = {}
    for u in U:
        for f in u["files"]:
            assert f not in assigned, f
            assigned[f] = u["id"]
    left = nonmit - set(assigned)
    extra = set(assigned) - nonmit
    print("unassigned:", sorted(left))
    print("not non-MIT:", sorted(extra))
    assert not left and not extra
    tot = {}
    for u in U:
        L = D = 0
        for f in u["files"]:
            r = reg.get(f)
            if r:
                L += int(r["lines"])
                D += int(r["derived_lines_est"] or 0)
            else:
                p = f"{REPO}/{f}"
                L += len(
                    Path(p).read_text(encoding="utf-8", errors="replace").splitlines()
                )
        u["lines"], u["derived"] = L, D
        u["cls"] = ", ".join(
            sorted({(reg.get(f) or spdx.get(f))["class"] for f in u["files"]})
        )
        ms = "v0.8.0" if u["effort"] == "L" or u["id"] == "M29" else "v0.7.0"
        if u["id"] in MOVED_V090:
            ms = "v0.9.0"
        u["milestone"] = ms
        t = tot.setdefault(ms, [0, 0, 0])
        t[0] += 1
        t[1] += L
        t[2] += D
    print(tot)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(U, indent=1), encoding="utf-8")
    for u in U:
        print(
            f"| {u['id']} | {u['title']} | {len(u['files'])} | {u['lines']:,} | {u['derived']:,} | {u['cls']} | {u['effort']} | {u['milestone']} |"
        )


if __name__ == "__main__":
    main()
