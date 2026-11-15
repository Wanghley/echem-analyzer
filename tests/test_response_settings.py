"""A number sent to the study remembers the analysis settings it was computed with, so the table and the report cannot disagree."""
import math

import pytest

from echem_analyzer import analyzers
from echem_analyzer.analyzers import ANALYZERS, ResponseSpec, settings_changed, stale_responses, upsert_responses
from echem_analyzer.models import Response
from echem_analyzer.study_report import analysis_sections
from helpers import make_window
from test_add_all import PEAK, dpv_curves, lab, open_ten_micromolar  # noqa: F401  (the lab fixture: a folder of synthetic measurements)
from test_study_report import kv, project  # noqa: F401  (a project of two electrodes with DPV responses)

SPEC = [ResponseSpec("Peak height", "µA", 1.0)]


def one_curve(project):
    return next(c for f in project.files for c in f.curves if "10 µM" in c.meta["run_title"])


# ===================================================================== the snapshot

def test_a_sent_number_keeps_the_settings_it_was_computed_with(project):
    c = one_curve(project)
    rows: list[Response] = []
    settings = {**PEAK.defaults(), "baseline": "poly"}
    upsert_responses(rows, c, "peak", SPEC, params=settings)
    assert rows[0].params == settings and rows[0].params is not settings          # a copy: later edits must not rewrite history
    upsert_responses(rows, c, "peak", SPEC, params={**PEAK.defaults(), "baseline": "none"})
    assert len(rows) == 1 and rows[0].params["baseline"] == "none"                # sending again replaces the snapshot with the new settings
    upsert_responses(rows, c, "peak", SPEC)                                       # callers that pass nothing change nothing
    assert rows[0].params["baseline"] == "none"


def test_the_snapshot_survives_saving_and_old_projects_without_it_still_load():
    r = Response(id="a", analyzer="peak", params={"baseline": "poly", "win_lo": -0.1})
    assert Response.from_dict(r.to_dict()).params == {"baseline": "poly", "win_lo": -0.1}
    old = {k: v for k, v in r.to_dict().items() if k != "params"}                  # a project written before 0.6.1
    assert Response.from_dict(old).params is None
    assert Response.from_dict({**r.to_dict(), "from_the_future": 1}).params == r.params


def test_settings_changed_compares_with_what_is_stored_now():
    d = PEAK.defaults()
    sent = Response(id="a", analyzer="peak", source_uid="u", params=d)
    assert not settings_changed(sent, None)                                        # nothing stored: the defaults, which is what it was sent with
    assert not settings_changed(sent, dict(d))
    assert settings_changed(sent, {**d, "baseline": "none"})
    assert settings_changed(Response(id="b", analyzer="peak", source_uid="u", params={**d, "smooth": 7}), None)
    assert not settings_changed(Response(id="c", analyzer="peak", source_uid="u"), {**d, "baseline": "none"})     # no snapshot (older project): cannot tell
    assert not settings_changed(Response(id="m", analyzer="manual", params=d), {"x": 1})                         # not an analysis
    partial = {"baseline": "poly"}
    assert not settings_changed(Response(id="p", analyzer="peak", params={**d, "baseline": "poly"}), partial)       # a stored subset is completed with defaults


def test_stale_responses_lists_only_the_rows_whose_settings_moved_on():
    d = PEAK.defaults()
    rows = [Response(id="1", analyzer="peak", source_uid="u1", params=d), Response(id="2", analyzer="peak", source_uid="u2", params=d)]
    stored = {"peak|u1": {**d, "baseline": "none"}, "peak|u2": dict(d)}
    assert [r.id for r in stale_responses(rows, stored)] == ["1"]


# ===================================================================== the report follows the table

def test_the_report_reruns_each_analysis_with_the_settings_its_number_was_sent_with(project):
    c = one_curve(project)
    row = next(r for r in project.responses if r.source_uid == c.uid and r.quantity == "Peak height")
    row.params = PEAK.defaults()                                                  # what the table's number was computed with
    project.extras["analysis_params"][f"peak|{c.uid}"] = {**PEAK.defaults(), "baseline": "none"}      # the settings were changed afterwards

    sec = next(s for s in analysis_sections(project, with_figures=False) if s.data["uid"] == c.uid)
    shown = float(kv(sec, "Results")["Peak height (baseline-corrected)"].split()[0])
    assert shown == pytest.approx(row.value, rel=1e-3)                            # the number in the table, not a new one
    assert kv(sec, "Settings")["Baseline"].startswith("Linear")                    # and the settings that made it

    row.params = None                                                             # a project from before the snapshot existed
    sec = next(s for s in analysis_sections(project, with_figures=False) if s.data["uid"] == c.uid)
    assert not math.isclose(float(kv(sec, "Results")["Peak height (baseline-corrected)"].split()[0]), row.value, rel_tol=1e-3)   # falls back to what is stored
    assert kv(sec, "Settings")["Baseline"].startswith("None")


# ===================================================================== in the Study tab

def peak_row(win, uid):
    return next(r for r in win.session.responses if r.source_uid == uid and r.quantity == "Peak height")


def test_numbers_whose_settings_changed_are_marked_and_can_be_updated_in_one_step(qapp, lab, tmp_path):
    win = make_window(tmp_path / "w")
    win.show()
    win.load_paths([lab])
    at = win.analysis_tab
    first = open_ten_micromolar(win)
    assert at.send_to_study() == 2
    rp = win.study_tab.responses
    assert peak_row(win, first.uid).params == PEAK.defaults()
    assert rp.stale_ids() == set() and rp.update_button.isHidden() and rp.stale_notice.isHidden()

    sent_value = peak_row(win, first.uid).value
    at._widgets["baseline"].setCurrentIndex(at._widgets["baseline"].findData("none"))           # change a setting without sending again
    assert at.result.responses[0].value != pytest.approx(sent_value, rel=1e-3)
    stale = rp.stale_ids()
    assert stale == {r.id for r in win.session.responses if r.source_uid == first.uid}
    assert not rp.update_button.isHidden() and not rp.stale_notice.isHidden() and "2" in rp.stale_notice.text()
    marked = [i for i, r in enumerate(rp._rows) if r.id in stale]
    assert marked and all(rp.table.item(i, 1).text().startswith("↻") for i in marked)
    assert peak_row(win, first.uid).value == pytest.approx(sent_value)                         # the table still holds what was sent

    assert rp.update_changed() == 2
    assert peak_row(win, first.uid).value == pytest.approx(at.result.responses[0].value)       # now the table has the new number
    assert peak_row(win, first.uid).params["baseline"] == "none"
    assert rp.stale_ids() == set() and rp.update_button.isHidden() and rp.stale_notice.isHidden()
    assert not any(rp.table.item(i, 1).text().startswith("↻") for i in range(rp.table.rowCount()))


def test_updating_keeps_what_the_user_typed_into_the_table(qapp, lab, tmp_path):
    win = make_window(tmp_path / "w")
    win.show()
    win.load_paths([lab])
    at = win.analysis_tab
    first = open_ten_micromolar(win)
    at.send_to_study()
    win.session.update_response(peak_row(win, first.uid).id, conc=10.0, group="E7", role="standard", note="fresh")
    at._widgets["baseline"].setCurrentIndex(at._widgets["baseline"].findData("none"))
    win.study_tab.responses.update_changed()
    row = peak_row(win, first.uid)
    assert (row.conc, row.group, row.note) == (10.0, "E7", "fresh")
