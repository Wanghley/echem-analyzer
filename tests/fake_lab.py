"""A stand-in for the real data folder, so the tests that need "a folder of PalmSens files" run everywhere (CI included).

It has the same four file names, run titles, point counts and structure as the real measurements the tests were first written
against: standard-addition staircases (CA) at -0.2 V, a decaying calibration run, a run with an upward event between two additions,
and five-scan cyclic voltammograms with a start-up transient on the first scan.  The numbers are synthetic and known.  Tests that
pin *values read off the real instrument output* (hand-inspected peak heights, for example) use ``real_data_dir`` instead and are
skipped when the real folder is not there.
"""
from pathlib import Path

import numpy as np

import synth

VOLT, AMP, SEC = "PalmSens.Units.Volt", "PalmSens.Units.MicroAmpere", "PalmSens.Units.Second"
DT = 0.1
STEP_UA = 0.45                      # extra cathodic current per addition
BASE_UA = 0.3256                    # the current before the first addition (shown negative: cathodic)

FILES = [
    "2026-11-02 A6 GY data.pssession",
    "2026-11-02 B2 GY data.csv",
    "2026-11-02 B2 GY data.pssession",
    "2026-11-02 B5 CSF C1 data.csv",
]
B2_STEPS = [20.0, 41.7, 65.3, 88.0, 110.9]
B5_STEPS = [26.6, 53.2, 83.5, 115.8, 146.5]
A6_STEPS = [12.2, 22.9, 49.7, 65.4]
A6_UPWARD = 36.0                    # a +0.23 µA jump between two additions, which the analysis must report and not count


def staircase(n_points: int, seed: int, steps: list[float], upward: float | None = None):
    """Current (µA) against time for ``n_points`` samples 0.1 s apart: a settled baseline, then one equal step at each time."""
    rng = np.random.default_rng(seed)
    t = np.arange(n_points) * DT
    level = np.full(n_points, BASE_UA)
    for k, ts in enumerate(steps, start=1):
        level += np.where(t >= ts, STEP_UA, 0.0)
        level += np.where(t >= ts, 0.12 * np.exp(-(t - ts) / 0.6), 0.0)        # the short transient after each addition
    if upward is not None:
        level -= np.where(t >= upward, 0.23, 0.0)                              # current falls back: an event in the opposite direction
    i = -level + rng.normal(0, 0.004, n_points)
    i[0] = -BASE_UA                                                            # the first reading is the baseline, noise-free
    return t.astype(np.float32).astype(float), i


def decay(n_points: int, seed: int):
    """A calibration run: current relaxing towards a plateau, with no additions in it."""
    rng = np.random.default_rng(seed)
    t = np.arange(n_points) * DT
    return t.astype(np.float32).astype(float), -(0.6 + 5.0 * np.exp(-t / 9.0)) + rng.normal(0, 0.004, n_points)


def cv_scans(seed: int, scans: int = 5):
    """Five scans of one couple between -0.3 and +0.3 V at 0.05 V/s: the anodic peak grows a little each scan, and the first scan
    starts with a large transient (the electrode has not settled)."""
    e_up = np.arange(-0.3, 0.3 + 1e-9, 0.005)
    e = np.r_[e_up, e_up[::-1][1:]]
    out = []
    for k in range(scans):
        up = len(e_up)
        anodic = np.r_[(9.0 + 0.7 * k) * np.exp(-0.5 * ((e_up - 0.18) / 0.045) ** 2) + 18.0 * (e_up + 0.3), np.zeros(len(e) - up)]
        cathodic = np.r_[np.zeros(up), -(9.6 + 0.3 * k) * np.exp(-0.5 * ((e[up:] + 0.06) / 0.045) ** 2)]
        i = anodic + cathodic + np.random.default_rng(seed + k).normal(0, 0.01, len(e))
        if k == 0:
            i[:6] += -140.0 * np.exp(-np.arange(6) / 1.5)                      # the start-up transient
        out.append((e, i))
    return out


CV_METHOD = {"SCAN_RATE": 0.05, "E_BEGIN": -0.3, "E_VTX1": -0.3, "E_VTX2": 0.3, "E_STEP": 0.005}


def csv_file(path: Path, ca_points: int, seed: int, steps: list[float]) -> None:
    t, i = staircase(ca_points, seed, steps)
    curves = [("Chronoamperometry [1]: CA i vs t [1]", t, i, "s", "µA")]
    for k, (e, ii) in enumerate(cv_scans(seed), start=1):
        curves.append(("Cyclic Voltammetry [1]: CV i vs E Scan %d" % k, e, ii, "V", "µA"))
    synth.write_pstrace_csv(path, curves, exported="2026-11-02 16:15:00")


def cv_measurement(title: str, seed: int) -> dict:
    return {"title": title, "method_id": "cv", "method": CV_METHOD,
            "curves": [(f"CV i vs E Scan {k}", e, ii, VOLT, AMP) for k, (e, ii) in enumerate(cv_scans(seed), start=1)]}


def ca_measurement(title: str, t, i) -> dict:
    return {"title": title, "method_id": "ca", "method": {"E": -0.2}, "curves": [("CA i vs t", t, i, SEC, AMP)]}


def write_fake_lab(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    synth.write_pssession(folder / FILES[0], [
        ca_measurement("calibration", *decay(774, 11)),
        ca_measurement("std addition GY 505.1mM", *staircase(2294, 12, A6_STEPS, upward=A6_UPWARD)),
        cv_measurement("A6 CV", 13)])
    csv_file(folder / FILES[1], 1349, 2, B2_STEPS)
    t, i = staircase(1349, 2, B2_STEPS)                                        # the same run as in the CSV, plus one the CSV never had
    synth.write_pssession(folder / FILES[2], [
        ca_measurement("B2 std addition", t, i),
        ca_measurement("B2 calibration", *decay(1726, 5)),
        cv_measurement("B2 CV", 2)])
    csv_file(folder / FILES[3], 1765, 4, B5_STEPS)
    return folder
