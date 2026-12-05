# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The preview tool's widget: it lies over the page (Host.add_preview_tool), draws the shapes, and turns mouse and keys
into changes of the slide's TikZ block, one Source-view undo step per finished gesture (Host.edit_slide_text).

What it paints: a shape the rendered page already shows as it is (the same shape in the drawing of the text the page
was rendered from) is left to the image; every other shape, a new one or one moved since, is a ghost, an outline in
its own colour, until the next render shows it. Shapes hidden on the reveal step the page shows are faint. The
selected shape gets its handles.
"""
from __future__ import annotations

import math
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QColorDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMenu, QToolButton, QVBoxLayout,
                               QWidget)

from . import geometry as g
from .model import (DEFAULT_COLOR, DEFAULT_THICKNESS, MENU_THICKNESSES, Arrow, Drawing, Ellipse, Rect, Style, line_width,
                    reveal_for, width_pt)
from .source_block import BlockError, drawing_of, with_drawing
from .tikz_write import with_custom_color

# The colour menu: the marker red and black first, then the deck's theme colours by their LaTeX names. The deck's own
# values come from the page (PreviewPage.colors, SlideMage 1.2.2); these are SlideMage_setup.tex's, for SlideMage 1.2.1
# and for a page whose colours are not known.
FIRST = (("c_custom_red", "Red"), ("black", "Black"))
DEFAULT_COLORS = {
    "c_text": "#1e1e1e", "c_primary_dark": "#1e1e1e", "c_primary_highlight": "#0066cc", "c_primary_gray": "#6f6f6f",
    "c_secondary_violet": "#ba68c8", "c_secondary_blue": "#3d8fe0", "c_secondary_green": "#4caf50",
    "c_secondary_red": "#f04848", "c_secondary_orange": "#ffb74d", "c_secondary_yellow": "#ffd500",
    "c_tertiary_violet": "#dcb4e4", "c_tertiary_blue": "#9ec7f0", "c_tertiary_green": "#81c784",
    "c_tertiary_red": "#f8a4a4", "c_tertiary_orange": "#ffdba6", "c_tertiary_yellow": "#ffe066",
    "c_tertiary_gray": "#e4e4e4", "c_custom_gray": "#2d2d2d", "c_custom_red": "#cc0000", "c_custom_green": "#1a8a1a",
    "c_custom_brown": "#996600", "black": "#000000", "white": "#ffffff"}
# Role colours that are a background or follow the light/dark mode of a surface: not for lines on the slide.
NOT_OFFERED = {"c_canvas", "c_card", "c_primary_white", "c_text_on_accent"}
TOOLS = (("select", "near_me", "Select (V)", Qt.Key.Key_V), ("rect", "crop_square", "Rectangle (R)", Qt.Key.Key_R),
         ("ellipse", "radio_button_unchecked", "Ellipse (E)", Qt.Key.Key_E),
         ("arrow", "arrow_right_alt", "Arrow (A)", Qt.Key.Key_A))
KINDS = {"rect": Rect, "ellipse": Ellipse, "arrow": Arrow}
HIT_PX = 6          # how near the pointer must be to an outline or a handle, in pixels
HANDLE_PX = 7       # a handle's side
CLICK_MM = 1.0      # a drag shorter than this is a click: a shape of the default size
DEFAULT_SIZE = (30.0, 15.0)
ARROW_LENGTH = 20.0


def page_colors(page) -> dict[str, str]:
    """{LaTeX name: "#rrggbb"} the page is typeset with: the deck's (PreviewPage.colors) over SlideMage's defaults."""
    return {**DEFAULT_COLORS, **(getattr(page, "colors", None) or {})}


def color_label(name: str) -> str:
    """A menu label for a LaTeX colour name: "c_primary_highlight" -> "Primary highlight"."""
    return (name[2:] if name.startswith("c_") else name).replace("_", " ").capitalize()


def color_choices(page) -> list[tuple[str, str, str]]:
    """The colour menu: (name, "#rrggbb", label), the marker red and black first, then the page's colours in the
    order SlideMage lists them (role colours, then the palette), backgrounds left out."""
    colors = page_colors(page)
    first = [(name, colors[name], label) for name, label in FIRST]
    order = list(getattr(page, "colors", None) or {}) or list(DEFAULT_COLORS)
    rest = [(name, colors[name], color_label(name)) for name in order
            if name not in dict(FIRST) and name not in NOT_OFFERED and name != "white"]
    return first + rest


def paint_color(name: str | None, drawing: Drawing, fallback: str, page=None) -> QColor:
    """The colour to paint a shape of colour `name` (None: the default) in: the deck's value of a theme colour."""
    name = name or DEFAULT_COLOR
    rgb = page_colors(page).get(name) or dict(drawing.colors).get(name)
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
        self.delete_button = self.host.IconButton("delete", "Delete (Del)")
        self.delete_button.clicked.connect(self.delete_selected)
        done = self.host.IconButton("close", "Close drawing (Esc)")
        done.clicked.connect(self.context.close)
        self.close_button = done
        for widget in (self.color_button, self.width_button, self.delete_button, done):
            row.addWidget(widget)
        outer.addLayout(row)
        # The selected shape's reveal steps: one button per step of the slide, pressed where the shape shows.
        self.steps_box = QWidget()
        self.steps_row = QHBoxLayout(self.steps_box)
        self.steps_row.setContentsMargins(0, 0, 0, 0)
        self.steps_row.setSpacing(theme.space_2xs)
        self.step_buttons: list[QToolButton] = []
        self._steps_key = None
        self.steps_box.hide()
        outer.addWidget(self.steps_box)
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
        self._sync_steps(selected if editable else None)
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

    def current_style(self) -> Style:
        """The style the menus tick: the selected shape's, else the one new shapes get."""
        shape = self.selected_shape()
        return shape.style if shape is not None else self.style

    def color_menu(self) -> QMenu:
        """The colour menu, the current colour ticked."""
        menu = QMenu(self)
        current = self.current_style().color or DEFAULT_COLOR
        entries = color_choices(self.page) + [(name, "#" + rgb, f"Custom #{rgb}") for name, rgb in self.drawing.colors]
        for name, rgb, label in entries:
            action = menu.addAction(self.host.icon("circle", rgb), label, lambda name=name: self.set_color(name))
            action.setCheckable(True)
            action.setChecked(name == current)
            action.setToolTip(name)
        menu.addSeparator()
        menu.addAction("Custom…", self._custom_color)
        return menu

    def _color_menu(self) -> None:
        self.color_menu().exec(self.color_button.mapToGlobal(self.color_button.rect().bottomLeft()))

    def _custom_color(self) -> None:
        color = QColorDialog.getColor(parent=self, title="Shape colour")
        if color.isValid():
            self.set_color(color.name()[1:].upper(), custom=True)

    def _line_icon(self, pt: float) -> QIcon:
        """A short line `pt` points thick (2 px per pt, at least 1 px), in the text colour."""
        pixmap = QPixmap(48, 16)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(self.host.theme().text), max(1.0, pt * 2), Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.FlatCap))
        painter.drawLine(QPointF(4, 8), QPointF(44, 8))
        painter.end()
        return QIcon(pixmap)

    def width_menu(self) -> QMenu:
        """The thickness menu: a line of each width with its width in pt, the current one ticked, and Other… for any
        width (written as line width=Npt)."""
        menu = QMenu(self)
        current = self.current_style().thickness or DEFAULT_THICKNESS
        choices = list(MENU_THICKNESSES)
        if current not in choices:
            choices.append(current)          # a width set by number or by hand: shown so it can be ticked
        for thickness in sorted(choices, key=width_pt):
            pt = width_pt(thickness)
            action = menu.addAction(self._line_icon(pt), f"{pt:g} pt",
                                    lambda thickness=thickness: self.set_thickness(thickness))
            action.setCheckable(True)
            action.setChecked(thickness == current)
            action.setToolTip(thickness)
        menu.addSeparator()
        menu.addAction("Other…", self._other_width)
        return menu

    def _width_menu(self) -> None:
        self.width_menu().exec(self.width_button.mapToGlobal(self.width_button.rect().bottomLeft()))

    def _other_width(self) -> None:
        pt, ok = QInputDialog.getDouble(self, "Line thickness", "Thickness in points:",
                                        width_pt(self.current_style().thickness), 0.1, 20.0, 1, step=0.1)
        if ok:
            self.set_thickness(line_width(round(pt, 1)))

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

    def step_count(self) -> int:
        """How many reveal steps the slide has: the page's count (SlideMage 1.2.2), else the step on show, and at least
        the highest step the selected shape names."""
        page, shape = self.page, self.selected_shape()
        count = getattr(page, "steps", None) or (page.step if page is not None and page.step else 1)
        if shape is not None and shape.reveal is not None:
            count = max(count, shape.reveal.highest())
        return count

    def shown_steps(self, shape, count: int) -> set[int]:
        return {k for k in range(1, count + 1) if shape.reveal is None or shape.reveal.shows(k)}

    def _sync_steps(self, shape) -> None:
        """The step buttons for the selected shape (hidden without one)."""
        if shape is None:
            self.steps_box.hide()
            self._steps_key = None
            return
        count = self.step_count()
        shown = self.shown_steps(shape, count)
        on_show = self.page.step if self.page is not None else None
        key = (count, frozenset(shown), on_show)
        self.steps_box.show()
        if key == self._steps_key:
            return
        self._steps_key = key
        while self.steps_row.count():
            widget = self.steps_row.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        theme = self.host.theme()
        label = QLabel("Steps")
        label.setStyleSheet(f"color: {theme.text_2}; font-size: {theme.font_small}px;")
        self.steps_row.addWidget(label)
        self.step_buttons = []
        for k in range(1, count + 1):
            button = QToolButton()
            button.setText(str(k))
            button.setCheckable(True)
            button.setChecked(k in shown)
            here = " (on show)" if k == on_show else ""
            button.setToolTip(f"Step {k}{here}: {'shown, click to hide' if k in shown else 'hidden, click to show'}")
            if k == on_show:
                font = button.font()
                font.setBold(True)
                font.setUnderline(True)
                button.setFont(font)
            button.clicked.connect(lambda _=False, k=k: self.toggle_step(k))
            self.steps_row.addWidget(button)
            self.step_buttons.append(button)
        more = QToolButton()
        more.setText("+")
        more.setToolTip(f"Show it only from a new step {count + 1} on")
        more.clicked.connect(lambda: self.set_steps({count + 1}, count + 1))
        self.steps_row.addWidget(more)
        self.steps_row.addStretch(1)
        self.more_step_button = more

    def toggle_step(self, step: int) -> None:
        """Show or hide the selected shape on `step`; the last step it shows on cannot be hidden."""
        shape = self.selected_shape()
        if shape is None:
            return
        count = self.step_count()
        shown = self.shown_steps(shape, count) ^ {step}
        if not shown:
            self._steps_key = None
            self._sync_steps(shape)
            return
        self.set_steps(shown, count)

    def set_steps(self, steps: set[int], count: int) -> None:
        """Show the selected shape on `steps` of a slide with `count` steps. Hidden on the last step, it is left out
        of the versions that show only the final page."""
        self._restyle(lambda shape: replace(shape, reveal=reveal_for(steps, count, shape.reveal)))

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
            later = step is not None and shape.reveal is not None and not shape.reveal.shows(step)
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
        color = paint_color(shape.style.color, self.drawing, theme.text, self.page)
        color.setAlpha(alpha)
        line_pt = width_pt(shape.style.thickness)
        pen = QPen(color, max(1.0, line_pt * page.rect[2] / page.size_pt[0]))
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
