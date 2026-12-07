# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The dialog for a shape's text: the text (Ctrl+B bold, Ctrl+I italic), its color, size and line spacing, and
whether it wraps at the shape's width."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QPlainTextEdit, QVBoxLayout)

from .model import LABEL_SIDE_LABELS, LINE_SPREADS, TEXT_SIZES

CUSTOM = "__custom__"


class TextDialog(QDialog):
    """`colors`: the color menu's (name, "#rrggbb", label); `icon(rgb)`: a swatch. After exec, values() is (text as
    typed, color: None for the outline's, a name, or ("custom", "RRGGBB"), size: None or a TEXT_SIZES name, wrap,
    spread: None or a line spacing factor). `side`: for a line's label, its LABEL_SIDES value; the dialog then asks
    where the label sits instead of whether it wraps, and side() gives the choice."""

    def __init__(self, parent, text: str, colors: list, icon, color: str | None, size: str | None, wrap: bool | None,
                 spread: float | None = None, side: str | None = None) -> None:
        """`wrap` None: text on its own (a text note), which neither wraps nor has a place."""
        super().__init__(parent)
        self.setWindowTitle("Text" if wrap is None else "Text in the shape" if side is None else "Text on the line")
        self._note = wrap is None
        wrap = bool(wrap)
        self._icon = icon
        layout = QVBoxLayout(self)
        self.edit = QPlainTextEdit(text)
        self.edit.setTabChangesFocus(True)
        layout.addWidget(self.edit)
        hint = QLabel("One line per line. LaTeX works ($x^2$); Ctrl+B bold, Ctrl+I italic.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        form = QFormLayout()
        self.color = QComboBox()
        self.color.addItem("The drawing's own" if self._note else "Like the outline" if side is None
                           else "Like the line", None)
        for name, rgb, label in colors:
            self.color.addItem(icon(rgb), label, name)
            self.color.setItemData(self.color.count() - 1, name, Qt.ItemDataRole.ToolTipRole)
        if color is not None and self.color.findData(color) < 0:
            self.color.addItem(color, color)          # a color written by hand: kept
        self.color.addItem("Custom…", CUSTOM)
        self.color.setCurrentIndex(max(0, self.color.findData(color)))
        self._last = self.color.currentIndex()
        self.color.activated.connect(self._color_picked)
        form.addRow("Color", self.color)
        self.size = QComboBox()
        self.size.addItem("The slide's size", None)
        for name, label, _ in TEXT_SIZES:
            self.size.addItem(label, name)
            self.size.setItemData(self.size.count() - 1, f"\\{name}", Qt.ItemDataRole.ToolTipRole)
        self.size.setCurrentIndex(max(0, self.size.findData(size)))
        form.addRow("Size", self.size)
        self.spread = QComboBox()
        self.spread.addItem("Normal", None)
        for factor, label in LINE_SPREADS:
            self.spread.addItem(label, factor)
        if spread is not None and self.spread.findData(spread) < 0:
            self.spread.addItem(f"{spread:g}", spread)     # a spacing written by hand: kept
        self.spread.setCurrentIndex(max(0, self.spread.findData(spread)))
        self.spread.setToolTip("How far apart the lines are (\\linespread)")
        form.addRow("Line spacing", self.spread)
        self.wrap = QCheckBox("Wrap lines at the shape's width")
        self.wrap.setToolTip("Off: the text breaks only where you start a new line")
        self.wrap.setChecked(wrap)
        self.place = QComboBox()
        for key, label in LABEL_SIDE_LABELS.items():
            self.place.addItem(label, key)
        self.place.setCurrentIndex(max(0, self.place.findData(side)))
        self.place.setToolTip("Beside the line: left of its direction, above a line drawn left to right")
        if self._note:              # text on its own breaks only at its line breaks
            pass
        elif side is None:
            form.addRow("", self.wrap)
        else:                       # a label never wraps: where it sits instead
            self.wrap.setChecked(False)
            form.addRow("Place", self.place)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.edit.installEventFilter(self)          # Ctrl+B and Ctrl+I in the text
        self.resize(420, 300)
        self.edit.setFocus()

    def eventFilter(self, watched, event) -> bool:
        if watched is self.edit and event.type() == QEvent.Type.KeyPress \
                and event.modifiers() == Qt.KeyboardModifier.ControlModifier \
                and event.key() in (Qt.Key.Key_B, Qt.Key.Key_I):
            self.wrap_selection("textbf" if event.key() == Qt.Key.Key_B else "textit")
            return True
        return super().eventFilter(watched, event)

    def wrap_selection(self, command: str) -> None:
        """Put the selection in \\command{...}; without one, insert \\command{} with the cursor between the braces."""
        cursor = self.edit.textCursor()
        selected = cursor.selectedText().replace(" ", "\n")
        cursor.insertText(f"\\{command}{{{selected}}}")
        if not selected:
            cursor.movePosition(cursor.MoveOperation.Left)
        self.edit.setTextCursor(cursor)

    def _color_picked(self, index: int) -> None:
        if self.color.itemData(index) != CUSTOM:
            self._last = index
            return
        picked = QColorDialog.getColor(parent=self, title="Text color")
        if not picked.isValid():
            self.color.setCurrentIndex(self._last)
            return
        rgb = picked.name()[1:].upper()
        self.color.insertItem(index, self._icon("#" + rgb), f"Custom #{rgb}", ("custom", rgb))
        self.color.setCurrentIndex(index)
        self._last = index

    def side(self) -> str:
        """Where a line's label sits (LABEL_SIDES)."""
        return self.place.currentData()

    def values(self) -> tuple:
        return (self.edit.toPlainText(), self.color.currentData(), self.size.currentData(), self.wrap.isChecked(),
                self.spread.currentData())
