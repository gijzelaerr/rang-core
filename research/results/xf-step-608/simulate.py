# SPDX-License-Identifier: MIT
"""#608 Amendment 2, test 1. Run from the repository root with snel._core built."""

import csv
import gzip
import io
from itertools import product
from pathlib import Path

import numpy as np
from snel import cal_pol, simtruth

OUT = Path("outputs/xf-step-608")
WIDTH = 544e6 / 1024
FREQ = 544e6 + WIDTH * (np.arange(1024) + 0.5)
UPPER = (FREQ - WIDTH / 2 >= 960e6) & (FREQ + WIDTH / 2 <= 1029.7e6)
NOISE = 0.05  # Jy per real or imaginary component
CASES = list(product((0, 130, 360), (0, 700, 800, 900), (608, 609, 610)))


def calibrator():
    """The #527 fixture with the same polarisation in the sky and solve model."""
    nant, dumps = 10, 6
    a1, a2 = np.triu_indices(nant, 1)
    t = np.repeat(np.arange(dumps), len(a1))
    pa = np.linspace(-1.0, 1.2, dumps)[t]
    chi = 0.576
    stokes = 10.0 * np.array([1, 0.098 * np.cos(2 * chi), 0.098 * np.sin(2 * chi), 0])
    sky = np.broadcast_to(simtruth.stokes_coherency(stokes), (len(t), 1, 4))
    model = simtruth.rotate(sky, pa, pa).repeat(len(FREQ), axis=1)
    return cal_pol.Loaded(
        ms=Path("synthetic.ms"),  # Metadata only. Both solves take arrays.
        field_id=0,
        rows=np.arange(len(t)),
        cols={
            "ANTENNA1": np.tile(a1, dumps),
            "ANTENNA2": np.tile(a2, dumps),
            "TIME": t.astype(float),
            "SCAN_NUMBER": np.ones(len(t), int),
        },
        data=np.empty(model.shape, np.complex64),
        model=model.astype(np.complex64),
        weights=np.full(model.shape, NOISE**-2, np.float32),
        flag=np.zeros(model.shape, bool),
        flag_row=np.zeros(len(t), bool),
        freq=FREQ,
        nant=nant,
        names=[f"m{a:03d}" for a in range(nant)],
        positions=np.zeros((nant, 3)),
        time_bin=np.zeros(len(t), np.int64),
        keys=[(0, 0)],
        angles=None,
    )


def ramp(delay_ns):
    return np.exp(2j * np.pi * delay_ns * 1e-9 * (FREQ - FREQ.mean()))


def inject(ld, delay_ps, step_mhz, seed):
    rng = np.random.default_rng(
        np.random.SeedSequence(seed, spawn_key=(delay_ps, step_mhz))
    )
    truth = np.exp(0.6j) * ramp(delay_ps / 1000)
    if step_mhz:
        truth[FREQ >= step_mhz * 1e6] *= -1
    data = ld.model.astype(complex)
    data[..., 1] *= truth
    data[..., 2] *= truth.conj()
    data += NOISE * (rng.normal(size=data.shape) + 1j * rng.normal(size=data.shape))
    ld.data[:] = data
    return truth


def solve(ld):
    k = cal_pol.kcross_solve(ld)
    if not k.ok[0] or not np.isfinite(k.delay_ns[0]):
        raise ValueError("KCROSS failed")
    correction = ramp(k.delay_ns[0]).conj()
    ld.data[..., 1] *= correction
    ld.data[..., 2] *= correction.conj()
    xf = cal_pol.xf_solve(ld)
    if not xf.ok.all() or not np.isfinite(xf.x).all():
        raise ValueError("Missing or non-finite Xf channel")
    return k.delay_ns[0], k.spectrum[0], xf.x[0]


def verdict(stepped, controls):
    """Absolute errors in ns, over individual fits, before rounding."""
    if min(stepped) > 0.5 and max(controls) <= 0.05:
        return "holds"
    if min(stepped) <= 0.05:
        return "fails"
    return "undecided"


def main():
    ld = calibrator()
    stepped, controls = [], []
    text = io.StringIO()
    text.write("# SPDX-License-Identifier: MIT\n")
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(
        [
            "true_ns",
            "step_mhz",
            "seed",
            "fit_ns",
            "freq_hz",
            "after_k_deg",
            "xf_deg",
            "residual_deg",
            "upper_residual_deg",
        ]
    )
    for delay_ps, step, seed in CASES:
        truth = inject(ld, delay_ps, step, seed)
        delay = delay_ps / 1000
        fit, spectrum, x = solve(ld)
        error = abs(fit - delay)
        (stepped if step else controls).append(error)

        # Compare to the injected response, not the noise used to fit Xf.
        after_k = truth / ramp(fit)
        residual = np.angle(after_k / x, deg=True)
        upper = x[UPPER].mean()
        phases = (
            np.angle(after_k, deg=True),
            np.angle(x, deg=True),
            residual,
            np.angle(after_k / upper, deg=True),
        )
        for freq, *angles in zip(FREQ, *phases, strict=True):
            writer.writerow(
                [delay, step, seed, fit, int(freq), *(f"{v:.7f}" for v in angles)]
            )

        at_truth = abs(np.mean(spectrum / ramp(delay)))
        at_fit = abs(np.mean(spectrum / ramp(fit)))
        print(
            f"| {delay:.2f} | {step or 'none'} | {seed} | {fit:+.6f} | {error:.6f} | "
            f"{np.angle(upper, deg=True):+.2f} | {np.sqrt(np.mean(residual**2)):.3f} | "
            f"{at_truth:.4f} | {at_fit:.4f} |"
        )

    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / "spectra.csv.gz").write_bytes(
        gzip.compress(text.getvalue().encode(), mtime=0)
    )
    print(f"Stepped errors {min(stepped):.9f} to {max(stepped):.9f} ns")
    print(f"Control maximum {max(controls):.9f} ns")
    print("H-step", verdict(stepped, controls))


if __name__ == "__main__":
    main()
