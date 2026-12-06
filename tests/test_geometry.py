# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The model and geometry: pt and mm both ways, the page map, snapping, hit tests, handles, Shift."""
from __future__ import annotations

import math

import pytest

from tikz_draw import geometry as g
from tikz_draw.model import Arrow, Drawing, Ellipse, Rect, Reveal, Style, Unknown

PAGE_PT = (g.mm_to_pt(160), g.mm_to_pt(90))


def close(a, b, tol=1e-9):
    return all(abs(x - y) <= tol for x, y in zip(a, b, strict=True))


def test_points_and_millimeters_both_ways():
    assert g.pt_to_mm(72) == pytest.approx(25.4)
    assert g.mm_to_pt(25.4) == pytest.approx(72)
    assert g.pt_to_mm(453.543307) == pytest.approx(160, abs=1e-5)     # SlideMage's page, 160 x 90 mm
    for mm in (0, 0.5, 33.3, 160):
        assert g.pt_to_mm(g.mm_to_pt(mm)) == pytest.approx(mm)


def test_the_page_map_goes_from_pixels_to_millimeters_and_back():
    page = g.PageMap((40, 30, 800, 450), PAGE_PT)
    assert close(page.size_mm, (160, 90), 1e-9)
    assert page.px_per_mm == pytest.approx(5)
    assert close(page.to_mm(40, 30), (0, 0)) and close(page.to_mm(840, 480), (160, 90))
    assert close(page.to_mm(140, 80), (20, 10))
    assert close(page.to_px(20, 10), (140, 80))
    assert page.contains(0, 0) and page.contains(160, 90) and not page.contains(-0.1, 5) and not page.contains(5, 90.1)
    # Another page size (a theme's 4:3 page) maps by its own size.
    other = g.PageMap((0, 0, 400, 300), (g.mm_to_pt(128), g.mm_to_pt(96)))
    assert close(other.to_mm(200, 150), (64, 48))


@pytest.mark.parametrize("value, snapped", [(0, 0.0), (0.2, 0.0), (0.25, 0.5), (0.74, 0.5), (0.75, 1.0),
                                            (12.26, 12.5), (-0.25, -0.5), (-0.2, 0.0), (159.9, 160.0)])
def test_snapping_to_half_millimeters(value, snapped):
    result = g.snap(value)
    assert result == snapped and math.copysign(1, result) == math.copysign(1, snapped)


def test_a_snapped_shape_has_every_coordinate_on_the_grid():
    assert g.snapped(Rect(1.1, 2.3, 10.76, 20.24)) == Rect(1.0, 2.5, 11.0, 20.0)
    assert g.snapped(Ellipse(5.1, 5.3, 2.2, 1.8)) == Ellipse(5.0, 5.5, 2.0, 2.0)


def test_hits_on_a_rectangle():
    rect = Rect(60, 50, 20, 30)             # drawn from the bottom right: the box is the same
    assert rect.box == (20, 30, 60, 50)
    assert g.hit(rect, 20.3, 40, 0.5) == "edge" and g.hit(rect, 40, 49.6, 0.5) == "edge"
    assert g.hit(rect, 19.6, 40, 0.5) == "edge"         # just outside, within the tolerance
    assert g.hit(rect, 40, 40, 0.5) == "inside"
    assert g.hit(rect, 19, 40, 0.5) is None and g.hit(rect, 40, 51, 0.5) is None


def test_hits_on_an_ellipse():
    ellipse = Ellipse(95, 40, 15, 8)
    assert g.hit(ellipse, 110, 40, 0.5) == "edge" and g.hit(ellipse, 95, 32.2, 0.5) == "edge"
    x, y = 95 + 15 * math.cos(1), 40 + 8 * math.sin(1)       # a point on the outline
    assert g.hit(ellipse, x, y, 0.3) == "edge"
    assert g.hit(ellipse, 95, 40, 0.5) == "inside" and g.hit(ellipse, 100, 42, 0.5) == "inside"
    assert g.hit(ellipse, 111, 40, 0.5) is None and g.hit(ellipse, 108, 46, 0.5) is None    # the box's corner


def test_hits_on_an_arrow():
    arrow = Arrow(60, 40, 80, 40)
    assert g.hit(arrow, 70, 40.4, 0.5) == "edge" and g.hit(arrow, 80.3, 40, 0.5) == "edge"
    assert g.hit(arrow, 70, 41, 0.5) is None and g.hit(arrow, 81, 40, 0.5) is None


def test_the_topmost_shape_is_picked_edges_first():
    shapes = [(0, Rect(0, 0, 100, 80)), (2, Rect(10, 10, 30, 30)), (3, Arrow(50, 50, 70, 50))]
    assert g.topmost(shapes, 20, 20, 0.5) == 2      # inside both: the later one
    assert g.topmost(shapes, 10, 20, 0.5) == 2      # on its edge
    assert g.topmost(shapes, 60, 50, 0.5) == 3
    assert g.topmost(shapes, 0.2, 40, 0.5) == 0
    assert g.topmost(shapes, 60, 60, 0.5) == 0      # only inside the big one
    assert g.topmost(shapes, 120, 60, 0.5) is None


def test_handle_positions():
    assert g.handles(Rect(20, 30, 60, 50)) == {"nw": (20, 30), "n": (40, 30), "ne": (60, 30), "e": (60, 40),
                                               "se": (60, 50), "s": (40, 50), "sw": (20, 50), "w": (20, 40)}
    assert g.handles(Ellipse(95, 40, 15, 8))["ne"] == (110, 32)
    assert g.handles(Arrow(1, 2, 3, 4)) == {"start": (1, 2), "end": (3, 4), "bend": (2, 3)}
    assert g.handle_at(Rect(20, 30, 60, 50), 59.7, 40.2, 0.5) == "e"
    assert g.handle_at(Rect(20, 30, 60, 50), 40, 40, 0.5) is None


def test_dragging_handles():
    rect = Rect(20, 30, 60, 50)
    assert g.drag_handle(rect, "se", 70, 55).box == (20, 30, 70, 55)
    assert g.drag_handle(rect, "n", 99, 25).box == (20, 25, 60, 50)       # an edge handle moves one side only
    assert g.drag_handle(rect, "w", 60.5, 0).box == (59, 30, 60, 50)      # at least 1 mm wide
    assert g.drag_handle(rect, "w", 80, 0).box == (60, 30, 80, 50)        # past the other side: turned over
    ellipse = g.drag_handle(Ellipse(95, 40, 15, 8), "e", 120, 0)
    assert (ellipse.cx, ellipse.cy, ellipse.rx, ellipse.ry) == (100, 40, 20, 8)     # the west side stays at 80
    assert g.drag_handle(Arrow(1, 2, 3, 4), "end", 9, 9) == Arrow(1, 2, 9, 9)
    with pytest.raises(ValueError):
        g.drag_handle(Arrow(1, 2, 3, 4), "nw", 0, 0)


def test_moving_keeps_style_and_step():
    style, reveal = Style(color="black", thickness="very thick"), Reveal(2)
    assert g.moved(Rect(1, 2, 3, 4, style, reveal), 1, -1) == Rect(2, 1, 4, 3, style, reveal)
    assert g.moved(Ellipse(5, 5, 2, 1, style), 0.5, 0.5) == Ellipse(5.5, 5.5, 2, 1, style)


def test_shift_makes_squares_and_45_degree_arrows():
    assert g.constrained(10, 10, 30, 15, Rect) == (30, 30)
    assert g.constrained(10, 10, 0, 14, Ellipse) == (-0, 20)
    x, y = g.constrained(0, 0, 10, 1, Arrow)
    assert close((x, y), (math.hypot(10, 1), 0))
    x, y = g.constrained(0, 0, 10, 9, Arrow)
    assert close((x, y), (math.hypot(10, 9) / math.sqrt(2),) * 2)


def test_the_drawing_keeps_unknown_lines_and_says_what_a_step_shows():
    drawing = Drawing((Rect(0, 0, 1, 1), Unknown("\\node at (5,5) {A};"), Arrow(0, 0, 1, 1, reveal=Reveal(3))))
    assert [i for i, _ in drawing.shapes] == [0, 2]
    assert [i for i, _ in drawing.visible_at(2)] == [0] and [i for i, _ in drawing.visible_at(3)] == [0, 2]
    assert [i for i, _ in drawing.visible_at(None)] == [0, 2]
    assert drawing.without(0).items[0] == Unknown("\\node at (5,5) {A};")
    with pytest.raises(ValueError):
        Style(thickness="huge")
    with pytest.raises(ValueError):
        Reveal(0)
