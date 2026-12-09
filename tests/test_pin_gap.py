"""The gap at a line's pinned ends (user, 2026-12-09: pinned lines started or ended very close to their word): written
as TikZ's shorten, read back, painted shortened, 1 mm by default when an end is pinned to a word, set from the menu."""

from __future__ import annotations

import math

import pytest

from tikz_draw.model import Arrow, Kink, Pin, Spot, Style
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import qapp as qapp  # noqa: E402,F401
from test_pins import TEXT, drag, pinned_overlay, px, word  # noqa: E402


def test_the_gap_is_written_only_at_pinned_ends_and_read_back():
    both = Arrow(0, 0, 0, 0, pin1=Pin("tdw1", "south"), pin2=Pin("tdw2", "north"), gap=1.5, end="Stealth")
    line = write_line(both)
    assert "shorten <=1.5mm" in line and "shorten >=1.5mm" in line
    assert read_line(line) == both
    one = Arrow(0, 0, 40, 50, pin1=Pin("tdw1", "south"), gap=1)
    line = write_line(one)
    assert "shorten <=1mm" in line and "shorten >" not in line
    assert read_line(line) == one
    free = Arrow(0, 0, 40, 50, gap=2)       # nothing pinned: nothing to keep away from
    assert "shorten" not in write_line(free)
    assert read_line(write_line(Arrow(0, 0, 40, 50, pin1=Pin("tdw1"), gap=0))).gap is None


def test_a_kinked_or_bent_pinned_line_keeps_its_gap():
    kinked = Arrow(0, 0, 80, 60, pin1=Pin("tdw1", "south"), kinks=(Kink(0, 30, 1, None), Kink(80, 30)), gap=2)
    assert read_line(write_line(kinked)) == kinked
    bent = Arrow(0, 0, 0, 0, pin1=Spot("tds1", "m", "b"), pin2=Pin("tdw2"), bend=30, gap=0.5)
    assert read_line(write_line(bent)) == bent


def test_hand_written_shortens_that_are_not_a_gap_stay_as_written():
    for line in (r"\draw[shorten >=2mm] (0,0) -- (40,50);",                       # a free end
                 r"\draw[shorten <=1mm, shorten >=2mm] (tdw1) -- (tdw2);",        # two different gaps
                 r"\draw[shorten <=1em] (tdw1) -- (40,50);"):                     # no length in mm or pt
        arrow = read_line(line)
        assert arrow.gap is None and any("shorten" in o for o in arrow.style.extra), line
        assert write_line(arrow).count("shorten") == line.count("shorten")


def test_the_drawn_line_stops_short_by_the_gap_never_past_its_middle():
    straight = Arrow(0, 0, 30, 40, pin1=Pin("tdw1"), pin2=Pin("tdw2"), gap=5)
    points, controls = straight.drawn()
    assert controls is None
    assert points[0] == pytest.approx((3, 4)) and points[-1] == pytest.approx((27, 36))
    short = Arrow(0, 0, 4, 0, pin1=Pin("tdw1"), pin2=Pin("tdw2"), gap=5)
    assert short.drawn()[0] == [pytest.approx((2, 0)), pytest.approx((2, 0))]
    kinked = Arrow(0, 0, 40, 30, pin2=Pin("tdw2"), kinks=(Kink(40, 0),), gap=2)
    points, _ = kinked.drawn()
    assert points == [(0, 0), (40, 0), pytest.approx((40, 28))]       # only the pinned end, along its own segment
    bent = Arrow(0, 0, 40, 0, pin1=Pin("tdw1"), bend=40, gap=3)
    (start, end), controls = bent.drawn()
    assert math.dist(start, (0, 0)) == pytest.approx(3, abs=0.1) and end == pytest.approx((40, 0))
    assert controls is not None
    assert Arrow(0, 0, 30, 40, gap=5).drawn()[0] == [(0, 0), (30, 40)]


def test_the_gap_counts_in_equality_only_where_it_is_written():
    pinned = Arrow(0, 0, 30, 40, pin1=Pin("tdw1"))
    assert pinned != Arrow(0, 0, 30, 40, pin1=Pin("tdw1"), gap=1)
    assert Arrow(0, 0, 30, 40) == Arrow(0, 0, 30, 40, gap=1)      # free ends: written alike
    with pytest.raises(ValueError):
        Arrow(0, 0, 1, 1, gap=-1)


def test_pinning_to_a_word_leaves_1_mm_and_the_menu_changes_it(qapp):
    text = with_drawing(TEXT, drawing_of(TEXT).adding(Arrow(10, 60, 50, 60, end="Stealth")))
    widget, host = pinned_overlay(qapp, text, [word(text, "revenue", 20), word(text, "costs", 70)])
    try:
        widget.selected = 0
        drag(widget, px(50, 60), px(73, 24.5))          # onto "costs"
        assert drawing_of(host.text).items[0].gap == 1.0 and "shorten >=1mm" in host.text
        menu = widget.gap_menu()
        labels = [a.text() for a in menu.actions() if a.text()]
        assert labels == ["None", "0.5 mm", "1 mm", "2 mm", "3 mm", "Other…"]
        assert [a.text() for a in menu.actions() if a.isChecked()] == ["1 mm"]
        widget.set_gap(2.0)
        assert "shorten >=2mm" in host.text
        widget.set_gap(0.0)
        assert "shorten" not in host.text and drawing_of(host.text).items[0].pin2 is not None
        widget.selected = 0
        drag(widget, px(10, 60), px(27, 24.5))          # a chosen gap (none) stays when the other end is pinned
        assert "shorten" not in host.text
    finally:
        widget.close()
