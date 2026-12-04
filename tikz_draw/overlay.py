# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The preview tool's widget: it lies over the page (Host.add_preview_tool), draws the shapes, and turns mouse and keys
into changes of the slide's TikZ block, one Source-view undo step per finished gesture (Host.edit_slide_text).

What it paints: a shape the rendered page already shows as it is (the same shape in the drawing of the text the page
was rendered from) is left to the image; every other shape, a new one or one moved since, is a ghost, an outline in
its own colour, until the next render shows it. Shapes of a later reveal step than the page shows are faint. The
selected shape gets its handles.
"""
from __future__ import annotations

import math
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QColorDialog, QFrame, QHBoxLayout, QLabel, QMenu, QSpinBox, QToolButton, QVBoxLayout,
                               QWidget)

from . import geometry as g
from .model import DEFAULT_COLOR, DEFAULT_THICKNESS, THICKNESSES, Arrow, Drawing, Ellipse, Rect, Reveal, Style
from .source_block import BlockError, drawing_of, with_drawing
from .tikz_write import with_custom_color

# The palette's colours (decision 9): SlideMage's marker red, black, the text colour and the accent blue, by the names
# SlideMage_setup.tex defines, with their colours for painting.
PALETTE = (("c_custom_red", "#cc0000", "Red"), ("black", "#000000", "Black"), ("c_text", "#1e1e1e", "Text colour"),
           ("c_primary_highlight", "#0066cc", "Accent blue"))
KNOWN = {name: rgb for name, rgb, _ in PALETTE}
WIDTH_PT = {"thin": 0.4, "thick": 0.8, "very thick": 1.2, "ultra thick": 1.6}
TOOLS = (("select", "near_me", "Select (V)", Qt.Key.Key_V), ("rect", "crop_square", "Rectangle (R)", Qt.Key.Key_R),
         ("ellipse", "radio_button_unchecked", "Ellipse (E)", Qt.Key.Key_E),
         ("arrow", "arrow_right_alt", "Arrow (A)", Qt.Key.Key_A))
KINDS = {"rect": Rect, "ellipse": Ellipse, "arrow": Arrow}
HIT_PX = 6          # how near the pointer must be to an outline or a handle, in pixels
HANDLE_PX = 7       # a handle's side
CLICK_MM = 1.0      # a drag shorter than this is a click: a shape of the default size
DEFAULT_SIZE = (30.0, 15.0)
ARROW_LENGTH = 20.0


def paint_color(name: str | None, drawing: Drawing, fallback: str) -> QColor:
    """The colour to paint a shape of colour `name` (None: the default) in."""
    name = name or DEFAULT_COLOR
    rgb = KNOWN.get(name) or dict(drawing.colors).get(name)
    if rgb:
        return QColor(rgb if rgb.startswith("#") else "#" + rgb)
    color = QColor(name)        # plain names TikZ shares with SVG: red, blue, ...
    return color if color.isValid() else QColor(fallback)


def new_shape(kind: type, x1: float, y1: float, x2: float, y2: float, style: Style):
    """The shape a drag from (x1, y1) to (x2, y2) makes (mm)."""
    if kind is Ellipse:
        return Ellipse((x1 + x2) / 2, (y1 + y2) / 2, abs(x2 - x1) / 2, abs(y2 - y1) / 2, style)
    shape = kind(x1, y1, x2, y2, style)
    return Rect(*shape.box, style) if kind is Rect else shape


def default_shape(kind: type, x: float, y: float, style: Style):
    """The shape a click at (x, y) makes: 30 x 15 mm from there, an arrow 20 mm long to the right."""
    if kind is Arrow:
        return Arrow(x, y, x + ARROW_LENGTH, y, style)
    return new_shape(kind, x, y, x + DEFAULT_SIZE[0], y + DEFAULT_SIZE[1], style)


class DrawOverlay(QWidget):
    """The widget build(context) returns. `host` is the plugin's Host."""

    def __init__(self, host, context) -> None:
        super().__init__()
        self.host, self.context = host, context
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.page = None
        self.drawing = Drawing()
        self.rendered: Drawing | None = None
        self.error = ""
        self.tool = "select"
        self.selected: int | None = None
        self.drag: tuple | None = None          # (what, ...) while the mouse button is down
        self.preview = None                     # (index or None, shape) while dragging
        self.style = Style()                    # the colour and thickness new shapes get
        self._build_palette()
        self._stop = context.on_page_changed(self._page_changed)
        self._page_changed(context.page())

    # -- the palette -----------------------------------------------------------------------------------------------

    def _build_palette(self) -> None:
        theme = self.host.theme()
        self.palette_box = box = QFrame(self)
        box.setObjectName("tikzDrawPalette")
        box.setStyleSheet(f"QFrame#tikzDrawPalette {{ background: {theme.surface}; border: 1px solid {theme.line};"
                          f" border-radius: {theme.radius_md}px; }}")
        outer = QVBoxLayout(box)
        outer.setContentsMargins(theme.space_xs, theme.space_xs, theme.space_xs, theme.space_xs)
        outer.setSpacing(theme.space_2xs)
        row = QHBoxLayout()
        row.setSpacing(theme.space_2xs)
        self.tool_buttons = {}
        for key, icon, tip, _ in TOOLS:
            button = self.host.IconButton(icon, tip)
            button.clicked.connect(lambda _=False, key=key: self.set_tool(key))
            row.addWidget(button)
            self.tool_buttons[key] = button
        self.color_button = self.host.IconButton("palette", "Colour")
        self.color_button.clicked.connect(self._color_menu)
        self.width_button = self.host.IconButton("line_weight", "Thickness")
        self.width_button.clicked.connect(self._width_menu)
        self.step = QSpinBox()
        self.step.setRange(0, 99)
        self.step.setSpecialValueText("All steps")
        self.step.setToolTip("Reveal step: the shape appears from this step on")
        self.step.valueChanged.connect(self._step_changed)
        self.delete_button = self.host.IconButton("delete", "Delete (Del)")
        self.delete_button.clicked.connect(self.delete_selected)
        done = self.host.IconButton("check", "Done (Esc)")
        done.clicked.connect(self.context.close)
        for widget in (self.color_button, self.width_button, self.step, self.delete_button, done):
            row.addWidget(widget)
        outer.addLayout(row)
        self.reason = QLabel()
        self.reason.setWordWrap(True)
        self.reason.setStyleSheet(f"color: {theme.text_2}; font-size: {theme.font_small}px;")
        self.reason.hide()
        outer.addWidget(self.reason)
        self._sync_palette()

    def _sync_palette(self) -> None:
        editable = self.editable()
        for key, button in self.tool_buttons.items():
            button.setEnabled(editable)
            if hasattr(button, "set_active"):
                button.set_active(key == self.tool)
        selected = self.selected_shape()
        for widget in (self.color_button, self.width_button):
            widget.setEnabled(editable)
        self.delete_button.setEnabled(editable and selected is not None)
        self.step.blockSignals(True)
        self.step.setEnabled(editable and selected is not None)
        self.step.setValue(selected.reveal.step if selected is not None and selected.reveal else 0)
        self.step.blockSignals(False)
        message = self.error or (self.page.reason if self.page is not None and not self.page.editable else "")
        if self.page is None and not message:
            message = "Waiting for the slide's preview."
        self.reason.setText(message)
        self.reason.setVisible(bool(message))
        self.palette_box.adjustSize()
        self._place_palette()

    def _place_palette(self) -> None:
        x, y, _, _ = self.context.page_rect()
        self.palette_box.move(int(x) + 8, max(0, int(y) - self.palette_box.height() - 4) if y > 40 else int(y) + 8)
        self.palette_box.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_palette()

    def _color_menu(self) -> None:
        menu = QMenu(self)
        for name, rgb, label in PALETTE:
            menu.addAction(self.host.icon("circle", rgb), label, lambda name=name: self.set_color(name))
        for name, rgb in self.drawing.colors:
            menu.addAction(self.host.icon("circle", "#" + rgb), name, lambda name=name: self.set_color(name))
        menu.addSeparator()
        menu.addAction("Custom…", self._custom_color)
        menu.exec(self.color_button.mapToGlobal(self.color_button.rect().bottomLeft()))

    def _custom_color(self) -> None:
        color = QColorDialog.getColor(parent=self, title="Shape colour")
        if color.isValid():
            self.set_color(color.name()[1:].upper(), custom=True)

    def _width_menu(self) -> None:
        menu = QMenu(self)
        for thickness in THICKNESSES:
            menu.addAction(thickness, lambda thickness=thickness: self.set_thickness(thickness))
        menu.exec(self.width_button.mapToGlobal(self.width_button.rect().bottomLeft()))

    # -- state -----------------------------------------------------------------------------------------------------

    def editable(self) -> bool:
        return self.page is not None and self.page.editable and not self.error

    def selected_shape(self):
        if self.selected is None or self.selected >= len(self.drawing.items):
            return None
        shape = self.drawing.items[self.selected]
        return shape if isinstance(shape, (Rect, Ellipse, Arrow)) else None

    def page_map(self) -> g.PageMap | None:
        if self.page is None:
            return None
        rect = self.context.page_rect()
        return g.PageMap(rect, self.page.size_pt) if rect[2] > 0 and rect[3] > 0 else None

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        if tool != "select":
            self.selected = None
        self._sync_palette()
        self.update()

    def _page_changed(self, page) -> None:
        if page is None or self.page is None or page.slide != self.page.slide:
            self.selected = None
        self.page = page
        self.reload()

    def reload(self) -> None:
        """Read the slide's drawing again (it may have been typed in the Source view) and what the page shows."""
        self.error = ""
        self.drawing, self.rendered = Drawing(), None
        if self.page is not None:
            try:
                self.drawing = drawing_of(self.host.slide_text(self.page.slide))
            except BlockError as exc:
                self.error = str(exc)
            except (OSError, ValueError) as exc:
                self.error = f"Cannot read the slide: {exc}"
            if self.page.rendered_text is not None:
                try:
                    self.rendered = drawing_of(self.page.rendered_text)
                except BlockError:
                    self.rendered = None
        if self.selected is not None and self.selected_shape() is None:
            self.selected = None
        self._sync_palette()
        self.update()

    # -- changing the slide ----------------------------------------------------------------------------------------

    def commit(self, change, select=None) -> bool:
        """Apply `change(drawing) -> drawing` to the slide's drawing as one edit; `select(drawing)` picks the shape to
        select afterwards. A refusal is shown, nothing changes."""
        if not self.editable():
            return False
        try:
            text = self.host.edit_slide_text(self.page.slide, lambda text: with_drawing(text, change(drawing_of(text))))
            self.drawing = drawing_of(text)
        except Exception as exc:        # a refused edit (frozen, protected, stale file, block changed by hand)
            self.host.show_message(str(exc) or type(exc).__name__, error=True)
            self.reload()
            return False
        if select is not None:
            self.selected = select(self.drawing)
        self._sync_palette()
        self.update()
        return True

    def _restyle(self, change) -> None:
        index = self.selected
        if index is not None and self.selected_shape() is not None:
            self.commit(lambda d: d.with_item(index, change(d.items[index])) if index < len(d.items) else d,
                        lambda d: index)

    def set_color(self, name: str, custom: bool = False) -> None:
        if custom:
            rgb = name
            name = with_custom_color(Drawing(), rgb)[1]
        color = None if name == DEFAULT_COLOR else name
        self.style = replace(self.style, color=color)
        index = self.selected
        if index is None or self.selected_shape() is None:
            return

        def change(drawing):
            if custom:
                drawing = with_custom_color(drawing, rgb)[0]
            if index >= len(drawing.items):
                return drawing
            shape = drawing.items[index]
            return drawing.with_item(index, replace(shape, style=replace(shape.style, color=color)))
        self.commit(change, lambda d: index)

    def set_thickness(self, thickness: str) -> None:
        value = None if thickness == DEFAULT_THICKNESS else thickness
        self.style = replace(self.style, thickness=value)
        self._restyle(lambda shape: replace(shape, style=replace(shape.style, thickness=value)))

    def _step_changed(self, step: int) -> None:
        def change(shape):
            if step == 0:
                return replace(shape, reveal=None)
            macro = shape.reveal.macro if shape.reveal is not None else "deckrevealfinal"
            return replace(shape, reveal=Reveal(step, macro))
        self._restyle(change)

    def delete_selected(self) -> None:
        index = self.selected
        if index is not None and self.selected_shape() is not None:
            self.selected = None
            self.commit(lambda d: d.without(index) if index < len(d.items) else d)

    def nudge(self, dx: float, dy: float) -> None:
        index = self.selected
        if index is not None and self.selected_shape() is not None:
            self.commit(lambda d: d.with_item(index, g.moved(d.items[index], dx, dy)) if index < len(d.items) else d,
                        lambda d: index)

    # -- mouse and keys --------------------------------------------------------------------------------------------

    def _mm(self, event) -> tuple[float, float] | None:
        page = self.page_map()
        if page is None:
            return None
        point = event.position()
        return page.to_mm(point.x(), point.y())

    def mousePressEvent(self, event) -> None:
        point = self._mm(event)
        if not self.editable() or point is None or event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        self.setFocus()
        self.reload()
        if not self.editable():
            return
        tolerance = HIT_PX / self.page_map().px_per_mm
        x, y = point
        if self.tool == "select":
            shape = self.selected_shape()
            handle = g.handle_at(shape, x, y, tolerance) if shape is not None else None
            if handle is not None:
                self.drag = ("handle", self.selected, handle, shape)
            else:
                visible = self.drawing.visible_at(self.page.step if self.page else None)
                index = g.topmost(visible, x, y, tolerance)
                self.selected = index
                self.drag = ("move", index, (x, y), self.drawing.items[index]) if index is not None else None
            self._sync_palette()
        else:
            self.drag = ("create", KINDS[self.tool], (x, y))
        self.update()

    def _dragged(self, event):
        """The shape the drag makes so far: (index or None, shape)."""
        point = self._mm(event)
        if self.drag is None or point is None:
            return None
        x, y = point
        free = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        what = self.drag[0]
        if what == "create":
            kind, (x1, y1) = self.drag[1], self.drag[2]
            if shift:
                x, y = g.constrained(x1, y1, x, y, kind)
            shape = new_shape(kind, x1, y1, x, y, self.style)
            return None, shape if free else g.snapped(shape)
        if what == "handle":
            index, handle, shape = self.drag[1:]
            if shift and isinstance(shape, Arrow):
                fixed = (shape.x2, shape.y2) if handle == "start" else (shape.x1, shape.y1)
                x, y = g.constrained(fixed[0], fixed[1], x, y, Arrow)
            moved = g.drag_handle(shape, handle, x, y)
            return index, moved if free else g.snapped(moved)
        index, (x0, y0), shape = self.drag[1:]
        dx, dy = x - x0, y - y0
        if not free:
            dx, dy = g.snap(dx), g.snap(dy)
        return index, g.moved(shape, dx, dy)

    def mouseMoveEvent(self, event) -> None:
        if self.drag is not None:
            self.preview = self._dragged(event)
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self.drag is None or event.button() != Qt.MouseButton.LeftButton:
            return
        result, drag = self._dragged(event), self.drag
        self.drag = self.preview = None
        if result is None:
            self.update()
            return
        index, shape = result
        if drag[0] == "create":
            x1, y1 = drag[2]
            point = self._mm(event)
            if point is None or math.hypot(point[0] - x1, point[1] - y1) < CLICK_MM:
                shape = g.snapped(default_shape(drag[1], x1, y1, self.style))
            self.commit(lambda d: d.adding(shape), lambda d: len(d.items) - 1)
        elif shape != self.drawing.items[index]:
            original = drag[-1]
            self.commit(lambda d: d.with_item(index, shape) if index < len(d.items) and d.items[index] == original
                        else d, lambda d: index)
        self.update()

    def keyPressEvent(self, event) -> None:
        key, mods = event.key(), event.modifiers()
        for tool, _, _, shortcut in TOOLS:
            if key == shortcut and not mods & ~Qt.KeyboardModifier.ShiftModifier:
                self.set_tool(tool)
                return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected()
            return
        steps = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if key in steps and self.selected is not None:
            size = 5.0 if mods & Qt.KeyboardModifier.ShiftModifier else 1.0
            self.nudge(steps[key][0] * size, steps[key][1] * size)
            return
        super().keyPressEvent(event)

    # -- painting --------------------------------------------------------------------------------------------------

    def _shown_by_image(self, shape) -> bool:
        return self.rendered is not None and any(shape == item for item in self.rendered.items)

    def paintEvent(self, event) -> None:
        page = self.page_map()
        if page is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        step = self.page.step
        dragged = self.preview[0] if self.preview is not None else None
        for index, shape in self.drawing.shapes:
            if index == dragged:
                continue
            later = step is not None and shape.reveal is not None and shape.reveal.step > step
            if self._shown_by_image(shape) and not later:
                continue
            self._paint_shape(painter, page, shape, 70 if later else 200)
        if self.preview is not None:
            self._paint_shape(painter, page, self.preview[1], 230)
        shape = self.preview[1] if self.preview is not None and self.preview[0] == self.selected else self.selected_shape()
        if shape is not None and self.tool == "select":
            self._paint_handles(painter, page, shape)
        painter.end()

    def _paint_shape(self, painter: QPainter, page: g.PageMap, shape, alpha: int) -> None:
        theme = self.host.theme()
        color = paint_color(shape.style.color, self.drawing, theme.text)
        color.setAlpha(alpha)
        width_pt = WIDTH_PT.get(shape.style.thickness or DEFAULT_THICKNESS, 0.8)
        pen = QPen(color, max(1.0, width_pt * page.rect[2] / page.size_pt[0]))
        if any(opt in ("dashed", "densely dashed", "loosely dashed") for opt in shape.style.extra):
            pen.setStyle(Qt.PenStyle.DashLine)
        elif any(opt in ("dotted", "densely dotted", "loosely dotted") for opt in shape.style.extra):
            pen.setStyle(Qt.PenStyle.DotLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if isinstance(shape, Arrow):
            start, end = QPointF(*page.to_px(shape.x1, shape.y1)), QPointF(*page.to_px(shape.x2, shape.y2))
            painter.drawLine(start, end)
            self._paint_tip(painter, start, end, pen.widthF(), color)
            return
        left, top, right, bottom = shape.box
        x1, y1 = page.to_px(left, top)
        x2, y2 = page.to_px(right, bottom)
        rect = QRectF(x1, y1, x2 - x1, y2 - y1)
        if isinstance(shape, Ellipse):
            painter.drawEllipse(rect)
        else:
            painter.drawRect(rect)

    @staticmethod
    def _paint_tip(painter: QPainter, start: QPointF, end: QPointF, width: float, color: QColor) -> None:
        dx, dy = end.x() - start.x(), end.y() - start.y()
        length = math.hypot(dx, dy)
        if length == 0:
            return
        ux, uy = dx / length, dy / length
        size = max(6.0, width * 4)
        back = QPointF(end.x() - ux * size, end.y() - uy * size)
        tip = QPolygonF([end, QPointF(back.x() - uy * size / 2, back.y() + ux * size / 2),
                         QPointF(back.x() + uy * size / 2, back.y() - ux * size / 2)])
        path = QPainterPath()
        path.addPolygon(tip)
        path.closeSubpath()
        painter.fillPath(path, color)

    def _paint_handles(self, painter: QPainter, page: g.PageMap, shape) -> None:
        theme = self.host.theme()
        painter.setPen(QPen(QColor(theme.selection), 1))
        painter.setBrush(QColor(theme.surface))
        for hx, hy in g.handles(shape).values():
            x, y = page.to_px(hx, hy)
            painter.drawRect(QRectF(x - HANDLE_PX / 2, y - HANDLE_PX / 2, HANDLE_PX, HANDLE_PX))

    def closeEvent(self, event) -> None:
        self._stop()
        super().closeEvent(event)
