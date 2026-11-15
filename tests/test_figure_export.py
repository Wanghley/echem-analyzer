"""A saved figure is always the light, print version at the export resolution, whatever theme is on screen."""
import io

import matplotlib.image as mpimg
import numpy as np
import pytest
from PySide6.QtWidgets import QFileDialog

from echem_analyzer import palette, plots, theme
from echem_analyzer.gui.mpl_canvas import PlotWidget
from echem_analyzer.prefs import prefs
from test_standard_addition_gui import tab  # noqa: F401  (a window with a synthetic standard-addition run loaded)


def draw_line(fig, p):
    ax = fig.add_subplot(111)
    ax.plot([0, 1, 2], [0, 1, 4], color=p.trace)
    ax.set_title("t", loc="left", color=p.text)


def corner_is_light(png: bytes) -> bool:
    img = mpimg.imread(io.BytesIO(png))
    return float(np.mean(img[2, 2, :3])) > 0.9                                          # the figure's own background, in a corner with no axes


# ===================================================================== the renderer

def test_render_makes_png_svg_and_pdf_in_the_light_palette_at_the_export_resolution():
    png = plots.render(draw_line, "png")
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and corner_is_light(png) and plots.png_dpi(png) == pytest.approx(prefs.get("export_dpi"), rel=0.01)
    svg = plots.render(draw_line, "svg").decode()
    assert svg.lstrip().startswith("<?xml") and palette.LIGHT.plot_bg.lower() in svg.lower() and palette.DARK.plot_bg.lower() not in svg.lower()
    pdf = plots.render(draw_line, "pdf")
    assert pdf.startswith(b"%PDF") and b"/FontFile2" in pdf                                                    # TrueType fonts are embedded, so a journal can edit the text
    assert plots.render_png(draw_line) == plots.render(draw_line, "png")                                       # the old entry point is the same thing


def test_render_can_be_asked_for_another_palette_size_and_resolution():
    dark = plots.render(draw_line, "png", palette=palette.DARK)
    assert not corner_is_light(dark)
    small, big = plots.render(draw_line, "png", figsize=(3, 2), dpi=100), plots.render(draw_line, "png", figsize=(3, 2), dpi=300)
    assert plots.png_size(small) == (300, 200) and plots.png_size(big) == (900, 600)


def test_an_unknown_format_is_refused():
    with pytest.raises(ValueError):
        plots.render(draw_line, "bmp")


# ===================================================================== the standard-addition export button

def test_exported_ca_figures_are_light_and_at_the_export_resolution_in_the_dark_theme(tab, qapp, tmp_path):
    win, ca = tab
    theme.apply(qapp, "dark")
    try:
        assert theme.current().name == "dark"
        out = tmp_path / "export"
        out.mkdir()
        written = {p.name: p for p in ca.export_to(out)}
        for name in ("ca_plot", "calibration"):
            png, svg = written[f"{name}.png"].read_bytes(), written[f"{name}.svg"].read_text()
            assert corner_is_light(png) and plots.png_dpi(png) == pytest.approx(prefs.get("export_dpi"), rel=0.01), name
            assert palette.DARK.plot_bg.lower() not in svg.lower(), name
    finally:
        theme.apply(qapp, "light")


# ===================================================================== the toolbar's Save

def test_the_toolbar_saves_the_print_version_of_a_plot_that_knows_how_to_draw_itself(qapp, tmp_path, monkeypatch):
    theme.apply(qapp, "dark")
    try:
        plot = PlotWidget()
        plot.show_with(draw_line)                                                                    # on screen: dark
        assert plot.fig.get_facecolor()[:3] != (1.0, 1.0, 1.0)
        target = tmp_path / "figure.png"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "PNG (*.png)")))
        plot.toolbar.save_figure()
        assert corner_is_light(target.read_bytes()) and plots.png_dpi(target.read_bytes()) == pytest.approx(prefs.get("export_dpi"), rel=0.01)
        svg = tmp_path / "figure.svg"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(svg), "SVG (*.svg)")))
        plot.toolbar.save_figure()
        assert palette.DARK.plot_bg.lower() not in svg.read_text().lower()
        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: ("", "")))        # cancelled: nothing is written, nothing breaks
        plot.toolbar.save_figure()
    finally:
        theme.apply(qapp, "light")


def test_a_plot_without_a_way_to_redraw_keeps_the_standard_save(qapp, monkeypatch):
    from matplotlib.backends.backend_qt import NavigationToolbar2QT
    called = []
    monkeypatch.setattr(NavigationToolbar2QT, "save_figure", lambda self, *a: called.append(1))
    PlotWidget().toolbar.save_figure()
    assert called == [1]


def test_every_study_plot_can_be_saved_as_a_print_figure(qapp, tmp_path):
    from helpers import make_window
    from echem_analyzer.models import Response
    win = make_window(tmp_path / "w")
    win.show()
    win.session.responses[:] = [Response(id=f"s{i}", quantity="Peak height", unit="µA", value=0.8 * c, conc=float(c), conc_unit="µM", group="E1", role="standard")
                                for i, c in enumerate((1, 2, 5, 10, 20))]
    win.session.responses_changed.emit()
    for name in ("calibration", "repro", "stability", "selectivity", "recovery", "temperature", "variants"):
        panel = getattr(win.study_tab, name)
        panel.recompute()
        assert panel.plot.export_draw is not None, name
        png = plots.render(panel.plot.export_draw, "png", figsize=tuple(panel.plot.fig.get_size_inches()))
        assert corner_is_light(png), name
