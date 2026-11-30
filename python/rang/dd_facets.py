# SPDX-License-Identifier: MIT
"""The facet direction-dependent (DD) convention (issue #15; owner decision
2026-11-28, research/dd15-beam-gate.md section 12).

- **The beam goes in the model.** Facet models hold apparent fluxes: the
  catalogue flux times the nominal primary beam B_nom at the component
  (DD4 section 3). The image gains therefore carry no beam factor.
- **The pins are kept.** Each off-axis facet's catalogue component holds its
  flux (DD3c); the minor cycle never searches the pin box. The image gains
  are DD11's rule Q: unit amplitude with the solved phase in cycles 0-1,
  the solved gains from cycle 2, and an untrusted gain (flagged, or an
  amplitude outside [1/3, 3]) replaced by 1.
- **Facets below half power** (B_nom < 0.5 at the facet centre) are a known
  limitation: no rule tested in DD14-DD15 holds such a facet's flux. Their
  flux is labelled uncalibrated. `low_beam="report"` (the default) keeps them
  as DD directions and labels them; `low_beam="exclude"` leaves them out of
  the DD solutions by merging their model into direction 0 (the
  direction-independent term), so their visibilities take d0's gains.
  DD9 measured a merge of d3 into d1 on simulation O: it tamed d3 and raised
  d2's error by 37 %, so "exclude" is an option, not the default.

`solve_dd` (cal_gain.py) is unchanged; this module only prepares its
inputs and reads its outputs.
"""

import math

import numpy as np

LOW_BEAM_THRESHOLD = 0.5  # the nominal beam's half-power point (DD15 section 2)
TRUST = (1.0 / 3.0, 3.0)  # DD11's rule U: trusted amplitudes
UNIT_CYCLES = 2  # rule Q: unit-amplitude image gains in cycles 0-1
LOW_BEAM_POLICIES = ("report", "exclude")
L_BAND_THETA_ARCMIN = 57.5  # Mauch et al. 2020: theta_b at 1.5 GHz
L_BAND_REF_HZ = 1.5e9


def mauch_power_beam(rho_deg, freq_hz):
    """MeerKAT L-band nominal power beam (Mauch et al. 2020): B(rho) =
    [cos(1.189 pi x) / (1 - 4 (1.189 x)^2)]^2 with x = rho / theta_b and
    theta_b = 57.5' x (1.5 GHz / nu). `rho_deg` may be an array."""
    theta = L_BAND_THETA_ARCMIN * (L_BAND_REF_HZ / float(freq_hz))
    x = 1.189 * np.asarray(rho_deg, float) * 60.0 / theta
    denom = 1.0 - 4.0 * x * x
    near = np.abs(denom) < 1e-12
    val = np.cos(math.pi * x) / np.where(near, 1.0, denom)
    return np.where(near, (math.pi / 4) ** 2, val * val)


def high_beam(b_nom, threshold=LOW_BEAM_THRESHOLD):
    """True per direction where B_nom >= threshold. Direction 0 (the phase
    centre, the direction-independent term) is always high."""
    b = np.asarray(b_nom, float)
    out = b >= threshold
    if out.size:
        out[0] = True
    return out


def untrusted(gains, flags, trust=TRUST):
    """(..., ndir) True where a gain cell is flagged or either hand's
    amplitude is outside `trust`. `gains` is (..., ndir, 2), `flags` (..., ndir)."""
    a = np.abs(gains)
    return (np.asarray(flags) != 0) | (a < trust[0]).any(-1) | (a > trust[1]).any(-1)


def pinned_image_gains(gains, flags, cycle, trust=TRUST, unit_cycles=UNIT_CYCLES):
    """Rule Q, the convention's image gains for one cycle: g/|g| while
    `cycle < unit_cycles`, the solved g after; untrusted cells -> 1.
    Returns (image gains, untrusted mask)."""
    gains = np.asarray(gains)
    bad = untrusted(gains, flags, trust)
    g = gains / np.abs(gains) if cycle < unit_cycles else gains
    return np.where(bad[..., None], 1.0 + 0j, g), bad


class LowBeamPlan:
    """Which directions are solved, and how flux is labelled, under a low-beam
    policy. `b_nom` per direction (index 0 is the phase centre)."""

    def __init__(self, b_nom, policy="report", threshold=LOW_BEAM_THRESHOLD):
        if policy not in LOW_BEAM_POLICIES:
            raise ValueError(f"low_beam must be one of {LOW_BEAM_POLICIES}")
        self.b_nom = np.asarray(b_nom, float)
        self.policy = policy
        self.threshold = float(threshold)
        self.high = high_beam(self.b_nom, threshold)
        self.low = [int(d) for d in np.nonzero(~self.high)[0]]
        if policy == "exclude":
            self.solved = [int(d) for d in np.nonzero(self.high)[0]]
        else:
            self.solved = list(range(self.b_nom.size))

    @property
    def ndir(self):
        return int(self.b_nom.size)

    def solve_models(self, models):
        """(rows, chans, ndir, 4) -> (rows, chans, nsolved, 4): under
        "exclude" each low direction's model is added to direction 0's."""
        models = np.asarray(models)
        if models.shape[2] != self.ndir:
            raise ValueError(
                f"models have {models.shape[2]} directions, plan {self.ndir}"
            )
        if self.policy == "report" or not self.low:
            return models
        out = models[:, :, self.solved].copy()
        for d in self.low:
            out[:, :, 0] += models[:, :, d]
        return out

    def full_gains(self, gains, flags):
        """Solved (..., nsolved, 2) gains and (..., nsolved) flags -> every
        direction's; an excluded direction takes direction 0's."""
        gains, flags = np.asarray(gains), np.asarray(flags)
        if self.policy == "report" or not self.low:
            return gains, flags
        src = [
            self.solved.index(d) if d in self.solved else 0 for d in range(self.ndir)
        ]
        return gains[..., src, :], flags[..., src]

    def flux_labels(self):
        """Per direction: "calibrated", or the uncalibrated label with why."""
        out = {}
        for d in range(self.ndir):
            if self.high[d]:
                out[f"d{d}"] = "calibrated"
            else:
                how = (
                    "merged into d0" if self.policy == "exclude" else "solved, not held"
                )
                out[f"d{d}"] = (
                    f"uncalibrated: B_nom {self.b_nom[d]:.3f} < {self.threshold} ({how})"
                )
        return out

    def record(self):
        return {"policy": self.policy, "threshold": self.threshold,
                "b_nom": [float(b) for b in self.b_nom], "low": self.low,
                "solved": self.solved, "flux": self.flux_labels(),
                "rule": "research/dd15-beam-gate.md section 12"}  # fmt: skip
