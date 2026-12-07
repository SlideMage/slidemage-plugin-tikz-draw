# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Text inside rectangles, ellipses and block arrows, and dashed and dotted lines (user, 2026-12-06): written, read,
set from the palette, painted."""
from __future__ import annotations

import pytest

from tikz_draw.model import DASHES, Arrow, BlockArrow, Ellipse, Pin, Rect, Style, Unknown, dash_pattern
from tikz_draw.tikz_read import read_line
from tikz_draw.tikz_write import tex_to_text, text_to_tex, write_line


@pytest.mark.parametrize("dash", DASHES)
def test_each_dash_is_written_and_read(dash):
    rect = Rect(0, 0, 10, 5, Style("black", "line width=1pt", dash=dash))
    line = write_line(rect)
    assert line == f"\\draw[black, line width=1pt, {dash}] (0,0) rectangle (10,5);"
    assert read_line(line) == rect
    arrow = Arrow(0, 0, 10, 0, Style(dash=dash), end="Stealth")
    assert read_line(write_line(arrow)) == arrow


def test_dash_patterns_follow_tikz():
    assert dash_pattern(None, 1.0) is None
    assert dash_pattern("dashed", 1.0) == [3.0, 3.0] and dash_pattern("loosely dashed", 2.0) == [1.5, 3.0]
    assert dash_pattern("dotted", 1.0) == [1.0, 2.0]            # a dot as long as the line is wide
    with pytest.raises(ValueError):
        Style(dash="wiggly")


def test_typed_text_becomes_latex_and_back():
    assert text_to_tex("Costs 50 %\n  & more #1 ") == "Costs 50 \\% \\\\ \\& more \\#1"
    assert text_to_tex("already \\% escaped, $x^2$") == "already \\% escaped, $x^2$"
    assert tex_to_text("Costs 50 \\% \\\\ \\& more") == "Costs 50 %\n& more"
    assert text_to_tex("  ") == ""


@pytest.mark.parametrize("shape, tail", [
    (Rect(20, 30, 60, 50, text="Hello"), "($(20,30)!0.5!(60,50)$) node[align=center, text width=36mm] {Hello}"),
    (Ellipse(50, 50, 10, 6, text="E"), "($(40,44)!0.5!(60,56)$) node[align=center, text width=10mm] {E}"),
    (BlockArrow(10, 20, 50, 20, text="go"), "($(10,20)!0.5!(50,20)$) node[align=center, text width=28mm] {go}"),
    (Rect(0, 0, 4, 4, Style(fill="black", fill_opacity=0.5), text="t"),
     "node[align=center, text width=5mm, text opacity=1] {t}"),
    (Rect(20, 30, 60, 50, side_pins=(None, Pin("tdw1", "south"), None, None), text="x"),
     "(60,50) let \\p1 = (20,0 |- tdw1.south), \\p2 = (60,50) in ($(\\p1)!0.5!(\\p2)$) "
     "node[align=center, text width={max(5mm,abs(\\x2-\\x1)-4mm)}] {x}"),        # TikZ works out the width
    (Rect(20, 30, 60, 50, side_pins=(None, Pin("tdw1", "south"), None, None), text="x", text_wrap=False),
     "(60,50) ($(20,0 |- tdw1.south)!0.5!(60,50)$) node[align=center] {x}"),     # not wrapped: read back so
    (Ellipse(50, 50, 10, 6, side_pins=(Pin("tdw1", "west"), None, None, None), text="e"),
     "($(\\p1)!0.5!(\\p2)$) node[align=center, text width={max(5mm,0.7*abs(\\x2-\\x1)-4mm)}] {e}"),
    (Ellipse(50, 50, 10, 6, side_pins=(Pin("tdw1", "west"), None, None, None), text="e", text_wrap=False),
     "($(\\p1)!0.5!(\\p2)$) node[align=center] {e}"),
    (Rect(0, 0, 10, 10, text="s", text_size="Large", text_spread=1.5),
     "node[align=center, text width=6mm, font=\\Large\\linespread{1.5}\\selectfont] {s}"),
    (BlockArrow(10, 20, 50, 20, pin2=Pin("tdw1"), text="go {\\bf x}", text_spread=0.8),
     "($(\\p1)!0.5!(\\p2)$) node[align=center, text width={max(5mm,veclen(\\x2-\\x1,\\y2-\\y1)-\\n2-4mm)}, "
     "font=\\linespread{0.8}\\selectfont] {go {\\bf x}}"),
])
def test_text_is_written_as_a_node_in_the_middle_and_read_back(shape, tail):
    line = write_line(shape)
    assert line.endswith(tail + ";")
    assert read_line(line) == shape and read_line(line).text == shape.text


def test_other_nodes_are_kept_as_written():
    for line in ("\\draw (0,0) rectangle (1,1) node {hand};", "\\draw (0,0) -- (1,1) ($(0,0)!0.5!(1,1)$) node[align=center] {x};",
                 "\\draw (0,0) rectangle (4,4) ($(0,0)!0.5!(4,4)$) node[align=center, text width=9mm] {t};"):
        assert read_line(line) == Unknown(line), line


# -- in the overlay -----------------------------------------------------------------------------------------------

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tikz_draw.model import Drawing  # noqa: E402
from tikz_draw.overlay import DrawOverlay  # noqa: E402
from tikz_draw.text_dialog import TextDialog  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import SLIDE, Context, Host, drag, page, px, qapp as qapp  # noqa: E402,F401


@pytest.fixture
def drawn(qapp):
    text = with_drawing(SLIDE, Drawing((Rect(10, 10, 50, 30), Arrow(60, 40, 90, 40))))
    host = Host(text)
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    yield widget, host
    widget.close()
    widget.deleteLater()


def test_the_line_style_menu_sets_the_selected_shape_and_new_ones(drawn):
    widget, host = drawn
    widget.selected = 1
    menu = widget.dash_menu()
    assert menu.toolTipsVisible()
    assert [a.text() for a in menu.actions()] == ["Solid", "Dashed", "Densely dashed", "Loosely dashed", "Dotted",
                                                  "Densely dotted", "Loosely dotted"]
    assert [a.text() for a in menu.actions() if a.isChecked()] == ["Solid"]
    next(a for a in menu.actions() if a.text() == "Densely dotted").trigger()
    assert "\\draw[densely dotted] (60,40) -- (90,40);" in host.text and widget.selected == 1
    assert [a.text() for a in widget.dash_menu().actions() if a.isChecked()] == ["Densely dotted"]
    widget.selected = None
    widget.set_tool("rect")
    drag(widget, px(20, 60), px(40, 70))
    assert "\\draw[line width=1pt, densely dotted] (20,60) rectangle (40,70);" in host.text
    widget.grab()                                   # dashed outlines and lines paint


def test_text_in_a_shape_from_the_button_or_a_double_click(drawn, monkeypatch):
    widget, host = drawn
    widget.selected = 1
    widget._sync_palette()
    assert widget.text_button.isVisibleTo(widget)                  # a line takes a label (2026-12-07)
    widget.selected = 0
    widget._sync_palette()
    assert widget.text_button.isVisibleTo(widget)
    asked = []

    def answer(dialog):
        asked.append(dialog.values())
        dialog.edit.setPlainText("Costs 50 %\nand more")
        return QtWidgets.QDialog.DialogCode.Accepted
    monkeypatch.setattr(TextDialog, "exec", answer)
    widget.text_button.click()
    assert "($(10,10)!0.5!(50,30)$) node[align=center, text width=36mm] {Costs 50 \\% \\\\ and more};" in host.text
    assert widget.selected == 0
    QTest.mouseDClick(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(30, 10))
    assert [a[0] for a in asked] == ["", "Costs 50 %\nand more"]  # the double-click shows the text as typed
    assert asked[1][1:] == (None, None, True, None)     # the outline's color, the slide's size, wrapped, normal spacing
    widget.grab()                                                   # the text paints until the render shows it
    drag(widget, px(50, 30), px(70, 40))                            # resized: the text wraps at the new width
    assert "text width=56mm" in host.text
    assert not widget.set_text("a } b") and "a } b" not in host.text and host.messages
    assert widget.set_text("") and "node[" not in host.text         # empty: no text


def test_the_text_dialog_sets_color_size_and_wrapping_and_ctrl_b_ctrl_i_format(drawn, monkeypatch):
    widget, host = drawn
    widget.selected = 0

    def answer(dialog):
        dialog.edit.setPlainText("Plain")
        cursor = dialog.edit.textCursor()
        cursor.select(cursor.SelectionType.WordUnderCursor)
        dialog.edit.setTextCursor(cursor)
        QTest.keyClick(dialog.edit, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)     # the selection in bold
        dialog.edit.moveCursor(dialog.edit.textCursor().MoveOperation.End)
        dialog.edit.insertPlainText(" ")
        QTest.keyClick(dialog.edit, Qt.Key.Key_I, Qt.KeyboardModifier.ControlModifier)     # no selection: \textit{|}
        dialog.edit.insertPlainText("it")
        dialog.color.setCurrentIndex(dialog.color.findData("black"))
        dialog.size.setCurrentIndex(dialog.size.findData("small"))
        dialog.wrap.setChecked(False)
        dialog.spread.setCurrentIndex(dialog.spread.findData(1.5))
        return QtWidgets.QDialog.DialogCode.Accepted
    monkeypatch.setattr(TextDialog, "exec", answer)
    widget.edit_text()
    assert ("node[align=center, text=black, font=\\small\\linespread{1.5}\\selectfont] {\\textbf{Plain} \\textit{it}};"
            in host.text)
    assert widget.selected == 0
    widget.grab()                                   # colored, sized, unwrapped text paints


def test_a_custom_text_color_from_the_dialog(drawn, monkeypatch):
    widget, host = drawn
    widget.selected = 0
    monkeypatch.setattr(QtWidgets.QColorDialog, "getColor", lambda *a, **k: QColor("#3366cc"))

    def answer(dialog):
        dialog.edit.setPlainText("Blue")
        custom = dialog.color.findData("__custom__")
        dialog.color.setCurrentIndex(custom)
        dialog._color_picked(custom)
        return QtWidgets.QDialog.DialogCode.Accepted
    monkeypatch.setattr(TextDialog, "exec", answer)
    widget.edit_text()
    assert "\\definecolor{tdraw-3366CC}{HTML}{3366CC}" in host.text and "text=tdraw-3366CC] {Blue}" in host.text


def test_the_context_menu_offers_what_the_shape_can_carry(drawn):
    widget, host = drawn

    def titles(menu):
        return [a.menu().title() if a.menu() else a.text() for a in menu.actions() if not a.isSeparator()]
    widget.selected = 1                             # the line
    labels = titles(widget.context_menu())
    assert {"Line color", "Thickness", "Line style", "Arrow tips"} <= set(labels)
    assert not {"Fill and transparency", "Corner rounding"} & set(labels) and "Text…" in labels    # a line: a label
    widget.selected = 0                             # the rectangle, no text yet
    labels = titles(widget.context_menu())
    assert {"Line color", "Thickness", "Line style", "Fill and transparency", "Corner rounding", "Text…"} <= set(labels)
    assert "Arrow tips" not in labels and "Text color" not in labels
    menu = widget.context_menu()
    style = next(a.menu() for a in menu.actions() if a.menu() and a.menu().title() == "Line style")
    next(a for a in style.actions() if a.text() == "Dashed").trigger()
    assert "\\draw[dashed] (10,10) rectangle (50,30);" in host.text and widget.selected == 0
    widget.set_text("Hi")
    menu = widget.context_menu()
    assert {"Text color", "Text size", "Line spacing", "Wrap text at the shape's width"} <= set(titles(menu))
    spacing = next(a.menu() for a in menu.actions() if a.menu() and a.menu().title() == "Line spacing")
    assert [a.text() for a in spacing.actions() if a.isChecked()] == ["Normal"]
    next(a for a in spacing.actions() if a.text().startswith("Double")).trigger()
    assert "font=\\linespread{2}\\selectfont] {Hi};" in host.text
    spacing = next(a.menu() for a in widget.context_menu().actions() if a.menu() and a.menu().title() == "Line spacing")
    next(a for a in spacing.actions() if a.text() == "Normal").trigger()
    sizes = next(a.menu() for a in menu.actions() if a.menu() and a.menu().title() == "Text size")
    next(a for a in sizes.actions() if a.text() == "Large").trigger()
    colors = next(a.menu() for a in widget.context_menu().actions() if a.menu() and a.menu().title() == "Text color")
    assert [a.text() for a in colors.actions() if a.isChecked()] == ["Like the outline"]
    next(a for a in colors.actions() if a.toolTip().startswith("black ")).trigger()
    next(a for a in widget.context_menu().actions() if a.text() == "Wrap text at the shape's width").trigger()
    assert "node[align=center, text=black, font=\\large] {Hi};" in host.text


def test_a_pinned_shape_keeps_its_wrap_setting_and_the_menu_shows_it(qapp, monkeypatch):
    """The user's ellipse with a side on a node (jt8, 2026-12-06): wrapping turned off in the dialog stays off, and
    the context menu's tick follows it."""
    line = ("\\draw[line width=1pt] let \\p1 = (tdw1.south), \\p2 = (113.5,78) in ($(\\p1)!0.5!(\\p2)$) ellipse "
            "[x radius={abs(\\x2-\\x1)/2}, y radius={abs(\\y2-\\y1)/2}] ($(\\p1)!0.5!(\\p2)$) "
            "node[align=center, font=\\Large] {A test};")
    assert read_line(line).text_wrap is False
    shape = Ellipse(90, 60, 20, 10, side_pins=(None, Pin("tdw1", "south"), None, None), text="A test",
                    text_size="Large")
    widget = DrawOverlay(Host(with_drawing(SLIDE, Drawing((shape,)))), Context(page()))
    host = widget.host
    widget.resize(800, 450)
    widget.selected = 0

    def wrap_tick():
        return next(a for a in widget.context_menu().actions() if a.text() == "Wrap text at the shape's width")
    assert wrap_tick().isChecked() and "text width={max(5mm,0.7*abs(\\x2-\\x1)-4mm)}" in host.text

    def answer(dialog):
        assert dialog.wrap.isChecked()
        dialog.wrap.setChecked(False)
        return QtWidgets.QDialog.DialogCode.Accepted
    monkeypatch.setattr(TextDialog, "exec", answer)
    widget.edit_text()
    assert "node[align=center, font=\\Large] {A test};" in host.text and not wrap_tick().isChecked()
    wrap_tick().trigger()
    assert "text width={max(" in host.text and wrap_tick().isChecked()
    widget.grab()
    widget.deleteLater()
