# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Several shapes selected at once (user, 2026-12-07): Shift-click adds or removes one, a frame dragged over the page
selects those it holds, Ctrl+A all; they move, restyle, copy and go together."""
from __future__ import annotations

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tikz_draw.model import Arrow, Drawing, Ellipse, Rect, Spot, Style  # noqa: E402
from tikz_draw import geometry as g  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import drag, px, qapp as qapp  # noqa: E402,F401

SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def three(qapp):
    """Two boxes, the line between them pinned to both, and a circle further off."""
    from tikz_draw.overlay import DrawOverlay
    from test_overlay import SLIDE, Context, Host, page
    shapes = (Rect(10, 10, 30, 30, name="tds1"), Rect(60, 10, 80, 30, name="tds2"),
              Arrow(0, 0, 0, 0, pin1=Spot("tds1", "b", "m"), pin2=Spot("tds2", "a", "m")),
              Ellipse(110, 70, 10, 10))
    host = Host(with_drawing(SLIDE, Drawing(shapes)))
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    yield widget, host
    widget.close()
    widget.deleteLater()


def items(host):
    return drawing_of(host.text).items


def test_shift_click_adds_and_removes_shapes(three):
    widget, _ = three
    QTest.mouseClick(widget, LEFT, NONE, px(10, 20))
    assert widget.selection() == [0]
    QTest.mouseClick(widget, LEFT, SHIFT, px(100, 70))
    assert sorted(widget.selection()) == [0, 3]
    widget.grab()                                       # paints the handles and the other's frame
    QTest.mouseClick(widget, LEFT, SHIFT, px(15, 10))     # off its handles
    assert widget.selection() == [3]
    QTest.mouseClick(widget, LEFT, NONE, px(70, 10))      # a plain click selects only that one
    assert widget.selection() == [1]


def test_a_frame_selects_the_shapes_it_holds_whole(three):
    widget, _ = three
    QTest.mousePress(widget, LEFT, NONE, px(5, 5))
    QTest.mouseMove(widget, px(50, 40))
    assert widget.band is not None
    widget.grab()
    QTest.mouseRelease(widget, LEFT, NONE, px(50, 40))
    assert widget.selection() == [0] and widget.band is None     # the line reaches into the other box
    drag(widget, px(5, 5), px(90, 40), SHIFT)
    assert sorted(widget.selection()) == [0, 1, 2]
    drag(widget, px(140, 5), px(150, 10))                # an empty frame selects nothing
    assert widget.selection() == []


def test_ctrl_a_selects_all_and_delete_removes_them(three):
    widget, host = three
    QTest.keyClick(widget, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert sorted(widget.selection()) == [0, 1, 2, 3]
    QTest.keyClick(widget, Qt.Key.Key_Delete)
    assert items(host) == ()


def test_dragging_one_of_several_moves_them_all_and_pins_between_them_stay(three):
    widget, host = three
    widget.select_more([0, 2])
    drag(widget, px(10, 15), px(15, 20))                # on the box's edge, off the frame's handles
    moved = items(host)
    assert moved[0] == Rect(15, 15, 35, 35, name="tds1")
    assert moved[2].pin1 == Spot("tds1", "b", "m")       # to a box that moves along: still pinned
    assert moved[2].pin2 is None and (moved[2].x2, moved[2].y2) == (65, 25)     # as when the line moves alone
    assert moved[1].box == (60, 10, 80, 30)
    assert sorted(widget.selection()) == [0, 2]


def test_a_click_on_one_of_several_selects_only_it(three):
    widget, _ = three
    widget.select_more([0, 1, 3])
    QTest.mouseClick(widget, LEFT, NONE, px(70, 10))
    assert widget.selection() == [1]


def test_nudge_color_and_thickness_go_to_all_selected(three):
    widget, host = three
    widget.select_more([0, 3])
    widget.nudge(1, 0)
    widget.set_color("black")
    widget.set_thickness("ultra thick")
    first, last = items(host)[0], items(host)[3]
    assert (first.x1, last.cx) == (11, 111)
    assert first.style.color == last.style.color == "black"
    assert first.style.thickness == last.style.thickness == "ultra thick"
    assert items(host)[1].style == Style()
    assert sorted(widget.selection()) == [0, 3]


def test_copy_and_paste_take_all_selected_shapes(three):
    widget, host = three
    widget.select_more([0, 3])
    assert widget.copy_selected()
    text = QGuiApplication.clipboard().text()
    assert text.count("\n") == 1 and "\\draw" in text
    widget.paste()
    assert len(items(host)) == 6
    assert sorted(widget.selection()) == [4, 5]


def test_the_frame_of_several_resizes_them_together_and_pins_between_them_stay(three):
    """The frame around several shapes (user, 2026-12-07): its corner stretches them all from the opposite corner."""
    widget, host = three
    widget.select_more([0, 1, 2])                       # frame (10, 10, 80, 30)
    drag(widget, px(80, 30), px(150, 50))               # the bottom right corner: twice as wide and high
    moved = items(host)
    assert moved[0].box == (10, 10, 50, 50) and moved[1].box == (110, 10, 150, 50)
    assert moved[2].pin1 == Spot("tds1", "b", "m") and moved[2].pin2 == Spot("tds2", "a", "m")
    assert moved[3] == Ellipse(110, 70, 10, 10)          # not selected: stays
    widget.grab()


def test_shift_keeps_the_frames_proportions(three):
    widget, host = three
    widget.select_more([0, 1])                          # frame (10, 10, 80, 30): 70 x 20
    drag(widget, px(80, 30), px(150, 35), SHIFT)        # twice as wide: twice as high too
    moved = items(host)
    assert moved[0].box == (10, 10, 50, 50) and moved[1].box == (110, 10, 150, 50)


def test_the_frames_round_handle_turns_them_together_about_its_middle(three):
    widget, host = three
    widget.select_more([0, 1])                          # frame (10, 10, 80, 30), middle (45, 20)
    drag(widget, px(45, 4), px(20, 19), SHIFT)          # from above the frame to its left: a quarter turn
    first, second = items(host)[:2]
    assert first.rotate == second.rotate == 90
    assert g.center(first) == pytest.approx((45, 45)) and g.center(second) == pytest.approx((45, -5))
    widget.grab()
