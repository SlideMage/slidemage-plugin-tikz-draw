# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Line and block arrow ends pinned to points of other shapes (user, 2026-12-06): the points, their TikZ, keeping the
drawing valid TikZ, and in the overlay."""
from __future__ import annotations

from dataclasses import replace

import pytest

from tikz_draw import spots
from tikz_draw.model import Arrow, BlockArrow, Drawing, Ellipse, Pin, Rect, Reveal, Spot, TextNote, Unknown
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line


@pytest.mark.parametrize("spot, ref, point", [
    (Spot("tds1", "a", "a"), "(tds1-a)", (10, 20)),
    (Spot("tds1", "b", "a"), "(tds1-b |- tds1-a)", (30, 20)),
    (Spot("tds1", "m", "m"), "($(tds1-a)!0.5!(tds1-b)$)", (20, 25)),
    (Spot("tds1", "m", "b"), "($(tds1-a |- tds1-b)!0.5!(tds1-b)$)", (20, 30)),
    (Spot("tds1", "a", "m"), "($(tds1-a)!0.5!(tds1-a |- tds1-b)$)", (10, 25)),
])
def test_a_spot_is_written_read_and_placed(spot, ref, point):
    assert spot.ref() == ref and spot.point((10, 20), (30, 30)) == point
    line = Arrow(0, 0, 1, 1, pin2=spot)
    assert read_line(write_line(line)) == line


@pytest.mark.parametrize("shape", [
    Rect(10, 10, 30, 20, name="tds1"), Ellipse(20, 20, 5, 3, name="tds2"),
    Ellipse(20, 20, 5, 3, side_pins=(Pin("tdw1", "west"), None, None, None), name="tds2"),
    Arrow(0, 0, 10, 10, pin2=Spot("tds1", "m", "a"), name="tds3"),
    BlockArrow(0, 0, 30, 0, name="tds4"), BlockArrow(0, 0, 30, 0, pin2=Spot("tds1", "a", "b"), name="tds4"),
    BlockArrow(0, 0, 30, 0, pin1=Spot("tds1", "m", "m")),
])
def test_named_shapes_and_ends_on_spots_are_written_and_read_back(shape):
    line = write_line(shape)
    assert read_line(line) == shape
    if shape.name:
        assert f"coordinate ({shape.name}-a)" in line and f"coordinate ({shape.name}-b)" in line


def test_hand_written_variants_are_kept_as_they_are():
    for line in ("\\draw (0,0) coordinate (tds1-b) -- (1,1) coordinate (tds1-a);",     # b before a
                 "\\draw (tds1-a |- 0,3) rectangle (5,5);",                            # a box side on a spot
                 "\\draw (0,0) -- ($(tds1-a)!0.3!(tds1-b)$);"):                        # not halfway
        assert read_line(line) == Unknown(line), line


def test_tidy_orders_frees_renames_and_keeps_steps():
    rect = Rect(10, 10, 30, 20, name="tds1")
    line = Arrow(0, 0, 10, 10, pin2=Spot("tds1", "a", "a"))
    note = Unknown("% a note")
    tidy = spots.tidy(Drawing((line, note, rect)))
    assert tidy.items == (note, rect, line)                          # after the shape it is pinned to
    assert spots.tidy(Drawing((line,))).items == (Arrow(0, 0, 10, 10),)                        # its shape is gone
    assert spots.tidy(Drawing((rect,))).items == (Rect(10, 10, 30, 20),)                       # nothing uses the name
    twice = spots.tidy(Drawing((rect, line, Rect(0, 0, 1, 1, name="tds1"))))
    assert twice.items[2].name is None and twice.items[0].name == "tds1"
    later = spots.tidy(Drawing((Rect(10, 10, 30, 20, reveal=Reveal(2), name="tds1"), line)))
    assert later.items[1].reveal == Reveal(2)                       # not drawn before its target is
    seen = spots.tidy(Drawing((Rect(10, 10, 30, 20, reveal=Reveal(2, "visible"), name="tds1"), line)))
    assert seen.items[1].reveal is None                             # \visible draws it invisibly: the point is there
    a = Arrow(0, 0, 1, 1, pin2=Spot("tds2", "a", "a"), name="tds1")
    b = Arrow(5, 5, 6, 6, pin2=Spot("tds1", "b", "b"), name="tds2")
    loop = spots.tidy(Drawing((a, b)))
    assert all(not spots.spot_pins(s) for s in loop.items)          # a loop TikZ cannot draw is freed
    assert spots.depends_on(Drawing((rect, line)), 0, 1) and not spots.depends_on(Drawing((rect, line)), 1, 0)
    assert spots.new_name(Drawing((rect, Rect(0, 0, 1, 1, name="tds3")))) == "tds2"


# -- in the overlay -----------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from tikz_draw.overlay import PIN_LOOP_THROUGH_TIP, PIN_LOOP_TIP, DrawOverlay  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import SLIDE, Context, Host, drag, page, px, qapp as qapp  # noqa: E402,F401


@pytest.fixture
def drawn(qapp):
    text = with_drawing(SLIDE, Drawing((Arrow(60, 60, 90, 60), Rect(10, 10, 40, 30), Ellipse(120, 30, 10, 5))))
    host = Host(text)
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    yield widget, host
    widget.close()
    widget.deleteLater()


def test_a_line_end_dragged_near_a_shapes_point_is_pinned_to_it_and_follows_it(drawn):
    widget, host = drawn
    widget.selected = 0
    drag(widget, px(60, 60), px(26, 31))            # the start near the rectangle's bottom middle (25, 30)
    items = drawing_of(host.text).items
    assert [type(s).__name__ for s in items] == ["Rect", "Arrow", "Ellipse"]     # the line now after the rectangle
    assert items[0].name == "tds1" and items[1].pin1 == Spot("tds1", "m", "b")
    assert "(10,10) coordinate (tds1-a) rectangle (40,30) coordinate (tds1-b)" in host.text
    assert "\\draw ($(tds1-a |- tds1-b)!0.5!(tds1-b)$) -- (90,60);" in host.text
    assert widget.selected == 1
    widget.selected = 1
    drag(widget, px(90, 60), px(119, 31))           # the end onto the ellipse's center (120, 30)
    line = drawing_of(host.text).items[2]
    assert line.pins == (Spot("tds1", "m", "b"), Spot("tds2", "m", "m"))
    widget.selected = 0
    drag(widget, px(20, 20), px(30, 25))            # the rectangle moves: the line's start follows
    shown = widget.resolved(drawing_of(host.text).items[2])
    assert (shown.x1, shown.y1) == (35, 35) and (shown.x2, shown.y2) == (120, 30)
    widget.selected = 0
    widget.delete_selected()                        # the rectangle goes: the start stays where it was, free
    items = drawing_of(host.text).items
    assert [type(s).__name__ for s in items] == ["Ellipse", "Arrow"]
    assert items[1].pin1 is None and (items[1].x1, items[1].y1) == (35, 35) and items[1].pin2 == Spot("tds2", "m", "m")


def test_points_show_while_dragging_and_ctrl_or_the_pin_button_turn_it_off(drawn):
    widget, host = drawn
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    widget.selected = 0
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(60, 60))
    QTest.mouseMove(widget, px(41, 11))
    assert len(widget.spot_targets) == 9 + 9 and widget.hover_spot[1:3] == ("b", "a")    # the top right corner
    widget.grab()
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, px(41, 11))
    assert drawing_of(host.text).items[0].pin1 is None and widget.spot_targets == []      # Ctrl: free
    DrawOverlay.pin_words = False
    try:
        widget.selected = 0
        drag(widget, px(41, 11), px(25, 31))
        assert drawing_of(host.text).items[0].pin1 is None
    finally:
        DrawOverlay.pin_words = True


def test_a_shape_cannot_be_pinned_to_one_pinned_to_it(drawn):
    widget, host = drawn
    widget.selected = 0
    drag(widget, px(90, 60), px(26, 31))            # the line's end onto the rectangle
    widget.set_tool("line")
    drag(widget, px(100, 70), px(130, 70))          # a second line
    widget.set_tool("select")
    widget.selected = 3
    drag(widget, px(100, 70), px(43, 45))           # its start onto the first line's middle (42.5, 45)
    items = drawing_of(host.text).items
    assert items[3].pin1 == Spot(items[1].name, "m", "m")
    widget.selected = 1
    widget.spot_at(1, 0, 0)
    assert len(widget.spot_targets) == 9 + 9        # the rectangle's and the ellipse's, not the second line's


def test_a_shape_comes_after_the_shape_whose_words_it_is_pinned_to():
    """Slide yiz (user, 2026-12-22): a block arrow pinned to a word of the drawing's own text was written before that
    text, and TeX stopped with "No shape named `tdw1' is known"."""
    note = TextNote(40, 50, "\\SMTikzword{tdw1}{Publish} or perish")
    arrow = BlockArrow(5, 50, 20, 50, pin2=Pin("tdw1", "west"))
    assert spots.tidy(Drawing((arrow, note))).items == (note, arrow)
    assert spots.tidy(Drawing((note, arrow))).items == (note, arrow)
    label = Rect(60, 40, 90, 60, text="A \\SMTikzword{tdw2}{box}")
    box = Rect(10, 40, 40, 60, side_pins=(None, Pin("tdw2", "north"), None, None))
    assert spots.tidy(Drawing((box, label))).items == (label, box)
    slide_word = Arrow(0, 0, 5, 5, pin2=Pin("tdw9", "west"))
    assert spots.tidy(Drawing((slide_word, note))).items == (slide_word, note)       # a word of the slide: any order
    late = replace(note, reveal=Reveal(2))
    assert spots.tidy(Drawing((arrow, late))).items[1].reveal == Reveal(2)           # not before the word is there


def test_only_the_pins_that_make_a_loop_through_words_are_freed():
    one = Arrow(0, 0, 10, 10, pin1=Pin("tdw8", "south"), pin2=Pin("tdw2", "west"), text="\\SMTikzword{tdw1}{One}")
    two = Arrow(5, 5, 20, 20, pin2=Pin("tdw1", "west"), text="\\SMTikzword{tdw2}{Two}")
    drawing = Drawing((one, two))
    assert spots.looped(drawing) == {0: {"tdw2"}, 1: {"tdw1"}}
    assert spots.depends_on(drawing, 0, 1) and spots.directly_pinned(drawing, 1, 0)
    first, second = spots.tidy(drawing).items
    assert first.pins == (Pin("tdw8", "south"), None) and second.pins == (None, None)
    own = Arrow(0, 0, 10, 10, pin2=Pin("tdw1", "west"), text="\\SMTikzword{tdw1}{Own}")
    assert spots.tidy(Drawing((own,))).items[0].pin2 is None


def _hint_at(widget, start, end):
    """The note beside the pointer while the handle at `start` is held at `end`."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    none = Qt.KeyboardModifier.NoModifier
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, none, start)
    QTest.mouseMove(widget, end)
    widget.grab()                                   # painted without an error
    hint = widget.pin_hint()
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, none, end)
    return hint


def test_a_note_says_why_an_end_cannot_be_pinned_to_a_shape_pinned_to_it(qapp):
    """The user's wish (2026-12-22): pinning that would make a loop is refused with a note beside the pointer."""
    rect = Rect(10, 10, 40, 30, name="tds1")
    one = Arrow(60, 60, 90, 60, pin1=Spot("tds1", "b", "b"), name="tds2")
    two = Arrow(100, 70, 130, 70, pin1=Spot("tds2", "b", "b"), name="tds3")
    three = Arrow(150, 20, 150, 60, pin1=Spot("tds3", "b", "b"))
    host = Host(with_drawing(SLIDE, Drawing((rect, one, two, three))))
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    try:
        before = host.text
        widget.selected = 1
        assert _hint_at(widget, px(90, 60), px(130, 71)) == PIN_LOOP_TIP              # the second line's end
        line = drawing_of(host.text).items[1]
        assert line.pin2 is None and (line.x2, line.y2) == (130, 71) and before != host.text      # placed freely
        assert widget.pin_hint() == ""                                                 # gone with the drag
        widget.selected = 1
        assert _hint_at(widget, px(130, 71), px(150, 60)) == PIN_LOOP_THROUGH_TIP      # the third's, through the second
        widget.selected = 1
        assert _hint_at(widget, px(150, 60), px(70, 80)) == ""                         # nowhere near a shape
        widget.selected = 3
        assert _hint_at(widget, px(150, 60), px(10, 11)) == ""                         # a pin that works
        assert drawing_of(host.text).items[3].pin2 == Spot("tds1", "a", "a")
    finally:
        widget.close()
