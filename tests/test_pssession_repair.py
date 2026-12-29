"""A session file that stops early is recovered as far as it goes, and says what it could not recover."""
import json

import numpy as np
import pytest

from echem_analyzer import dataqc, pairing, project, pssession_repair, readers
from echem_analyzer.io_palmsens import load_pssession

import synth

T = np.round(np.arange(40) * 0.1, 6)
RAW = np.round(-1.0 - np.sin(T) * 0.5, 6)
PLOTTED = RAW.copy()
PLOTTED[[7, 23]] += 0.001                                                 # two points PSTrace smoothed
E = np.round(np.linspace(-0.2, 0.2, 12), 6)
SCANS = [(E, np.round(E * k, 6)) for k in (1, 2, 3)]
RUNS = [{"title": "Cyclic Voltammetry", "kind": "cv", "t": T[:12], "scans": SCANS},
        {"title": "Chronoamperometry", "kind": "ca", "t": T, "i": RAW, "e": -0.1, "plotted": PLOTTED,
         "notes": "20%20ul%20PBS%crlfBlank"},
        {"title": "Chronoamperometry [1]", "kind": "ca", "t": T, "i": RAW * 2, "e": -0.2, "plotted": PLOTTED * 2}]
FULL = synth.pstrace_session(RUNS)


def _load(tmp_path, data: bytes, name: str = "cut.pssession"):
    path = tmp_path / name
    path.write_bytes(data)
    return load_pssession(path)


def _originals() -> dict[str, tuple[np.ndarray, list[np.ndarray]]]:
    out = {f"CV i vs E Scan {k}": (e, [i]) for k, (e, i) in enumerate(SCANS, start=1)}
    out["CA i vs t"] = (T, [PLOTTED, RAW])
    out["CA i vs t [1]"] = (T, [PLOTTED * 2, RAW * 2])
    return out


def _check_values(data) -> None:
    """Every number that was loaded is one that the file held, and a short curve says so."""
    original = _originals()
    for c in data.curves:
        x, ys = original[c.title]
        assert np.array_equal(c.x, x[:c.n])
        assert all(any(c.y[k] == y[k] for y in ys) for k in range(c.n)), c.title
        info = c.meta.get("recovered")
        if c.n < len(x):
            assert info and (info["missing"] == len(x) - c.n or info["length_unknown"]), (c.title, c.n, info)
            assert any(f.code == "incomplete" and f.severity == dataqc.ERROR for f in dataqc.check_curve(c))


def test_intact_file_has_no_warning(tmp_path):
    data = _load(tmp_path, FULL)
    assert data.warnings == [] and len(data.curves) == 5
    assert not any("recovered" in c.meta for c in data.curves)
    assert np.array_equal(data.curves[3].y, PLOTTED)


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8"])
def test_cut_anywhere(tmp_path, encoding):
    """Cut the file at many places: each gives correct data with a warning, or a plain error."""
    full = synth.pstrace_session(RUNS, encoding)
    loaded = 0
    for end in range(0, len(full) - 8, 37):               # an odd step also cuts characters and numbers in half
        try:
            data = _load(tmp_path, full[:end])
        except ValueError as exc:
            assert "Expecting" not in str(exc) and "column" not in str(exc), (end, exc)
            continue
        loaded += 1
        assert data.warnings and "ends early" in data.warnings[0], end
        _check_values(data)
    assert loaded > 50


def _cut_inside(marker: str, nth: int, extra: int) -> bytes:
    """The file cut ``extra`` characters after the nth occurrence of ``marker``."""
    text = FULL.decode("utf-16")
    at = -1
    for _ in range(nth):
        at = text.index(marker, at + 1)
    return text[:at + extra].encode("utf-16")


def test_cut_curve_is_completed_from_the_raw_data(tmp_path):
    # inside the plotted current of the last run: the raw block is complete
    data = _load(tmp_path, FULL[: len(FULL) - 1200])
    last = data.curves[-1]
    assert last.title == "CA i vs t [1]" and last.n == T.size
    info = last.meta["recovered"]
    assert info["missing"] == 0 and 0 < info["restored"] < T.size
    assert [f.severity for f in dataqc.check_curve(last) if f.code == "incomplete"] == [dataqc.WARNING]
    assert not any("recovered" in c.meta for c in data.curves[:-1])          # earlier runs are untouched


def test_run_without_method_or_curves(tmp_path):
    data = _load(tmp_path, _cut_inside('"Description":"current"', 3, 600))     # inside the second CA run's raw current
    last = data.curves[-1]
    assert last.title == "CA i vs t [1]" and last.kind == "CA" and 0 < last.n < T.size
    assert last.meta["E"] == pytest.approx(-0.2) and last.meta["dt"] == pytest.approx(0.1)
    assert last.meta["recovered"]["missing"] == T.size - last.n and last.meta["recovered"]["inferred"]
    assert "itself may be incomplete" in data.warnings[0]


def test_run_that_had_only_started_is_named(tmp_path):
    data = _load(tmp_path, _cut_inside('"Title":"Chronoamperometry [1]"', 1, 60))
    assert "'Chronoamperometry [1]' had only just started" in data.warnings[0]


def test_cv_scans_are_rebuilt_from_the_raw_data(tmp_path):
    only_cv = synth.pstrace_session(RUNS[:1])
    text = only_cv.decode("utf-16")
    data = _load(tmp_path, text[: text.index('"Title":"CV i vs E Scan 2"')].encode("utf-16"))
    assert [c.title for c in data.curves] == [f"CV i vs E Scan {k}" for k in (1, 2, 3)]
    _check_values(data)
    assert data.curves[0].meta["scan_rate"] == 0.05


def test_damage_in_the_middle_is_refused(tmp_path):
    text = FULL.decode("utf-16")
    at = text.index('"Method"')
    with pytest.raises(ValueError, match="damaged"):
        _load(tmp_path, (text[:at] + "}}]" + text[at:]).encode("utf-16"))


@pytest.mark.parametrize("data, words", [(b"", "empty"), (b"\0" * 4096, "empty"), (b"hello", "not a PalmSens"),
                                         (json.dumps({"Type": "x"}).encode("utf-16"), "not a PalmSens"),
                                         (synth.pstrace_session([]), "no measurements")])
def test_readable_errors(tmp_path, data, words):
    with pytest.raises(ValueError, match=words):
        _load(tmp_path, data)


def test_operator_notes(tmp_path):
    data = _load(tmp_path, FULL)
    assert data.curves[3].meta["notes"] == "20 ul PBS\nBlank"


def test_cut_point_rejects_text_with_nothing_complete():
    with pytest.raises(pssession_repair.Unrepairable):
        pssession_repair.salvage('{"Type":"x","Measurements":[')


def test_cut_file_is_still_recognised(tmp_path):
    path = tmp_path / "cut.pssession"
    path.write_bytes(FULL[:-500])
    assert readers.load(path).warnings


def test_warnings_survive_a_project(tmp_path):
    path = tmp_path / "cut.pssession"
    path.write_bytes(FULL[: len(FULL) - 1200])
    data = load_pssession(path)
    for k, c in enumerate(data.curves):
        c.uid = f"{path}#{k}"
    saved = tmp_path / "p.echemproj"
    project.save_project(saved, project.ProjectData(meta=project.ProjectMeta(), files=[data]), include_plots=False)
    again = project.load_project(saved).files[0]
    assert again.warnings == data.warnings
    assert again.curves[-1].meta["recovered"] == data.curves[-1].meta["recovered"]
    assert again.curves[3].meta["notes"] == data.curves[3].meta["notes"]


def _folder(tmp_path, session: bytes, curves) -> list:
    (tmp_path / "run.pssession").write_bytes(session)
    synth.write_pstrace_csv(tmp_path / "run.csv", curves)
    return [readers.load(p) for p in readers.find_files(tmp_path)]


def _csv_curves(*names):
    all_ = {"CA": ("Chronoamperometry: CA i vs t", T, PLOTTED, "s", "µA"),
            "CA1": ("Chronoamperometry [1]: CA i vs t [1]", T, PLOTTED * 2, "s", "µA"),
            **{f"S{k}": (f"Cyclic Voltammetry: CV i vs E Scan {k}", e, i, "V", "µA") for k, (e, i) in enumerate(SCANS, start=1)}}
    return [all_[n] for n in names]


def test_folder_with_equal_exports_loads_the_session(tmp_path):
    kept, notes = pairing.choose(_folder(tmp_path, FULL, _csv_curves("S1", "S2", "S3", "CA", "CA1")))
    assert [f.fmt for f in kept] == ["pssession"] and "run.csv" in notes[0]


def test_folder_keeps_the_csv_of_a_cut_session(tmp_path):
    cut = _cut_inside('"Description":"current"', 3, 600)
    kept, notes = pairing.choose(_folder(tmp_path, cut, _csv_curves("S1", "S2", "S3", "CA", "CA1")))
    assert [f.fmt for f in kept] == ["csv"] and "ends early" in notes[0]
    ca = [c for c in kept[0].curves if c.kind == "CA"]
    assert [c.meta["E"] for c in ca] == pytest.approx([-0.1, -0.2])          # taken from the session's method
    assert ca[0].meta["notes"] == "20 ul PBS\nBlank" and not any("recovered" in c.meta for c in ca)


def test_folder_loads_both_when_each_has_its_own_run(tmp_path):
    curves = _csv_curves("CA") + [("Extra: CA i vs t [9]", T, RAW * 9, "s", "µA")]
    kept, notes = pairing.choose(_folder(tmp_path, FULL, curves))
    assert sorted(f.fmt for f in kept) == ["csv", "pssession"] and not notes
