# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Writing a drawing as TikZ and reading it back: the plan's block, round trips, hand edits kept."""
from __future__ import annotations

from dataclasses import replace

import pytest

from tikz_draw import geometry as g
from tikz_draw.model import line_width, reveal_for, width_pt, Arrow, Drawing, Ellipse, Rect, Reveal, Style, Unknown
from tikz_draw.tikz_read import read_block, read_line, write_block
from tikz_draw.tikz_write import fmt, new_block, with_custom_color, write_line

BLOCK = """\
\t% TikZ drawing (the TikZ drawing plugin reads and writes this block; plain TikZ, edit freely)
\t\\vbox to 0pt{\\vss\\begin{tikzpicture}[remember picture, overlay,
\t\t\tshift={(current page.north west)}, x=1mm, y=-1mm, c_custom_red, thick]
\t\t\\definecolor{tdraw-3366CC}{HTML}{3366CC}
\t\t\\draw (20,30) rectangle (60,50);
\t\t\\draw[very thick] (95,40) ellipse [x radius=15, y radius=8];
\t\t\\deckrevealfinal[2]{\\draw[->, black] (60,40) -- (80,40);}
\t\t\\draw[tdraw-3366CC] (10,10) rectangle (12.5,11);
\t\\end{tikzpicture}}"""

DRAWING = Drawing((Rect(20, 30, 60, 50), Ellipse(95, 40, 15, 8, Style(thickness="very thick")),
                   Arrow(60, 40, 80, 40, Style(color="black"), Reveal(2), end="to"),
                   Rect(10, 10, 12.5, 11, Style(color="tdraw-3366CC"))), (("tdraw-3366CC", "3366CC"),))


def test_the_block_is_written_as_planned_and_read_back():
    assert new_block(DRAWING) == BLOCK
    block = read_block(BLOCK)
    assert block.drawing == DRAWING and block.indent == "\t\t"
    assert write_block(block, block.drawing) == BLOCK


def test_numbers_are_written_short():
    assert [fmt(v) for v in (12.5, 12.0, -0.0, 1 / 3, -2.25, 0.0004)] == ["12.5", "12", "0", "0.333", "-2.25", "0"]


def test_a_hand_written_line_stays_as_written_until_the_shape_changes():
    line = "\\draw [black , very thick](20 , 30) rectangle(60,50) ;"
    shape = read_line("\t\t" + line)
    assert shape == Rect(20, 30, 60, 50, Style("black", "very thick")) and shape.line == line
    assert write_line(shape) == line
    assert write_line(g.moved(shape, 1, 0)) == "\\draw[black, very thick] (21,30) rectangle (61,50);"


def test_spellings_and_units_are_read():
    assert read_line("\\draw (1cm,2cm) rectangle (3cm,4cm);") == Rect(10, -20, 30, -40)    # units: y upwards
    assert read_line("\\draw (5,5) ellipse (3 and 2);") == Ellipse(5, 5, 3, 2)
    assert read_line("\\draw (5,5) circle [radius=2];") == Ellipse(5, 5, 2, 2)
    assert read_line("\\draw (5,5) circle (2mm);") == Ellipse(5, 5, 2, 2)
    assert read_line("\\draw (5,5) ellipse [radius=3];") == Ellipse(5, 5, 3, 3)
    assert read_line("\\draw (5,5) ellipse [y radius=2, x radius=4];") == Ellipse(5, 5, 4, 2)
    assert read_line("\\draw[dashed, blue!50, ->] (0,0)--(1,2);") == Arrow(0, 0, 1, 2, Style("blue!50", dash="dashed"),
                                                                                  end="to")
    assert read_line("\\draw[line width=2pt] (0,0) rectangle (1,1);").style == Style(None, "line width=2pt")
    assert read_line("\\draw[line width = 0.8pt] (0,0) rectangle (1,1);").style == Style(None, "thick")


def test_a_thickness_set_by_number_round_trips():
    shape = Rect(0, 0, 10, 10, Style(None, line_width(1.5)))
    line = write_line(shape)
    assert "line width=1.5pt" in line and read_line(line) == shape
    assert line_width(1.2) == "very thick" and width_pt("line width=1.5pt") == 1.5 and width_pt(None) == 0.8
    with pytest.raises(ValueError):
        Style(None, "line width=wide")


def test_reveal_wrappers_are_read_and_written():
    for line, reveal in (("\\deckrevealfinal[3]{\\draw (0,0) rectangle (1,1);}", Reveal(3)),
                         ("\\deckreveal[2]{\\draw (0,0) rectangle (1,1);}", Reveal(2, "deckreveal")),
                         ("\\visible<4->{\\draw (0,0) rectangle (1,1);}", Reveal(4, "visible")),
                         ("\\deckrevealfinal[1-2,4]{\\draw (0,0) rectangle (1,1);}", Reveal(((1, 2), (4, None)))),
                         ("\\deckonly<2-3,5>[instructor]{\\draw (0,0) rectangle (1,1);}",
                          Reveal(((2, 3), (5, 5)), "deckonly")),
                         ("\\visible<1,3->{\\draw (0,0) rectangle (1,1);}", Reveal(((1, 1), (3, None)), "visible"))):
        shape = read_line(line)
        assert shape == Rect(0, 0, 1, 1, reveal=reveal)
        assert write_line(replace(shape, line=None)) == line


@pytest.mark.parametrize("line", [
    "\\node at (5,5) {A};",
    "% a comment",
    "\\draw[>-] (0,0) -- (1,1);",                 # a tip the wrong way round
    "\\draw[-{Stealth[length=2mm]}] (0,0) -- (1,1);",   # a tip with options
    "\\draw[-{Foo}] (0,0) -- (1,1);",
    "\\draw[->] (0,0) rectangle (1,1);",          # a tip on a rectangle
    "\\draw (0,0) rectangle (1,1); \\draw (2,2) rectangle (3,3);",
    "\\draw (0,0) rectangle (1,1)",               # no semicolon: the command goes on on the next line
    "\\draw (0,0) ellipse [x radius=2, rotate=30];",
    "\\deckrevealfinal[0]{\\draw (0,0) rectangle (1,1);}",
])
def test_what_is_not_understood_is_kept_verbatim(line):
    item = read_line("    " + line)
    assert item == Unknown(line) and write_line(item) == line


def test_hand_edits_survive_a_change_elsewhere_in_the_block():
    text = BLOCK.replace("\\draw (20,30) rectangle (60,50);", "\\node[red] at (40,40) {Hand};\n\t\t\\draw (20,30) rectangle   (60,50);")
    text = text.replace("c_custom_red, thick]", "c_custom_red, thick, dashed]")      # picture options changed by hand
    block = read_block(text)
    drawing = block.drawing
    assert isinstance(drawing.items[0], Unknown)
    index = next(i for i, item in drawing.shapes if isinstance(item, Ellipse))
    changed = write_block(block, drawing.with_item(index, g.moved(drawing.items[index], 5, 0)))
    assert "\\node[red] at (40,40) {Hand};" in changed and "rectangle   (60,50);" in changed
    assert "thick, dashed]" in changed and "\\draw[very thick] (100,40) ellipse [x radius=15, y radius=8];" in changed
    assert write_block(block, drawing) == text


def test_a_custom_color_is_defined_once_and_dropped_when_unused():
    drawing, name = with_custom_color(Drawing((Rect(0, 0, 1, 1),)), "3366cc")
    assert name == "tdraw-3366CC" and with_custom_color(drawing, "3366CC")[0] == drawing
    assert "\\definecolor" not in new_block(drawing)                  # no shape uses it yet
    used = drawing.with_item(0, Rect(0, 0, 1, 1, Style(color=name)))
    assert new_block(used).count("\\definecolor{tdraw-3366CC}{HTML}{3366CC}") == 1
    with pytest.raises(ValueError):
        with_custom_color(drawing, "blue")


def test_an_empty_or_broken_block():
    empty = new_block(Drawing())
    block = read_block(empty)
    assert block.drawing == Drawing() and write_block(block, Drawing((Rect(1, 2, 3, 4),))).count("rectangle") == 1
    assert read_block("\\vbox to 0pt{\\vss}") is None
    assert read_block("\\begin{tikzpicture}[unclosed\n\\end{tikzpicture}") is None


@pytest.mark.parametrize("line", [
    "\\deckrevealfinal[2-3]{\\draw (0,0) rectangle (1,1);}",        # its last part runs to the end: no range
    "\\deckonly<2>[instructor,after-course]{\\draw (0,0) rectangle (1,1);}",
    "\\deckonly<3,1>[instructor]{\\draw (0,0) rectangle (1,1);}",
    "\\visible<0->{\\draw (0,0) rectangle (1,1);}",
])
def test_reveals_the_editor_does_not_write_stay_as_they_are(line):
    assert read_line(line) == Unknown(line)


def test_reveal_for_a_set_of_steps():
    assert reveal_for({1, 2, 3}, 3) is None
    assert reveal_for({2, 3}, 3) == Reveal(2)
    assert reveal_for({1, 3}, 3) == Reveal(((1, 1), (3, None)))
    assert reveal_for({1, 2}, 3) == Reveal(((1, 2),), "deckonly")
    assert reveal_for({4}, 4, Reveal(2, "deckreveal")) == Reveal(4, "deckreveal")
    assert reveal_for({1}, 3, Reveal(2, "deckreveal")) == Reveal(((1, 1),), "deckonly")
    assert Reveal(((1, 2), (4, None))).shows(5) and not Reveal(((1, 2), (4, None))).shows(3)
    with pytest.raises(ValueError):
        reveal_for(set(), 3)


HES_LINE = (r"\deckrevealfinal[3]{\draw[{Stealth}-, line width=0.75pt, shorten <=0.2mm] let \p1 = (tdw3.south), "
            r"\p2 = (153.5,52.5) in (\p1) -- (\x1,67.5) -- (153.5,67.5) -- (\p2);}")


def test_a_line_with_a_comment_after_it_is_read_and_keeps_the_comment():
    """Slide hes (user, 2026-12-11): a line with "% ends where it meets line 2" after it was an Unknown line, so the
    editor could not move it. It is read as the line, written back as it was, and keeps its comment when it changes."""
    commented = HES_LINE + "  % ends where it meets line 2"
    arrow = read_line(commented)
    assert isinstance(arrow, Arrow) and arrow == read_line(HES_LINE) and arrow.line == commented
    assert write_line(arrow) == commented
    moved = replace(arrow, x2=150)
    assert write_line(moved).endswith(";}  % ends where it meets line 2") and "(150,52.5)" in write_line(moved)
    assert read_line(write_line(moved)) == moved


@pytest.mark.parametrize("line", [r"% \draw (20,30) rectangle (60,50);", "%", r"\draw (20,30) rectangle (60,50) % no ;"])
def test_a_comment_line_or_a_shape_cut_by_its_comment_stays_unknown(line):
    assert read_line(line) == Unknown(line)


def test_an_escaped_percent_is_not_a_comment():
    from tikz_draw.tikz_read import split_comment

    assert split_comment(r"\node at (1,2) {50\,\%};") == (r"\node at (1,2) {50\,\%};", "")
    assert split_comment(r"a \\% b") == (r"a \\", "% b")
    assert split_comment(r"\draw (0,0) -- (1,1);" + "\t% note") == (r"\draw (0,0) -- (1,1);", "\t% note")
