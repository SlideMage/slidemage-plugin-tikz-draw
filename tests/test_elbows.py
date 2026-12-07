# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Elbow connectors (user, 2026-12-07): a line goes across, then up or down to its end ("-|"), or the other way round
("|-"); picked under Route in the right-click menu; pins and labels work as on a straight line."""
from __future__ import annotations

import pytest

from tikz_draw import geometry as g, spots
from tikz_draw.model import Arrow, Pin, Spot
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line


@pytest.mark.parametrize("arrow, line", [
    (Arrow(10, 10, 40, 30, elbow="-|", end="Stealth"), "\\draw[-{Stealth}] (10,10) -| (40,30);"),
    (Arrow(10, 10, 40, 30, elbow="|-", text="x"), "\\draw (10,10) |- node[midway, auto, align=center] {x} (40,30);"),
    (Arrow(0, 0, 0, 0, elbow="-|", pin1=Spot("tds1", "b", "m"), pin2=Pin("tdw1", "south")),
     "\\draw ($(tds1-b |- tds1-a)!0.5!(tds1-b)$) -| (tdw1.south);"),
])
def test_elbows_are_written_and_read_back(arrow, line):
    assert write_line(arrow) == line
    assert read_line(line) == arrow


def test_an_elbow_turns_at_its_corner_and_cannot_also_bend():
    across, down = Arrow(10, 10, 40, 30, elbow="-|"), Arrow(10, 10, 40, 30, elbow="|-")
    assert across.corner == (40, 10) and down.corner == (10, 30)
    assert across.middle == (40, 10) and across.box == (10, 10, 40, 30)
    assert across.curve() == [(10, 10), (40, 10), (40, 30)]
    assert g.hit(across, 25, 10, 0.5) == "edge" and g.hit(across, 40, 20, 0.5) == "edge"
    assert g.hit(across, 25, 20, 0.5) is None
    assert set(g.handles(across)) == {"start", "end"}
    assert spots.codes(across) == spots.LINE_CODES[::2]
    with pytest.raises(ValueError):
        Arrow(0, 0, 1, 1, elbow="-|", bend=30)
    with pytest.raises(ValueError):
        Arrow(0, 0, 1, 1, elbow="--")


QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from tikz_draw.source_block import drawing_of  # noqa: E402
from test_overlay import drag, overlay as overlay, px, qapp as qapp  # noqa: E402,F401


def test_route_menu_sets_and_clears_the_elbow(overlay):
    widget, host = overlay
    widget.set_tool("line")
    drag(widget, px(20, 20), px(60, 50))
    widget.set_tool("select")
    widget.selected = 0
    titles = [a.menu().title() for a in widget.context_menu().actions() if a.menu()]
    assert "Route" in titles
    labels = [a.text() for a in widget.route_menu().actions()]
    assert labels == ["Straight", "Across, then up or down", "Up or down, then across"]
    widget.set_elbow("-|")
    assert "(20,20) -| (60,50)" in host.text
    assert [a.text() for a in widget.route_menu().actions() if a.isChecked()] == ["Across, then up or down"]
    widget.grab()                                       # paints the elbow
    widget.straighten()
    assert drawing_of(host.text).items[0].elbow == "" and "(20,20) -- (60,50)" in host.text
