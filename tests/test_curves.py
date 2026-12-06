# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Curved lines (user, 2026-12-06): a line's middle handle bends it into TikZ's `to[bend left=30]`; written, read,
hit, painted and bent in the overlay."""
from __future__ import annotations

import math

import pytest

from tikz_draw import geometry as g
from tikz_draw import spots
from tikz_draw.model import Arrow, Pin, Spot, Style, Unknown
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line


def test_a_bend_follows_tikz_out_and_in_angles():
    arrow = Arrow(0, 0, 100, 0, bend=90)
    (c1x, c1y), (c2x, c2y) = arrow.controls
    assert math.isclose(c1x, 0, abs_tol=1e-9) and math.isclose(c1y, -39.15)    # left of travel: up the page
    assert math.isclose(c2x, 100, abs_tol=1e-9) and math.isclose(c2y, -39.15)
    mx, my = arrow.middle
    assert math.isclose(mx, 50) and math.isclose(my, -0.75 * 39.15)
    assert Arrow(0, 0, 100, 0).controls is None and Arrow(0, 0, 100, 0).middle == (50, 0)
    right = Arrow(0, 0, 100, 0, bend=-30)
    assert right.middle[1] > 0 and right.box[3] == pytest.approx(right.middle[1], abs=0.01)


def test_bend_for_inverts_the_middle_and_goes_loose_past_90_degrees():
    arrow = Arrow(60, 40, 90, 40)
    reach = 0.75 * 0.3915 * 30
    assert g.bend_for(arrow, 75, 40 - reach / 2) == (30.0, 1.0)
    assert g.bend_for(arrow, 75, 40 + reach / 2) == (-30.0, 1.0)
    assert g.bend_for(arrow, 75, 40 - 2 * reach) == (90.0, 2.0)
    assert g.bend_for(arrow, 80, 40.5) == (0.0, 1.0)            # near the straight line: straight
    assert g.bend_for(Arrow(5, 5, 5, 5), 9, 9) == (0.0, 1.0)
    bent = g.drag_handle(arrow, "bend", 75, 40 - reach / 2)
    assert (bent.bend, bent.looseness) == (30.0, 1.0)
    assert bent.middle == pytest.approx((75, 40 - reach / 2), abs=0.05)


def test_dragging_the_bend_keeps_the_pins_and_moving_keeps_the_bend():
    arrow = Arrow(0, 0, 40, 0, pin1=Pin("tdw1", "south"), end="Stealth")
    bent = g.drag_handle(arrow, "bend", 20, -5)
    assert bent.pin1 == Pin("tdw1", "south") and bent.bend > 0
    assert g.moved(bent, 3, 4).bend == bent.bend
    assert g.snapped(bent).bend == bent.bend
    assert "bend" in g.handles(bent) and g.handles(bent)["bend"] == bent.middle


@pytest.mark.parametrize("arrow, path", [
    (Arrow(10, 20, 40, 20, bend=30), "(10,20) to[bend left=30] (40,20)"),
    (Arrow(10, 20, 40, 20, bend=-45), "(10,20) to[bend right=45] (40,20)"),
    (Arrow(10, 20, 40, 20, bend=90, looseness=1.5), "(10,20) to[bend left=90, looseness=1.5] (40,20)"),
    (Arrow(0, 0, 40, 20, bend=20, pin1=Pin("tdw1", "south"), pin2=Spot("tds1", "m", "b")),
     "(tdw1.south) to[bend left=20] ($(tds1-a |- tds1-b)!0.5!(tds1-b)$)"),
])
def test_bent_lines_are_written_and_read_back(arrow, path):
    line = write_line(arrow)
    assert line == f"\\draw {path};"
    assert read_line(line) == arrow


def test_a_bent_line_with_named_points_and_tips():
    arrow = Arrow(10, 20, 40, 20, Style("black"), end="Stealth", bend=-30, name="tds2")
    line = write_line(arrow)
    assert line == "\\draw[-{Stealth}, black] (10,20) coordinate (tds2-a) to[bend right=30] (40,20) coordinate (tds2-b);"
    assert read_line(line) == arrow


def test_hand_written_bends_are_read_and_other_to_paths_kept():
    assert read_line("\\draw (0,0) to [bend left] (10,0);") == Arrow(0, 0, 10, 0, bend=30)
    assert read_line("\\draw (0,0) to[ bend right = 60 , looseness=0.8 ] (10,0);") == \
        Arrow(0, 0, 10, 0, bend=-60, looseness=0.8)
    assert read_line("\\draw (0,0) to[bend left=0] (10,0);") == Arrow(0, 0, 10, 0)
    for line in ("\\draw (0,0) to[out=30, in=150] (10,0);", "\\draw (0,0) to (10,0);",
                 "\\draw (0,0) to[bend left, bend right] (10,0);"):
        assert isinstance(read_line(line), Unknown), line
    kept = "\\draw (0,0) to [bend left] (10,0);"            # unchanged: written back as it was
    assert write_line(read_line(kept)) == kept


def test_a_bent_line_is_hit_along_its_curve_and_offers_only_its_ends():
    arrow = Arrow(0, 0, 100, 0, bend=90)
    mx, my = arrow.middle
    assert g.hit(arrow, mx, my, 0.5) == "edge"
    assert g.hit(arrow, 50, 0, 0.5) is None                    # the straight line's middle is off the curve
    assert spots.codes(arrow) == (("a", "a"), ("b", "b"))
    assert spots.codes(Arrow(0, 0, 100, 0)) == (("a", "a"), ("m", "m"), ("b", "b"))


# -- in the overlay -----------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402

from tikz_draw.model import Drawing  # noqa: E402
from tikz_draw.overlay import DrawOverlay, paint_arrow  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import SLIDE, Context, Host, drag, page, px, qapp as qapp  # noqa: E402,F401

REACH = 0.75 * 0.3915 * 30          # how far a 30 mm line's middle goes at 90 degrees


@pytest.fixture
def line(qapp):
    host = Host(with_drawing(SLIDE, Drawing((Arrow(60, 40, 90, 40),))))
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    widget.selected = 0
    yield widget, host
    widget.close()
    widget.deleteLater()


def test_dragging_the_middle_handle_bends_the_line_and_back(line):
    widget, host = line
    drag(widget, px(75, 40), px(75, 40 - REACH / 2))
    assert "\\draw (60,40) to[bend left=30] (90,40);" in host.text
    drag(widget, px(75, 40 - REACH / 2), px(75, 40 + 2 * REACH))
    assert "\\draw (60,40) to[bend right=90, looseness=2] (90,40);" in host.text
    drag(widget, px(75, 40 + 2 * REACH), px(75, 40.4))
    assert "\\draw (60,40) -- (90,40);" in host.text
    assert widget.selected == 0


def test_straighten_from_the_right_click_menu(line):
    widget, host = line
    drag(widget, px(75, 40), px(75, 36))
    labels = [a.text() for a in widget.context_menu().actions()]
    assert "Straighten" in labels
    widget.straighten()
    assert drawing_of(host.text).items[0] == Arrow(60, 40, 90, 40)
    assert "Straighten" not in [a.text() for a in widget.context_menu().actions()]


def test_a_bent_line_is_painted_along_its_curve():
    image = QImage(200, 120, QImage.Format.Format_ARGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    arrow = Arrow(20, 100, 180, 100, bend=90)
    controls = tuple(QPointF(*c) for c in arrow.controls)
    paint_arrow(painter, QPointF(20, 100), QPointF(180, 100), 1.0, 3.0, "none", "Stealth", QColor("black"),
                controls=controls)
    painter.end()
    mx, my = arrow.middle
    assert image.pixelColor(round(mx), round(my)).lightness() < 100        # on the curve
    assert image.pixelColor(100, 100).lightness() > 200                    # not on the straight line
