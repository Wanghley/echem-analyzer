"""The license, and that people can cite the software without hunting for how."""
import re
import tomllib
from pathlib import Path

import yaml
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication

import echem_analyzer
from echem_analyzer import about
from echem_analyzer.gui.about_dialog import AboutDialog
from echem_analyzer.report import NoteBlock, build_report
from echem_analyzer.models import ProjectData, ProjectMeta
from helpers import make_window

ROOT = Path(__file__).resolve().parents[1]


def test_the_license_is_mit_with_a_citation_condition_and_names_the_author():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("Echem Analyzer License") and f"Copyright (c) {about.CITATION_YEAR} {about.AUTHOR}" in text
    assert "Permission is hereby granted, free of charge" in text and 'THE SOFTWARE IS PROVIDED "AS IS"' in text      # the MIT grant and warranty text
    assert re.search(r"2\. Citation\.", text) and "you must cite the Software" in text and "CITATION.cff" in text
    assert "outside your own\n   organisation" in text or "outside your own organisation" in re.sub(r"\s+", " ", text)   # the scope of the duty is stated
    assert re.sub(r"\s+", " ", about.citation("X.Y.Z")[:60]) in re.sub(r"\s+", " ", text)                           # the short form in the license matches the code
    assert "3. Modified versions" in text and "4. Third-party components" in text


def test_the_citation_file_agrees_with_the_code_and_the_current_version():
    cff = yaml.safe_load((ROOT / "CITATION.cff").read_text(encoding="utf-8"))
    assert cff["cff-version"] == "1.2.0" and cff["type"] == "software" and cff["title"] == "Echem Analyzer"
    assert cff["version"] == echem_analyzer.__version__, "update CITATION.cff (version and date-released) with every release"
    (author,) = cff["authors"]
    assert (author["given-names"], author["family-names"]) == (about.AUTHOR_GIVEN, about.AUTHOR_FAMILY)
    assert f"{author['given-names']} {author['family-names']}" == about.AUTHOR
    assert cff["repository-code"] == about.PROJECT.url and cff["license-url"] == about.LICENSE_URL
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(cff["date-released"])) and str(cff["date-released"]).startswith(str(about.CITATION_YEAR))


def test_the_citation_text_and_bibtex_name_the_author_the_version_and_the_address():
    c = about.citation("1.2.3")
    assert c == "Soares Martins, W. (2026). Echem Analyzer (version 1.2.3) [Computer software]. https://github.com/Wanghley/echem-analyzer"
    b = about.bibtex("1.2.3")
    assert b.startswith("@misc{soares2026echem,") and "author = {Soares Martins, Wanghley}" in b and "version = {1.2.3}" in b and b.endswith("}")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "[Echem Analyzer License](LICENSE)" in readme and "CITATION.cff" in readme and "@misc{soares2026echem," in readme
    assert "No license has been chosen" not in readme and "you must cite it" in readme


def test_the_project_metadata_points_at_the_license():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert meta["license"] == {"file": "LICENSE"}


def test_the_about_window_shows_the_citation_and_copies_it(qapp, tmp_path):
    win = make_window(tmp_path / "w")
    dlg = AboutDialog(win, win.updates)
    assert dlg.citation.text() == about.citation(echem_analyzer.__version__)
    assert about.LICENSE_SUMMARY in [lab.text() for lab in dlg.findChildren(type(dlg.citation))]
    dlg.btn_cite.click()
    assert QGuiApplication.clipboard().text() == about.citation(echem_analyzer.__version__) and dlg.btn_cite.text() == "Copied"
    dlg.btn_cite.click()                                                                              # a second click keeps the real label to go back to
    assert dlg.btn_cite.property("base_label") == "Copy citation"
    dlg.btn_bibtex.click()
    assert QGuiApplication.clipboard().text() == about.bibtex(echem_analyzer.__version__) and dlg.btn_bibtex.text() == "Copied"
    running = [t for t in dlg.btn_cite.findChildren(QTimer) if t.isActive()]                         # the first click's timer was stopped
    assert len(running) == 1 and running[0].isSingleShot() and running[0].parent() is dlg.btn_cite      # one timer, owned by the button
    assert dlg.btn_license.text() == "Read the license" and about.LICENSE_URL.endswith("/blob/main/LICENSE")
    dlg.btn_cite.setText("Copy citation")
    dlg.deleteLater()                                                                                 # closing the window before the timer fires is harmless
    qapp.processEvents()


def test_every_report_says_how_to_cite_the_software():
    rep = build_report(ProjectData(meta=ProjectMeta(name="x")), with_figures=False)
    notes = [b.text for s in rep.sections if s.title == "About this report" for b in s.blocks if isinstance(b, NoteBlock)]
    assert any(about.citation(echem_analyzer.__version__) in n and "license asks you to cite" in n for n in notes)
