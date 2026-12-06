# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Text inside rectangles, ellipses and block arrows, and dashed and dotted lines (user, 2026-12-06): written, read,
set from the palette, painted."""
from __future__ import annotations

import pytest

from tikz_draw.model import DASHES, Arrow, BlockArrow, Ellipse, Pin, Rect, Style, Unknown, dash_pattern
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import tex_to_text, text_to_tex, write_line


@pytest.mark.parametrize("dash", DASHES)
def test_each_dash_is_written_and_read(dash):
    rect = Rect(0, 0, 10, 5, Style("black", "line width=1pt", dash=dash))
    line = write_line(rect)
    assert line == f"\\draw[black, line width=1pt, {dash}] (0,0) rectangle (10,5);"
    assert read_line(line) == rect
    arrow = Arrow(0, 0, 10, 0, Style(dash=dash), end="Stealth")
    assert read_line(write_line(arrow)) == arrow


def test_dash_patterns_follow_tikz():
    assert dash_pattern(None, 1.0) is None
    assert dash_pattern("dashed", 1.0) == [3.0, 3.0] and dash_pattern("loosely dashed", 2.0) == [1.5, 3.0]
    assert dash_pattern("dotted", 1.0) == [1.0, 2.0]            # a dot as long as the line is wide
    with pytest.raises(ValueError):
        Style(dash="wiggly")


def test_typed_text_becomes_latex_and_back():
    assert text_to_tex("Costs 50 %\n  & more #1 ") == "Costs 50 \\% \\\\ \\& more \\#1"
    assert text_to_tex("already \\% escaped, $x^2$") == "already \\% escaped, $x^2$"
    assert tex_to_text("Costs 50 \\% \\\\ \\& more") == "Costs 50 %\n& more"
    assert text_to_tex("  ") == ""


@pytest.mark.parametrize("shape, tail", [
    (Rect(20, 30, 60, 50, text="Hello"), "($(20,30)!0.5!(60,50)$) node[align=center, text width=36mm] {Hello}"),
    (Ellipse(50, 50, 10, 6, text="E"), "($(40,44)!0.5!(60,56)$) node[align=center, text width=10mm] {E}"),
    (BlockArrow(10, 20, 50, 20, text="go"), "($(10,20)!0.5!(50,20)$) node[align=center, text width=28mm] {go}"),
    (Rect(0, 0, 4, 4, Style(fill="black", fill_opacity=0.5), text="t"),
     "node[align=center, text width=5mm, text opacity=1] {t}"),
    (Rect(20, 30, 60, 50, side_pins=(None, Pin("tdw1", "south"), None, None), text="x"),
     "($(20,0 |- tdw1.south)!0.5!(60,50)$) node[align=center] {x}"),
    (BlockArrow(10, 20, 50, 20, pin2=Pin("tdw1"), text="go {\\bf x}"), "($(\\p1)!0.5!(\\p2)$) node[align=center] {go {\\bf x}}"),
])
def test_text_is_written_as_a_node_in_the_middle_and_read_back(shape, tail):
    line = write_line(shape)
    assert line.endswith(tail + ";")
    assert read_line(line) == shape and read_line(line).text == shape.text


def test_other_nodes_are_kept_as_written():
    for line in ("\\draw (0,0) rectangle (1,1) node {hand};", "\\draw (0,0) -- (1,1) ($(0,0)!0.5!(1,1)$) node[align=center] {x};",
                 "\\draw (0,0) rectangle (4,4) ($(0,0)!0.5!(4,4)$) node[align=center, text width=9mm] {t};"):
        assert read_line(line) == Unknown(line), line


# -- in the overlay -----------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tikz_draw.model import Drawing  # noqa: E402
from tikz_draw.overlay import DrawOverlay  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import SLIDE, Context, Host, drag, page, px, qapp as qapp  # noqa: E402,F401


@pytest.fixture
def drawn(qapp):
    text = with_drawing(SLIDE, Drawing((Rect(10, 10, 50, 30), Arrow(60, 40, 90, 40))))
    host = Host(text)
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    yield widget, host
    widget.close()
    widget.deleteLater()


def test_the_line_style_menu_sets_the_selected_shape_and_new_ones(drawn):
    widget, host = drawn
    widget.selected = 1
    menu = widget.dash_menu()
    assert menu.toolTipsVisible()
    assert [a.text() for a in menu.actions()] == ["Solid", "Dashed", "Densely dashed", "Loosely dashed", "Dotted",
                                                  "Densely dotted", "Loosely dotted"]
    assert [a.text() for a in menu.actions() if a.isChecked()] == ["Solid"]
    next(a for a in menu.actions() if a.text() == "Densely dotted").trigger()
    assert "\\draw[densely dotted] (60,40) -- (90,40);" in host.text and widget.selected == 1
    assert [a.text() for a in widget.dash_menu().actions() if a.isChecked()] == ["Densely dotted"]
    widget.selected = None
    widget.set_tool("rect")
    drag(widget, px(20, 60), px(40, 70))
    assert "\\draw[line width=1pt, densely dotted] (20,60) rectangle (40,70);" in host.text
    widget.grab()                                   # dashed outlines and lines paint


def test_text_in_a_shape_from_the_button_or_a_double_click(drawn, monkeypatch):
    widget, host = drawn
    widget.selected = 1
    widget._sync_palette()
    assert not widget.text_button.isVisibleTo(widget)              # a line has no text
    widget.selected = 0
    widget._sync_palette()
    assert widget.text_button.isVisibleTo(widget)
    asked = []

    def answer(parent, title, label, text):
        asked.append(text)
        return "Costs 50 %\nand more", True
    monkeypatch.setattr(QtWidgets.QInputDialog, "getMultiLineText", answer)
    widget.text_button.click()
    assert "($(10,10)!0.5!(50,30)$) node[align=center, text width=36mm] {Costs 50 \\% \\\\ and more};" in host.text
    assert widget.selected == 0
    QTest.mouseDClick(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(30, 10))
    assert asked == ["", "Costs 50 %\nand more"]                   # the double-click shows the text as typed
    widget.grab()                                                   # the text paints until the render shows it
    drag(widget, px(50, 30), px(70, 40))                            # resized: the text wraps at the new width
    assert "text width=56mm" in host.text
    assert not widget.set_text("a } b") and "a } b" not in host.text and host.messages
    assert widget.set_text("") and "node[" not in host.text         # empty: no text
