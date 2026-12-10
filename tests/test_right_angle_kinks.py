"""Right angles at the kinks, however many (user, 2026-12-10, slide hes: a hand-written or dragged line with three
kinks): every segment level or upright by turns, the ends kept, the kinks moved as little as it takes."""
from __future__ import annotations

import math

import pytest

from tikz_draw import geometry as g
from tikz_draw import spots
from tikz_draw.model import Arrow, Drawing, Kink, Pin, Spot, TextNote
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from tikz_draw.overlay import DrawOverlay  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import SLIDE, Context, Host, page, qapp as qapp  # noqa: E402,F401


@pytest.mark.parametrize("line", [
    Arrow(20, 30, 80, 70, kinks=(Kink(25, 50),)),
    Arrow(20, 30, 150, 60, kinks=(Kink(29.6, 34.6), Kink(153.5, 34.6), Kink(153.5, 50))),
    Arrow(0, 0, 100, 100, kinks=(Kink(10, 30), Kink(60, 35), Kink(65, 80), Kink(90, 85))),
    Arrow(0, 0, 100, 10, kinks=(Kink(30, 2), Kink(70, 8))),
])
def test_any_number_of_kinks_turns_at_right_angles_and_the_ends_stay(line):
    square = g.with_right_angles(line)
    assert g.right_angled(square) and len(square.kinks) == len(line.kinks)
    assert square.points[0] == line.points[0] and square.points[-1] == line.points[-1]
    assert g.with_right_angles(square) == square                      # nothing more to do
    assert read_line(write_line(square)) == square


def test_the_kinks_move_as_little_as_it_takes():
    square = g.with_right_angles(Arrow(20, 30, 80, 70, kinks=(Kink(25, 50),)))
    assert square.kinks == (Kink(20, 70),)                            # nearer than (80, 30)
    hes = g.with_right_angles(Arrow(20, 30, 150, 60, kinks=(Kink(29.6, 34.6), Kink(153.5, 34.6), Kink(153.5, 50))))
    assert hes.points == [(20, 30), (20, 34.6), (153.5, 34.6), (153.5, 60), (150, 60)]
    assert g.with_right_angles(Arrow(0, 0, 10, 10)) == Arrow(0, 0, 10, 10)          # no kinks: as it was


def test_kinks_next_to_pinned_ends_are_tied_to_them():
    line = Arrow(20, 30, 150, 60, pin1=Pin("tdw4", "south"), pin2=Spot("tds1", "b", "m"),
                 kinks=(Kink(29.6, 34.6), Kink(153.5, 34.6), Kink(153.5, 50)))
    square = g.with_right_angles(line)
    assert (square.kinks[0].x_end, square.kinks[-1].y_end) == (1, 2)
    assert "let \\p1 = (tdw4.south)" in write_line(square) and "(\\x1,34.6)" in write_line(square)


def test_the_menu_entry_squares_the_selected_line(qapp):
    note = TextNote(111, 52.5, "x", name="tds1")
    line = Arrow(20, 30, 0, 0, pin2=Spot("tds1", "b", "m"), kinks=(Kink(29.6, 34.6), Kink(153.5, 34.6), Kink(153.5, 50)))
    host = Host(with_drawing(SLIDE, spots.tidy(Drawing((note, line)))))
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    try:
        widget.selected = 1
        entry = next(a for a in widget.context_menu().actions() if a.text() == "Right angles at the kinks")
        assert entry.isEnabled()
        entry.trigger()
        shown = widget.resolved(drawing_of(host.text).items[1])
        assert g.right_angled(shown) and math.dist(shown.points[0], (20, 30)) < 1e-9
        assert not next(a for a in widget.context_menu().actions() if a.text() == "Right angles at the kinks").isEnabled()
    finally:
        widget.close()
        widget.deleteLater()
