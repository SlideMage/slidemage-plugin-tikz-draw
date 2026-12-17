# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The block in a slide's text: inserted before the frame's closing line (typeset last, so it lies on top), found,
rewritten, removed; hand edits and the rest of the slide untouched."""
from __future__ import annotations

import pytest

from tikz_draw import geometry as g
from tikz_draw.model import Drawing, Ellipse, Rect, Unknown
from tikz_draw.source_block import (NO_FRAME, TOO_CHANGED, BlockError, drawing_of, find, insert_point, with_drawing,
                                    without_drawing)
from tikz_draw.tikz_write import COMMENT

SLIDE = """\
%% Included in decks: demo
%%

% A slide.
\\setSlideVersion{1-0-0}
\\begin{standardframe}{QR codes}
\t\\cornerfigure[corner=se]{x}
\tText.
\\end{standardframe}
"""

ONE = Drawing((Rect(20, 30, 60, 50),))


def _block(text: str) -> str:
    """The block's lines in `text`, from its comment line to after its last line."""
    found = find(text)
    return text[found.start:found.end]


def test_a_slide_without_a_block_gets_one_before_the_frame_closes():
    assert drawing_of(SLIDE) == Drawing() and find(SLIDE) is None
    text = with_drawing(SLIDE, ONE)
    lines = text.split("\n")
    closing = lines.index("\\end{standardframe}")
    comment = lines.index("\t" + COMMENT)
    assert lines[comment - 1] == "\tText." and comment < closing
    assert lines[closing - 2] == "\t\t\\draw (20,30) rectangle (60,50);"
    assert lines[closing - 1] == "\t\\end{tikzpicture}}"
    assert drawing_of(text) == ONE
    assert without_drawing(text) == SLIDE       # removing it gives back the slide exactly


def test_a_block_after_the_frame_line_moves_to_the_frame_end_on_its_next_edit():
    opening = "\\begin{standardframe}{QR codes}\n"
    old = SLIDE.replace(opening, opening + _block(with_drawing(SLIDE, ONE)))
    assert old.split("\n")[6] == "\t" + COMMENT and drawing_of(old) == ONE
    two = ONE.adding(Ellipse(95, 40, 15, 8))
    moved = with_drawing(old, two)
    assert moved.count(COMMENT) == 1 and drawing_of(moved) == two
    assert moved.split("\n")[6] == "\t\\cornerfigure[corner=se]{x}"
    assert moved.index(COMMENT) > moved.index("\tText.")
    assert moved.endswith("\\end{tikzpicture}}\n\\end{standardframe}\n")
    assert with_drawing(moved, two) == moved    # at the end it stays where it is


def test_the_block_is_rewritten_in_place_and_the_rest_kept():
    text = with_drawing(SLIDE, ONE)
    text = text.replace("\\draw (20,30) rectangle (60,50);", "\\draw (20,30) rectangle (60,50);\n\t\t\\node at (5,5) {Hand};")
    drawing = drawing_of(text)
    assert drawing.items[1] == Unknown("\\node at (5,5) {Hand};")
    changed = with_drawing(text, drawing.adding(Ellipse(95, 40, 15, 8)))
    assert changed.count(COMMENT) == 1 and "\\node at (5,5) {Hand};" in changed
    assert changed.startswith(text[:text.index(COMMENT)]) and changed.endswith("\\end{tikzpicture}}\n\\end{standardframe}\n")
    moved = with_drawing(changed, drawing_of(changed).with_item(0, g.moved(ONE.items[0], 1, 1)))
    assert "\\draw (21,31) rectangle (61,51);" in moved and moved.count("\n") == changed.count("\n")


def test_a_comment_after_the_block_still_counts_as_the_frame_end():
    text = with_drawing(SLIDE, ONE).replace("\\end{standardframe}", "% a note\n\n\\end{standardframe}")
    changed = with_drawing(text, ONE.adding(Ellipse(95, 40, 15, 8)))
    assert changed.index(COMMENT) == text.index(COMMENT) and "% a note\n\n\\end{standardframe}" in changed


def test_an_empty_drawing_removes_the_block():
    text = with_drawing(SLIDE, ONE)
    assert with_drawing(text, Drawing()) == SLIDE
    assert with_drawing(SLIDE, Drawing()) == SLIDE


def test_the_frame_line_with_options_a_long_title_and_its_indentation():
    slide = "\\begin{figureframe}[t]{A title\n  over two lines}\n    \\includegraphics{x}\n\\end{figureframe}\n"
    position, indent = insert_point(slide)
    assert slide[position:] == "\\end{figureframe}\n" and indent == "    "
    text = with_drawing(slide, ONE)
    assert text.split("\n")[3] == "    " + COMMENT
    commented = "% \\begin{standardframe}{Old}\n\\begin{sectionframe}{New}\n\\end{sectionframe}"
    position, indent = insert_point(commented)
    assert commented[position:] == "\\end{sectionframe}" and indent == "\t"
    at_the_end = with_drawing("\\begin{standardframe}{T}", ONE)
    assert at_the_end.startswith("\\begin{standardframe}{T}\n\t" + COMMENT) and at_the_end.endswith("}}\n")


# The frame closes on the last line of a note.
NOTE = SLIDE.replace("\tText.\n", "\tText.\n\t\\note{A question.\n\nAsk it first}")


def test_a_frame_closed_on_the_line_of_its_last_content_gets_the_block_inside():
    """Slide g96 (user, 2026-12-17): the block was written after the frame, so it was not on the slide."""
    assert "Ask it first}\\end{standardframe}\n" in NOTE
    text = with_drawing(NOTE, ONE)
    assert "Ask it first}\n\t" + COMMENT + "\n" in text
    assert text.endswith("\\end{tikzpicture}}\n\\end{standardframe}\n")
    assert drawing_of(text) == ONE and with_drawing(text, ONE) == text
    assert without_drawing(text) == NOTE.replace("first}\\end", "first}\n\\end")
    one_line = with_drawing("\\begin{standardframe}{T}Text.\\end{standardframe}\n", ONE)
    assert one_line.startswith("\\begin{standardframe}{T}Text.\n\t" + COMMENT)
    assert one_line.endswith("}}\n\\end{standardframe}\n")


def test_a_commented_out_end_does_not_close_the_frame():
    for comment in ("\t% \\end{standardframe}\n", "\tMore. % old: \\end{standardframe}\n"):
        slide = SLIDE.replace("\tText.\n", "\tText.\n" + comment)
        text = with_drawing(slide, ONE)
        assert comment + "\t" + COMMENT in text and without_drawing(text) == slide
    escaped = SLIDE.replace("\tText.\n", "\tBy 5\\%")
    assert with_drawing(escaped, ONE).endswith("}}\n\\end{standardframe}\n")


def test_a_block_after_the_frame_moves_into_it_on_its_next_edit():
    two = ONE.adding(Ellipse(95, 40, 15, 8))
    for slide in (NOTE, SLIDE):
        outside = slide + _block(with_drawing(SLIDE, ONE))
        assert drawing_of(outside) == ONE
        moved = with_drawing(outside, two)
        assert moved == with_drawing(slide, two) and moved.count(COMMENT) == 1
        assert without_drawing(outside) == slide


def test_a_block_in_a_second_frame_stays_there():
    text = SLIDE + with_drawing(SLIDE, ONE)
    changed = with_drawing(text, ONE.adding(Ellipse(95, 40, 15, 8)))
    assert changed.startswith(SLIDE) and changed.index(COMMENT) == text.index(COMMENT)


def test_a_slide_without_a_frame_or_with_a_broken_block_is_refused():
    with pytest.raises(BlockError, match=NO_FRAME):
        with_drawing("\\titleframe{Hello}\n", ONE)
    text = with_drawing(SLIDE, ONE)
    broken = text.replace("\\vbox to 0pt{\\vss", "")
    for bad in (broken, text.replace("\\end{tikzpicture}}", "")):
        with pytest.raises(BlockError, match=TOO_CHANGED):
            drawing_of(bad)
        with pytest.raises(BlockError):
            with_drawing(bad, Drawing((Rect(0, 0, 1, 1),)))
