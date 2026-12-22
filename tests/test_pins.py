# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Arrow ends pinned to words (P8): reading and writing "(name.anchor)" ends, wrapping and unwrapping words with
\\SMTikzword, where a wrapped word is on the page, the reveal step it passes on, and the overlay pinning and unpinning
an end by dragging it."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from tikz_draw import geometry as g, pins
from tikz_draw.model import Arrow, BlockArrow, Ellipse, Pin, Rect, Reveal
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line

TEXT = ("\\setSlideVersion{1-0-0}\n\\begin{standardframe}{T}\n"
        "\tThe revenue rises while the costs stay flat.\n\\end{standardframe}\n")


def word(text, value, start_mm, k=0, top=20.0):
    """A page word: `value`'s k-th occurrence in `text`, its box from `start_mm` (x), 5 mm high at `top` mm."""
    at = -1
    for _ in range(k + 1):
        at = text.index(value, at + 1)
    width = len(value) * 2.0
    box = tuple(g.mm_to_pt(v) for v in (start_mm, top, start_mm + width, top + 5))
    return SimpleNamespace(text=value, box=box, source=(at, at + len(value)))


# -- reading and writing --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("line", ["\\draw[->] (tdw1.south) -- (tdw2.north east);", "\\draw (tdw1) -- (80,40);",
                                  "\\draw[-{Stealth}] (10,20) -- (mark.west);"])
def test_an_end_on_a_named_node_reads_and_writes_back_as_written(line):
    arrow = read_line(line)
    assert isinstance(arrow, Arrow) and (arrow.pin1 or arrow.pin2)
    assert write_line(replace(arrow, line=None)) == line


def test_a_pinned_end_s_coordinates_are_not_part_of_the_line():
    arrow = Arrow(1, 2, 80, 40, pin1=Pin("tdw1", "south"))
    assert arrow == replace(arrow, x1=55, y1=66) and arrow != replace(arrow, x2=81)
    assert write_line(replace(arrow, x1=55)) == "\\draw (tdw1.south) -- (80,40);"
    assert read_line("\\draw (current page.north) -- (1,2);").__class__.__name__ == "Unknown"
    with pytest.raises(ValueError):
        Pin("tdw1", "up")


def test_moving_an_arrow_or_dragging_its_end_unpins_it():
    arrow = Arrow(10, 10, 50, 10, pin1=Pin("tdw1", "south"), pin2=Pin("tdw2", "north"))
    assert g.moved(arrow, 1, 1).pins == (None, None)
    assert g.drag_handle(arrow, "end", 60, 20).pins == (Pin("tdw1", "south"), None)
    assert g.snapped(replace(arrow, x1=10.26)).x1 == 10.26      # where the word is, not on the grid


# -- the text -------------------------------------------------------------------------------------------------------

def test_wrapping_and_unwrapping_keep_the_text_otherwise_identical():
    start = TEXT.index("revenue")
    wrapped = pins.wrap(TEXT, start, start + 7, pins.new_name(TEXT))
    assert "The \\SMTikzword{tdw1}{revenue} rises" in wrapped
    assert pins.new_name(wrapped) == "tdw2"
    assert pins.wrapper_at(wrapped, wrapped.index("revenue"), wrapped.index("revenue") + 7).name == "tdw1"
    assert pins.unwrap(wrapped, "tdw1") == TEXT and pins.unwrap_unused(wrapped) == TEXT
    used = wrapped + "% \\draw (tdw1.south) -- (1,2);\n"
    assert pins.unwrap_unused(used) == used
    own = TEXT.replace("costs", "\\SMTikzword{mine}{costs}")
    assert pins.unwrap_unused(own) == own           # the author's own node stays


def test_a_word_is_found_again_in_a_changed_text():
    rendered = "a revenue b revenue c"
    second = rendered.rindex("revenue")
    assert pins.same_place(rendered, rendered, second, second + 7) == (second, second + 7)
    changed = "new words first: " + rendered
    at = pins.same_place(rendered, changed, second, second + 7)
    assert changed[at[0]:at[1]] == "revenue" and at[0] == changed.rindex("revenue")
    assert pins.same_place(rendered, "nothing here", second, second + 7) is None


def test_a_wrapped_word_s_box_comes_from_the_page_words():
    start = TEXT.index("revenue")
    wrapped = pins.wrap(TEXT, start, start + 7, "tdw1")
    words = [word(wrapped, "The", 10), word(wrapped, "revenue", 20), word(wrapped, "rises", 40)]
    box = pins.boxes(wrapped, words)["tdw1"]
    assert [round(g.pt_to_mm(v), 6) for v in box] == [20, 20, 34, 25]
    assert pins.anchor_point((0, 0, 10, 4), "south") == (5, 4) and pins.anchor_point((0, 0, 10, 4), None) == (5, 2)
    assert pins.nearest_anchor((0, 0, 10, 4), 11, 5) == "south east"
    assert pins.boxes(None, words) == {} and pins.boxes(wrapped, None) == {}
    marked = TEXT.replace("rises", "\\SMTikzmark{up}rises")
    x0, y0, x1, y1 = pins.boxes(marked, [word(marked, "revenue", 20), word(marked, "rises", 40)])["up"]
    assert (x0, y0) == (x1, y1) and round(g.pt_to_mm(x0), 6) == 40      # where the next word starts


def test_the_word_s_first_reveal_step_is_passed_on():
    text = ("\\begin{itemize}\n\\item<2-> costs \\deckreveal[3]{grow fast}\n\\item plain\n\\end{itemize}\n"
            "\\visible<4->{late}\n")
    assert [pins.first_step(text, text.index(w)) for w in ("costs", "fast", "plain", "late")] == [2, 3, None, 4]
    assert pins.inherited_reveal(None, 3) == Reveal(3)
    assert pins.inherited_reveal(Reveal(2), 3) == Reveal(2) and pins.inherited_reveal(None, 1) is None


# -- the overlay ----------------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from test_overlay import Context, Host, drag, overlay as overlay, page, px, qapp as qapp  # noqa: E402,F401
from tikz_draw.overlay import DrawOverlay  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402


class WordContext(Context):
    """A context whose page has words: word_at finds the one whose box holds the point."""

    def __init__(self, page_, words):
        super().__init__(page_)
        self.words = words

    def word_at(self, x_pt, y_pt):
        return next((w for w in self.words if w.box[0] <= x_pt <= w.box[2] and w.box[1] <= y_pt <= w.box[3]), None)


def pinned_overlay(qapp, text, words):
    host = Host(text)
    shown = page(rendered=text)
    shown.words = tuple(words)
    widget = DrawOverlay(host, WordContext(shown, words))
    widget.resize(800, 450)
    widget.show()
    return widget, host


def test_dragging_an_arrow_end_onto_a_word_pins_it_and_off_again_unpins_it(qapp):
    text = with_drawing(TEXT, drawing_of(TEXT).adding(Arrow(10, 60, 50, 60, end="Stealth")))
    words = [word(text, "revenue", 20), word(text, "costs", 70)]
    widget, host = pinned_overlay(qapp, text, words)
    try:
        widget.selected = 0
        drag(widget, px(50, 60), px(73, 24.5))          # onto "costs", near its bottom: the south anchor
        assert "\\SMTikzword{tdw1}{costs}" in host.text
        line = drawing_of(host.text).items[0]
        assert line.pin2 == Pin("tdw1", "south") and "(10,60) -- (tdw1.south)" in host.text
        assert host.text.replace("\\SMTikzword{tdw1}{costs}", "costs").count("costs") == TEXT.count("costs")

        # The page rendered with the wrapper: the end is drawn where the word is, and can be dragged off it
        rendered = host.text
        moved_words = [word(rendered, "revenue", 20), word(rendered, "costs", 70)]
        widget.context.words = moved_words
        again = page(rendered=rendered)
        again.words = tuple(moved_words)
        widget._page_changed(again)
        assert widget.resolved(drawing_of(host.text).items[0]).x2 == pytest.approx(75)
        widget.selected = 0
        drag(widget, px(75, 25), px(120, 70))
        assert "SMTikzword" not in host.text and drawing_of(host.text).items[0].pin2 is None
        assert "(10,60) -- (120,70)" in host.text
    finally:
        widget.close()


def test_pinning_both_ends_to_one_wrapped_word_reuses_its_node_and_inherits_its_step(qapp):
    body = TEXT.replace("the costs", "the \\deckreveal[2]{costs}")
    text = with_drawing(body, drawing_of(body).adding(Arrow(10, 60, 50, 60)))
    words = [word(text, "revenue", 20), word(text, "costs", 70)]
    widget, host = pinned_overlay(qapp, text, words)
    try:
        widget.selected = 0
        drag(widget, px(50, 60), px(71, 20.5))           # the north west corner of "costs"
        arrow = drawing_of(host.text).items[0]
        assert arrow.pin2 == Pin("tdw1", "north west") and arrow.reveal == Reveal(2)
        assert "\\deckreveal[2]{\\SMTikzword{tdw1}{costs}}" in host.text
    finally:
        widget.close()


def test_without_page_words_an_end_is_dragged_as_before(overlay):
    widget, host = overlay
    widget.commit(lambda d: d.adding(Arrow(10, 60, 50, 60)), lambda d: 0)
    drag(widget, px(50, 60), px(73, 24.5))
    assert "SMTikzword" not in host.text and "(10,60) -- (73,24.5)" in host.text


def test_clicking_a_pinned_line_or_its_end_keeps_its_pins(qapp):
    """The user's case: pin the end to one word, click the line to select it, pin the start to another word; both
    stay pinned, and a click on a pinned end's handle does not free it either."""
    text = with_drawing(TEXT, drawing_of(TEXT).adding(Arrow(10, 60, 50, 60)))
    words = [word(text, "revenue", 20), word(text, "costs", 70)]
    widget, host = pinned_overlay(qapp, text, words)
    try:
        widget.selected = 0
        drag(widget, px(50, 60), px(73, 24.5))          # the end onto "costs"
        assert "(10,60) -- (tdw1.south)" in host.text
        widget.selected = None
        drag(widget, px(42.5, 42.5), px(42.5, 42.5))    # a click on the line (now up to "costs") selects it
        assert widget.selected == 0 and "(10,60) -- (tdw1.south)" in host.text
        drag(widget, px(75, 25), px(75.4, 25.2))        # a click (with a wobble) on the pinned end
        assert "(10,60) -- (tdw1.south)" in host.text
        drag(widget, px(10, 60), px(27, 24.5))          # the start onto "revenue", under its middle
        assert "(tdw2.south) -- (tdw1.south)" in host.text
        assert "\\SMTikzword{tdw2}{revenue}" in host.text and "\\SMTikzword{tdw1}{costs}" in host.text
    finally:
        widget.close()


def test_a_pinned_line_stays_while_a_render_arrives_without_its_words_and_an_end_near_a_word_pins(qapp):
    """The user's second case: after a pin the next render's page has no words for a moment (they are read after
    it is shown); the line is still drawn and can be clicked. An end dropped just below a word pins to it."""
    text = with_drawing(TEXT, drawing_of(TEXT).adding(Arrow(10, 60, 50, 60)))
    words = [word(text, "revenue", 20), word(text, "costs", 70)]
    widget, host = pinned_overlay(qapp, text, words)
    try:
        widget.selected = 0
        drag(widget, px(50, 60), px(75, 27.5))          # 2.5 mm below "costs" (its box ends at 25 mm)
        assert "(10,60) -- (tdw1.south)" in host.text and "\\SMTikzword{tdw1}{costs}" in host.text
        arrived = page(rendered=host.text)              # the new render, its words not read yet
        arrived.words = None
        widget._page_changed(arrived)
        assert widget.resolved(drawing_of(host.text).items[0]) is not None
        widget.selected = None
        drag(widget, px(42.5, 42.5), px(42.5, 42.5))
        assert widget.selected == 0 and widget.pin_button.isVisible()
        widget.selected = None
        widget._sync_palette()
        assert not widget.pin_button.isVisible()        # only for a selected line
        widget.selected = 0
        drag(widget, px(10, 60), px(30, 50))            # the start nowhere near a word: not pinned
        assert "(30,50) -- (tdw1.south)" in host.text
    finally:
        widget.close()


def test_the_pin_button_p_and_ctrl_switch_pinning(qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    text = with_drawing(TEXT, drawing_of(TEXT).adding(Arrow(10, 60, 50, 60)))
    words = [word(text, "revenue", 20), word(text, "costs", 70)]
    widget, host = pinned_overlay(qapp, text, words)
    try:
        widget.selected = 0
        drag(widget, px(50, 60), px(73, 24.5), Qt.KeyboardModifier.ControlModifier)    # Ctrl: placed freely
        assert "SMTikzword" not in host.text and "(10,60) -- (73,24.5)" in host.text
        assert widget.pin_button.isVisible() and DrawOverlay.pin_words
        widget.pin_button.click()                                                     # off
        assert not DrawOverlay.pin_words and "off" in widget.pin_button.toolTip()
        drag(widget, px(73, 24.5), px(23, 24.5))
        assert "SMTikzword" not in host.text and "(10,60) -- (23,24.5)" in host.text
        drag(widget, px(23, 24.5), px(27, 24.5), Qt.KeyboardModifier.ControlModifier)  # off, but Ctrl: pinned
        assert "(10,60) -- (tdw1.south)" in host.text
        drag(widget, px(27, 25), px(50, 60))                                           # off the word again
        assert "SMTikzword" not in host.text and "(10,60) -- (50,60)" in host.text
        drag(widget, px(50, 60), px(23, 24.5))
        QTest.keyClick(widget, Qt.Key.Key_P)                                          # P: on again
        assert DrawOverlay.pin_words
        drag(widget, px(23, 24.5), px(73, 24.5))
        assert "(10,60) -- (tdw1.south)" in host.text
    finally:
        DrawOverlay.pin_words = True
        widget.close()


def test_a_rectangle_corner_and_an_ellipse_side_dragged_onto_words_are_pinned(qapp):
    """A rectangle's corner handle dropped on a word pins both its sides there, a side handle of an ellipse only that
    side; another handle dragged keeps the pins of the sides it does not move, and moving the shape frees them."""
    text = with_drawing(TEXT, drawing_of(TEXT).adding(Rect(10, 40, 40, 60)).adding(Ellipse(100, 60, 10, 5)))
    words = [word(text, "revenue", 20), word(text, "costs", 70)]
    widget, host = pinned_overlay(qapp, text, words)
    try:
        widget.selected = 0
        widget._sync_palette()
        assert widget.pin_button.isVisible()            # a rectangle can be pinned too
        drag(widget, px(40, 40), px(34.5, 25.5))        # the top right corner onto "revenue", at its south east
        assert "SMTikzword{tdw1}{revenue}" in host.text
        rect = drawing_of(host.text).items[0]
        assert rect.side_pins == (None, Pin("tdw1", "south east"), Pin("tdw1", "south east"), None)
        assert "(10,0 |- tdw1.south east) rectangle (tdw1.south east |- 0,60)" in host.text
        shown = widget.resolved(rect)
        assert (shown.x2, shown.y1) == pytest.approx((34, 25)) and (shown.x1, shown.y2) == (10, 60)

        widget.selected = 0
        drag(widget, px(10, 60), px(5, 65))             # the free corner: the pinned one stays
        rect = drawing_of(host.text).items[0]
        assert rect.side_pins[1:3] == (Pin("tdw1", "south east"),) * 2 and (rect.x1, rect.y2) == (5, 65)

        widget.selected = 1
        drag(widget, px(110, 60), px(70, 22.5))         # the ellipse's right side past its left, onto "costs" (west)
        ellipse = drawing_of(host.text).items[1]
        assert ellipse.side_pins == (Pin("tdw2", "west"), None, None, None)       # turned over: now its left side
        assert "let \\p1 = (tdw2.west |- 0,55), \\p2 = (90,65) in" in host.text
        assert widget.resolved(ellipse).box == pytest.approx((70, 55, 90, 65))

        widget.selected = 0
        drag(widget, px(20, 50), px(25, 50))            # moving the rectangle frees it; "revenue" is unwrapped
        assert drawing_of(host.text).items[0].side_pins == (None,) * 4
        assert "SMTikzword{tdw1}" not in host.text and "SMTikzword{tdw2}{costs}" in host.text
    finally:
        widget.close()


@pytest.mark.parametrize("shape, start", [(Rect(60, 40, 110, 70, text="Label"), (110, 70)),
                                          (Ellipse(85, 55, 25, 15, text="Label"), (110, 55)),
                                          (BlockArrow(60, 55, 110, 55, text="Label"), (110, 55)),
                                          (Arrow(60, 55, 110, 55, text="Label"), (110, 55))])
def test_a_shape_is_not_pinned_to_its_own_text(qapp, shape, start):
    """The user's case: a shape made smaller until its edge meets its own text took that text for a word to pin to."""
    text = with_drawing(TEXT, drawing_of(TEXT).adding(shape))
    words = [word(text, "Label", 80)]
    x0, y0, x1, y1 = (v * 25.4 / 72 for v in words[0].box)
    widget, host = pinned_overlay(qapp, text, words)
    try:
        widget.selected = 0
        drag(widget, px(*start), px(x1 + 1, y1 + 1))
        assert "SMTikzword" not in host.text
        after = drawing_of(host.text).items[0]
        assert after != shape and after.text == "Label" and not any(getattr(after, "side_pins", ()) or getattr(after, "pins", ()))
    finally:
        widget.close()


def test_of_two_shapes_with_the_same_text_only_the_other_s_can_be_pinned_to():
    from tikz_draw.source_block import shape_span

    one, two = Rect(10, 40, 40, 60, text="Label"), Rect(60, 40, 90, 60, text="Label")
    text = with_drawing(TEXT, drawing_of(TEXT).adding(one).adding(two))
    first, second = (shape_span(text, drawing_of(text), k) for k in (0, 1))
    assert "(10,40)" in text[slice(*first)] and "(60,40)" in text[slice(*second)]
    # The page is older than the drawing: the shape was moved, or its text changed, since.
    now = drawing_of(text).with_item(1, Rect(61, 41, 90, 60, text="Label"))
    assert shape_span(text, now, 1) == second
    now = drawing_of(text).with_item(1, Rect(60, 40, 90, 60, text="Other"))
    assert shape_span(text, now, 1) == second


def test_a_block_arrow_end_dragged_onto_a_word_is_pinned(qapp):
    text = with_drawing(TEXT, drawing_of(TEXT).adding(BlockArrow(10, 60, 50, 60)))
    words = [word(text, "revenue", 20), word(text, "costs", 70)]
    widget, host = pinned_overlay(qapp, text, words)
    try:
        widget.selected = 0
        widget._sync_palette()
        assert widget.pin_button.isVisible()            # a block arrow can be pinned too
        drag(widget, px(50, 60), px(73, 24.5))          # its point onto "costs", near its bottom
        arrow = drawing_of(host.text).items[0]
        assert isinstance(arrow, BlockArrow) and arrow.pins == (None, Pin("tdw1", "south"))
        assert "let \\p1 = (10,60), \\p2 = (tdw1.south)" in host.text
        shown = widget.resolved(arrow)
        assert (shown.x2, shown.y2) == pytest.approx((75, 25))       # the middle of the word's foot
        widget.selected = 0
        drag(widget, px(42.5, 42.5), px(47.5, 42.5))    # moving it frees it; "costs" is unwrapped
        assert drawing_of(host.text).items[0].pins == (None, None) and "SMTikzword" not in host.text
    finally:
        widget.close()


def test_a_note_says_pinning_waits_while_the_page_has_no_words_yet(qapp):
    text = with_drawing(TEXT, drawing_of(TEXT).adding(Arrow(10, 60, 50, 60)))
    widget, host = pinned_overlay(qapp, text, [word(text, "costs", 70)])
    try:
        assert widget.words_ready()
        widget.page.words = None                        # a render is in, its words are still being read
        widget.context.words = []
        assert not widget.words_ready()
        widget.selected = 0
        QTest.mousePress(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(50, 60))
        QTest.mouseMove(widget, px(60, 40))
        QTest.mouseMove(widget, px(73, 24.5))
        assert widget.pin_waits and widget.pointer is not None
        widget.grab()                                   # paints the note
        QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(73, 24.5))
        assert not widget.pin_waits and drawing_of(host.text).items[0].pin2 is None
    finally:
        widget.close()


def test_the_note_shows_too_while_the_page_s_text_is_not_known(qapp):
    """The user's case (2026-12-07): a page from the render store, shown before the slide is rendered again, has words
    but no source text, so none of them can be pinned to; dragging an end says why instead of doing nothing."""
    text = with_drawing(TEXT, drawing_of(TEXT).adding(Arrow(10, 60, 50, 60)))
    widget, host = pinned_overlay(qapp, text, [word(text, "costs", 70)])
    try:
        widget.page.rendered_text = None
        widget.page.words = tuple(SimpleNamespace(text=w.text, box=w.box, source=None) for w in widget.page.words)
        widget.context.words = list(widget.page.words)
        assert not widget.words_ready()
        widget.selected = 0
        QTest.mousePress(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(50, 60))
        QTest.mouseMove(widget, px(73, 24.5))
        assert widget.pin_waits
        QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(73, 24.5))
        assert not widget.pin_waits and drawing_of(host.text).items[0].pin2 is None
    finally:
        widget.close()


def test_the_drawing_tools_have_a_cross_cursor(overlay):
    widget, _ = overlay
    for tool, shape in (("rect", Qt.CursorShape.CrossCursor), ("line", Qt.CursorShape.CrossCursor),
                        ("select", Qt.CursorShape.ArrowCursor)):
        widget.set_tool(tool)
        assert widget.cursor().shape() == shape, tool


def test_an_end_pinned_to_a_word_of_the_drawings_own_text_is_written_after_it_and_a_loop_is_refused(qapp):
    """Slide yiz (user, 2026-12-22): the arrow comes after the text whose word it is pinned to, and stays selected; a
    shape is not pinned to a word of a shape that is pinned to it, and a note says why."""
    from tikz_draw.overlay import PIN_LOOP_TIP

    arrow, box = BlockArrow(5, 60, 50, 60), Rect(100, 60, 130, 80, text="Label")
    text = with_drawing(TEXT, drawing_of(TEXT).adding(arrow).adding(box))
    widget, host = pinned_overlay(qapp, text, [word(text, "Label", 110)])
    try:
        x0, y0, x1, y1 = (g.pt_to_mm(v) for v in widget.page.words[0].box)
        widget.selected = 0
        drag(widget, px(50, 60), px(x0 + 0.5, (y0 + y1) / 2))
        items = drawing_of(host.text).items
        assert [type(i).__name__ for i in items] == ["Rect", "BlockArrow"] and items[1].pin2 == Pin("tdw1", "west")
        assert host.text.index("\\SMTikzword{tdw1}{Label}") < host.text.index("(tdw1.west)")
        assert widget.selected == 1

        # Now the arrow has a text of its own: the box's corner cannot go on a word of it.
        widget.commit(lambda d: d.with_item(1, replace(d.items[1], text="Arrow")))
        rendered = host.text
        words = [word(rendered, "Label", 110), word(rendered, "Arrow", 20)]
        again = page(rendered=rendered)
        again.words = tuple(words)
        widget.context.words = words
        widget._page_changed(again)
        x0, y0, x1, y1 = (g.pt_to_mm(v) for v in words[1].box)
        widget.selected = 0
        QTest.mousePress(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(100, 80))
        QTest.mouseMove(widget, px(x0 + 1, y1 - 1))
        assert widget.pin_hint() == PIN_LOOP_TIP and widget.hover_word is None
        QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(x0 + 1, y1 - 1))
        assert not any(drawing_of(host.text).items[0].side_pins) and "{Arrow}" in host.text.replace("SMTikzword{tdw2}", "")
        assert "SMTikzword{tdw2}" not in host.text
    finally:
        widget.close()
