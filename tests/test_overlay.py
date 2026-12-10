# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The overlay with a stand-in host and context (no SlideMage needed): drawing, clicking, selecting, moving,
resizing, nudging, deleting, restyling, and a page that cannot be drawn on."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tikz_draw.model import Ellipse, Rect, Style, TextNote  # noqa: E402
from tikz_draw.overlay import DrawOverlay, paint_color  # noqa: E402
from tikz_draw.source_block import drawing_of  # noqa: E402

SLIDE = "\\setSlideVersion{1-0-0}\n\\begin{standardframe}{T}\n\tText.\n\\end{standardframe}\n"
PAGE_PT = (160 / 25.4 * 72, 90 / 25.4 * 72)
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class Button(QtWidgets.QToolButton):
    def __init__(self, icon, tip):
        super().__init__()
        self.setText(icon)
        self.setToolTip(tip)

    def set_active(self, on):
        self.active = on


NEW = Style(thickness="line width=1pt")      # what a new shape gets

class Host:
    def __init__(self, text):
        self.text, self.messages, self.edits = text, [], 0

    def theme(self):
        return SimpleNamespace(surface="#ffffff", line="#cccccc", text="#1e1e1e", text_2="#555555", text_3="#888888", selection="#0078d7",
                               radius_sm=4, radius_md=6, space_2xs=2, space_xs=4, font_small=12)

    def IconButton(self, icon, tip, faint=False):
        return Button(icon, tip)

    def icon(self, name, color, px=16):
        return QIcon()

    def slide_text(self, path):
        return self.text

    def edit_slide_text(self, path, change):
        after = change(self.text)
        if after != self.text:
            self.text, self.edits = after, self.edits + 1
        return self.text

    def show_message(self, text, error=False):
        self.messages.append(text)


class Context:
    def __init__(self, page):
        self._page, self.callbacks, self.closed = page, [], False

    def page(self):
        return self._page

    def page_rect(self):
        return (0.0, 0.0, 800.0, 450.0)      # 5 px per mm

    def on_page_changed(self, callback):
        self.callbacks.append(callback)
        return lambda: None

    def close(self):
        self.closed = True


def page(editable=True, rendered=None, step=None, colors=None, steps=None):
    return SimpleNamespace(slide=Path("slides/abc-EN-T-current.tex"), editable=editable,
                           reason="" if editable else "A pinned version cannot be drawn on.", size_pt=PAGE_PT,
                           rendered_text=rendered, step=step, colors=colors or {}, steps=steps)


@pytest.fixture
def overlay(qapp):
    host = Host(SLIDE)
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    yield widget, host
    widget.close()
    widget.deleteLater()


def px(x_mm, y_mm):
    return QPoint(round(x_mm * 5), round(y_mm * 5))


def drag(widget, start, end, modifier=Qt.KeyboardModifier.NoModifier):
    QTest.mousePress(widget, LEFT, modifier, start)
    QTest.mouseMove(widget, end)
    QTest.mouseRelease(widget, LEFT, modifier, end)


def test_drawing_a_rectangle_writes_it_into_the_slide(overlay):
    widget, host = overlay
    widget.set_tool("rect")
    drag(widget, px(20, 30), px(60.2, 50.1))          # snapped to 0.5 mm
    assert "\t\t\\draw[line width=1pt] (20,30) rectangle (60,50);" in host.text and host.edits == 1
    assert drawing_of(host.text).items == (Rect(20, 30, 60, 50, NEW),) and widget.selected == 0


def test_a_click_makes_a_default_shape_and_shift_a_circle(overlay):
    widget, host = overlay
    widget.set_tool("ellipse")
    QTest.mouseClick(widget, LEFT, Qt.KeyboardModifier.NoModifier, px(20, 20))
    assert drawing_of(host.text).items == (Ellipse(35, 27.5, 15, 7.5, NEW),)
    drag(widget, px(100, 20), px(120, 30), Qt.KeyboardModifier.ShiftModifier)
    assert drawing_of(host.text).items[1] == Ellipse(110, 30, 10, 10, NEW)


def test_select_move_resize_nudge_restyle_and_delete(overlay):
    widget, host = overlay
    widget.set_tool("rect")
    drag(widget, px(20, 30), px(60, 50))
    widget.set_tool("select")
    drag(widget, px(20, 35), px(25, 35))              # the left edge, away from its handle: move 5 mm right
    assert drawing_of(host.text).items == (Rect(25, 30, 65, 50, NEW),) and widget.selected == 0
    drag(widget, px(65, 50), px(75, 55))              # the south-east handle
    assert drawing_of(host.text).items == (Rect(25, 30, 75, 55, NEW),)
    QTest.keyClick(widget, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
    assert drawing_of(host.text).items == (Rect(20, 30, 70, 55, NEW),)
    widget.set_thickness("very thick")
    widget.set_color("black")
    assert [b.text() for b in widget.step_buttons] == ["1"]        # a one-page render: one step
    widget.more_step_button.click()                                  # show it only from a new step 2 on
    assert "\\deckrevealfinal[2]{\\draw[black, very thick] (20,30) rectangle (70,55);}" in host.text
    widget.set_color("3366CC", custom=True)
    assert "\\definecolor{tdraw-3366CC}{HTML}{3366CC}" in host.text and "[tdraw-3366CC, very thick]" in host.text
    QTest.keyClick(widget, Qt.Key.Key_Delete)
    assert host.text == SLIDE                          # the last shape gone: the block is gone too
    assert widget.selected is None


def test_new_shapes_take_the_last_style_and_keys_pick_tools(overlay):
    widget, host = overlay
    widget.set_thickness("thin")
    QTest.keyClick(widget, Qt.Key.Key_L)
    assert widget.tool == "line"
    drag(widget, px(10, 10), px(30, 10))
    assert "\\draw[thin] (10,10) -- (30,10);" in host.text


def test_a_page_that_cannot_be_drawn_on_takes_no_input(qapp):
    host = Host(SLIDE)
    widget = DrawOverlay(host, Context(page(editable=False)))
    widget.resize(800, 450)
    widget.show()
    widget.set_tool("rect")
    drag(widget, px(20, 30), px(60, 50))
    assert host.text == SLIDE and host.edits == 0
    assert widget.reason.text() == "A pinned version cannot be drawn on." and not widget.tool_buttons["rect"].isEnabled()
    widget.close()


def test_what_the_image_shows_is_not_painted_again(qapp):
    host = Host(SLIDE)
    widget = DrawOverlay(host, Context(page()))
    widget.set_tool("rect")
    widget.resize(800, 450)
    drag(widget, px(20, 30), px(60, 50))
    shape = widget.drawing.items[0]
    assert not widget._shown_by_image(shape)          # not rendered yet: a ghost
    widget._page_changed(page(rendered=host.text))
    assert widget._shown_by_image(widget.drawing.items[0])
    assert widget._shown_by_image(Rect(20, 30, 60, 50, NEW)) and not widget._shown_by_image(Rect(20, 30, 60, 50))
    widget.close()


def checked(menu):
    return [action.text() for action in menu.actions() if action.isChecked()]


def test_the_color_menu_offers_the_deck_colors_and_ticks_the_current_one(qapp):
    deck = {"c_text": "#111111", "c_canvas": "#ffffff", "c_primary_highlight": "#ffd500", "c_secondary_green": "#00aa00"}
    host = Host(SLIDE)
    widget = DrawOverlay(host, Context(page(colors=deck)))
    labels = [action.text() for action in widget.color_menu().actions()]
    assert labels[:5] == ["Red", "Black", "Text", "Primary highlight", "Secondary green"] and "Canvas" not in labels
    assert checked(widget.color_menu()) == ["Red"]
    widget.set_color("c_primary_highlight")
    assert checked(widget.color_menu()) == ["Primary highlight"]
    assert paint_color("c_primary_highlight", widget.drawing, "#000000", widget.page).name() == "#ffd500"
    assert paint_color("c_primary_highlight", widget.drawing, "#000000", page()).name() == "#0066cc"   # SlideMage 1.2
    widget.close()


def test_the_width_menu_shows_points_ticks_the_current_and_takes_any_number(overlay, monkeypatch):
    widget, host = overlay
    assert [a.text() for a in widget.width_menu().actions() if a.text()] == ["0 pt", "0.5 pt", "1 pt", "1.5 pt", "2 pt", "Other…"]
    assert checked(widget.width_menu()) == ["1 pt"]
    monkeypatch.setattr(QtWidgets.QInputDialog, "getDouble", staticmethod(lambda *a, **k: (2.5, True)))
    widget._other_width()
    assert widget.style.thickness == "line width=2.5pt" and checked(widget.width_menu()) == ["2.5 pt"]
    widget.set_tool("rect")
    drag(widget, px(20, 30), px(60, 50))
    assert "\\draw[line width=2.5pt] (20,30) rectangle (60,50);" in host.text
    assert widget.close_button.text() == "close"


def test_step_buttons_show_and_hide_the_shape_per_step(qapp):
    host = Host(SLIDE)
    widget = DrawOverlay(host, Context(page(step=2, steps=4)))
    widget.resize(800, 450)
    widget.show()

    def line():
        return next(text.strip() for text in host.text.split("\n") if "rectangle" in text)

    def click(*steps):
        for k in steps:
            widget.step_buttons[k - 1].click()

    try:
        assert widget.steps_box.isHidden()                          # nothing selected
        widget.set_tool("rect")
        drag(widget, px(20, 30), px(60, 50))
        widget.set_tool("select")
        drag(widget, px(20, 35), px(20, 35))                        # select it
        assert [b.isChecked() for b in widget.step_buttons] == [True] * 4 and widget.step_buttons[1].font().bold()
        click(1)                                                    # hidden on step 1: from step 2 on
        assert line() == "\\deckrevealfinal[2]{\\draw[line width=1pt] (20,30) rectangle (60,50);}"
        click(4)                                                    # hidden on the last step: instructor only
        assert line() == "\\deckonly<2-3>[instructor]{\\draw[line width=1pt] (20,30) rectangle (60,50);}"
        click(4, 2, 1)                                              # steps 1, 3 and 4
        assert line() == "\\deckrevealfinal[1,3]{\\draw[line width=1pt] (20,30) rectangle (60,50);}"
        assert [b.isChecked() for b in widget.step_buttons] == [True, False, True, True]
        click(1, 3)
        assert line() == "\\deckrevealfinal[4]{\\draw[line width=1pt] (20,30) rectangle (60,50);}"
        click(4)                                                    # the only step left cannot be hidden
        assert line() == "\\deckrevealfinal[4]{\\draw[line width=1pt] (20,30) rectangle (60,50);}"
        assert widget.step_buttons[3].isChecked()
        click(1, 2, 3)
        assert line() == "\\draw[line width=1pt] (20,30) rectangle (60,50);"     # every step: no wrapper
    finally:
        widget.close()
        widget.deleteLater()


def test_a_shape_stays_selected_while_the_preview_shows_no_page_between_renders(overlay):
    """After a change of tip, thickness or fill the Preview may show no page until the new render is in: the shape
    stays selected for further changes (user, 2026-12-06); another slide drops the selection."""
    widget, host = overlay
    widget.set_tool("rect")
    drag(widget, px(20, 30), px(60, 50))
    widget.set_tool("select")
    widget.selected = 0
    widget.set_thickness("line width=1.5pt")
    widget._page_changed(None)
    assert widget.selected_shape() is None
    widget._page_changed(page())
    assert widget.selected == 0 and widget.selected_shape().style.thickness == "line width=1.5pt"
    widget.set_fill("black")
    widget._page_changed(None)
    other = page()
    other.slide = Path("slides/xyz-EN-Other-current.tex")
    widget._page_changed(other)
    assert widget.selected is None


def test_a_text_on_the_slide_leaves_line_ends_draggable(qapp):
    """A text note has no name, which pinning an end to other shapes once assumed (user, 2026-12-10: with a text on
    the slide, a line's ends could be gripped but not dragged)."""
    host = Host(SLIDE)
    widget = DrawOverlay(host, Context(page()))
    widget.resize(800, 450)
    widget.show()
    widget.set_tool("line")
    drag(widget, px(30, 50), px(100, 50))
    widget.commit(lambda d: d.adding(TextNote(110, 20, "a")), lambda d: len(d.items) - 1)
    widget.set_tool("select")
    drag(widget, px(60, 50), px(60, 50))            # select the line
    drag(widget, px(100, 50), px(130, 70))          # its end, then its start
    drag(widget, px(30, 50), px(20, 40))
    assert "(20,40) -- (130,70)" in host.text
    widget.set_tool("line")
    drag(widget, px(20, 80), px(60, 80))            # and a new line, pinned to the first one's end
    widget.set_tool("select")
    drag(widget, px(40, 80), px(40, 80))
    drag(widget, px(60, 80), px(130, 70))
    assert "(tds1-b)" in host.text
    widget.close()
    widget.deleteLater()


def test_another_slide_drops_a_drag_in_progress(overlay):
    """No line follows the pointer onto the next slide when a drag was never finished (user, 2026-12-10)."""
    widget, _ = overlay
    widget.set_tool("line")
    QTest.mousePress(widget, LEFT, Qt.KeyboardModifier.NoModifier, px(30, 50))
    QTest.mouseMove(widget, px(100, 50))
    assert widget.preview is not None
    other = page()
    other.slide = Path("other-current.tex")
    widget._page_changed(other)
    assert widget.drag is None and widget.preview is None
