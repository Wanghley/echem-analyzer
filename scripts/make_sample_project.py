#!/usr/bin/env python3
"""Write a small synthetic ``.echemproj`` with the code of whatever version of Echem Analyzer it is run against.

Why: a project saved by an older release must still open in a newer one. The only honest test of that is a file the *old* code wrote, so
each release gets one sample (``tests/fixtures/projects/sample_v<version>.echemproj``) and ``tests/test_old_projects.py`` opens every one
of them with the current code. Run this at release time, from the tagged tree (or a worktree of the tag):

    uv run python scripts/make_sample_project.py                      # the current tree
    cd /tmp && PYTHONPATH=/path/to/tag-worktree python /path/to/make_sample_project.py OUT_DIR   # an older release

It uses only what exists in every release and adds a field only where the data model has it (the table of responses grew a
temperature in 0.6.0, for example), so the file is what that release really wrote. The data is synthetic: a standard-addition staircase,
a three-scan voltammogram and a six-level DPV calibration with its responses and study settings.
"""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import numpy as np

import echem_analyzer
from echem_analyzer import models
from echem_analyzer.project import save_project

DT = 0.1


def has(cls, name: str) -> bool:
    return name in {f.name for f in dataclasses.fields(cls)}


def make(**kw):
    """The dataclass call with only the fields this version has."""
    cls = kw.pop("_cls")
    return cls(**{k: v for k, v in kw.items() if has(cls, k)})


def staircase():
    t = np.arange(0, 60.0, DT)
    steps = [10.0, 20.0, 30.0, 40.0, 50.0]
    level = 0.3 + sum(0.4 * (t >= s) for s in steps)
    i = -level + np.random.default_rng(1).normal(0, 0.003, t.size)
    return t, i, steps


def voltammogram(scan: int):
    e_up = np.arange(-0.2, 0.6, 0.005)
    e = np.r_[e_up, e_up[::-1]]
    up = 8.0 * np.exp(-0.5 * ((e_up - 0.2) / 0.04) ** 2)
    down = -8.0 * np.exp(-0.5 * ((e_up[::-1] - 0.15) / 0.04) ** 2)
    return e, np.r_[up, np.zeros_like(e_up)] + np.r_[np.zeros_like(e_up), down] * (1 - 0.02 * scan)


def dpv(conc: float):
    e = np.arange(-0.1, 0.5, 0.005)
    return e, 0.8 * conc * np.exp(-0.5 * ((e - 0.2) / 0.03) ** 2) + 2.0 * e + 0.5


def build() -> "models.ProjectData":
    ca_t, ca_i, steps = staircase()
    ca = models.Curve(kind="CA", title="CA i vs t [1]", x=ca_t, y=ca_i, x_unit="s", y_unit="µA", meta={"run_title": "std addition", "dt": DT},
                      source="sample_ca.csv", uid="sample_ca.csv#0")
    cvs = [models.Curve(kind="CV", title=f"CV i vs E Scan {k}", x=voltammogram(k)[0], y=voltammogram(k)[1], x_unit="V", y_unit="µA", scan=k,
                        meta={"run_title": "CV"}, source="sample_cv.csv", uid=f"sample_cv.csv#{k - 1}") for k in (1, 2, 3)]
    levels = [0.0, 1.0, 2.0, 5.0, 10.0, 20.0]
    dpvs = [models.Curve(kind="DPV", title="DPV i vs E", x=dpv(c)[0], y=dpv(c)[1], x_unit="V", y_unit="µA", meta={"run_title": f"DPV {c:g} µM"},
                         source="sample_dpv.pssession", uid=f"sample_dpv.pssession#{k}") for k, c in enumerate(levels)]
    files = [models.DataFile(path=Path("sample_ca.csv"), fmt="csv", curves=[ca], exported_at="2026-11-02 16:15:00"),
             models.DataFile(path=Path("sample_cv.csv"), fmt="csv", curves=cvs, exported_at="2026-11-02 16:15:00"),
             models.DataFile(path=Path("sample_dpv.pssession"), fmt="pssession", curves=dpvs)]

    s = make(_cls=models.CAAnalysisSettings, step_times=steps, stock_conc=10.0, stock_unit="mM", v0_ml=10.0, v_add_ul=100.0, drop_last=0,
             step_volumes_ul=[100.0] * len(steps), step_conc_override=[None] * len(steps), step_included=[True] * len(steps))
    cv_set = make(_cls=models.CVSettings, scan_rate=0.05, baseline="linear")

    responses, params = [], {}
    for k, (curve, c) in enumerate(zip(dpvs, levels)):
        height = 0.8 * c
        base = dict(id=f"{curve.uid}|peak|Peak height|", source_uid=curve.uid, source_label=f"DPV {c:g} µM", technique="DPV", analyzer="peak",
                    quantity="Peak height", unit="µA", value=height, conc=c if c else None, conc_unit="µM", group="E1",
                    role="standard" if c else "blank")
        if has(models.Response, "params"):
            base["params"] = {"baseline": "linear", "use_window": False}
        responses.append(make(_cls=models.Response, **base))
        params[f"peak|{curve.uid}"] = {"baseline": "linear", "use_window": False}
    responses.append(make(_cls=models.Response, id="spike", source_label="sample + 10 µM", quantity="Peak height", unit="µA", value=0.8 * 9.5,
                          conc=10.0, conc_unit="µM", group="E1", role="sample", temp_c=25.0))
    extras = {"analysis_params": params, "study": {"calibration": {"quantity": "Peak height", "condition": "analyte", "model": "linear"}}}
    if has(models.Response, "params"):
        extras["study"]["calibration"].update({"k_lod": 3.0, "k_loq": 10.0})

    meta = make(_cls=models.ProjectMeta, name=f"Sample project ({echem_analyzer.__version__})", operator="Tester", electrode="E1", analyte="GY",
                matrix="buffer", notes="Synthetic data written by scripts/make_sample_project.py")
    return make(_cls=models.ProjectData, meta=meta, files=files, ca_settings={ca.uid: s}, cv_settings={cvs[0].uid: cv_set},
                ui={"tab": 0}, app_version=echem_analyzer.__version__, responses=responses, extras=extras)


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "projects"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"sample_v{echem_analyzer.__version__.replace('.', '_')}.echemproj"
    save_project(path, build(), include_plots=False)
    print(f"{path}  ({path.stat().st_size / 1024:.0f} KB, written by Echem Analyzer {echem_analyzer.__version__})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
