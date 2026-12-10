"""Free text offers points to pin lines to (user, 2026-12-10: "The tikz text does not offer any pin points"): its
node's corners, the middles of its sides and its center, written as the named node's anchors so the line meets the
text where TikZ sets it."""
from __future__ import annotations

import pytest

from tikz_draw import spots
from tikz_draw.model import Arrow, Drawing, Spot, TextNote, Unknown
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from tikz_draw.overlay import DrawOverlay  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import SLIDE, Context, Host, drag, page, px, qapp as qapp  # noqa: E402,F401


def test_a_named_text_note_is_written_with_its_corners_and_read_back():
    note = TextNote(60, 40, "Revenue rises", name="tds1")
    line = write_line(note)
    assert line == ("\\node[align=center] (tds1) at (60,40) {Revenue rises} (tds1.north west) coordinate (tds1-a)"
                    " (tds1.south east) coordinate (tds1-b);")
    assert read_line(line) == note
    plain = TextNote(60, 40, "Revenue rises")
    assert write_line(plain) == "\\node[align=center] at (60,40) {Revenue rises};" and read_line(write_line(plain)) == plain


def test_hand_written_named_nodes_stay_as_written():
    for line in ("\\node[align=center] (tds1) at (60,40) {Revenue};",          # a name without its points
                 "\\node[align=center] (label) at (60,40) {Revenue};"):        # a name of its own
        assert isinstance(read_line(line), Unknown), line


def test_a_text_note_offers_its_nodes_corners_middles_and_center():
    note = TextNote(60, 40, "Revenue rises")
    assert spots.codes(note) == spots.BOX_CODES
    assert spots.codes(TextNote(60, 40, "Revenue rises", rotate=30)) == spots.TURNED_CODES
    left, top, right, bottom = note.box
    assert spots.spot_point(note, "m", "b") == pytest.approx((60, bottom))
    assert spots.spot_point(note, "a", "a") == pytest.approx((left, top))


def test_tidy_keeps_a_text_notes_name_while_a_line_is_pinned_to_it():
    note, line = TextNote(60, 40, "Revenue", name="tds1"), Arrow(60, 90, 0, 0, pin2=Spot("tds1", "m", "b"))
    tidy = spots.tidy(Drawing((line, note)))
    assert [type(s).__name__ for s in tidy.items] == ["TextNote", "Arrow"]       # the text before the line
    assert tidy.items[0].name == "tds1"
    assert spots.tidy(Drawing((note,))).items[0].name is None                   # nothing pinned: no name


def test_a_line_end_dragged_near_a_text_point_is_pinned_to_it(qapp):
    host = Host(with_drawing(SLIDE, Drawing((Arrow(60, 90, 100, 90), TextNote(60, 40, "Revenue rises")))))
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    try:
        bottom = TextNote(60, 40, "Revenue rises").box[3]
        widget.selected = 0
        drag(widget, px(60, 90), px(60.5, bottom + 0.5))        # the start near the text's bottom middle
        items = drawing_of(host.text).items
        assert [type(s).__name__ for s in items] == ["TextNote", "Arrow"]
        assert items[0].name == "tds1" and items[1].pin1 == Spot("tds1", "m", "b")
        assert "(tds1) at (60,40) {Revenue rises} (tds1.north west) coordinate (tds1-a)" in host.text
        widget.selected = 0
        drag(widget, px(60, 40), px(70, 50))                     # the text moves: the line's start follows
        shown = widget.resolved(drawing_of(host.text).items[1])
        assert (shown.x1, shown.y1) == pytest.approx((70, bottom + 10))
    finally:
        widget.close()
        widget.deleteLater()
