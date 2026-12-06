# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fills (a colour and its transparency), rounded corners and the block arrow: written, read, hit, dragged, set from
the palette's menus."""
from __future__ import annotations

from dataclasses import replace

import pytest

from tikz_draw import geometry as g
from tikz_draw.model import Arrow, BlockArrow, Ellipse, Pin, Rect, Style, Unknown, block_arrow_from
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line

BLUE = "tdraw-3366CC"


@pytest.mark.parametrize("shape, text", [
    (Rect(0, 0, 10, 5, Style(fill="c_secondary_blue")), "\\draw[fill=c_secondary_blue] (0,0) rectangle (10,5);"),
    (Rect(0, 0, 10, 5, Style("black", fill="c_secondary_blue", fill_opacity=0.25, rounded=2)),
     "\\draw[black, fill=c_secondary_blue, fill opacity=0.25, rounded corners=2mm] (0,0) rectangle (10,5);"),
    (Ellipse(5, 5, 3, 2, Style(fill=BLUE, fill_opacity=0.5)),
     "\\draw[fill=tdraw-3366CC, fill opacity=0.5] (5,5) ellipse [x radius=3, y radius=2];"),
    (BlockArrow(10, 20, 40, 20, style=Style(fill="c_primary_highlight")),
     "\\draw[fill=c_primary_highlight] (10,16) -- (32,16) -- (32,12) -- (40,20) -- (32,28) -- (32,24) -- (10,24)"
     " -- cycle;"),
    (BlockArrow(10, 20, 30, 35, 6, 14, 7, Style(rounded=1)), None),
])
def test_fills_corners_and_block_arrows_are_written_and_read_back(shape, text):
    line = write_line(shape)
    if text is not None:
        assert line == text
    assert read_line(line) == shape


def test_hand_written_forms_are_read_or_kept():
    style = read_line("\\draw[fill=red!20, rounded corners=4pt] (0,0) rectangle (1,1);").style
    assert style.fill == "red!20" and style.rounded == pytest.approx(4 * 25.4 / 72.27)
    assert read_line("\\draw[fill opacity=0.5] (0,0) rectangle (1,1);").style == Style(extra=("fill opacity=0.5",))
    assert read_line("\\draw[rounded corners] (0,0) rectangle (1,1);").style == Style(extra=("rounded corners",))
    other = "\\draw (0,0) -- (1,0) -- (1,1) -- (0,1) -- (0,2) -- (3,3) -- (2,2) -- cycle;"
    assert read_line(other) == Unknown(other)           # seven corners, but not an arrow's


def test_a_block_arrow_is_hit_inside_and_on_its_edge_and_has_four_handles():
    arrow = BlockArrow(10, 20, 40, 20)                  # shaft 16..24, head 12..28 from x=32
    assert g.hit(arrow, 20, 20, 0.5) == "inside" and g.hit(arrow, 20, 16, 0.5) == "edge"
    assert g.hit(arrow, 36, 14, 0.5) is None and g.hit(arrow, 20, 10, 0.5) is None
    assert g.handles(arrow) == {"start": (10, 20), "end": (40, 20), "head": (32, 12), "shaft": (21, 16)}
    assert g.drag_handle(arrow, "head", 30, 10) == BlockArrow(10, 20, 40, 20, 8, 20, 10)
    assert g.drag_handle(arrow, "shaft", 20, 17) == BlockArrow(10, 20, 40, 20, 6, 16, 8)
    assert g.drag_handle(arrow, "end", 40, 50).x2 == 40 and g.moved(arrow, 1, 2) == BlockArrow(11, 22, 41, 22)
    assert g.snapped(BlockArrow(10.2, 20, 40, 20, 7.8, 16.1, 8.3)) == BlockArrow(10, 20, 40, 20, 8, 16, 8.5)
    assert block_arrow_from(arrow.corners) == (10, 20, 40, 20, 8, 16, 8)


# -- in the overlay -----------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tikz_draw.overlay import DrawOverlay  # noqa: E402
from tikz_draw.source_block import drawing_of  # noqa: E402
from test_overlay import SLIDE, Context, Host, drag, page, px, qapp as qapp  # noqa: E402,F401


@pytest.fixture
def overlay(qapp):
    host = Host(SLIDE)
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    yield widget, host
    widget.close()
    widget.deleteLater()


def test_fill_transparency_and_rounding_from_the_menus(overlay):
    widget, host = overlay
    widget.set_tool("rect")
    drag(widget, px(20, 30), px(60, 50))
    menu = widget.fill_menu()
    labels = [a.text() for a in menu.actions() if a.text()]
    assert labels[0] == "No fill" and "Transparency" in labels and "50 %" in labels
    assert not next(a for a in menu.actions() if a.text() == "50 %").isEnabled()     # nothing to see through yet
    next(a for a in menu.actions() if a.toolTip().startswith("Fill with c_secondary_blue ")).trigger()
    assert "\\draw[line width=1pt, fill=c_secondary_blue] (20,30) rectangle (60,50);" in host.text
    next(a for a in widget.fill_menu().actions() if a.text() == "50 %").trigger()
    assert "[line width=1pt, fill=c_secondary_blue, fill opacity=0.5]" in host.text
    next(a for a in widget.round_menu().actions() if a.text() == "Rounded, 2 mm").trigger()
    assert "[line width=1pt, fill=c_secondary_blue, fill opacity=0.5, rounded corners=2mm]" in host.text
    widget.set_fill("3366CC", custom=True)
    assert "\\definecolor{tdraw-3366CC}{HTML}{3366CC}" in host.text and "fill=tdraw-3366CC" in host.text
    widget.set_fill(None)
    assert "\\draw[line width=1pt, rounded corners=2mm] (20,30) rectangle (60,50);" in host.text


def test_new_shapes_take_only_what_they_can_show(overlay):
    widget, host = overlay
    widget.selected = None
    widget.set_fill("black")
    widget.set_rounded(3)
    widget.set_tool("ellipse")
    drag(widget, px(10, 10), px(30, 20))
    widget.set_tool("line")
    drag(widget, px(10, 40), px(30, 40))
    widget.set_tool("block")
    drag(widget, px(10, 60), px(40, 60))
    shapes = [s for _, s in drawing_of(host.text).shapes]
    assert shapes[0].style == Style(thickness="line width=1pt", fill="black")                       # an ellipse has no corners
    assert shapes[1] == Arrow(10, 40, 30, 40, Style(thickness="line width=1pt"))                           # a line has no fill
    assert shapes[2] == BlockArrow(10, 60, 40, 60, style=Style(thickness="line width=1pt", fill="black", rounded=3))


def test_a_block_arrow_is_drawn_resized_and_has_the_right_buttons(overlay):
    widget, host = overlay
    QTest.keyClick(widget, Qt.Key.Key_B)
    assert widget.tool == "block"
    assert widget.fill_button.isVisibleTo(widget) and widget.round_button.isVisibleTo(widget)
    assert not widget.tip_button.isVisibleTo(widget)
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(20, 20))
    assert drawing_of(host.text).items == (BlockArrow(20, 20, 50, 20, style=Style(thickness="line width=1pt")),)     # a click: 30 mm long
    widget.set_tool("select")
    widget.selected = 0
    drag(widget, px(42, 12), px(40, 10))                                    # the head's corner
    assert drawing_of(host.text).items == (BlockArrow(20, 20, 50, 20, 8, 20, 10, Style(thickness="line width=1pt")),)
    for kind_tool, fill, rounded in (("ellipse", True, False), ("line", False, False), ("rect", True, True)):
        widget.set_tool(kind_tool)
        assert widget.fill_button.isVisibleTo(widget) is fill, kind_tool
        assert widget.round_button.isVisibleTo(widget) is rounded, kind_tool


def test_a_box_handle_dragged_past_the_opposite_side_turns_the_box_over():
    rect = Rect(10, 10, 30, 20)
    assert g.drag_handle(rect, "se", 5, 4) == Rect(5, 4, 10, 10)                 # above and left of the nw corner
    assert g.drag_handle(rect, "e", 4, 99) == Rect(4, 10, 10, 20)
    assert g.drag_handle(rect, "n", 0, 25) == Rect(10, 20, 30, 25)
    assert g.drag_handle(rect, "e", 10.5, 15) == Rect(10, 10, 11, 20)            # never thinner than 1 mm
    assert g.drag_handle(Ellipse(20, 15, 10, 5), "w", 40, 0) == Ellipse(35, 15, 5, 5)
    assert [g.landed_handle(rect, "se", *p) for p in ((5, 4), (40, 4), (5, 40), (40, 40))] == ["nw", "ne", "sw", "se"]
    assert g.landed_handle(rect, "n", 0, 25) == "s" and g.landed_handle(rect, "w", 0, 0) == "w"
    pin = Pin("tdw1", "west")
    turned = g.drag_handle(replace(rect, side_pins=(pin, None, None, None)), "e", 4, 0)
    assert turned.side_pins == (None, None, pin, None) and turned.box == (4, 10, 10, 20)   # the pinned side is now right


def test_a_block_arrow_with_a_pinned_end_is_written_as_a_let_path_and_read_back():
    arrow = BlockArrow(10, 20, 40, 20, 6, 14, 7, Style(fill="black"), pin2=Pin("tdw1", "south"))
    line = write_line(arrow)
    assert line.startswith("\\draw[fill=black] let \\p1 = (10,20), \\p2 = (tdw1.south), \\n1 = {atan2(")
    assert "\\n2 = {min(7mm,veclen(" in line and "(\\n1+90:3mm)" in line and "(\\n1-90:7mm)" in line
    assert read_line(line) == arrow and read_line(line).pin2 == Pin("tdw1", "south")
    both = replace(arrow, pin1=Pin("tdw2"))
    assert read_line(write_line(both)) == both
    assert isinstance(read_line(line.replace("(\\n1+90:7mm)", "(\\n1+90:8mm)")), Unknown)     # not one the editor writes
    assert g.drag_handle(arrow, "end", 50, 20).pin2 is None and g.moved(arrow, 1, 1).pins == (None, None)
    assert g.drag_handle(arrow, "head", 30, 10).pin2 == Pin("tdw1", "south")         # the head's size keeps the pin
