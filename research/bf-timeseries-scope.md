# BF: beamformed time series, scoping note (issue #19)

Issue #19 (gijzelaerr/rang-core, milestone "Later"): filterbank input,
incoherent dedispersion, single-pulse search and folding, with GPU and CPU
paths; oracles PRESTO, DSPSR and Heimdall; gate "frozen per product on
simulated pulses and on public MeerTRAP or MeerTime data". Branch
`bf-scope-19`, host glacier, written 2026-12-05.

**Status: proposed. Nothing here is built or measured, except the probes in
section 9 and B0's reader half (section 10, engineering, no claim).** AGENTS.md makes time series "new scope, scoped in a note before
anything is built"; this is that note for the beamformed path. It follows
[v1-timeseries-scope.md](v1-timeseries-scope.md) (V1, 2026-11-11), which put
image-plane light curves first and deferred this path because no public
MeerKAT filterbank data were found. The image-plane products since shipped:
[ts-p1.md](ts-p1.md), [ts-p2.md](ts-p2.md), [ts-v-62.md](ts-v-62.md). Every
bound in section 5 is a proposal, frozen per product in its own protocol note
before that product's code. No novelty claim: every product here is a parity
port of a published tool.

## 0. The answer in brief

1. **Public MeerKAT search-mode data: still none found** (section 1). MeerTRAP
   candidate filterbanks are "shared on reasonable request"; TRAPUM keeps
   filterbanks internally and deletes most; MeerTime releases folded PSRFITS
   (MPTA, TPA) and TPA's dedispersed single-pulse PSRFITS (Zenodo, 34.7 GB).
   None of these is a dispersed filterbank that a dedispersion or
   single-pulse gate can read. Public non-MeerKAT SIGPROC filterbanks exist
   and are small (PRESTO's GBT tutorial file, the `your` test set, Lovell's
   FRB 20121102A pulses).
2. **Products, in order** (section 3): B0 SIGPROC filterbank reader and
   writer (infrastructure); B1 incoherent dedispersion, brute force, CPU and
   GPU; B2 single-pulse search (boxcar matched filter over DM-time); B3
   folding at a known ephemeris; B4 PSRFITS search-mode reader; B5 FDMT as a
   speed-up of B1, gated against B1.
3. **Oracles** (section 4): the tight gate is always an independent float64
   NumPy reference with a written convention; PRESTO 6.4.0 (GPL-2.0) is the
   main external oracle for B0-B3; TransientX (GPL-3.0) is the runnable CPU
   single-pulse oracle; DSPSR (AFL, release 2026-03-31) for folding;
   Heimdall (GPU, no releases, last update 2023-06-14) is a non-gating
   cross-check unless a CUDA host is booked. None is installed on glacier
   (probe, section 9).
4. **Gates** (section 5): exact or near-exact against the NumPy reference on
   simulated pulses; derived quantities (DM, arrival time, S/N, period,
   profile) against PRESTO at looser bounds, because conventions differ.
   GPU against CPU: bit-identical for integer (8-bit, 16-bit) input, a
   written relative bound for float input.
5. **B0's reader is built** (section 10): `rang.filterbank`, equal to
   sigpyproc 2.0.0 on header, length and data for five generated files.
6. **Kernel** (section 6): brute force first, in integer arithmetic where the
   input allows (exact), parallel over DM trials; FDMT later as a speed-up
   with brute force as its oracle; the tree algorithm not planned.
7. **Effort** (section 7): about 4-6 weeks of agent time for B0-B3 with
   oracles, CPU and GPU; B0 alone is about one day.
8. **Owner decisions** (section 8): whether to open #19 now and gate on
   simulations plus non-MeerKAT public files (which bends "MeerKAT first");
   whether to ask MeerTRAP or search the SARAO archive for MeerKAT
   filterbanks; which oracles to build; Heimdall's GPU; licence handling.

## 1. Public beamformed data (checked 2026-12-05)

Facts below come from web-search summaries and page fetches on 2026-12-05,
not from full readings, unless marked *(fetched)* (the page or record was
read directly). Each is to be checked again before a protocol quotes it.

### 1.1 MeerKAT

| Source | What is public | Format | Access | Usable for |
| --- | --- | --- | --- | --- |
| MeerTRAP (TUSE, commensal FRB/transient search) | candidate filterbanks are written per detection: 1024 channels, 306.24 µs at L band, 449.39 µs at S band, the dispersed pulse plus 0.5 s padding; PTUSE sub-array L band 4096 channels at 38.28 µs (FRB 20240619D paper, MNRAS 540 1685, *(fetched)*) | SIGPROC filterbank | **"shared on reasonable request to the corresponding author"** (same paper, data availability *(fetched)*); the 2022 MeerTRAP Galactic transients paper says the same (search summary). Zenodo 6047539 holds three FRBs' localisation maps and metadata only, no filterbanks (search summary) | B1-B2 real-data read, only through a request (owner or coordinator; agents may not ask) |
| TRAPUM (APSUSE, targeted pulsar searches) | nothing public found. APSUSE writes search-mode filterbanks without coherent dedispersion; most raw beams are deleted, only candidate beams kept (search summaries of TRAPUM Fermi and globular cluster papers) | SIGPROC filterbank | none found | none |
| MeerTime MPTA (4.5-year release) | folded archives: 8 s sub-integrations, 1024 phase bins, 4 polarisations; ToAs, templates (search summaries) | PSRFITS fold mode | MeerTime portal (pulsars.org.au), AAO Data Central; non-embargoed data public, embargo quoted as 18 months in one paper | not B1-B3 (already folded); a PSRFITS fold-mode reader, not planned |
| MeerTime TPA single-pulse census (Zenodo 10.5281/zenodo.18980771, CC BY 4.0, 34.7 GB in 12 zips *(fetched)*) | 1192 pulsars, about 1000 pulses each, sets of 256 consecutive pulses; **dedispersed**, Faraday-corrected, Stokes; 16 channels and 1024 bins per period by default (arXiv:2606.10807, HTML *(fetched)*) | PSRFITS (single-pulse, per-period) | anonymous | not B1-B2 (no dispersion left); a later single-pulse-statistics product only |
| SARAO archive | not checked: whether it serves PTUSE/APSUSE/TUSE beamformer products at all, and to whom | ? | SARAO account (owner) | owner decision 2 |

### 1.2 Not MeerKAT (for the reader, the oracle runs and development)

| Source | Content | Size, licence | Note |
| --- | --- | --- | --- |
| PRESTO search tutorial file `GBT_Lband_PSR.fil` (cv.nrao.edu/~sransom) | GBT L band search-mode data of a known pulsar, the input of PRESTO's own tutorial (readfile, rfifind, prepsubband, prepfold) | about 25 MB (search summary); licence not stated | the natural B0-B3 real-data development file: PRESTO's own commands on it are documented. Link not yet tested |
| `your` test data, Zenodo 3905426 *(fetched)* | `FRB180417.fil` (ASKAP, incoherent sum), `B0329+54.fil` (two single pulses, Greenburst backend; the page names no telescope) | 1.7 MB and 33.6 MB, CC BY 4.0 | an FRB and a pulsar pulse in two different headers; small enough for CI-adjacent checks |
| Lovell FRB 20121102A pulses, Zenodo 3974768 *(fetched)* | single-pulse SIGPROC filterbanks with a list of pulse times | 4.1 GB tar, CC BY 4.0 | a held-out real set for B2 (known pulse times, a published DM) |
| Zenodo 7555187 (FRB 20200120E burst storm) | 60 bursts, Stokes I filterbanks, **coherently dedispersed** at 87.7527, 5.12 µs | 16.6 GB, CC BY 4.0 | not MeerKAT (M81 is at Dec +69°, out of MeerKAT's sky); already dedispersed: not useful for B1 |
| LOFAR LTA beamformed | not checked (V1 named it as the natural LOFAR source) | ? | LOFAR in mind only (vision.md) |

**Consequence.** Issue #19's gate "on public MeerTRAP or MeerTime data"
cannot be met as written: no public MeerKAT dispersed search-mode data
exist that we found. The gates below use simulated pulses (development and
held-out) and the non-MeerKAT public files; a MeerKAT real-data read waits
for owner decision 2.

## 2. What users need

From the MeerKAT pipelines in use and what V1's survey found:

- **MeerTRAP** runs a real-time GPU pipeline (AstroAccelerate-based, then
  FETCH-style classification) on 1024-channel filterbanks; offline, people
  rerun **PRESTO** (`prepsubband`, `single_pulse_search.py`), **Heimdall**
  and **TransientX** on candidate files, and 2025 papers run TransientX and
  Heimdall side by side (V1 section 1). The AstroAccelerate and FETCH
  names are from memory, not verified this session.
- **TRAPUM** searches with PEASOUP (GPU acceleration search) and folds with
  PRESTO `prepfold` and PulsarX; MeerTime folds with DSPSR and times with
  PSRCHIVE/tempo2. From memory, not verified this session; only "PTUSE
  records MeerTime's fold-mode data" and "APSUSE records TRAPUM's
  filterbanks" come from this session's search summaries.
- What a user of an agentic repository asks for first: "read this `.fil`,
  show me the dynamic spectrum, dedisperse it at DM x, is there a pulse,
  fold it at this ephemeris". Readers, a dedispersed time series, a
  single-pulse candidate list with S/N, DM, time and width, and a folded
  profile are the common core of every pipeline above. Acceleration search,
  coherent dedispersion, RFI excision specific to beamformed data and
  machine-learned classification are later and each needs its own note.
- What rang can add (not a claim; a hypothesis for a later proposal): one
  cross-platform install (Windows, macOS, Linux wheels) with GPU and CPU paths
  that agree within a written tolerance, readable by an agent. PRESTO,
  DSPSR and Heimdall are Linux-first and Heimdall is CUDA-only.

## 3. Products, in order

| ID | Product | Command (working name) | Depends on | Oracle (section 4) |
| --- | --- | --- | --- | --- |
| B0 | SIGPROC filterbank reader and writer: header (all standard keys), data for `nbits` 1, 2, 4, 8, 16, 32 (float), `nifs` 1, either sign of `foff`; missing `nsamples` computed from the file size | `rang.filterbank` (Python), `rang_core::filterbank` (Rust) | none | sigpyproc 2.0.0, PRESTO `readfile` 6.4.0, an independent pure-Python writer |
| B1 | Incoherent dedispersion: a DM-time array over a DM grid, and one time series at one DM; brute force; CPU and GPU | `rang-core dedisperse` | B0 | NumPy float64 reference; PRESTO `prepdata`/`prepsubband` |
| B2 | Single-pulse search: per DM trial, boxcar widths 1..2^k samples, running-median baseline and robust σ, candidates above a threshold, clustered over DM and time | `rang-core singlepulse` | B1 | NumPy reference; PRESTO `single_pulse_search.py`; TransientX; Heimdall (non-gating) |
| B3 | Folding at a known ephemeris (period, period derivative, DM; or a tempo2 predictor later): sub-integrations × channels × phase bins | `rang-core fold` | B0, B1's delay rule | NumPy reference; PRESTO `prepfold -nosearch`; DSPSR `-c P -D DM` (to the profile, not the archive bytes) |
| B4 | PSRFITS search-mode reader (MeerKAT PTUSE's native search mode; Parkes, GBT) | inside B0's API | B0 | PRESTO `readfile`, `your` 0.6.7 |
| B5 | FDMT dedispersion (Zackay & Ofek 2017, arXiv:1411.5373), CPU and GPU | option of B1 | B1 | B1's brute force (same delay rule) |

**Not planned without a note of its own:** acceleration search, coherent
dedispersion (needs voltages), RFI excision for beamformed data, candidate
classification, tempo2 predictors and timing.

**Why B0 first.** It is pure infrastructure, every later product reads
through it, its oracle is exact (bytes and header values), it costs minutes of
compute, and it makes no scientific claim; it merges on ordinary checks
(AGENTS.md, Claims).

## 4. Oracles and versions

| Oracle | Version to pin | Licence | Role | Install (none on glacier today) |
| --- | --- | --- | --- | --- |
| NumPy reference in the scorer | the repository's NumPy | BSD | the tight gate for B1-B3: own delay rule, own sums in float64 or integers, independent of the Rust code | none |
| Independent pure-Python SIGPROC writer | in `tests/` | (rang) | B0 round trips; written from the SIGPROC format document, not from rang's reader | none |
| sigpyproc | 2.0.0 (PyPI, py3-none-any, Python ≥ 3.12, MIT; pulls numba, matplotlib, seaborn, h5py) | MIT | B0 header and data parity | an isolated venv, run as an oracle script; **not** a rang dependency |
| PRESTO | v6.4.0 (2026-11-28) | GPL-2.0 (COPYING is the GPL v2 text; whether "or later" applies is not established) | B0 `readfile`; B1 `prepdata`/`prepsubband`; B2 `single_pulse_search.py`; B3 `prepfold` | WSL Docker image `rang-presto:6.4.0` built from source (FFTW, PGPLOT, cfitsio, TEMPO); about 1 day |
| TransientX | v0.1 (2024-03-14; master pushed 2026-07-24: pin a commit) | GPL-3.0 | B2, CPU, the runnable single-pulse oracle | WSL Docker; about half a day |
| DSPSR (with PSRCHIVE) | release tarball `dspsr-2026-03-31` (SourceForge, updated 2026-08-24) | Academic Free License (SourceForge page) | B3 folded profile | WSL Docker; 1-2 days (PSRCHIVE, tempo2) |
| Heimdall | SourceForge `heimdall-astro`, no releases, last update 2023-06-14: pin a commit; licence not stated on the page | ? | B2 GPU cross-check, non-gating | needs CUDA; glacier's GPU is booked (F8); nash's GPUs not checked |
| `your` | 0.6.7 (PyPI; GitHub tag 0.6.8) | GPL-3.0 | B4 PSRFITS search-mode parity | venv |

**Licence rule.** Every rang source file carries an SPDX MIT line and the
pre-push hook enforces the MIT relicense register
(`research/results/mit-relicense-audit/files.csv`), while
`core/Cargo.toml` still declares `GPL-3.0-only`; the aim is MIT where
possible (vision.md). Kernels are written from the
format documents, the published algorithms (Zackay & Ofek for FDMT) and the
oracles' observed behaviour, as V8 decided for CASA; no oracle source is
copied.

**Convention differences that set the looser bounds.**

- Dispersion constant: SIGPROC, Heimdall and most FRB codes use
  4.148808e3 s MHz² pc⁻¹ cm³; PRESTO uses DM/(0.000241 f²), i.e.
  4.149378e3 (`delay_from_dm`, `src/dispersion.c` line 38, master read
  2026-12-05). The constants differ by 1.37e-4, so a DM read by PRESTO is 1.4e-4 relatively off rang's
  for the same delays.
- Reference frequency (top of band, centre, or infinite) and channel
  frequency (centre or edge; SIGPROC `fch1` is the first channel's centre).
- Rounding of fractional sample delays (nearest or floor), and edge samples
  (dropped or padded).
- S/N definitions (boxcar normalisation, baseline and σ estimators).

rang's rule is written once (section 6), and each external comparison
converts to the oracle's convention before scoring.

## 5. Frozen-gate shape (proposed; each product freezes its own)

Each product gets a protocol note in the house form
([ts-v-62.md](ts-v-62.md) is the template): hypothesis, simulation with
seeds `bf-<id>-dev` and `bf-<id>-held` (held-out generated after the code
freeze and read once), arms, gates with bounds, teeth checks, a decision rule
named before any result, amendments dated and labelled post hoc.

**Simulation** (`examples/bf_sim.py`, NumPy, own truth): Gaussian noise of
known σ per channel, a bandpass, quantisation to the arm's `nbits`;
injected pulses with known DM, arrival time at infinite frequency, width,
fluence, spectral index and scattering time; a periodic pulsar with known P,
Ṗ, DM and profile; narrow-band and zero-DM RFI in a separate arm only.
MeerKAT-like settings: 1024 channels over 856-1712 MHz at 306.24 µs
(MeerTRAP L band) and 4096 channels at 38.28 µs (PTUSE), as stated in
section 1.1.

| Product | Gate against the NumPy reference (tight) | Gate against PRESTO (derived) | Recovery on simulation |
| --- | --- | --- | --- |
| B0 | header values equal; data byte-identical after unpacking, every `nbits`; round trip writer → reader → writer byte-identical | `readfile` header values equal (after unit conversion); sigpyproc's data array equal | n/a |
| B1 | integer input: DM-time array **bit-identical**; float input: relative L∞ ≤ 1e-6 | PRESTO `prepsubband` series at the same DMs, in PRESTO's constant and reference: correlation ≥ 0.9999 and peak index equal (bound to be set by the dev arm, frozen before held-out) | peak DM within one trial, peak time within one sample of the truth |
| B2 | candidate list equal (DM, time, width, S/N within 1e-6) | for every injected pulse with true S/N ≥ 8 found by PRESTO and TransientX: DM within one trial, time within the larger width, S/N within 10 % (to freeze from dev) | ≥ 95 % of pulses with true S/N ≥ 8 recovered; false alarms on the noise-only arm within 3 Poisson σ of the Gaussian expectation at the threshold |
| B3 | folded cube equal within 1e-9 relative (float64) | `prepfold -nosearch` and DSPSR profiles: normalised L∞ ≤ 1e-3 of the peak after aligning by the stated phase convention | profile S/N within 3σ of the analytic expectation |
| GPU (B1, B2, B5) | against the CPU path: bit-identical on integer input; relative L∞ ≤ 1e-6 on float input | n/a | n/a |
| B5 | against B1 brute force: the FDMT DM grid differs from brute force's, so the gate is per FDMT trial against brute force at the same delays, bit-identical on integer input | n/a | as B1 |

**Real-data reads (not numeric gates):** PRESTO's tutorial file (the known
pulsar's period and DM recovered as in the tutorial); the `your` test set
(FRB180417 and the B0329+54 pulses found at their published DMs); Lovell's
FRB 20121102A pulses as a held-out set (every listed pulse time found).
A MeerKAT read only after owner decision 2.

**Cost (reported, not gated, labelled as a small cut):** wall time and
memory against PRESTO and TransientX at the same thread count, and the
GPU path against the CPU path, on one simulated minute of MeerTRAP-like
data.

## 6. Rust kernel design

**Delay rule (written once).** `delay_c(DM) = K · DM · (f_c⁻² − f_ref⁻²)`
with `K = 4.148808e3 s MHz² pc⁻¹ cm³`, `f_c` the channel centre from `fch1`
and `foff`, `f_ref` the highest channel centre (the SIGPROC and Heimdall
habit), shift `s_c = round_half_away(delay_c / tsamp)`, output length
`nsamples − s_max`. Settable K and f_ref so oracle runs can match PRESTO.

**Brute force (B1, the reference).** For each DM trial and output sample,
sum channel `c` at sample `t + s_c(DM)`. Cost `N_DM · N_chan · N_t`: for
MeerTRAP L band (1024 channels, 3,266 samples/s) and 2,000 trials, 6.7e9
additions per second of data. Layout: time-major channel blocks, a tile of
DM trials × time samples per task, rayon over tiles; channels accumulated in
order so the result does not depend on the thread count.

- **Exactness.** 8-bit input summed in `u32`: the maximum is 255 × 4096 =
  1,044,480, below 2²⁴ (16,777,216), so it is also exact in `f32`; 16-bit
  input in `u32`/`i64`. Integer sums are associative, so CPU threads, SIMD
  and the GPU give bit-identical results: the GPU tolerance on integer input
  is zero. Float (`nbits` 32) input is summed in `f64` in a fixed channel
  order on the CPU; the GPU in `f32` gets the written 1e-6 relative bound
  (or `f64` where the adapter supports it, as X2's gridder does).
- **GPU.** The existing wgpu plumbing (`core/src/gpu`, X2,
  [x2-wgpu.md](x2-wgpu.md)) behind the `gpu` feature: one compute shader
  per DM tile with the channel block in workgroup memory. CUDA is not used,
  so Windows, macOS and Linux all have the GPU path; the CPU path is always
  built.

**FDMT (B5, the speed-up).** Zackay & Ofek's fast dispersion measure
transform: `N_t · N_f · log₂ N_f` for the dyadic merges plus the output
trials; for 1024 channels and 2,000 trials the operation count is about
100-200× below brute force (estimate, not measured). Its DM grid is set by
the transform, so it is gated against brute force evaluated at the same
delays, not at the same DMs. Merge only on that gate and a small-cut timing.

**Tree (Taylor 1974) not planned:** it assumes a linear sweep within
sub-bands and needs piecewise correction; FDMT covers the same need with an
exact quadratic delay at each level.

**Single pulse (B2).** Per DM series: running-median baseline over a
window of the user's choice, σ from the median absolute deviation, boxcar
filters from prefix sums (exact in `i64` for integer input), widths 1, 2,
4, ... 2^k; S/N = sum / (σ √w); candidates above threshold clustered
friends-of-friends over (DM, time). Output a CSV/JSON candidate list and,
per candidate, a dedispersed dynamic-spectrum cut for an agent or a human
to look at.

**Fold (B3).** Phase from the ephemeris at each sample's time
(topocentric; barycentring out of scope at first, documented as a refusal),
nearest-bin accumulation, sub-integrations × channels × bins in `f64`.

**Where it lives.** `core/src/filterbank.rs` (B0), `core/src/dedisperse.rs`
(B1, B5), `core/src/singlepulse.rs` (B2), `core/src/fold.rs` (B3); bindings
in `core/py/src/`; Python orchestration and the CLI in
`python/rang/filterbank.py` and `core_cli.py`. The MeerKAT boundary:
SIGPROC `telescope_id` and the header's frequency range are checked and
anything not MeerKAT-like is accepted with a warning, not refused, since
the development files are not MeerKAT (owner decision 1).

## 7. Effort (estimate)

| Piece | Agent time | Compute |
| --- | --- | --- |
| B0 reader and writer, tests, sigpyproc and `readfile` oracle receipts | 1 day (2 with `readfile`, which needs the PRESTO image) | minutes |
| PRESTO 6.4.0 image in WSL, TransientX image | 1.5 days | one build each |
| B1 CPU and GPU, protocol, simulation, gates | 4-5 days | hours on a small cut |
| B2 with protocol | 4-5 days | hours |
| B3 with DSPSR image and protocol | 4-5 days | hours |
| B4 | 2 days | minutes |
| B5 FDMT | 3-4 days | hours |

About 4-6 weeks for B0-B3; no heavy campaign, no large download (the public
files total under 5 GB, the Lovell set being 4.1 GB of it).

## 8. Owner decisions

1. **Open #19 now, gated on simulations plus non-MeerKAT public files?**
   No public MeerKAT search-mode data were found, so "MeerKAT first" can
   only be kept by waiting. Recommendation: yes for B0 now (infrastructure,
   no claim), B1-B3 after P1-era work the owner ranks higher, with MeerKAT
   simulated settings and a MeerKAT read added when data arrive.
2. **MeerKAT data.** Either the owner (or the coordinator, on the owner's
   word) asks the MeerTRAP authors for candidate filterbanks (for example the
   FRB 20240619D files or the twelve Galactic transients), or searches the
   SARAO archive with the owner's account for beamformer products. Agents
   may not ask (brief).
3. **Oracles.** Build PRESTO 6.4.0 and TransientX images in WSL (1.5 days,
   a few GB on D:); DSPSR later for B3. Heimdall: non-gating unless a CUDA
   GPU is booked for it (glacier's is booked; nash's not checked).
4. **Licence.** rang's files are SPDX MIT (Cargo.toml still says
   GPL-3.0-only). PRESTO is GPL-2.0 (whether "or later" applies is not
   established) and TransientX and `your` GPL-3.0: oracles only, run as
   binaries, nothing copied; rang's kernels written from documents and
   papers. Confirm, given the MIT aim.
5. **Order.** B0, B1, B2, B3, then B4 and B5; or B3 (folding) before B2 if
   pulsar users come first.

## 9. Probes run for this note (2026-12-05, glacier)

| Probe | Result |
| --- | --- |
| `gh issue view 19` | as quoted above; no comments |
| PRESTO `src/dispersion.c` (master) | `delay_from_dm` returns `dm / (0.000241 * f * f)` |
| GitHub API, oracles | PRESTO GPL-2.0, v6.4.0 2026-11-28; sigpyproc3 (FRBs/sigpyproc3) MIT, v2.0.0 2026-10-17; `your` GPL-3.0, release 0.6.8 2025-04-27; TransientX GPL-3.0, v0.1 2024-03-14, master pushed 2026-07-24 |
| SourceForge pages | Heimdall: no licence stated, last update 2023-06-14; DSPSR: AFL, `dspsr-2026-03-31.tar.gz`, updated 2026-08-24 |
| PyPI | sigpyproc 2.0.0, one py3-none-any wheel, Python ≥ 3.12, dependencies listed in section 4; `your` 0.6.7 |
| WSL on glacier: `which prepfold readfile dspsr heimdall`, `find` over home and `/opt`, Docker images | **none installed**; no PRESTO, DSPSR, Heimdall or TransientX image |
| Zenodo records 3905426, 3974768, 7555187, 18980771 | as in section 1 *(fetched)* |
| MNRAS 540 1685 (FRB 20240619D) data availability | "will be shared on reasonable request" *(fetched)* |
| arXiv:2606.10807 HTML | TPA single pulses: PSRFITS, dedispersed, 16 channels, 1024 bins *(fetched)* |

## 10. B0, first piece: the SIGPROC reader (implemented 2026-12-05)

Engineering, no claim; merges on ordinary checks.

- **Code.** `core/src/filterbank.rs` (header parser and unpacker, written
  from the SIGPROC format description), bindings
  `rang._core.filterbank_header` and `filterbank_read`
  (`core/py/src/filterbank.rs`), `rang.filterbank.read_header` and `read`
  (`python/rang/filterbank.py`): float32 data `(samples, nifs, nchans)`,
  channel frequencies `fch1 + i·foff`.
- **Scope of this piece.** `nbits` 8 (unsigned, or signed with `signed` =
  1), 16 (unsigned), 32 (float); any `nifs`; either sign of `foff`;
  `FREQUENCY_START`/`END` skipped. `nsamples` from the file size (the
  header's value kept as read); a trailing partial sample is not read and
  warns. Refused with ValueError: 1, 2 and 4 bits (bit order differs
  between writers, unchecked), unknown keywords (sigpyproc 2.0.0 instead
  keeps them as raw bytes under `unknown_keys`), signed 16-bit, a file
  without `HEADER_START`. The writer (B0's second half) is not built yet.
- **Tests.** Rust: 5 unit tests (`cargo test -p rang-core filterbank`).
  Python: `tests/test_bf_filterbank.py`, 16 round trips through an
  independent struct-based writer (`nbits` 8/8 signed/16/32 × `nifs` 1, 2
  × `foff` ±), header `nsamples` kept and file size used with a trailing
  partial sample, frequency flags, refusals.
- **Oracle (sigpyproc 2.0.0, isolated venv, public PyPI).**
  `tools/oracles/bf/sigpyproc_dump.py` writes five files with sigpyproc's
  own header encoder (a second independent writer: 1024 × 600 u8 with
  negative `foff`, 64 × 257 u8 with positive `foff`, 64 × 129 signed i8,
  4096 × 33 u16, 256 × 100 f32; seed 20261205) and reads them with
  sigpyproc (`parse_header`, `FilReader.read_block`): it reads its own
  writing back equal in all five (wall 5.0 s, glacier).
  `tools/oracles/bf/compare_filterbank.py` reads the same files with
  rang: **pass in all five**: every header keyword sigpyproc parsed equal
  (13 or 14 per file), header length and `nsamples` equal, data equal
  element by element (max |Δ| 0). Receipt
  [results/bf-b0/sigpyproc-parity.json](results/bf-b0/sigpyproc-parity.json)
  (wall 0.55 s, glacier). The generated files (6 MB) are not archived;
  the dump script regenerates them from its seed.
- **Checks.** `pytest tests/test_bf_filterbank.py`: 19 passed, none skipped (worktree venv, glacier). `tools/check_all.py --quick` PASS (1,165 s, lock wait of
  about 95 min excluded; glacier); branch CI `tests` and `docs` green on
  the B0 commit.
- **Known gap:** a file with a frequency table (`fchannel` entries) and no
  `fch1`/`foff` parses, but `frequencies_mhz()` raises KeyError; such
  files are not yet supported.
- **Not done:** PRESTO `readfile` parity (needs the PRESTO image, owner
  decision 3); public real files (`your` test set, PRESTO's tutorial file):
  no download made for this piece.

## 11. For the coordinator

- **Implemented and measured:** B0's reader half (section 10), engineering,
  no claim; merges on ordinary checks. Everything else in this note is
  proposed.
- **Compute:** one quick check, cargo and pytest runs, the sigpyproc
  oracle (seconds). Downloads: web pages and sigpyproc 2.0.0 into an
  isolated scratch venv; no data (the Zenodo index fetch returned the HTML
  page, not the file).
- **Remaining B0 work** (no owner decision needed except the PRESTO
  image): the writer; 1-, 2-, 4-bit data with the bit order checked against
  sigpyproc and PRESTO; PRESTO `readfile` parity; a first read of a real
  public file (the `your` test set, 35 MB, CC BY 4.0), the most likely place
  for the reader to fail first, since unknown keywords are refused and both
  test writers share one keyword list.
- **No new dependencies:** sigpyproc lives only in the oracle's isolated
  venv.
- Owner decisions 1-5 above; decision 2 is the only way to a MeerKAT
  real-data read.
