# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The step buttons tell shown from hidden steps at a glance, and copy, cut and paste of the selected shape (keys and
the right-click menu)."""
from __future__ import annotations

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tikz_draw.model import Arrow, Drawing, Rect, Reveal, Style  # noqa: E402
from tikz_draw.overlay import DrawOverlay, pasted, read_clipboard  # noqa: E402
from tikz_draw.source_block import drawing_of, with_drawing  # noqa: E402
from test_overlay import SLIDE, Context, Host, page, qapp as qapp  # noqa: E402,F401

CTRL = Qt.KeyboardModifier.ControlModifier
BLUE = "tdraw-3366CC"


@pytest.fixture
def two_steps(qapp):
    """A rectangle hidden on step 1 and shown on step 2, and a blue line, on a slide whose page shows step 1."""
    drawing = Drawing((Rect(10, 10, 30, 20, reveal=Reveal(2)), Arrow(40, 40, 60, 40, Style(BLUE), end="Kite")),
                      colors=((BLUE, "3366CC"),))
    host = Host(with_drawing(SLIDE, drawing))
    widget = DrawOverlay(host, Context(page(step=1, steps=2)))
    widget.resize(800, 450)
    widget.show()
    yield widget, host
    widget.close()
    widget.deleteLater()


def test_shown_and_hidden_steps_look_different(two_steps):
    widget, _ = two_steps
    widget.selected = 0
    widget._sync_palette()
    hidden, shown = widget.step_buttons
    assert not hidden.isChecked() and shown.isChecked()
    assert "dashed" in hidden.styleSheet() and "line-through" in hidden.styleSheet()
    assert "#0078d7" in shown.styleSheet() and "dashed" not in shown.styleSheet()
    assert "bold" in hidden.styleSheet() and "bold" not in shown.styleSheet()     # step 1 is on show
    assert "hidden" in hidden.toolTip() and "shown" in shown.toolTip()


def test_copy_and_paste_on_the_same_slide_moves_the_copy_aside(two_steps):
    widget, host = two_steps
    widget.selected = 1
    widget.setFocus()
    QTest.keyClick(widget, Qt.Key.Key_C, CTRL)
    text = QGuiApplication.clipboard().text()
    assert text == ("\\definecolor{tdraw-3366CC}{HTML}{3366CC}\n"
                    "\\draw[-{Kite}, tdraw-3366CC] (40,40) -- (60,40);")
    QTest.keyClick(widget, Qt.Key.Key_V, CTRL)
    items = drawing_of(host.text).items
    assert items[2] == Arrow(45, 45, 65, 45, Style(BLUE), end="Kite") and widget.selected == 2
    QTest.keyClick(widget, Qt.Key.Key_V, CTRL)
    assert drawing_of(host.text).items[3] == Arrow(50, 50, 70, 50, Style(BLUE), end="Kite")


def test_cut_removes_and_paste_on_another_slide_drops_the_reveal(two_steps):
    widget, host = two_steps
    widget.selected = 0
    widget.setFocus()
    QTest.keyClick(widget, Qt.Key.Key_X, CTRL)
    assert [type(s).__name__ for _, s in drawing_of(host.text).shapes] == ["Arrow"] and widget.selected is None
    QTest.keyClick(widget, Qt.Key.Key_V, CTRL)                  # back in place, with its steps
    assert drawing_of(host.text).items[1] == Rect(10, 10, 30, 20, reveal=Reveal(2))
    other = Host(SLIDE)
    other_page = page()
    other_page.slide = other_page.slide.with_name("other.tex")
    elsewhere = DrawOverlay(other, Context(other_page))
    elsewhere.resize(800, 450)
    elsewhere.paste()
    assert drawing_of(other.text).items == (Rect(10, 10, 30, 20),)
    elsewhere.close()


class LockedClipboard:
    """A clipboard another program holds open: it refuses new text and keeps what it had (Qt only logs a warning)."""

    def __init__(self, held=""):
        self.held = held

    def setText(self, text):        # noqa: N802 (Qt's name)
        pass

    def text(self):
        return self.held


@pytest.fixture
def locked(monkeypatch):
    clipboard = LockedClipboard("words from another program")
    monkeypatch.setattr("tikz_draw.overlay.QGuiApplication.clipboard", staticmethod(lambda: clipboard))
    return clipboard


def test_cut_keeps_the_shape_when_the_clipboard_is_locked(two_steps, locked, monkeypatch):
    widget, host = two_steps
    before, earlier = host.text, ("earlier copy", None)
    monkeypatch.setattr(DrawOverlay, "copied", earlier)
    widget.selected = 0
    widget.setFocus()
    QTest.keyClick(widget, Qt.Key.Key_X, CTRL)
    assert host.text == before and widget.selected == 0 and DrawOverlay.copied == earlier
    assert host.messages == ["The clipboard is in use by another program: nothing was cut. Try again in a moment."]


def test_a_failed_copy_returns_false_and_keeps_the_last_copy(two_steps, locked, monkeypatch):
    widget, host = two_steps
    earlier = ("earlier copy", None)
    monkeypatch.setattr(DrawOverlay, "copied", earlier)
    widget.selected = 1
    assert widget.copy_selected() is False and DrawOverlay.copied == earlier
    assert host.messages == ["The clipboard is in use by another program: nothing was copied. Try again in a moment."]


def test_a_locked_clipboard_that_already_holds_the_shape_still_counts_as_copied(two_steps, locked):
    """Readback is the check: when the clipboard already holds exactly these lines, a cut loses nothing."""
    widget, host = two_steps
    widget.selected = 1
    locked.held = ("\\definecolor{tdraw-3366CC}{HTML}{3366CC}\n"
                   "\\draw[-{Kite}, tdraw-3366CC] (40,40) -- (60,40);")
    widget.cut_selected()
    assert [type(s).__name__ for _, s in drawing_of(host.text).shapes] == ["Rect"] and host.messages == []
    assert DrawOverlay.copied[0] == locked.held


def test_a_good_copy_is_never_reported_as_failed(two_steps):
    """On the real platform clipboard (offscreen in the tests), where ownsClipboard() is False even after a good copy."""
    widget, host = two_steps
    widget.selected = 0
    assert widget.copy_selected() and host.messages == []
    widget.cut_selected()
    assert [type(s).__name__ for _, s in drawing_of(host.text).shapes] == ["Arrow"] and host.messages == []


def test_the_custom_color_comes_along_and_text_without_shapes_pastes_nothing(qapp):
    shapes, colors = read_clipboard("\\definecolor{tdraw-3366CC}{HTML}{3366cc}\n% note\n"
                                    "\\draw[tdraw-3366CC] (0,0) rectangle (5,5);\n\\node at (1,1) {A};")
    assert shapes == [Rect(0, 0, 5, 5, Style(BLUE))] and colors == [(BLUE, "3366CC")]
    assert pasted(Drawing(), shapes, colors, False).colors == ((BLUE, "3366CC"),)
    host = Host(SLIDE)
    widget = DrawOverlay(host, Context(page()))
    QGuiApplication.clipboard().setText("just words")
    widget.paste()
    assert host.text == SLIDE and host.messages == ["The clipboard holds no shape to paste."]
    widget.close()


def test_the_right_click_menu_selects_and_offers_the_clipboard(two_steps):
    widget, _ = two_steps
    widget.selected = 1
    labels = [a.text() for a in widget.context_menu().actions() if a.text()]
    assert labels[:4] == ["Cut", "Copy", "Paste", "Delete"] and "Bring to front" in labels
    widget.selected = None
    actions = {a.text(): a.isEnabled() for a in widget.context_menu().actions() if a.text()}
    assert actions == {"Cut": False, "Copy": False, "Paste": True, "Delete": False}


def test_the_step_row_fits_in_the_palette_the_first_time_a_shape_is_selected(two_steps):
    """The palette grows by the step row at once, which sits above the tools (user, 2026-12-09: on opening, the row
    overlapped the tools until the next change)."""
    widget, _ = two_steps
    widget.selected = 0
    widget._sync_palette()
    box, steps = widget.palette_box, widget.steps_box
    assert steps.isVisible() and steps.height() > 0
    assert box.height() >= box.sizeHint().height()
    tools_top = min(b.geometry().top() for b in widget.tool_buttons.values())
    assert steps.geometry().bottom() < tools_top                 # above the tools (user, 2026-12-09)
