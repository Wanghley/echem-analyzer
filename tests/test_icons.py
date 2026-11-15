"""The app's logo: the new icon on screen, the macOS margin, and a fallback if the picture is ever missing."""
import pytest

from echem_analyzer import theme


@pytest.fixture()
def fresh_icon():
    theme._icon_image = None
    yield
    theme._icon_image = None


def px(pm, x, y):
    img = pm.toImage()
    return img.pixelColor(int(x * img.width()), int(y * img.height()))


def test_the_logo_is_the_new_icon_a_dark_tile_with_transparent_corners(qapp, fresh_icon):
    pm = theme.app_logo(72)
    assert pm.devicePixelRatio() == 2.0 and (pm.width(), pm.height()) == (144, 144)
    assert px(pm, 0.01, 0.01).alpha() == 0                                                  # the tile is rounded: its corners are clear
    centre = px(pm, 0.5, 0.5)
    assert centre.alpha() > 240 and centre.red() < 60 and centre.green() < 70 and centre.blue() < 110      # the dark navy of the tile
    assert any(px(pm, x / 100, 0.5).green() > 150 for x in range(20, 80))                   # and the bright strokes of the mark are there


def test_a_margin_leaves_room_round_the_tile_for_the_macos_dock(qapp, fresh_icon):
    plain, padded = theme.app_logo(64), theme.app_logo(64, margin=0.1)
    assert px(plain, 0.5, 0.04).alpha() > 0 and px(padded, 0.5, 0.04).alpha() == 0          # the padded tile starts further in
    assert px(padded, 0.5, 0.5).alpha() > 240
    assert not theme.window_icon().isNull()


def test_a_missing_picture_falls_back_to_the_drawn_mark_instead_of_a_blank(qapp, fresh_icon, monkeypatch, tmp_path):
    monkeypatch.setattr(theme, "ICON_FILE", tmp_path / "gone.png")
    pm = theme.app_logo(64)
    assert not pm.isNull() and px(pm, 0.5, 0.2).alpha() > 240                                # the old blue tile, not nothing
    assert px(pm, 0.5, 0.2).blue() > px(pm, 0.5, 0.2).red()


def test_the_picture_is_where_the_package_expects_it():
    assert theme.ICON_FILE.is_file() and theme.ICON_FILE.parent.name == "resources"
