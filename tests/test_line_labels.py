# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Labels on lines (user, 2026-12-07): a line's text written as a node halfway along it, turned to its slope, above
it, below it or on the line; read back, set from the text dialog and the right-click menu, painted."""
from __future__ import annotations

import pytest

from tikz_draw.model import Arrow, Pin, Spot, Style, Unknown
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import write_line


@pytest.mark.parametrize("arrow, line", [
    (Arrow(10, 20, 40, 20, text="+12 \\%"), "\\draw (10,20) -- node[midway, sloped, above, align=center] {+12 \\%} (40,20);"),
    (Arrow(10, 20, 40, 20, text="a", label="below"),
     "\\draw (10,20) -- node[midway, sloped, below, align=center] {a} (40,20);"),
    (Arrow(10, 20, 40, 20, text="a", label="on", text_color="black", text_size="small"),
     "\\draw (10,20) -- node[midway, sloped, fill=c_canvas, align=center, text=black, font=\\small] {a} (40,20);"),
    (Arrow(10, 20, 40, 20, Style("black"), end="Stealth", bend=30, text="two \\\\ \\textbf{lines}", text_spread=1.5),
     "\\draw[-{Stealth}, black] (10,20) to[bend left=30] node[midway, sloped, above, align=center, "
     "font=\\linespread{1.5}\\selectfont] {two \\\\ \\textbf{lines}} (40,20);"),
    (Arrow(0, 0, 40, 20, pin1=Pin("tdw1", "south"), pin2=Spot("tds1", "b", "b"), text="x", name="tds2"),
     "\\draw (tdw1.south) coordinate (tds2-a) -- node[midway, sloped, above, align=center] {x} (tds1-b) coordinate (tds2-b);"),
])
def test_labels_are_written_and_read_back(arrow, line):
    assert write_line(arrow) == line
    assert read_line(line) == arrow


def test_the_label_counts_in_equality_only_with_text():
    assert Arrow(0, 0, 1, 1, text="a") != Arrow(0, 0, 1, 1, text="a", label="on")
    assert Arrow(0, 0, 1, 1, label="on") == Arrow(0, 0, 1, 1)
    with pytest.raises(ValueError):
        Arrow(0, 0, 1, 1, label="left")


def test_other_nodes_on_a_line_are_kept_as_written():
    for line in ("\\draw (0,0) -- node[above] {x} (10,0);", "\\draw (0,0) -- node[midway, auto] {x} (10,0);",
                 "\\draw (0,0) -- node[midway, auto, align=center] {x}} (10,0);"):
        assert isinstance(read_line(line), Unknown), line
        assert write_line(read_line(line)) == line


# -- in the overlay -----------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tikz_draw.model import Drawing  # noqa: E402
from tikz_draw.overlay import DrawOverlay  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from tikz_draw.text_dialog import TextDialog  # noqa: E402
from test_overlay import SLIDE, Context, Host, page, px, qapp as qapp  # noqa: E402,F401


@pytest.fixture
def line(qapp):
    host = Host(with_drawing(SLIDE, Drawing((Arrow(60, 40, 90, 40),))))
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    widget.selected = 0
    widget._sync_palette()
    yield widget, host
    widget.close()
    widget.deleteLater()


def test_a_double_click_on_a_line_edits_its_label_with_a_place_instead_of_wrapping(line, monkeypatch):
    widget, host = line
    assert widget.text_button.isVisible()
    seen = {}

    def run(dialog):
        seen["title"], seen["wrap shown"] = dialog.windowTitle(), dialog.wrap.isVisibleTo(dialog)
        dialog.edit.setPlainText("costs\nrise")
        dialog.place.setCurrentIndex(dialog.place.findData("below"))
        return QtWidgets.QDialog.DialogCode.Accepted
    monkeypatch.setattr(TextDialog, "exec", run)
    QTest.mouseDClick(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(75, 40))
    assert seen == {"title": "Text on the line", "wrap shown": False}
    assert "\\draw (60,40) -- node[midway, sloped, below, align=center] {costs \\\\ rise} (90,40);" in host.text


def test_the_right_click_menu_sets_the_label_place(line):
    widget, host = line
    widget.set_text("Label")
    menu = widget.context_menu()
    titles = [a.menu().title() if a.menu() else a.text() for a in menu.actions() if not a.isSeparator()]
    assert {"Text…", "Text color", "Text size", "Line spacing", "Label place"} <= set(titles)
    assert "Wrap text at the shape's width" not in titles
    places = widget.label_side_menu()
    assert [a.isChecked() for a in places.actions()] == [True, False, False]
    places.actions()[2].trigger()
    assert drawing_of(host.text).items[0] == Arrow(60, 40, 90, 40, text="Label", label="on")
    widget.set_text_style(wrap=True)                 # ignored for a line
    assert drawing_of(host.text).items[0].text_wrap is False


def test_the_label_is_painted_beside_the_line_on_the_chosen_side(line):
    widget, host = line
    widget.set_text("Label")
    page_map = widget.page_map()
    font = widget.font()
    font.setPixelSize(12)
    shape = drawing_of(host.text).items[0]
    above, angle, _, _ = widget.label_box(page_map, shape, font)
    assert angle == 0
    below, _, _, _ = widget.label_box(page_map, Arrow(60, 40, 90, 40, text="Label", label="below"), font)
    on, _, _, _ = widget.label_box(page_map, Arrow(60, 40, 90, 40, text="Label", label="on"), font)
    y = page_map.to_px(75, 40)[1]
    assert above.bottom() < y < below.top()
    assert on.top() < y < on.bottom()
    assert above.center().x() == pytest.approx(page_map.to_px(75, 40)[0])
    widget.grab()                                   # paints it
