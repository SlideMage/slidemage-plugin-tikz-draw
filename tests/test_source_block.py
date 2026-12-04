# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The block in a slide's text: inserted after the frame's opening line, found, rewritten, removed; hand edits and
the rest of the slide untouched."""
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


def test_a_slide_without_a_block_gets_one_after_the_frame_line():
    assert drawing_of(SLIDE) == Drawing() and find(SLIDE) is None
    text = with_drawing(SLIDE, ONE)
    lines = text.split("\n")
    opening = lines.index("\\begin{standardframe}{QR codes}")
    assert lines[opening + 1] == "\t" + COMMENT
    assert lines[opening + 4] == "\t\t\\draw (20,30) rectangle (60,50);"
    assert lines[opening + 5] == "\t\\end{tikzpicture}}" and lines[opening + 6] == "\t\\cornerfigure[corner=se]{x}"
    assert drawing_of(text) == ONE
    assert without_drawing(text) == SLIDE       # removing it gives back the slide exactly


def test_the_block_is_rewritten_in_place_and_the_rest_kept():
    text = with_drawing(SLIDE, ONE)
    text = text.replace("\\draw (20,30) rectangle (60,50);", "\\draw (20,30) rectangle (60,50);\n\t\t\\node at (5,5) {Hand};")
    drawing = drawing_of(text)
    assert drawing.items[1] == Unknown("\\node at (5,5) {Hand};")
    changed = with_drawing(text, drawing.adding(Ellipse(95, 40, 15, 8)))
    assert changed.count(COMMENT) == 1 and "\\node at (5,5) {Hand};" in changed
    assert changed.startswith(text[:text.index(COMMENT)]) and changed.endswith("\t\\cornerfigure[corner=se]{x}\n\tText.\n\\end{standardframe}\n")
    moved = with_drawing(changed, drawing_of(changed).with_item(0, g.moved(ONE.items[0], 1, 1)))
    assert "\\draw (21,31) rectangle (61,51);" in moved and moved.count("\n") == changed.count("\n")


def test_an_empty_drawing_removes_the_block():
    text = with_drawing(SLIDE, ONE)
    assert with_drawing(text, Drawing()) == SLIDE
    assert with_drawing(SLIDE, Drawing()) == SLIDE


def test_the_frame_line_with_options_a_long_title_and_its_indentation():
    slide = "\\begin{figureframe}[t]{A title\n  over two lines}\n    \\includegraphics{x}\n\\end{figureframe}\n"
    position, indent = insert_point(slide)
    assert slide[:position].endswith("over two lines}\n") and indent == "    "
    text = with_drawing(slide, ONE)
    assert text.split("\n")[2] == "    " + COMMENT
    commented = "% \\begin{standardframe}{Old}\n\\begin{sectionframe}{New}\n\\end{sectionframe}"
    position, indent = insert_point(commented)
    assert commented[:position].endswith("\\begin{sectionframe}{New}\n") and indent == "\t"
    at_the_end = with_drawing("\\begin{standardframe}{T}", ONE)
    assert at_the_end.startswith("\\begin{standardframe}{T}\n\t" + COMMENT)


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
