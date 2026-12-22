# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Described pictures (user, 2026-12-08): selected shapes combined into one picture, written as a tikzillustration
that SlideMage's Images page lists for a description; it is self-contained, read back, and moved as one."""
from __future__ import annotations

import pytest

from tikz_draw import illustrations
from tikz_draw.model import Arrow, Drawing, Ellipse, Pin, Rect, Spot, Style, TextNote, Unknown
from tikz_draw.source_block import drawing_of, find, with_drawing

SLIDE = "\\setSlideVersion{1-0-0}\n\\begin{standardframe}{Title}\n\tSome text.\n\\end{standardframe}\n"


def test_a_picture_is_written_as_a_tikzillustration_before_the_others_and_read_back():
    drawing = Drawing((Rect(10, 10, 30, 20), Rect(40, 10, 60, 20, illustration="abc-tikz"),
                       Arrow(30, 15, 40, 15, Style(color="tdraw-3366CC"), illustration="abc-tikz"),
                       Unknown("% a note of mine", illustration="abc-tikz")),
                      colors=(("tdraw-3366CC", "3366CC"),))
    text = with_drawing(SLIDE, drawing)
    picture = text.index("\\vbox to 0pt{\\vss\\begin{tikzillustration}[remember picture, overlay,")
    assert text.index("% TikZ drawing") < picture < text.index("\\begin{tikzpicture}")
    assert "y=-1mm, c_custom_red, thick]{abc-tikz}\n" in text
    body = text[picture:text.index("\\end{tikzillustration}}")]
    assert "(40,10) rectangle (60,20)" in body and "\\definecolor{tdraw-3366CC}" in body and "% a note of mine" in body
    assert "(10,10) rectangle (30,20)" not in body
    again = drawing_of(text)
    assert again == illustrations.ordered(drawing)
    assert with_drawing(text, again) == text
    found = find(text)
    assert [name for name, _ in found.pictures] == ["abc-tikz"] and len(found.block.drawing.items) == 1


def test_slidemage_finds_the_picture_by_its_id_with_options_and_body():
    alt_blocks = pytest.importorskip("slidemage.alt_blocks")
    text = with_drawing(SLIDE, Drawing((Rect(40, 10, 60, 20, illustration="abc-tikz"),)))
    (name, options, body), = alt_blocks.referenced_tikz_illustrations(text)
    assert name == "abc-tikz" and options.startswith("[remember picture, overlay,") and "rectangle" in body


def test_a_picture_with_every_shape_and_no_others_keeps_an_empty_main_picture():
    drawing = Drawing((Ellipse(50, 50, 10, 5, illustration="abc-tikz"), TextNote(50, 70, "Hi", illustration="abc-tikz")))
    text = with_drawing(SLIDE, drawing)
    assert drawing_of(text) == drawing and text.count("\\begin{tikzpicture}") == 1
    assert with_drawing(text, Drawing()) == SLIDE


def test_hand_edits_in_the_pictures_opening_are_kept():
    text = with_drawing(SLIDE, Drawing((Rect(40, 10, 60, 20, illustration="abc-tikz"),)))
    text = text.replace("thick]{abc-tikz}", "thick, every node/.style={font=\\small}]{abc-tikz}")
    moved = with_drawing(text, Drawing((Rect(45, 10, 60, 20, illustration="abc-tikz"),)))
    assert "every node/.style={font=\\small}]{abc-tikz}" in moved and "(45,10)" in moved


def test_ids_follow_the_slide_and_skip_those_in_use():
    drawing = Drawing((Rect(0, 0, 1, 1, illustration="1pn-tikz"),))
    assert illustrations.slide_id("1pn-EN-Describing-Diagrams-current") == "1pn"
    assert illustrations.new_id("1pn", "", Drawing()) == "1pn-tikz"
    assert illustrations.new_id("1pn", "", drawing) == "1pn-tikz2"
    assert illustrations.new_id("1pn", "\\begin{tikzillustration}[x=1cm]{1pn-tikz2}", drawing) == "1pn-tikz3"


def test_a_picture_is_self_contained_but_others_may_pin_to_it():
    from tikz_draw import spots
    drawing = Drawing((Rect(10, 10, 30, 30, name="tds1"),
                       Rect(60, 10, 80, 30, name="tds2", illustration="p"),
                       Arrow(30, 20, 60, 20, pin1=Spot("tds1", "b", "m"), pin2=Spot("tds2", "a", "m"), illustration="p"),
                       Arrow(5, 5, 60, 10, pin1=Pin("tdw1", "north"), pin2=Spot("tds2", "a", "a")),
                       Arrow(1, 1, 2, 2, pin1=Pin("tdw2", "south"), illustration="p"),
                       Rect(1, 1, 5, 5, side_pins=(Pin("tdw3", "west"), None, None, None), illustration="p")))
    tidy = spots.tidy(drawing)
    inside = [item for item in tidy.items if item.illustration == "p"]
    assert [type(item) for item in inside] == [Rect, Arrow, Arrow, Rect]            # the picture first
    assert inside[1].pin1 is None and inside[1].pin2 == Spot("tds2", "a", "m")     # outside: free; inside: kept
    assert inside[2].pin1 is None and not any(inside[3].side_pins)                 # no words
    outside = [item for item in tidy.items if item.illustration is None]
    assert outside[-1].pin1 == Pin("tdw1", "north") and outside[-1].pin2 == Spot("tds2", "a", "a")


# -- in the overlay -----------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from test_overlay import drag, px, qapp as qapp  # noqa: E402,F401

SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def boxes(qapp):
    from tikz_draw.overlay import DrawOverlay
    from test_overlay import SLIDE as OVERLAY_SLIDE, Context, Host, page
    shapes = (Rect(10, 10, 30, 30), Rect(60, 10, 80, 30), Ellipse(110, 70, 10, 10))
    host = Host(with_drawing(OVERLAY_SLIDE, Drawing(shapes)))
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    yield widget, host
    widget.close()
    widget.deleteLater()


def test_the_button_combines_the_selected_shapes_and_a_click_then_selects_the_picture(boxes):
    widget, host = boxes
    assert widget.picture_button.isHidden()
    QTest.mouseClick(widget, LEFT, NONE, px(20, 20))
    QTest.mouseClick(widget, LEFT, SHIFT, px(70, 20))
    assert widget.picture_button.isVisible()
    widget.picture_button.click()
    drawing = drawing_of(host.text)
    assert [getattr(s, "illustration", None) for s in drawing.items] == ["abc-tikz", "abc-tikz", None]
    assert "tikz:abc-tikz" in host.messages[-1] and "{abc-tikz}" in host.text
    assert sorted(widget.selection()) == [0, 1] and widget.selected_picture() == "abc-tikz"
    assert not widget.grab().isNull()                         # paints the picture's frame and name
    QTest.mouseClick(widget, LEFT, NONE, px(110, 70))         # something else
    QTest.mouseClick(widget, LEFT, NONE, px(20, 20))          # a shape of the picture: the whole picture
    assert sorted(widget.selection()) == [0, 1]
    QTest.mouseClick(widget, LEFT, NONE, px(20, 20))          # again: that shape alone
    assert widget.selection() == [0]
    drag(widget, px(70, 20), px(75, 25))                      # a drag on the picture moves it as one
    moved = drawing_of(host.text).items
    assert moved[0].box == (15, 15, 35, 35) and moved[1].box == (65, 15, 85, 35)


def test_take_out_of_the_picture_and_the_picture_is_gone(boxes):
    widget, host = boxes
    QTest.mouseClick(widget, LEFT, NONE, px(20, 20))
    QTest.mouseClick(widget, LEFT, SHIFT, px(70, 20))
    widget.make_picture()
    assert "tikzillustration" in host.text
    widget.toggle_picture()                                   # all in the picture: the button takes them out
    assert "tikzillustration" not in host.text
    assert all(getattr(s, "illustration", None) is None for s in drawing_of(host.text).items)


def test_combining_with_a_shape_of_a_picture_adds_to_that_picture(boxes):
    widget, host = boxes
    QTest.mouseClick(widget, LEFT, NONE, px(20, 20))
    widget.make_picture()
    QTest.mouseClick(widget, LEFT, NONE, px(110, 70))
    QTest.mouseClick(widget, LEFT, SHIFT, px(20, 20))
    widget.make_picture()
    names = [getattr(s, "illustration", None) for s in drawing_of(host.text).items]
    assert names.count("abc-tikz") == 2 and names.count(None) == 1
    assert host.text.count("\\begin{tikzillustration}") == 1


def test_the_context_menu_offers_it(boxes):
    widget, _ = boxes
    QTest.mouseClick(widget, LEFT, NONE, px(20, 20))
    labels = [a.text() for a in widget.context_menu().actions()]
    assert "Make one picture with a description" in labels and "Take out of the picture" not in labels
    widget.make_picture()
    labels = [a.text() for a in widget.context_menu().actions()]
    assert "Take out of the picture" in labels


def test_the_box_around_the_block_is_not_copied_into_a_picture_rendered_on_its_own():
    """SlideMage copies the frame's lines that start with a definition into that render; the box would not close there."""
    tikz_render = pytest.importorskip("slidemage.tikz_render")
    slide = "\\begin{standardframe}{T}\n\t\\def\\x{1}\n\tText.\n\\end{standardframe}\n"
    text = with_drawing(slide, Drawing((Rect(20, 30, 60, 50, illustration="a-tikz"),)))
    assert tikz_render.frame_definitions(text, "a-tikz") == "\\def\\x{1}\n"
