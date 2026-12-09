# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Editing a line's kinks (user, 2026-12-09): added and removed from the right-click menu, dragged by their handles
(right angles kept unless Shift is held), right-angle elbows, kinks that follow a moved end, kinks tied to pinned ends,
rounded kinks."""
from __future__ import annotations

from dataclasses import replace

import math

import pytest

from tikz_draw import geometry as g
from tikz_draw.model import Arrow, Kink, Pin, Spot, Style

pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402

from tikz_draw.model import Drawing  # noqa: E402
from tikz_draw.overlay import DrawOverlay, paint_arrow  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import SLIDE, Context, Host, drag, page, px, qapp as qapp  # noqa: E402,F401


def L(*kinks, **kw):
    return Arrow(20, 30, 80, 70, kinks=tuple(Kink(*k) for k in kinks), **kw)


# -- geometry -------------------------------------------------------------------------------------------------------

def test_a_kink_is_added_on_the_nearest_segment_and_a_bend_goes():
    bent = Arrow(20, 30, 80, 30, bend=30)
    added = g.with_kink_added(bent, 50, 40)                  # 5 mm off the line, on the side clicked
    assert added.kinks == (Kink(50, 35),) and added.bend == 0 and added.looseness == 1.0
    on_line = g.with_kink_added(Arrow(20, 30, 80, 30), 50, 30)
    assert on_line.kinks == (Kink(50, 25),)                  # clicked on the line: up
    assert g.with_kink_added(Arrow(20, 30, 20, 80), 20, 50).kinks == (Kink(15, 50),)       # upright: left
    two = g.with_kink_added(on_line, 70, 30)                 # on the second segment, off it
    points = two.points
    assert two.kinks[0] == Kink(50, 25) and all(math.dist(a, b) >= g.KINK_NEAR_MM for a, b in zip(points, points[1:]))


def test_an_elbow_whose_kinks_would_fall_on_its_ends_stands_off_the_line():
    """A level or upright line's elbows (user, 2026-12-09: the kinks lay on the ends and could not be picked)."""
    level = Arrow(20, 30, 80, 30)
    for how in ("two, level first", "two, upright first"):
        assert g.with_elbow(level, how).points == [(20, 30), (20, 25), (80, 25), (80, 30)]       # a bracket, up
        assert g.right_angled(g.with_elbow(level, how))
    upright = Arrow(40, 20, 41, 80)
    assert g.with_elbow(upright, "two, level first").points == [(40, 20), (35, 20), (35, 80), (41, 80)]
    assert g.with_elbow(level, "one, level first").points == [(20, 30), (50, 25), (80, 30)]
    for line in (level, upright, Arrow(20, 30, 80, 32)):
        for how in g.ELBOWS:
            points = g.with_elbow(line, how).points
            assert all(math.dist(a, b) >= g.KINK_NEAR_MM for a, b in zip(points, points[1:])), (line, how)


def test_a_label_stays_on_the_half_of_its_segment_that_holds_its_middle():
    line = Arrow(0, 0, 100, 0, text="x")
    assert g.with_kink_added(line, 70, 0).label_segment == 0        # the middle (50) is before the kink
    assert g.with_kink_added(line, 30, 0).label_segment == 1
    two = Arrow(0, 0, 100, 0, kinks=(Kink(40, 0),), text="x", label_segment=1)
    assert g.with_kink_added(two, 10, 0).label_segment == 2          # a kink before it: the label's segment moves on
    assert g.with_kink_removed(two, 0).label_segment == 0
    assert g.with_kink_removed(Arrow(0, 0, 100, 0, kinks=(Kink(40, 0), Kink(60, 0)), text="x", label_segment=1), 1) \
        .label_segment == 1


def test_a_right_angle_elbow_has_level_and_upright_segments():
    line = Arrow(20, 30, 80, 70)
    assert g.with_elbow(line, "one, level first").points == [(20, 30), (80, 30), (80, 70)]
    assert g.with_elbow(line, "one, upright first").points == [(20, 30), (20, 70), (80, 70)]
    assert g.with_elbow(line, "two, level first").points == [(20, 30), (50, 30), (50, 70), (80, 70)]
    assert g.with_elbow(line, "two, upright first").points == [(20, 30), (20, 50), (80, 50), (80, 70)]
    assert all(g.right_angled(g.with_elbow(line, how)) for how in g.ELBOWS)
    assert not g.right_angled(L((50, 30)))
    with pytest.raises(ValueError):
        g.with_elbow(line, "round")


def test_moving_an_end_keeps_the_right_angles():
    one = g.with_elbow(Arrow(20, 30, 80, 70), "one, level first")           # (20,30) - (80,30) - (80,70)
    moved = g.drag_handle(one, "start", 20, 10)
    assert moved.points == [(20, 10), (80, 10), (80, 70)]
    assert g.drag_handle(one, "end", 90, 90).points == [(20, 30), (90, 30), (90, 90)]
    two = g.with_elbow(Arrow(20, 30, 80, 70), "two, level first")           # H, V, H
    assert g.drag_handle(two, "start", 25, 20).points == [(25, 20), (50, 20), (50, 70), (80, 70)]
    assert g.drag_handle(two, "end", 80, 90).points == [(20, 30), (50, 30), (50, 90), (80, 90)]
    plain = L((50, 40))                                                      # not right-angled: kinks stay
    assert g.drag_handle(plain, "start", 25, 20).kinks == plain.kinks


def test_dragging_a_kink_of_a_right_angled_line_keeps_it_right_angled_unless_free():
    one = g.with_elbow(Arrow(20, 30, 80, 70), "one, level first")           # corner (80,30)
    assert g.drag_handle(one, "kink0", 30, 60).kinks == (Kink(20, 70),)      # nearer the other corner
    assert g.drag_handle(one, "kink0", 70, 40).kinks == (Kink(80, 30),)
    assert g.drag_handle(one, "kink0", 33, 61, free=True).kinks == (Kink(33, 61),)
    two = g.with_elbow(Arrow(20, 30, 80, 70), "two, level first")
    assert g.drag_handle(two, "kink1", 65, 55).kinks == (Kink(65, 30), Kink(65, 70))      # the middle slides across
    assert g.drag_handle(two, "kink0", 40, 33).kinks == (Kink(40, 30), Kink(40, 70))
    upright = g.with_elbow(Arrow(20, 30, 80, 70), "two, upright first")
    assert g.drag_handle(upright, "kink0", 33, 60).kinks == (Kink(20, 60), Kink(80, 60))
    free = L((50, 30), (60, 50))
    assert g.drag_handle(free, "kink1", 61, 52).kinks == (Kink(50, 30), Kink(61, 52))


def test_kinks_next_to_a_pinned_end_are_tied_when_they_stand_level_or_upright_with_it():
    line = Arrow(0, 0, 80, 70, pin1=Pin("tdw1", "south"), pin2=Pin("tdw2"))
    line = replace(line, x1=20, y1=30)
    elbow = g.with_elbow(line, "one, upright first")                         # (20,70): x in line with the start
    assert (elbow.kinks[0].x_end, elbow.kinks[0].y_end) == (1, 2)           # and y in line with the end
    two = g.with_elbow(line, "two, level first")                             # (50,30) (50,70)
    assert [(k.x_end, k.y_end) for k in two.kinks] == [(None, 1), (None, 2)]
    plain = g.tied(replace(line, kinks=(Kink(50, 50),)))
    assert not plain.kinks[0].tied
    moved = replace(elbow, x1=25, y2=75)                                     # the words moved: the kink goes with them
    assert (moved.kinks[0].x, moved.kinks[0].y) == (25, 75)


# -- the overlay ----------------------------------------------------------------------------------------------------

@pytest.fixture
def widget_with(qapp):
    made = []

    def make(*items):
        host = Host(with_drawing(SLIDE, Drawing(tuple(items))))
        widget = DrawOverlay(host, Context(page()))
        widget.resize(800, 450)
        widget.show()
        widget.selected = 0
        made.append(widget)
        return widget, host
    yield make
    for widget in made:
        widget.close()
        widget.deleteLater()


def test_add_a_kink_from_the_menu_drag_it_and_remove_it(widget_with):
    widget, host = widget_with(Arrow(20, 30, 80, 30))
    widget.menu_point = (50.0, 30.0)
    labels = [a.text() for a in widget.context_menu().actions()]
    assert "Add a kink here" in labels and "Straighten" not in labels
    widget.add_kink((50.0, 31.0))
    line = drawing_of(host.text).items[0]
    assert line == Arrow(20, 30, 80, 30, kinks=(Kink(50, 35),))         # off the line, on the side clicked
    drag(widget, px(50, 35), px(50, 50))                               # a straight line's kink: free
    assert drawing_of(host.text).items[0].kinks == (Kink(50, 50),)
    widget.menu_point = (50.0, 50.0)
    assert "Remove this kink" in [a.text() for a in widget.context_menu().actions()]
    widget.remove_kink(0)
    assert drawing_of(host.text).items[0] == Arrow(20, 30, 80, 30)


def test_only_two_kinks_are_offered_and_straighten_removes_them(widget_with):
    widget, host = widget_with(Arrow(20, 30, 80, 30))
    widget.add_kink((30.0, 30.0))
    widget.add_kink((70.0, 30.0))
    widget.add_kink((50.0, 30.0))                                      # a third: refused
    assert len(drawing_of(host.text).items[0].kinks) == 2
    widget.menu_point = (50.0, 30.0)
    add = next(a for a in widget.context_menu().actions() if a.text().startswith("Add a kink"))
    assert not add.isEnabled()
    widget.straighten()
    assert drawing_of(host.text).items[0] == Arrow(20, 30, 80, 30)


def test_a_right_angle_elbow_from_the_menu_keeps_its_angles_when_an_end_is_dragged(widget_with):
    widget, host = widget_with(Arrow(20, 30, 80, 70))
    widget.set_elbow("two, level first")
    assert "(20,30) -- (50,30) -- (50,70) -- (80,70)" in host.text
    drag(widget, px(80, 70), px(80, 90))                               # the end goes down: the last leg follows
    assert "(20,30) -- (50,30) -- (50,90) -- (80,90)" in host.text
    drag(widget, px(50, 30), px(60, 40))                               # a kink's handle slides the middle segment
    assert "(20,30) -- (60,30) -- (60,90) -- (80,90)" in host.text
    drag(widget, px(60, 90), px(70, 80), Qt.KeyboardModifier.ShiftModifier)    # Shift: free
    assert "(20,30) -- (60,30) -- (70,80) -- (80,90)" in host.text


def test_a_new_label_on_a_kinked_line_sits_on_its_longest_segment(widget_with):
    widget, host = widget_with(Arrow(20, 30, 100, 70, kinks=(Kink(30, 30), Kink(30, 70))))
    widget.set_text("Hi")
    assert drawing_of(host.text).items[0].label_segment == 2


def test_the_menu_offers_rounding_for_kinks_only(widget_with):
    widget, host = widget_with(Arrow(20, 30, 80, 70))
    labels = lambda: [a.text() for a in widget.context_menu().actions()]    # noqa: E731
    assert "Kink rounding" not in labels() and "Right-angle elbow" in labels()
    widget.set_elbow("one, level first")
    assert "Kink rounding" in labels()
    widget.set_kink_rounding(2.0)
    assert "rounded corners=2mm" in host.text
    assert drawing_of(host.text).items[0].style.rounded == 2.0


def test_rounded_kinks_are_painted_round():
    image = QImage(120, 120, QImage.Format.Format_ARGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    paint_arrow(painter, QPointF(10, 10), QPointF(110, 110), 1.0, 2.0, "none", "none", QColor("black"),
                via=(QPointF(110, 10),), rounding=30.0)
    painter.end()
    dark = lambda x, y: image.pixelColor(x, y).lightness() < 100        # noqa: E731
    assert dark(60, 10) and dark(110, 60)
    assert not dark(109, 11)                                            # the corner is cut off
    assert dark(103, 17) or dark(104, 16) or dark(102, 14)              # and rounded off beside it
