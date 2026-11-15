"""Small things in the main window: tab shortcuts, the data-package export in the toolbar, a stale hint, and the empty standard-addition tab."""
import pytest
from PySide6.QtGui import QKeySequence

from echem_analyzer import help_content, theme
from echem_analyzer.gui.main_window import START_HINT
from helpers import make_window
from test_add_all import lab  # noqa: F401  (a folder of synthetic measurements: DPV series, EIS, OCP and a CV series, no CA run)

TAB_NAMES = ["Measurements", "Standard addition", "Voltammetry", "Analysis", "Electrode", "Sensor study", "Compare"]


# ===================================================================== tab shortcuts

def test_ctrl_1_to_7_switch_to_the_tabs_in_order(qapp, lab, tmp_path):
    win = make_window(tmp_path / "w")
    win.show()
    win.load_paths([lab])
    assert [win.tabs.tabText(i) for i in range(win.tabs.count())] == TAB_NAMES
    assert [a.shortcut().toString(QKeySequence.PortableText) for a in win.act_tabs] == [f"Ctrl+{i}" for i in range(1, 8)]
    for i in (3, 5, 0, 6):
        win.act_tabs[i].trigger()
        assert win.tabs.currentIndex() == i and win.tabs.tabText(i) == TAB_NAMES[i]


def test_a_tab_shortcut_does_nothing_before_anything_is_loaded_and_leaves_the_start_page_alone(qapp, tmp_path):
    win = make_window(tmp_path / "w")
    win.show()
    before = win.tabs.currentIndex()
    win.act_tabs[4].trigger()
    assert win.tabs.currentIndex() == before and win.stack.currentWidget() is win.welcome


def test_a_tab_shortcut_brings_the_work_back_from_the_start_page(qapp, lab, tmp_path):
    win = make_window(tmp_path / "w")
    win.show()
    win.load_paths([lab])
    win.show_home()
    assert win.stack.currentWidget() is win.welcome
    win.act_tabs[5].trigger()
    assert win.stack.currentWidget() is win.tabs and win.tabs.currentIndex() == 5


def test_the_shortcuts_are_listed_in_the_guide():
    entry = next(v for k, v in help_content.SHORTCUTS if k == "Ctrl/⌘ + 1")
    assert "2 … 7" in entry and all(name in entry for name in TAB_NAMES)                  # every tab is named, in order


# ===================================================================== export menu

def test_the_toolbar_export_menu_has_the_data_package_and_follows_whether_there_is_data(qapp, lab, tmp_path):
    win = make_window(tmp_path / "w")
    win.show()
    assert win.act_package in win.export_btn.menu().actions() and not win.act_package.isEnabled()
    win.load_paths([lab])
    assert win.act_package.isEnabled() and all(a.isEnabled() for a in win.export_btn.menu().actions())
    assert [a.text() for a in win.export_btn.menu().actions()][-1].startswith("Export data package")


# ===================================================================== the start hint

def test_the_start_hint_goes_away_once_something_is_loaded(qapp, lab, tmp_path):
    win = make_window(tmp_path / "w")
    win.show()
    assert win.statusBar().currentMessage() == START_HINT
    win.session.add_paths([lab])                                                  # loaded without going through load_paths' own message
    win.session.files_changed.emit()
    assert win.statusBar().currentMessage() != START_HINT


# ===================================================================== the empty standard-addition tab

def test_the_empty_standard_addition_tab_says_what_is_actually_missing(qapp, lab, tmp_path):
    win = make_window(tmp_path / "w")
    win.show()
    ca = win.ca_tab
    ca._show_empty()
    text = ca.ax_ca.texts[0]
    assert "Open a data file" in text.get_text()
    win.load_paths([lab])                                                         # data is loaded, but none of it is a CA run
    ca._show_empty()
    text = ca.ax_ca.texts[0]
    assert "standard-addition" in text.get_text() and "Open a data file" not in text.get_text()
    assert text.get_color() == theme.current().muted                              # a theme colour, not a fixed grey


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_the_empty_state_follows_the_theme(qapp, tmp_path, mode):
    win = make_window(tmp_path / "w")
    theme.apply(qapp, mode)
    try:
        win.ca_tab._show_empty()
        assert win.ca_tab.ax_ca.texts[0].get_color() == theme.current().muted
    finally:
        theme.apply(qapp, "light")
