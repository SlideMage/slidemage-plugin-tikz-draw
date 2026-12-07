# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lining shapes up (user, 2026-12-07): guides while dragging snap an edge or middle onto another shape's or the
page's; Align and Distribute in the right-click menu move the selected shapes."""
from __future__ import annotations

import pytest

from tikz_draw import geometry as g


def test_guided_snaps_the_nearest_edge_or_middle_per_axis():
    dx, dy, guides = g.guided((10.4, 50, 20.4, 60), [(20, 0, 30, 10)], 1.0)
    assert (dx, dy) == pytest.approx((-0.4, 0)) and guides == [("x", 20)]
    dx, dy, guides = g.guided((31, 9.5, 41, 19.5), [(30, 0, 40, 10)], 1.0)
    assert (dx, dy) == pytest.approx((-1, 0.5))
    assert ("x", 30) in guides and ("x", 35) in guides and ("x", 40) in guides and ("y", 10) in guides
    assert g.guided((50, 50, 60, 60), [(0, 0, 10, 10)], 1.0) == (0.0, 0.0, [])


def test_aligned_lines_up_on_the_outermost_or_the_common_middle():
    boxes = {0: (10, 10, 20, 20), 1: (30, 40, 50, 44)}
    assert g.aligned(boxes, "left") == {0: (0, 0), 1: (-20, 0)}
    assert g.aligned(boxes, "right") == {0: (30, 0), 1: (0, 0)}
    assert g.aligned(boxes, "center") == {0: (15, 0), 1: (-10, 0)}
    assert g.aligned(boxes, "bottom") == {0: (0, 24), 1: (0, 0)}
    assert g.aligned(boxes, "middle") == {0: (0, 12), 1: (0, -15)}


def test_distributed_makes_equal_gaps_and_keeps_the_outermost():
    boxes = {0: (0, 0, 10, 5), 2: (12, 0, 22, 5), 1: (50, 0, 60, 5), 3: (70, 0, 80, 5)}
    shifts = g.distributed(boxes, 0)
    assert shifts[0] == (0, 0) and shifts[3] == (0, 0)
    lefts = sorted(boxes[i][0] + shifts[i][0] for i in boxes)
    assert lefts == pytest.approx([0, 23.333333, 46.666667, 70])


# -- in the overlay -----------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tikz_draw.model import Arrow, Drawing, Ellipse, Pin, Rect  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import px, qapp as qapp  # noqa: E402,F401

LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def shapes(qapp):
    from tikz_draw.overlay import DrawOverlay
    from test_overlay import SLIDE, Context, Host, page
    drawing = Drawing((Rect(10, 10, 30, 20), Rect(50, 30, 60, 50), Ellipse(100, 70, 5, 5),
                       Arrow(0, 0, 40, 60, pin1=Pin("tdw1", "south"))))
    host = Host(with_drawing(SLIDE, drawing))
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    yield widget, host
    widget.close()
    widget.deleteLater()


def items(host):
    return drawing_of(host.text).items


def test_a_dragged_shape_snaps_onto_another_ones_edge_and_shows_the_guide(shapes):
    widget, host = shapes
    QTest.mousePress(widget, LEFT, Qt.KeyboardModifier.NoModifier, px(50, 40))
    QTest.mouseMove(widget, px(50, 35))
    QTest.mouseMove(widget, px(49, 30.5))         # top edge 20.5: lines up with the first box's bottom (20)
    assert ("y", 20) in widget.guides
    widget.grab()
    QTest.mouseRelease(widget, LEFT, Qt.KeyboardModifier.NoModifier, px(49, 30.5))
    assert items(host)[1] == Rect(49, 20, 59, 40)
    assert widget.guides == []


def test_alt_drags_without_guides(shapes):
    widget, host = shapes
    alt = Qt.KeyboardModifier.AltModifier
    QTest.mousePress(widget, LEFT, alt, px(50, 40))
    QTest.mouseMove(widget, px(49, 30.6))
    QTest.mouseRelease(widget, LEFT, alt, px(49, 30.6))
    assert items(host)[1].y1 == pytest.approx(20.6, abs=0.2)


def test_align_and_distribute_move_the_selected_shapes_but_not_pinned_ones(shapes):
    widget, host = shapes
    widget.selected = 0
    widget.select_more([1, 3])
    menu = widget.context_menu()
    titles = [a.menu().title() for a in menu.actions() if a.menu()]
    assert "Align and distribute" in titles
    sub = widget.align_menu()
    enabled = {a.text(): a.isEnabled() for a in sub.actions() if a.text()}
    assert enabled["Align left"] and not enabled["Distribute horizontally"]      # the pinned line does not count
    widget.align("left")
    assert items(host)[1] == Rect(10, 30, 20, 50)
    assert items(host)[3].pin1 == Pin("tdw1", "south")
    assert sorted(widget.selection()) == [0, 1, 3]
    widget.select_more([2])
    widget.align("top")
    assert (items(host)[0].y1, items(host)[1].y1, items(host)[2].cy) == (10, 10, 15)
    widget.distribute(0)
    lefts = [items(host)[0].x1, items(host)[1].x1, items(host)[2].cx - 5]
    assert lefts == pytest.approx([47.5, 10, 95])            # the narrow box was leftmost: it and the circle stay
