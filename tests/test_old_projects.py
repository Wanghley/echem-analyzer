"""A project saved by an older release still opens, with everything in it, in the current one.

The files in tests/fixtures/projects were written by the code of each release (scripts/make_sample_project.py, run from that release's
tagged tree), so this is the real thing and not a file made to fit the current reader.
"""
import re
from pathlib import Path

import pytest

from echem_analyzer import project as pj
from echem_analyzer.analyzers import stale_responses
from echem_analyzer.project import ProjectError, load_project, save_project
from echem_analyzer.report import build_report
from echem_analyzer.study_report import compute_study
from helpers import make_window

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "projects"
SAMPLES = sorted(FIXTURES.glob("sample_v*.echemproj"))
FIRST_SAMPLED = (0, 4, 0)                 # the oldest release there is a tag to write a sample from


def version_of(path: Path) -> str:
    return ".".join(re.fullmatch(r"sample_v(\d+)_(\d+)_(\d+)", path.stem).groups())


ids = [version_of(p) for p in SAMPLES]


def test_there_is_a_sample_from_every_release_in_the_changelog():
    """Releasing a version means writing its sample: `uv run python scripts/make_sample_project.py` from the tagged tree."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    released = {m for m in re.findall(r"^## \[(\d+\.\d+\.\d+)\]", text, flags=re.M) if tuple(map(int, m.split("."))) >= FIRST_SAMPLED}
    assert released and released <= set(ids), f"no sample project for release(s) {sorted(released - set(ids))}"


# ===================================================================== every old file opens

@pytest.mark.parametrize("path", SAMPLES, ids=ids)
def test_an_old_project_opens_with_everything_in_it(path):
    data = load_project(path)
    assert data.app_version == version_of(path) and data.meta.name == f"Sample project ({version_of(path)})"
    assert [f.path.name for f in data.files] == ["sample_ca.csv", "sample_cv.csv", "sample_dpv.pssession"]
    assert sorted(len(f.curves) for f in data.files) == [1, 3, 6]
    ca = next(c for f in data.files for c in f.curves if c.kind == "CA")
    assert ca.n == 600 and ca.x_unit == "s" and ca.y_unit == "µA" and ca.meta["run_title"] == "std addition"
    s = data.ca_settings[ca.uid]
    assert len(s.step_times) == 5 and s.stock_conc == 10.0 and s.v0_ml == 10.0
    assert next(iter(data.cv_settings.values())).scan_rate == 0.05
    assert len(data.responses) == 7 and {r.role for r in data.responses} == {"standard", "blank", "sample"}
    assert len(data.extras["analysis_params"]) == 6 and data.extras["study"]["calibration"]["quantity"] == "Peak height"


@pytest.mark.parametrize("path", SAMPLES, ids=ids)
def test_the_study_and_the_report_work_on_an_old_project(path):
    data = load_project(path)
    study = compute_study(list(data.responses), data.extras)
    cal = study.calibrations[0]
    assert not study.errors and cal.ok and cal.sensitivity == pytest.approx(0.8, rel=1e-6) and cal.lod > 0
    assert cal.samples and cal.samples[0].conc == pytest.approx(9.5, rel=1e-6)
    kept = [r for r in data.responses if r.params is not None]
    wrote_snapshots = tuple(map(int, version_of(path).split("."))) >= (0, 6, 1)                  # 0.6.1 is the first release whose rows keep their analysis settings
    assert len(kept) == (6 if wrote_snapshots else 0)                                            # the six analysed peaks; the typed-in spike row never has any
    assert stale_responses(data.responses, data.extras["analysis_params"]) == []                  # no snapshot, or one that still matches: nothing is out of date
    report = build_report(data)
    titles = [sec.title for sec in report.sections]
    assert "Sensor study" in titles and any(t.startswith("Calibration") for t in titles) and len(titles) >= 10


@pytest.mark.parametrize("path", SAMPLES, ids=ids)
def test_an_old_project_opens_in_the_window_and_fills_the_study(qapp, tmp_path, path):
    win = make_window(tmp_path / "w")
    win.show()
    assert win.open_project_from(path)
    assert len(win.session.files) == 3 and len(win.session.responses) == 7 and not win.session.dirty
    panel = win.study_tab.calibration
    panel.refresh()
    assert panel.study.ok and float(panel.kpis[0].value.text()) == pytest.approx(0.8, rel=1e-3)
    win.analysis_tab.select_measurement(win.session.all_curves()[-1].uid)
    assert win.analysis_tab.result is not None


@pytest.mark.parametrize("path", SAMPLES, ids=ids)
def test_an_old_project_saves_again_in_the_current_format_and_reads_back_the_same(path, tmp_path):
    old = load_project(path)
    again = tmp_path / "again.echemproj"
    save_project(again, old, include_plots=False)
    new = load_project(again)
    assert [r.to_dict() for r in new.responses] == [r.to_dict() for r in old.responses]
    assert new.extras == old.extras and new.meta.name == old.meta.name
    assert [(c.uid, c.n) for f in new.files for c in f.curves] == [(c.uid, c.n) for f in old.files for c in f.curves]


# ===================================================================== the format version and its migrations

def test_every_format_version_below_the_current_one_has_a_migration():
    """Bumping VERSION without writing the step that upgrades the previous format is caught here, not by a user's old file."""
    assert pj.VERSION >= 1 and all(v in pj.MIGRATIONS for v in range(1, pj.VERSION))


def test_migrations_run_in_order_and_stamp_the_version(monkeypatch):
    seen = []
    monkeypatch.setattr(pj, "VERSION", 4)
    monkeypatch.setattr(pj, "MIGRATIONS", {1: lambda d: seen.append(("1to2", d.setdefault("a", 1))), 2: lambda d: seen.append(("2to3", d["a"])),
                                           3: lambda d: d.update(renamed=d.pop("old", None))})
    doc = pj.migrate({"version": 1, "old": "kept"})
    assert doc["version"] == 4 and doc["renamed"] == "kept" and [s[0] for s in seen] == ["1to2", "2to3"]
    assert pj.migrate({"version": 4, "x": 1}) == {"version": 4, "x": 1}                         # already current: untouched


def test_a_missing_migration_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(pj, "VERSION", 3)
    monkeypatch.setattr(pj, "MIGRATIONS", {2: lambda d: None})
    with pytest.raises(ProjectError, match="old format"):
        pj.migrate({"version": 1})


@pytest.mark.parametrize("version", [0, -1, "1", 1.5, None, True])
def test_a_nonsense_format_version_is_refused(tmp_path, version):
    import json
    import zipfile
    path = tmp_path / "bad.echemproj"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("project.json", json.dumps({"format": pj.FORMAT, "version": version}))
    with pytest.raises(ProjectError, match="not valid"):
        load_project(path)


def test_a_project_from_a_newer_format_asks_for_an_update(tmp_path):
    import json
    import zipfile
    path = tmp_path / "future.echemproj"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("project.json", json.dumps({"format": pj.FORMAT, "version": pj.VERSION + 1}))
    with pytest.raises(ProjectError, match="newer version"):
        load_project(path)
