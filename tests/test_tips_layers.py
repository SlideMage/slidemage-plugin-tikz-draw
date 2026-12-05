# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Arrow tips (written, read, their size as TikZ draws them, the tip menu) and the drawing order (restacking, the
layer menu, PgUp/PgDn), and the render the overlay asks for after a change."""
from __future__ import annotations

import pytest

from tikz_draw.model import DEFAULT_TIP, TIPS, Arrow, Drawing, Ellipse, Rect, Style, Unknown
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line
from tikz_draw.tips import tip_length, tip_shape


@pytest.mark.parametrize("tip, both, text", [
    ("to", False, "\\draw[->] (0,0) -- (10,0);"),
    ("to", True, "\\draw[<->] (0,0) -- (10,0);"),
    ("Stealth", False, "\\draw[-{Stealth}] (0,0) -- (10,0);"),
    ("Latex", True, "\\draw[{Latex}-{Latex}] (0,0) -- (10,0);"),
    ("Triangle", False, "\\draw[-{Triangle}] (0,0) -- (10,0);"),
    ("Kite", True, "\\draw[{Kite}-{Kite}] (0,0) -- (10,0);"),
    ("none", False, "\\draw (0,0) -- (10,0);"),
])
def test_each_tip_is_written_and_read_back(tip, both, text):
    arrow = Arrow(0, 0, 10, 0, tip=tip, both=both)
    assert write_line(arrow) == text
    assert read_line(text) == arrow


def test_other_spellings_are_read():
    assert read_line("\\draw[-Stealth, black] (0,0) -- (1,0);") == Arrow(0, 0, 1, 0, Style("black"), tip="Stealth")
    assert read_line("\\draw[-{To}] (0,0) -- (1,0);") == Arrow(0, 0, 1, 0, tip="to")
    assert read_line("\\draw[tdraw-3366CC] (0,0) -- (1,0);") == Arrow(0, 0, 1, 0, Style("tdraw-3366CC"), tip="none")
    assert read_line("\\draw[<-] (0,0) -- (1,0);") == Unknown("\\draw[<-] (0,0) -- (1,0);")


def test_new_arrows_get_stealth_and_a_line_has_no_tips_at_both_ends():
    assert DEFAULT_TIP == "Stealth" and Arrow(0, 0, 1, 1).tip == "Stealth"
    assert Arrow(0, 0, 1, 1, tip="none", both=True).both is False
    with pytest.raises(ValueError):
        Arrow(0, 0, 1, 1, tip="Foo")


@pytest.mark.parametrize("tip", [t for t in TIPS if t != "none"])
def test_tips_point_at_the_end_and_grow_with_the_line(tip):
    thin, thick = tip_shape(tip, 0.8), tip_shape(tip, 5.0)
    xs = [v for command in thick.path for v in command[1::2]]
    assert max(xs) <= 1e-9                       # nothing beyond the end
    assert thick.line_end < 0                    # the line stops under the tip
    assert tip_length(tip, 5.0) > tip_length(tip, 0.8) > 0
    assert thin.filled == thick.filled == (tip != "to")


def test_tip_sizes_follow_tikz():
    assert tip_length("Stealth", 1.0) == pytest.approx(7.5)        # 3pt + 4.5 w
    assert tip_length("Latex", 1.0) == pytest.approx(7.5)
    assert tip_length("Triangle", 1.0) == pytest.approx(6.3 * 3 ** 0.5 / 2)   # sides 2.7pt + 3.6 w
    assert tip_length("Kite", 1.0) == pytest.approx(9.0)           # 3.6pt + 5.4 w
    assert tip_shape("none", 1.0) is None and tip_length("none", 1.0) == 0


def test_restacking_moves_a_shape_in_steps_and_keeps_other_lines_in_place():
    a, b, c = Rect(0, 0, 1, 1), Ellipse(5, 5, 1, 1), Arrow(0, 0, 9, 9)
    note = Unknown("% a note")
    drawing = Drawing((a, note, b, c))
    up, index = drawing.restacked(0, "forward")
    assert up.items == (b, note, a, c) and index == 2
    top, index = drawing.restacked(0, "front")
    assert top.items == (b, note, c, a) and index == 3
    down, index = drawing.restacked(3, "backward")
    assert down.items == (a, note, c, b) and index == 2
    bottom, index = drawing.restacked(3, "back")
    assert bottom.items == (c, note, a, b) and index == 0
    same, index = drawing.restacked(3, "front")
    assert same == drawing and index == 3
    with pytest.raises(ValueError):
        drawing.restacked(1, "front")


# -- in the overlay -----------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter, QColor  # noqa: E402
from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tikz_draw.overlay import DrawOverlay, paint_arrow  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import SLIDE, Context, Host, drag, page, px, qapp as qapp  # noqa: E402,F401


class RenderingContext(Context):
    def __init__(self, page):
        super().__init__(page)
        self.renders = 0

    def render(self):
        self.renders += 1


@pytest.fixture
def drawn(qapp):
    text = with_drawing(SLIDE, Drawing((Rect(10, 10, 30, 30), Ellipse(50, 20, 10, 5), Arrow(60, 40, 90, 40, tip="to"))))
    host = Host(text)
    context = RenderingContext(page())
    widget = DrawOverlay(host, context)
    widget.resize(800, 450)
    widget.show()
    yield widget, host, context
    widget.close()
    widget.deleteLater()


def test_the_tip_menu_sets_the_selected_arrows_tip_and_both_ends(drawn):
    widget, host, context = drawn
    widget.selected = 2
    menu = widget.tip_menu()
    labels = [a.text() for a in menu.actions() if a.text()]
    assert labels[0] == "Stealth" and "Tips at both ends" in labels
    assert [a.text() for a in menu.actions() if a.isChecked()] == ["TikZ default (to)"]
    widget.set_tip("Latex")
    assert drawing_of(host.text).items[2] == Arrow(60, 40, 90, 40, tip="Latex")
    widget.set_tip(both=True)
    assert "\\draw[{Latex}-{Latex}] (60,40) -- (90,40);" in host.text
    assert context.renders == 2                  # each change asks for a render
    widget.selected = None
    widget.set_tip("Kite")                       # nothing selected: the next arrows get it
    assert widget.tip == ("Kite", True)


def test_new_arrows_take_the_chosen_tip(drawn):
    widget, host, _ = drawn
    widget.selected = None
    widget.set_tip("Triangle")
    widget.set_tool("arrow")
    drag(widget, px(20, 70), px(60, 70))
    assert "\\draw[-{Triangle}] (20,70) -- (60,70);" in host.text


def test_page_keys_and_the_layer_menu_restack_the_selected_shape(drawn):
    widget, host, context = drawn
    widget.selected = 0
    widget.setFocus()
    QTest.keyClick(widget, Qt.Key.Key_PageUp)
    assert [type(s).__name__ for _, s in drawing_of(host.text).shapes] == ["Ellipse", "Rect", "Arrow"]
    assert widget.selected == 1
    QTest.keyClick(widget, Qt.Key.Key_PageUp, Qt.KeyboardModifier.ShiftModifier)
    assert [type(s).__name__ for _, s in drawing_of(host.text).shapes] == ["Ellipse", "Arrow", "Rect"]
    assert widget.selected == 2
    labels = [a.text() for a in widget.layer_menu().actions()]
    assert labels == ["Bring to front", "Bring forward", "Send backward", "Send to back"]
    widget.layer_menu().actions()[3].trigger()
    assert [type(s).__name__ for _, s in drawing_of(host.text).shapes] == ["Rect", "Ellipse", "Arrow"]
    assert widget.selected == 0 and context.renders == 3


def test_without_a_render_call_the_overlay_still_works(qapp):
    host = Host(SLIDE)
    widget = DrawOverlay(host, Context(page()))      # SlideMage 1.2: the context has no render()
    widget.resize(800, 450)
    widget.set_tool("rect")
    drag(widget, px(10, 10), px(30, 20))
    assert len(drawing_of(host.text).shapes) == 1
    widget.close()


@pytest.mark.parametrize("tip", TIPS)
def test_each_tip_paints_and_no_line_shows_beyond_it(qapp, tip):
    image = QImage(200, 60, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    paint_arrow(painter, QPointF(10, 30), QPointF(150, 30), 2.0, 5.0, tip, True, QColor("black"))
    painter.end()
    assert image.pixelColor(100, 30).lightness() < 50                  # the line
    assert image.pixelColor(158, 30).lightness() > 200                 # nothing past the end
    assert image.pixelColor(2, 30).lightness() > 200                   # nor past the start
