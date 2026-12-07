# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Rotate shapes (user, 2026-12-07): a box, an ellipse or a text note turned about its center, written as TikZ's
`rotate around={30:(cx,cy)}` (a text note's and a shape's text `rotate=30`); turned by a round handle above the shape
or the Rotate menu."""
from __future__ import annotations

import math

import pytest

from tikz_draw import geometry as g, spots
from tikz_draw.model import Arrow, Drawing, Ellipse, Pin, Rect, Spot, Style, TextNote, Unknown, turn_angle
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line


@pytest.mark.parametrize("shape, line", [
    (Rect(30, 30, 70, 50, rotate=30, text="Mike"),
     "\\draw[rotate around={30:(50,40)}] (30,30) rectangle (70,50) ($(30,30)!0.5!(70,50)$) "
     "node[align=center, text width=36mm, rotate=30] {Mike};"),
    (Ellipse(50, 40, 20, 10, Style("black"), rotate=-45),
     "\\draw[black, rotate around={-45:(50,40)}] (50,40) ellipse [x radius=20, y radius=10];"),
    (Rect(0, 0, 20, 10, outline="diamond", rotate=90, name="tds1"),
     "\\draw[rotate around={90:(10,5)}] (0,0) coordinate (tds1-a) (20,10) coordinate (tds1-b) "
     "(10,0) -- (20,5) -- (10,10) -- (0,5) -- cycle;"),
    (TextNote(10, 10, "Hi", rotate=15), "\\node[align=center, rotate=15] at (10,10) {Hi};"),
])
def test_turned_shapes_are_written_and_read_back(shape, line):
    assert write_line(shape) == line
    assert read_line(line) == shape


def test_other_turns_are_kept_as_written():
    line = "\\draw[rotate around={30:(0,0)}] (30,30) rectangle (70,50);"     # about another point
    shape = read_line(line)
    assert isinstance(shape, Rect) and shape.rotate == 0 and write_line(shape) == line
    line = "\\draw[rotate around={30:(50,40)}] (30,30) rectangle (70,50) ($(30,30)!0.5!(70,50)$) node {x};"
    assert isinstance(read_line(line), Unknown)              # its text not turned with it
    with pytest.raises(ValueError):
        Rect(0, 0, 1, 1, rotate=200)
    with pytest.raises(ValueError):
        Rect(0, 0, 1, 1, side_pins=(Pin("tdw1", "west"), None, None, None), rotate=10)
    assert turn_angle(270) == -90 and turn_angle(-180) == 180


def test_a_turned_shape_is_hit_sized_and_turned_where_it_is_shown():
    rect = Rect(30, 30, 70, 50, rotate=90)               # 40 x 20, turned upright: 20 wide, 40 high
    assert g.outer_box(rect) == pytest.approx((40, 20, 60, 60))
    assert g.hit(rect, 50, 22, 0.3) == "inside" and g.hit(rect, 35, 40, 0.3) is None
    assert g.handles(rect)["nw"] == pytest.approx((40, 60))
    assert g.rotate_handle(rect) == pytest.approx((34, 40))
    assert g.handle_at(rect, 34, 40, 1) == "rotate"
    sized = g.drag_handle(rect, "se", 70, 10)            # the opposite corner stays where it is shown
    assert g.handles(sized)["nw"] == pytest.approx(g.handles(rect)["nw"])
    assert sized.rotate == 90
    assert g.drag_handle(rect, "rotate", 50, 60).rotate == 180
    assert g.rotation_for(rect, 40, 30, 15) == 45
    assert g.outer_box(Ellipse(0, 0, 20, 10, rotate=90)) == pytest.approx((-10, -20, 10, 20))
    assert g.rotate_handle(Rect(0, 0, 10, 10, side_pins=(Pin("tdw1", "west"), None, None, None))) is None


def test_a_turned_shape_offers_its_named_corners_and_center_and_lines_on_other_points_come_off():
    rect = Rect(30, 30, 70, 50, rotate=30, name="tds1")
    assert spots.codes(rect) == spots.TURNED_CODES
    assert spots.codes(Ellipse(0, 0, 5, 5, rotate=10)) == spots.TURNED_CENTER
    a, b = spots.points(rect)
    assert a == pytest.approx((27.679, 41.340), abs=1e-3) and b == pytest.approx((72.321, 38.660), abs=1e-3)
    lines = (Arrow(0, 0, 0, 0, pin2=Spot("tds1", "a", "a")), Arrow(0, 0, 0, 0, pin2=Spot("tds1", "a", "m")))
    tidy = spots.tidy(Drawing((rect,) + lines))
    assert tidy.items[1].pin2 == Spot("tds1", "a", "a") and tidy.items[2].pin2 is None


# -- in the overlay -----------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402

from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import SLIDE, drag, overlay as overlay, px, qapp as qapp  # noqa: E402,F401


def _with(widget, host, *shapes):
    host.text = with_drawing(SLIDE, Drawing(shapes))
    widget.reload()
    widget.selected = 0
    widget._sync_palette()


def test_the_round_handle_turns_the_shape_in_steps_of_15_with_shift(overlay):
    widget, host = overlay
    _with(widget, host, Rect(40, 40, 80, 60))
    drag(widget, px(60, 34), px(42, 31), Qt.KeyboardModifier.ShiftModifier)   # from the handle, up and left
    shape = drawing_of(host.text).items[0]
    assert shape.rotate == 45 and shape.box == (40, 40, 80, 60)
    widget.grab()                                       # paints it turned, with its handles


def test_the_rotate_menu_turns_by_quarters_and_sets_upright(overlay):
    widget, host = overlay
    _with(widget, host, TextNote(50, 50, "Note"))
    menu = widget.context_menu()
    assert "Rotate" in [a.menu().title() for a in menu.actions() if a.menu()]
    turns = widget.rotate_menu().actions()
    turns[0].trigger()
    assert drawing_of(host.text).items[0].rotate == 90
    widget.turn_by(-90.0)
    widget.turn_by(-90.0)
    assert drawing_of(host.text).items[0].rotate == -90
    widget.rotate_menu().actions()[2].trigger()
    assert drawing_of(host.text).items[0].rotate == 0
    widget.grab()


def test_a_turned_box_does_not_pin_its_sides(overlay):
    widget, host = overlay
    _with(widget, host, Rect(40, 40, 80, 60, rotate=30))
    assert not widget.pin_button.isVisibleTo(widget)
