"""Slides with pauses (user, 2026-12-10, slide hes: \\conditionalpause[instructor] steps; the drawing at the frame's
end showed only on the last step, misplaced before it, so its lines had been moved into pictures by hand where the
plugin could not edit them): the block starts with \\onslide<1->, and a word after pauses shows from their step."""
from __future__ import annotations

from tikz_draw import pins
from tikz_draw.model import Arrow, Drawing, Reveal
from tikz_draw.source_block import drawing_of, with_drawing

PAUSED = ("\\setSlideVersion{1-0-0}\n\\begin{standardframe}{T}\n\t\\begin{itemize}\n\t\t\\item One\n"
          "\t\t\\conditionalpause[instructor]\n\t\t\\item Two\n\t\t\\pause\n\t\t\\item Three\n"
          "\t\\end{itemize}\n\\end{standardframe}\n")
PLAIN = "\\setSlideVersion{1-0-0}\n\\begin{standardframe}{T}\n\tText.\n\\end{standardframe}\n"


def test_a_block_after_pauses_is_on_every_step_and_reads_back():
    drawing = Drawing((Arrow(20, 60, 60, 60), Arrow(20, 70, 60, 70, reveal=Reveal(2))))
    text = with_drawing(PAUSED, drawing)
    lines = text.split("\n")
    comment = next(k for k, line in enumerate(lines) if "% TikZ drawing" in line)
    assert lines[comment + 1].strip().startswith("\\onslide<1->")
    assert drawing_of(text) == drawing
    assert with_drawing(text, drawing) == text                         # written once
    assert with_drawing(text, Drawing()) == PAUSED                     # and gone with the block


def test_a_block_without_pauses_has_no_onslide():
    text = with_drawing(PLAIN, Drawing((Arrow(20, 60, 60, 60),)))
    assert "\\onslide" not in text
    commented = PLAIN.replace("Text.", "Text. % \\pause later")
    assert "\\onslide" not in with_drawing(commented, Drawing((Arrow(20, 60, 60, 60),)))


def test_a_block_gets_its_onslide_once_a_pause_is_added_and_loses_it_when_they_go():
    drawing = Drawing((Arrow(20, 60, 60, 60),))
    plain = with_drawing(PLAIN, drawing)
    paused = plain.replace("Text.", "Text.\n\t\\pause\n\tMore.")
    assert "\\onslide<1->" in with_drawing(paused, drawing)
    back = with_drawing(paused, drawing).replace("\t\\pause\n", "")
    assert "\\onslide" not in with_drawing(back, drawing)


def test_a_word_after_pauses_shows_from_their_step():
    assert pins.first_step(PAUSED, PAUSED.index("One")) is None
    assert pins.first_step(PAUSED, PAUSED.index("Two")) == 2
    assert pins.first_step(PAUSED, PAUSED.index("Three")) == 3
    commented = PAUSED.replace("\t\t\\pause\n", "\t\t% \\pause\n")
    assert pins.first_step(commented, commented.index("Three")) == 2
