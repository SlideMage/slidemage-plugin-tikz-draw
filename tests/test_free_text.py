# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Free text (user, 2026-12-07): the Text tool puts text on its own on the slide, written as
"\\node[align=center] at (x,y) {Text};"; read back, picked, moved, restyled, emptied away."""
from __future__ import annotations

import pytest

from tikz_draw import geometry as g, spots
from tikz_draw.model import Reveal, Style, TextNote, Unknown
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line


@pytest.mark.parametrize("note, line", [
    (TextNote(40, 30, "Hello"), "\\node[align=center] at (40,30) {Hello};"),
    (TextNote(40, 30, "two \\\\ \\textbf{lines}", Style("black"), text_size="small", text_spread=1.5),
     "\\node[black, align=center, font=\\small\\linespread{1.5}\\selectfont] at (40,30) {two \\\\ \\textbf{lines}};"),
    (TextNote(12.5, 7, "later", reveal=Reveal(2)), "\\deckrevealfinal[2]{\\node[align=center] at (12.5,7) {later};}"),
])
def test_notes_are_written_and_read_back(note, line):
    assert write_line(note) == line
    assert read_line(line) == note


def test_other_nodes_are_kept_as_written():
    for line in ("\\node at (1,2) {x};", "\\node[draw, align=center] at (1,2) {x};",
                 "\\node[align=center] (n) at (1,2) {x};", "\\node[align=center] at (1,2) {x}};"):
        assert isinstance(read_line(line), Unknown), line
    with pytest.raises(ValueError):
        TextNote(0, 0, "  ")


def test_a_note_is_picked_moved_and_snapped_has_no_handles_and_offers_points():
    note = TextNote(40, 30, "Hello world")
    left, top, right, bottom = note.box
    assert left < 40 < right and top < 30 < bottom
    assert g.hit(note, 40, 30, 0.5) == "edge" and g.hit(note, 40, 40, 0.5) is None
    assert g.handles(note) == {} and spots.codes(note) == spots.BOX_CODES        # points since 2026-12-10
    assert g.moved(note, 1, 2) == TextNote(41, 32, "Hello world")
    assert g.snapped(TextNote(40.2, 30.3, "x")) == TextNote(40, 30.5, "x")
    assert len(TextNote(0, 0, "a \\\\ b").box) == 4 and TextNote(0, 0, "a \\\\ b").box[3] > note.box[3] - 30


# -- in the overlay -----------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tikz_draw.model import Drawing, Rect  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from tikz_draw.text_dialog import TextDialog  # noqa: E402
from test_overlay import drag, overlay as overlay, px, qapp as qapp  # noqa: E402,F401


def answer(monkeypatch, text, size=None, seen=None):
    def run(dialog):
        if seen is not None:
            seen.update(title=dialog.windowTitle(), wrap=dialog.wrap.isVisibleTo(dialog),
                        place=dialog.place.isVisibleTo(dialog))
        dialog.edit.setPlainText(text)
        if size is not None:
            dialog.size.setCurrentIndex(dialog.size.findData(size))
        return QtWidgets.QDialog.DialogCode.Accepted
    monkeypatch.setattr(TextDialog, "exec", run)


def test_the_text_tool_asks_for_the_text_and_puts_it_where_clicked(overlay, monkeypatch):
    widget, host = overlay
    seen = {}
    answer(monkeypatch, "Costs\nrise", "small", seen)
    QTest.keyClick(widget, Qt.Key.Key_T)
    assert widget.tool == "text"
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(40.2, 30.1))
    assert seen == {"title": "Text", "wrap": False, "place": False}
    assert "\\node[align=center, font=\\small] at (40,30) {Costs \\\\ rise};" in host.text
    assert widget.tool == "select" and widget.selected == 0
    widget._sync_palette()
    assert widget.text_button.isVisibleTo(widget) and not widget.width_button.isVisibleTo(widget)
    assert not widget.dash_button.isVisibleTo(widget) and not widget.tip_button.isVisibleTo(widget)
    widget.grab()                                   # paints it and its frame


def test_typing_nothing_adds_nothing(overlay, monkeypatch):
    widget, host = overlay
    answer(monkeypatch, "  ")
    widget.set_tool("text")
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(40, 30))
    assert "\\node" not in host.text


@pytest.fixture
def noted(qapp):
    from tikz_draw.overlay import DrawOverlay
    from test_overlay import SLIDE, Context, Host, page
    host = Host(with_drawing(SLIDE, Drawing((Rect(20, 20, 60, 40), TextNote(40, 30, "Hello")))))
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    yield widget, host
    widget.close()
    widget.deleteLater()


def test_a_note_in_a_box_is_picked_first_moved_recolored_and_emptied_away(noted, monkeypatch):
    widget, host = noted
    drag(widget, px(40, 30), px(45, 35))
    assert widget.selected == 1
    assert drawing_of(host.text).items[1] == TextNote(45, 35, "Hello")
    widget.set_color("black")
    assert drawing_of(host.text).items[1] == TextNote(45, 35, "Hello", Style("black"))
    menu = widget.context_menu()
    titles = [a.menu().title() if a.menu() else a.text() for a in menu.actions() if not a.isSeparator()]
    assert {"Color", "Text…", "Text size", "Line spacing"} <= set(titles)
    assert not {"Thickness", "Line style", "Text color", "Wrap text at the shape's width"} & set(titles)
    widget.set_text_style(size="large")
    assert drawing_of(host.text).items[1].text_size == "large"
    answer(monkeypatch, "")
    QTest.mouseDClick(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(45, 35))
    assert drawing_of(host.text).items == (Rect(20, 20, 60, 40),)
