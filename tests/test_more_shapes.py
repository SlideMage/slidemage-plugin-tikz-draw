# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""More shapes (user, 2026-12-07): a diamond and a triangle in a box, written as a closed path of their corners. A
circle is the Ellipse tool's with Shift (no tool of its own); the Ellipse and Diamond buttons show their shape."""
from __future__ import annotations

import pytest

from tikz_draw import geometry as g, spots
from tikz_draw.model import Pin, Rect, Style, Unknown
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line


@pytest.mark.parametrize("shape, line", [
    (Rect(10, 10, 30, 20, outline="diamond"), "\\draw (20,10) -- (30,15) -- (20,20) -- (10,15) -- cycle;"),
    (Rect(10, 10, 30, 20, Style(fill="black"), outline="triangle", text="Hi"),
     "\\draw[fill=black] (20,10) -- (30,20) -- (10,20) -- cycle ($(10,10)!0.5!(30,20)$) "
     "node[align=center, text width=6mm] {Hi};"),
    (Rect(0, 0, 20, 10, outline="diamond", name="tds1"),
     "\\draw (0,0) coordinate (tds1-a) (20,10) coordinate (tds1-b) (10,0) -- (20,5) -- (10,10) -- (0,5) -- cycle;"),
])
def test_diamonds_and_triangles_are_written_and_read_back(shape, line):
    assert write_line(shape) == line
    assert read_line(line) == shape


def test_other_closed_paths_are_kept_as_written():
    for line in ("\\draw (0,0) -- (10,0) -- (10,10) -- (0,10) -- cycle;", "\\draw (0,0) -- (10,0) -- (5,10) -- cycle;"):
        assert isinstance(read_line(line), Unknown), line
    # An open chain of points is a line with kinks (tests/test_kinks.py), not an outline.
    assert not isinstance(read_line("\\draw (20,10) -- (30,15) -- (20,20) -- (10,15);"), Rect)
    with pytest.raises(ValueError):
        Rect(0, 0, 1, 1, outline="hexagon")
    with pytest.raises(ValueError):
        Rect(0, 0, 1, 1, side_pins=(Pin("tdw1", "west"), None, None, None), outline="diamond")


def test_a_diamond_is_hit_on_its_outline_and_inside_and_offers_its_corners():
    diamond = Rect(10, 10, 30, 20, outline="diamond")
    assert g.hit(diamond, 25, 12.5, 0.3) == "edge" and g.hit(diamond, 20, 15, 0.3) == "inside"
    assert g.hit(diamond, 11, 11, 0.3) is None              # the box's corner is outside the diamond
    assert set(g.handles(diamond)) == set(g.HANDLES)
    assert g.moved(diamond, 1, 1) == Rect(11, 11, 31, 21, outline="diamond")
    assert spots.codes(diamond) == spots.OUTLINE_CODES["diamond"]
    assert [spots.spot_point(diamond, *c) for c in spots.codes(diamond)][:4] == diamond.corners
    triangle = Rect(10, 10, 30, 20, outline="triangle")
    assert {spots.spot_point(triangle, *c) for c in spots.codes(triangle)} >= set(triangle.corners)


QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tikz_draw.model import Ellipse  # noqa: E402
from tikz_draw.source_block import drawing_of  # noqa: E402
from test_overlay import drag, overlay as overlay, px, qapp as qapp  # noqa: E402,F401


@pytest.mark.parametrize("key, outline", [(Qt.Key.Key_D, "diamond"), (Qt.Key.Key_A, "triangle")])
def test_the_diamond_and_triangle_tools_draw_their_shape(overlay, key, outline):
    widget, host = overlay
    QTest.keyClick(widget, key)
    assert widget.tool == outline
    drag(widget, px(20, 20), px(60, 50))
    shape = drawing_of(host.text).items[0]
    assert shape == Rect(20, 20, 60, 50, shape.style, outline=outline)
    widget.selected = 0
    widget._sync_palette()
    assert widget.fill_button.isVisibleTo(widget) and not widget.pin_button.isVisibleTo(widget)
    widget.grab()


def test_a_circle_is_the_ellipse_tool_with_shift_and_the_buttons_show_their_shape(overlay):
    widget, host = overlay
    assert "circle" not in widget.tool_buttons
    QTest.keyClick(widget, Qt.Key.Key_E)
    assert widget.tool == "ellipse"
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, px(20, 20))
    QTest.mouseMove(widget, px(60, 30))
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, px(60, 30))
    shape, = drawing_of(host.text).items
    assert isinstance(shape, Ellipse) and shape.rx == shape.ry
    for tool in ("ellipse", "diamond"):
        button = widget.tool_buttons[tool]
        assert not button.text() and not button.icon().isNull(), tool
