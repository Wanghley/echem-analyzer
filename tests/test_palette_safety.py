"""The plot colours stay distinguishable for colour-blind readers, and the interface text and controls stay readable.

The colour maths is the standard one: sRGB to OKLab, and Machado, Oliveira and Fernandes (2009) simulation of protanopia and deuteranopia
at full severity.  Distances are OKLab ΔE × 100.  The thresholds are those of the data-visualisation palette checks: neighbouring series
at least 8 apart under simulated colour-vision deficiency and 15 apart under normal vision, and 3:1 contrast for the outline of a control.
"""
import math

import pytest

from echem_analyzer import palette as P
from echem_analyzer import theme
from echem_analyzer.prefs import prefs

MACHADO = {
    "protan": [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
    "deutan": [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],
}


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear(hex_colour):
    h = hex_colour.lstrip("#")
    return [srgb_to_linear(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4)]


def oklab(rgb):
    r, g, b = rgb
    l_, m_, s_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b, 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b,
                  0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    l_, m_, s_ = l_ ** (1 / 3), m_ ** (1 / 3), s_ ** (1 / 3)
    return (0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_, 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
            0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_)


def simulated(hex_colour, kind):
    rgb = linear(hex_colour)
    if kind is None:
        return rgb
    return [max(0.0, min(1.0, sum(w * c for w, c in zip(row, rgb)))) for row in MACHADO[kind]]


def delta_e(a, b, kind=None):
    return 100 * math.dist(oklab(simulated(a, kind)), oklab(simulated(b, kind)))


def apart(a, b):
    """(smallest distance under protan / deutan simulation, distance under normal vision)."""
    return min(delta_e(a, b, "protan"), delta_e(a, b, "deutan")), delta_e(a, b)


def luminance(hex_colour):
    r, g, b = linear(hex_colour)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


CASES = [("light", P.LIGHT), ("dark", P.DARK)]


# ===================================================================== the colour-blind palette

def test_the_colour_blind_safe_palette_is_what_a_new_install_starts_with():
    assert prefs.get("plot_palette") == "colorblind"                       # the isolated test preferences start from the defaults


@pytest.mark.parametrize("mode, base", CASES, ids=[c[0] for c in CASES])
def test_neighbouring_series_stay_apart_for_colour_blind_readers(mode, base):
    series = P.styled(base, "colorblind").series
    assert len(series) == 8 and len(set(series)) == 8
    for a, b in zip(series, series[1:]):
        cvd, normal = apart(a, b)
        assert cvd >= 8.0 and normal >= 15.0, (mode, a, b, round(cvd, 1), round(normal, 1))


@pytest.mark.parametrize("mode, base", CASES, ids=[c[0] for c in CASES])
def test_the_pairs_the_plots_use_for_meaning_stay_apart(mode, base):
    p = P.styled(base, "colorblind")
    meaning = {"peak window vs interferent": (p.window, p.cx), "step marker vs window": (p.step, p.window), "step marker vs sample": (p.step, p.cx),
               "trace vs peak": (p.trace, p.cx), "trace vs window": (p.trace, p.window)}
    for what, (a, b) in meaning.items():
        assert apart(a, b)[0] >= 8.0, (mode, what, a, b)


@pytest.mark.parametrize("mode, base", CASES, ids=[c[0] for c in CASES])
def test_every_series_can_be_seen_on_the_plot_surface(mode, base):
    p = P.styled(base, "colorblind")
    hues = p.series[:6]                                                    # the two neutrals are for "other" and for baselines
    weak = [(c, round(contrast(c, p.plot_bg), 1)) for c in hues if contrast(c, p.plot_bg) < 2.2]
    assert not weak, weak                                                  # the lightest Okabe-Ito hues sit near 2.3:1 on white: lines and legends carry them
    assert all(contrast(c, p.plot_bg) >= 3.0 for c in p.series[6:7])


def test_the_measuring_stick_itself_agrees_with_known_values():
    """If the colour maths were wrong every test above would be meaningless, so check it against numbers known from outside."""
    assert contrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert delta_e("#FFFFFF", "#FFFFFF") == 0 and delta_e("#000000", "#FFFFFF") == pytest.approx(100.0, abs=0.5)
    red, green = "#C2255C", "#0F9D58"
    assert apart(red, green)[0] < apart(red, "#2563EB")[0]                # red and green are the pair colour-blind readers confuse
    assert apart("#4B5563", "#C2255C")[0] < 3.0                           # the classic palette's grey and magenta: the reason it is no longer the default


# ===================================================================== interface text and controls

@pytest.mark.parametrize("mode, p", CASES, ids=[c[0] for c in CASES])
def test_secondary_text_reaches_aa_contrast_on_every_surface(mode, p):
    for token in ("muted", "faint"):
        for surface in (p.surface, p.bg, p.surface2):
            assert contrast(getattr(p, token), surface) >= 4.5, (mode, token, surface)


@pytest.mark.parametrize("mode, p", CASES, ids=[c[0] for c in CASES])
def test_the_outline_of_a_control_reaches_3_to_1(mode, p):
    for surface in (p.surface, p.bg, p.surface2):
        assert contrast(p.border_control, surface) >= 3.0, (mode, surface)
    assert contrast(p.border_control, p.surface) < contrast(p.text, p.surface)              # still quieter than text


@pytest.mark.parametrize("mode, p", CASES, ids=[c[0] for c in CASES])
def test_buttons_and_inputs_use_the_control_outline_and_everything_that_takes_focus_shows_it(mode, p):
    css = theme.stylesheet(p)
    for selector in ("QPushButton, QToolButton#Soft", "QPushButton#Chip", "QComboBox, QSpinBox, QDoubleSpinBox", "QLineEdit, QPlainTextEdit, QTextEdit"):
        rule = next(line for line in css.splitlines() if line.startswith(selector + " {"))
        assert f"border: 1px solid {p.border_control}" in rule, selector
    assert css.count(f"1px solid {p.border_control}") >= 4
    for focus in ("QPushButton:focus", "QCheckBox:focus", "QTabBar::tab:focus", "QTableWidget:focus", "QLineEdit:focus", "QComboBox:focus"):
        assert focus in css, focus
    assert p.accent in css.split("QPushButton:focus")[1].split("}")[0]


@pytest.mark.parametrize("mode, p", CASES, ids=[c[0] for c in CASES])
def test_the_control_outline_is_its_own_token_not_a_reuse_of_the_decorative_borders(mode, p):
    assert p.border_control not in (p.border, p.border_strong)
