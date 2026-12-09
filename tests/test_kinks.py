# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lines with kinks (user, 2026-12-09): a polyline written as "(x1,y1) -- (kx,ky) -- (x2,y2)", read back (also when
written by hand), a kink tied to a pinned end written with a let path; moved, snapped, scaled and turned with its line."""
from __future__ import annotations

import math

import pytest

from tikz_draw import geometry as g
from tikz_draw import spots
from tikz_draw.model import Arrow, Kink, Pin, Spot, Style, Unknown
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line


def test_a_kinked_line_runs_through_its_kinks():
    arrow = Arrow(10, 20, 80, 60, kinks=(Kink(50, 20), Kink(50, 60)))
    assert arrow.points == [(10, 20), (50, 20), (50, 60), (80, 60)]
    assert arrow.curve() == arrow.points and arrow.controls is None
    assert arrow.box == (10, 20, 80, 60)
    assert arrow.longest_segment() == 0 and arrow.label_ends == ((10, 20), (50, 20))
    assert Arrow(0, 0, 10, 0).points == [(0, 0), (10, 0)]
    with pytest.raises(ValueError):
        Arrow(0, 0, 10, 0, bend=30, kinks=(Kink(5, 5),))
    with pytest.raises(ValueError):
        Kink(0, 0, x_end=3)


def test_a_kink_follows_only_an_end_that_is_pinned_and_sits_where_the_end_is():
    tied = Kink(0, 0, 1, 2)
    free = Arrow(5, 6, 20, 30, kinks=(tied,))
    assert free.kinks[0] == Kink(0, 0) and (free.kinks[0].x_end, free.kinks[0].y_end) == (None, None)
    pinned = Arrow(5, 6, 20, 30, pin1=Pin("tdw1", "south"), pin2=Pin("tdw2"), kinks=(tied,))
    assert (pinned.kinks[0].x, pinned.kinks[0].y) == (5, 30)
    from dataclasses import replace
    moved = replace(pinned, x1=9, y2=40)                    # the ends move (the word reflowed): the kink goes with them
    assert (moved.kinks[0].x, moved.kinks[0].y) == (9, 40)
    assert replace(moved, pin1=None).kinks[0].x_end is None and replace(moved, pin1=None).kinks[0].x == 9


@pytest.mark.parametrize("arrow, line", [
    (Arrow(10, 20, 80, 60, kinks=(Kink(50, 20),)), r"\draw (10,20) -- (50,20) -- (80,60);"),
    (Arrow(10, 20, 80, 60, kinks=(Kink(50, 20), Kink(50, 60)), end="Stealth"),
     r"\draw[-{Stealth}] (10,20) -- (50,20) -- (50,60) -- (80,60);"),
    (Arrow(10, 20, 80, 60, kinks=(Kink(50, 20),), text="Hi"),
     r"\draw (10,20) -- node[midway, sloped, above, align=center] {Hi} (50,20) -- (80,60);"),
    (Arrow(10, 20, 80, 60, kinks=(Kink(50, 20),), text="Hi", label="below", label_segment=1),
     r"\draw (10,20) -- (50,20) -- node[midway, sloped, below, align=center] {Hi} (80,60);"),
    (Arrow(0, 0, 0, 0, pin1=Pin("tdw1", "south"), pin2=Pin("tdw2", "north"), kinks=(Kink(0, 0, 1, 2),)),
     r"\draw let \p1 = (tdw1.south), \p2 = (tdw2.north) in (\p1) -- (\x1,\y2) -- (\p2);"),
    (Arrow(0, 0, 80, 60, pin1=Pin("tdw1", "south"), kinks=(Kink(0, 20, 1, None), Kink(40, 20), Kink(40, 60))),
     r"\draw let \p1 = (tdw1.south), \p2 = (80,60) in (\p1) -- (\x1,20) -- (40,20) -- (40,60) -- (\p2);"),
])
def test_kinked_lines_are_written_and_read_back(arrow, line):
    assert write_line(arrow) == line
    read = read_line(line)
    assert isinstance(read, Arrow) and read == arrow and read.line == line
    assert [k.key() for k in read.kinks] == [k.key() for k in arrow.kinks]
    assert write_line(read) == line                         # as read, written back as it was


def test_a_changed_kink_is_written_afresh_and_names_the_ends_points():
    arrow = read_line(r"\draw (10,20)   --   (50,20) -- (80,60);")
    assert write_line(arrow) == r"\draw (10,20)   --   (50,20) -- (80,60);"
    from dataclasses import replace
    assert write_line(replace(arrow, kinks=(Kink(60, 20),))) == r"\draw (10,20) -- (60,20) -- (80,60);"
    named = replace(arrow, name="tds1")
    assert write_line(named) == r"\draw (10,20) coordinate (tds1-a) -- (50,20) -- (80,60) coordinate (tds1-b);"
    assert read_line(write_line(named)) == named


def test_a_pinned_end_with_a_kink_is_written_as_the_node_and_a_tied_kink_as_a_let_path():
    arrow = Arrow(0, 0, 80, 60, pin1=Pin("tdw1", "south"), kinks=(Kink(30, 30),), end="to")
    assert write_line(arrow) == r"\draw[->] (tdw1.south) -- (30,30) -- (80,60);"
    spot = Arrow(0, 0, 0, 0, pin2=Spot("tds1", "m", "b"), pin1=Pin("tdw1"), kinks=(Kink(0, 0, 1, 2),), name="tds2")
    line = write_line(spot)
    assert line == (r"\draw let \p1 = (tdw1), \p2 = ($(tds1-a |- tds1-b)!0.5!(tds1-b)$) in (\p1) coordinate (tds2-a) "
                    r"-- (\x1,\y2) -- (\p2) coordinate (tds2-b);")
    assert read_line(line) == spot


@pytest.mark.parametrize("line", [
    r"\draw (0,0) -- (1,1) -- (2,2) -- cycle;",                                  # closed: not a line
    r"\draw (0,0) to[bend left=30] (10,0) -- (10,10);",                          # a bend in a chain
    r"\draw (0,0) -- (tdw1.south) -- (10,10);",                                  # a node between the ends
    r"\draw let \p1 = (0,0), \p2 = (9,9) in (\p1) -- (5,5) -- (\p2);",          # a let path with nothing tied
    r"\draw let \p1 = (0,0), \p2 = (9,9) in (\p1) -- (\x1,5) -- (\p2);",        # tied to an end that is not pinned
    r"\draw (0,0) -- (5,5) -- node[midway] {A} node[midway] {B} (9,9);",         # two labels
    r"\draw[->, <-] (0,0) -- (5,5) -- (9,9);",                                   # two tip options
])
def test_other_chains_are_kept_as_written(line):
    assert read_line(line) == Unknown(line) or not isinstance(read_line(line), Arrow)


def test_hand_written_polylines_are_read_with_units_and_any_number_of_kinks():
    arrow = read_line(r"\draw[thick, red] (0,0) -- (1cm,0) -- (1cm,-1cm) -- (30,5) -- (40,40);")
    assert isinstance(arrow, Arrow)
    assert [(k.x, k.y) for k in arrow.kinks] == [(10, 0), (10, 10), (30, 5)]      # a length with a unit counts upwards
    assert arrow.style == Style("red", "thick") and (arrow.x2, arrow.y2) == (40, 40)


def test_closed_shapes_with_the_same_corners_are_read_as_before():
    from tikz_draw.model import Rect
    diamond = read_line(r"\draw (50,10) -- (90,30) -- (50,50) -- (10,30) -- cycle;")
    assert isinstance(diamond, Rect) and diamond.outline == "diamond"


def test_a_kinked_line_is_hit_along_its_segments():
    arrow = Arrow(10, 20, 80, 60, kinks=(Kink(50, 20),))
    assert g.hit(arrow, 30, 20.5, 1) == "edge" and g.hit(arrow, 65, 40, 1) == "edge"
    assert g.hit(arrow, 30, 40, 1) is None                                       # not on the chord
    assert g.topmost([(0, arrow)], 50, 20, 1) == 0


def test_kinks_go_with_their_line_when_it_moves_snaps_scales_and_turns():
    arrow = Arrow(10, 20, 80, 60, kinks=(Kink(50.2, 20.1), Kink(50.2, 59.9)))
    assert [pytest.approx((k.x, k.y)) for k in g.moved(arrow, 5, -5).kinks] == [(55.2, 15.1), (55.2, 54.9)]
    assert [(k.x, k.y) for k in g.snapped(arrow).kinks] == [(50, 20), (50, 60)]
    after = g.scaled_into(arrow, (10, 20, 80, 60), (0, 0, 140, 40))
    assert [(round(k.x, 3), round(k.y, 3)) for k in after.kinks] == [(80.4, 0.1), (80.4, 39.9)]
    turned = g.turned_about(Arrow(0, 0, 20, 10, kinks=(Kink(10, 0),)), (0, 0), 90)
    assert turned.kinks[0].x == pytest.approx(0, abs=1e-9) and turned.kinks[0].y == pytest.approx(-10)


def test_moving_a_line_unties_its_kinks_and_keeps_where_they_are():
    arrow = Arrow(0, 0, 80, 60, pin1=Pin("tdw1"), pin2=Pin("tdw2"), kinks=(Kink(0, 0, 1, 2),))
    moved = g.moved(arrow, 3, 4)
    assert moved.pin1 is None and moved.kinks[0].x_end is None
    assert (moved.kinks[0].x, moved.kinks[0].y) == (arrow.kinks[0].x + 3, arrow.kinks[0].y + 4)


def test_the_handles_of_a_kinked_line_are_its_ends_and_kinks_not_a_bend():
    arrow = Arrow(10, 20, 80, 60, kinks=(Kink(50, 20), Kink(50, 60)))
    assert g.handles(arrow) == {"start": (10, 20), "end": (80, 60), "kink0": (50, 20), "kink1": (50, 60)}
    assert "bend" in g.handles(Arrow(10, 20, 80, 60))
    dragged = g.drag_handle(arrow, "kink1", 55, 65, free=True)       # (right-angled: else the middle slides)
    assert dragged.kinks == (Kink(50, 20), Kink(55, 65))
    with pytest.raises(ValueError):
        g.drag_handle(arrow, "kink2", 1, 1)
    assert g.handle_at(arrow, 50.2, 59.8, 1) == "kink1"


def test_a_kinked_line_offers_only_its_ends_to_pin_to():
    assert spots.codes(Arrow(0, 0, 10, 10, kinks=(Kink(5, 0),))) == (("a", "a"), ("b", "b"))
    assert len(spots.codes(Arrow(0, 0, 10, 10))) == 3


def test_a_label_is_sloped_to_its_segment_and_halfway_along_it():
    arrow = Arrow(0, 0, 60, 40, kinks=(Kink(40, 0),), text="x", label_segment=1)
    assert arrow.middle == (50, 20) and arrow.label_ends == ((40, 0), (60, 40))
    assert Arrow(0, 0, 60, 40, kinks=(Kink(40, 0),), text="x", label_segment=7).label_segment == 1   # kept in range
    assert math.isclose(Arrow(0, 0, 60, 40, kinks=(Kink(10, 0),)).longest_segment(), 1)


def test_a_kinked_line_is_painted_through_its_kinks_with_its_tip_along_the_last_segment():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QImage, QPainter
    from tikz_draw.overlay import paint_arrow
    image = QImage(200, 140, QImage.Format.Format_ARGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    paint_arrow(painter, QPointF(20, 20), QPointF(180, 120), 1.0, 3.0, "none", "Stealth", QColor("black"),
                via=(QPointF(100, 20), QPointF(100, 120)))
    painter.end()
    dark = lambda x, y: image.pixelColor(x, y).lightness() < 100        # noqa: E731
    assert dark(60, 20) and dark(100, 70) and dark(140, 120)            # on the three segments
    assert not dark(60, 70)                                             # not on the chord
    assert dark(176, 120) and not dark(176, 100)                        # the tip points along the last (level) segment
