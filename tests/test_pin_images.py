# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Ends and sides pinned to the slide's images: naming an image's node in the command that places it and taking the name
away again, where a named image is on the page, the overlay's points on images, and a block arrow's gap."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from tikz_draw import geometry as g, pins
from tikz_draw.model import Arrow, BlockArrow, Pin, Rect, Reveal, Spot
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line

PHOTO = "\\includegraphics[height=2cm]{media/a.jpg}"


@pytest.mark.parametrize("command, named", [
    (PHOTO, f"\\SMTikzword{{tdw1}}{{{PHOTO}}}"),
    ("\\fitfigure{media/a.png}", "\\fitfigure[node={name=tdw1}]{media/a.png}"),
    ("\\cornerfigure[corner=se, width=3cm]{media/a.png}",
     "\\cornerfigure[corner=se, width=3cm, node={name=tdw1}]{media/a.png}"),
    ("\\begin{besidefigure}[height=2cm, node={SMImageBorder}]{media/a.png}",
     "\\begin{besidefigure}[height=2cm, node={SMImageBorder, name=tdw1}]{media/a.png}"),
])
def test_an_image_s_node_is_named_found_and_unnamed_again(command, named):
    text = f"Before {command} after"
    start = text.index(command)
    changed = pins.name_image(text, start, start + len(command), "tdw1")
    assert changed == f"Before {named} after"
    at = changed.index(PHOTO) if command == PHOTO else changed.index(named)
    assert pins.image_node(changed, at, at + len(PHOTO if command == PHOTO else named)) == "tdw1"
    assert pins.new_name(changed) == "tdw2"
    used = changed + "\n\\draw (1,2) -- (tdw1.east);"
    assert pins.unwrap_unused(used) == used and pins.unwrap_unused(changed) == text


def test_a_name_the_author_gave_is_used_and_kept():
    command = "\\cornerfigure[node={draw, name=chart}, width=3cm]{media/a.png}"
    assert pins.image_node(command, 0, len(command)) == "chart"
    assert pins.unwrap_unused(command) == command
    other = "\\cornerfigure[width=3cm, note={node={name=x}}]{media/a.png}"     # in another option's value
    assert pins.image_node(other, 0, len(other)) is None


def test_an_unbraced_node_option_gets_braces():
    command = "\\fitfigure[node=SMImageBorder, gap=2pt]{media/a.png}"
    named = pins.name_image(command, 0, len(command), "tdw3")
    assert named == "\\fitfigure[node={SMImageBorder, name=tdw3}, gap=2pt]{media/a.png}"


def test_where_named_images_are_on_the_page():
    corner = "\\cornerfigure[width=3cm, node={name=tdw2}]{media/b.png}"
    text = f"\\SMTikzword{{tdw1}}{{{PHOTO}}} {corner} {PHOTO}"
    first, second = text.index(PHOTO), text.index(corner)
    images = [SimpleNamespace(box=(0, 0, 9, 9), source=None),
              SimpleNamespace(box=(10, 20, 30, 40), source=(first, first + len(PHOTO))),
              SimpleNamespace(box=(50, 20, 70, 40), source=(second, second + len(corner)))]
    assert pins.boxes(text, (), images) == {"tdw1": (10, 20, 30, 40), "tdw2": (50, 20, 70, 40)}


@pytest.mark.parametrize("arrow", [
    BlockArrow(0, 0, 0, 0, 1.1, 3.2, 2.6, pin1=Pin("tdw1", "east"), pin2=Pin("tdw2", "west"), gap=1, text="Buys"),
    BlockArrow(10, 60, 0, 0, pin2=Spot("tds1", "m", "b"), gap=2.5, name="tds2"),
    BlockArrow(0, 0, 80, 60, pin1=Pin("tdw1")),
])
def test_a_block_arrow_s_gap_is_written_at_its_pinned_ends_and_read_back(arrow):
    line = write_line(arrow)
    assert line.count("mm! ") == (sum(p is not None for p in arrow.pins) if arrow.gap else 0)
    assert read_line(line) == arrow


def test_a_block_arrow_is_drawn_short_of_its_nodes_by_the_gap_and_free_ends_have_none():
    arrow = BlockArrow(0, 0, 30, 40, pin1=Pin("tdw1"), pin2=Pin("tdw2"), gap=5)
    assert arrow.ends == pytest.approx((3, 4, 27, 36)) and arrow.corners[3] == pytest.approx((27, 36))
    assert BlockArrow(0, 0, 30, 40, gap=5).ends == (0, 0, 30, 40)
    line = write_line(arrow)
    assert read_line(line.replace("!5mm!", "!4mm!", 1)) != arrow            # two different gaps: kept as written
    assert write_line(read_line(line.replace("!5mm!", "!4mm!", 1))) == line.replace("!5mm!", "!4mm!", 1)


# -- the overlay ----------------------------------------------------------------------------------------------------

pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from test_overlay import drag, page, px, qapp as qapp  # noqa: E402,F401
from test_pins import pinned_overlay, word  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402

BODY = ("\\setSlideVersion{1-0-0}\n\\begin{standardframe}{T}\n\tThe costs \\deckreveal[2]{" + PHOTO + "}\n"
        "\t\\cornerfigure[corner=se, width=3cm]{media/b.png}\n\\end{standardframe}\n")
CORNER = "\\cornerfigure[corner=se, width=3cm]{media/b.png}"


def image(text, command, x0, y0, x1, y1):
    at = text.index(command)
    return SimpleNamespace(path="media/x", box=tuple(g.mm_to_pt(v) for v in (x0, y0, x1, y1)),
                           source=(at, at + len(command)))


def image_overlay(qapp, shape, words=()):
    """The overlay over a page with `shape` and two images: the photo at (20, 20)-(50, 40) mm, the corner figure at
    (100, 20)-(130, 40) mm."""
    text = with_drawing(BODY, drawing_of(BODY).adding(shape))
    widget, host = pinned_overlay(qapp, text, [word(text, *w) for w in words])
    shown = page(rendered=text)
    shown.words = widget.page.words
    shown.images = (image(text, PHOTO, 20, 20, 50, 40), image(text, CORNER, 100, 20, 130, 40))
    widget._page_changed(shown)
    widget.selected = 0
    return widget, host


def test_an_arrow_between_two_images_follows_them(qapp):
    widget, host = image_overlay(qapp, BlockArrow(60, 60, 90, 60, 4, 8, 4))
    try:
        drag(widget, px(90, 60), px(99, 31))            # near the middle of the corner figure's left side
        assert "corner=se, width=3cm, node={name=tdw1}]{media/b.png}" in host.text
        drag(widget, px(60, 60), px(51, 29))            # and near the middle of the photo's right side
        assert f"\\deckreveal[2]{{\\SMTikzword{{tdw2}}{{{PHOTO}}}}}" in host.text
        arrow = drawing_of(host.text).items[0]
        assert arrow.pins == (Pin("tdw2", "east"), Pin("tdw1", "west")) and arrow.gap == 1
        assert arrow.reveal == Reveal(2)                # the photo's step
        assert widget.resolved(arrow).ends == pytest.approx((51, 30, 99, 30))
        widget.set_gap(0.0)
        assert "mm!" not in host.text and drawing_of(host.text).items[0].pins == arrow.pins
        drag(widget, px(75, 30), px(75, 60))            # moved as a whole: free, and the images' names are gone
        assert "tdw" not in host.text and PHOTO in host.text and CORNER in host.text
    finally:
        widget.close()


def test_an_end_dropped_elsewhere_in_an_image_stays_free(qapp):
    """An arrow that points at a part of a chart: only the image's own points pin."""
    widget, host = image_overlay(qapp, Arrow(60, 60, 90, 60))
    try:
        QTest.mousePress(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(90, 60))
        QTest.mouseMove(widget, px(80, 50))
        QTest.mouseMove(widget, px(108, 34))
        assert len(widget.spot_targets) == 18 and widget.hover_image is None        # nine rings an image
        widget.grab()                                   # paints them
        QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(108, 34))
        assert "(60,60) -- (108,34)" in host.text and "tdw" not in host.text and not widget.spot_targets
        drag(widget, px(108, 34), px(115, 30), Qt.KeyboardModifier.ControlModifier)     # Ctrl: free on a ring too
        assert "(60,60) -- (115,30)" in host.text
    finally:
        widget.close()


def test_a_rectangle_s_corner_is_pinned_to_an_image_s_corner(qapp):
    widget, host = image_overlay(qapp, Rect(60, 60, 90, 80))
    try:
        drag(widget, px(60, 60), px(49.5, 40.5))
        assert drawing_of(host.text).items[0].side_pins == (Pin("tdw1", "south east"),) * 2 + (None, None)
    finally:
        widget.close()


def test_a_word_under_the_pointer_wins_over_an_image_s_point(qapp):
    widget, host = image_overlay(qapp, Arrow(60, 60, 90, 60), [("costs", 30, 0, 38)])      # over the photo's foot
    try:
        drag(widget, px(90, 60), px(35, 41))
        assert "\\SMTikzword{tdw1}{costs}" in host.text and "{\\includegraphics" in host.text
    finally:
        widget.close()


def test_pinning_waits_while_the_images_are_still_being_read(qapp):
    widget, _ = image_overlay(qapp, Arrow(60, 60, 90, 60), [("costs", 30)])
    try:
        assert widget.words_ready()
        widget.page.images = None
        assert not widget.words_ready()
    finally:
        widget.close()
