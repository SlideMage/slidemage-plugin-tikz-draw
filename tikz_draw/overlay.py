# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The preview tool's widget: it lies over the page (Host.add_preview_tool), draws the shapes, and turns mouse and keys
into changes of the slide's TikZ block, one Source-view undo step per finished gesture (Host.edit_slide_text).

What it paints: a shape the rendered page already shows as it is (the same shape in the drawing of the text the page
was rendered from) is left to the image; every other shape, a new one or one moved since, is a ghost, an outline in
its own color with its arrow tips as TikZ draws them (tips.py), until the next render shows it. After each change it
asks SlideMage to render the slide again (PreviewToolContext.render, SlideMage 1.2.2-beta.2; older versions render when the
user has rendering after each save on). Shapes hidden on the reveal step the page shows are faint. The selected
shape gets its handles.

Ctrl+C, Ctrl+X and Ctrl+V copy, cut and paste the selected shape as its TikZ line (with the \\definecolor of a custom
color), so it can also be pasted into the Source view or another slide.

An arrow's end dragged onto a word of the slide is pinned to it (pins.py): the word under the pointer is outlined while
dragging, and dropping there wraps it in \\SMTikzword and writes the end as the node at the anchor nearest the drop
point, so the arrow follows the word when the text reflows. A pinned end is drawn with a dot where the rendered page
has its word; dragging it off the word, or moving the whole arrow, unpins it. The pin button (P) turns pinning off
and on; Ctrl held while dragging does the opposite of the button for that drag (places an end freely while pinning
is on, pins it while pinning is off), and Shift (45 degree steps) never pins (user, 2026-12-06). This needs the page's words (PreviewToolContext.word_at, SlideMage 1.2.2-beta.2);
without them ends are never pinned.

Images are pinned to as other shapes are: while an end or a box's handle is dragged, the corners, side middles and center
of the page's images show as rings, and dropping near one pins it there; dropped elsewhere in an image it stays free, to
point at a part of it (PreviewPage.images, SlideMage 1.3.7; without them images are not offered).
"""
from __future__ import annotations

import math
from dataclasses import replace

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QGuiApplication, QIcon, QKeySequence, QPainter, QPainterPath, QPainterPathStroker,
                           QFontMetricsF, QPen, QPixmap, QTextLayout, QTextOption, QTransform)
from PySide6.QtWidgets import (QColorDialog, QDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QMenu, QToolButton,
                               QVBoxLayout, QWidget, QWidgetAction)

from . import geometry as g, illustrations, pins, spots
from .model import (ANCHORS, DASHES, DASH_LABELS, LABEL_SIDE_LABELS, LINE_SPREADS, TEXT_SIZES, dash_pattern, DEFAULT_COLOR, DEFAULT_THICKNESS, NEW_THICKNESS, FILLED, MENU_THICKNESSES, ROUNDED, TIP_LABELS, TIPS, Arrow,
                    BlockArrow, Drawing, Ellipse, Pin, Rect, Spot, Style, TextNote, is_shape, line_width, reveal_for, turn_angle, width_pt)
from .text_dialog import TextDialog
from .tips import tip_shape
from .source_block import BlockError, drawing_of, shape_at, shape_span, with_drawing
from .tikz_read import DEFINECOLOR_RE, read_line
from .tikz_write import CUSTOM_PREFIX, tex_to_text, text_to_tex, wrap_width, write_line, with_custom_color

# The color menu: the marker red and black first, then the deck's theme colors by their LaTeX names. The deck's own
# values come from the page (PreviewPage.colors, SlideMage 1.2.2); these are SlideMage_setup.tex's, for SlideMage 1.2.1
# and for a page whose colors are not known.
FIRST = (("c_custom_red", "Red"), ("black", "Black"))
DEFAULT_COLORS = {
    "c_text": "#1e1e1e", "c_primary_dark": "#1e1e1e", "c_primary_highlight": "#0066cc", "c_primary_gray": "#6f6f6f",
    "c_secondary_violet": "#ba68c8", "c_secondary_blue": "#3d8fe0", "c_secondary_green": "#4caf50",
    "c_secondary_red": "#f04848", "c_secondary_orange": "#ffb74d", "c_secondary_yellow": "#ffd500",
    "c_tertiary_violet": "#dcb4e4", "c_tertiary_blue": "#9ec7f0", "c_tertiary_green": "#81c784",
    "c_tertiary_red": "#f8a4a4", "c_tertiary_orange": "#ffdba6", "c_tertiary_yellow": "#ffe066",
    "c_tertiary_gray": "#e4e4e4", "c_custom_gray": "#2d2d2d", "c_custom_red": "#cc0000", "c_custom_green": "#1a8a1a",
    "c_custom_brown": "#996600", "black": "#000000", "white": "#ffffff"}
# Role colors that are a background or follow the light/dark mode of a surface: not for lines on the slide.
NOT_OFFERED = {"c_canvas", "c_card", "c_primary_white", "c_text_on_accent"}
TOOLS = (("select", "near_me", "Select (V)", Qt.Key.Key_V), ("rect", "crop_square", "Rectangle (R)", Qt.Key.Key_R),
         ("ellipse", "", "Ellipse (E); with Shift, a circle", Qt.Key.Key_E),
         ("diamond", "", "Diamond (D)", Qt.Key.Key_D),
         ("triangle", "change_history", "Triangle (A)", Qt.Key.Key_A),
         ("line", "horizontal_rule", "Line (L); arrow tips from the tip menu", Qt.Key.Key_L),
         ("block", "forward", "Block arrow (B): drag from its tail to its point", Qt.Key.Key_B),
         ("text", "title", "Text (T): click where the text goes", Qt.Key.Key_T))
KINDS = {"rect": Rect, "ellipse": Ellipse, "diamond": Rect, "triangle": Rect, "line": Arrow, "block": BlockArrow,
         "text": TextNote}
TRANSPARENCIES = (0, 25, 50, 75)    # the fill menu's transparencies, in per cent
ROUNDINGS = (1.0, 2.0, 3.0, 5.0)
WORD_GAP_MM = 1.0                   # the gap a line gets at an end pinned to a word or image, until one is chosen (user, 2026-12-09)
GAPS = (0.5, 1.0, 2.0, 3.0)         # the gap menu's, in mm    # the corner menu's radii, in mm
NO_TIPS = ("none", "none")      # a new line's tips (start, end)
PASTE_OFFSET_MM = 5.0           # a shape pasted where its copy already lies moves this far right and down
TIP_ICON_PX = 40                # the tip menu's icons, square, so a tip's shape shows
PICTURE_TIP = ("Make one picture with a description: the selected shapes become a picture the Images page lists, "
               "to describe it for screen readers and the transcript")
PICTURE_MARGIN_PX = 6           # the described picture's frame, around its shapes
TURN_STEP = 15.0                # degrees: the turning handle's steps with Shift
TOOL_ICON_PX = 18               # a drawn tool icon, the size of the icon font's glyphs
HIT_PX = 6          # how near the pointer must be to an outline or a handle, in pixels
HANDLE_PX = 7       # a handle's side
PIN_DOT_PX = 5      # a pinned end's dot
TEXTED = (Rect, Ellipse, BlockArrow, Arrow, TextNote)    # the shapes that can hold text (a line: a label)
TEXT_PT = 10        # the preview's text size until the render shows the real one
SPOT_REACH_MM = 2.5  # a dragged line end this near a point of another shape or of an image is pinned to it
SPOT_PX = 4         # the ring marking a point of a shape an end can be pinned to
PIN_WAIT_TIP = "Pinning works once the slide has rendered"
PIN_LOOP_TIP = "Cannot pin here: that shape is already pinned to this one"
PIN_LOOP_THROUGH_TIP = "Cannot pin here: that shape is already pinned to this one through another shape"
PIN_REACH_MM = 3.0  # an arrow end dropped this near a word is pinned to it
PIN_TIP = ("Pinning is on (P): a line's end dropped on a word, or on a ring of an image or shape, follows it. Hold Ctrl "
           "while dragging to place an end freely")
PIN_OFF_TIP = ("Pinning is off (P): line ends are placed freely. Hold Ctrl while dragging to pin an end to a word, an "
               "image or a shape")
CLICK_MM = 1.0      # a drag shorter than this is a click: a shape of the default size
CLICK_PX = 4        # a select or handle drag shorter than this (pixels) is a click: nothing moves
GUIDE_COLOR = "#e0389a"     # alignment guides while dragging: a magenta that stands out from the slide
DEFAULT_SIZE = (30.0, 15.0)
ARROW_LENGTH = 20.0
# The drawing order: (where, menu label, key, with Shift). Later shapes are drawn on top.
LAYERS = (("front", "Bring to front", Qt.Key.Key_PageUp, True),
          ("forward", "Bring forward", Qt.Key.Key_PageUp, False),
          ("backward", "Send backward", Qt.Key.Key_PageDown, False), ("back", "Send to back", Qt.Key.Key_PageDown, True))
LAYER_TIPS = {"front": "Draw it on top of all other shapes", "forward": "Draw it above the next shape",
              "backward": "Draw it below the shape under it", "back": "Draw it below all other shapes"}


def page_colors(page) -> dict[str, str]:
    """{LaTeX name: "#rrggbb"} the page is typeset with: the deck's (PreviewPage.colors) over SlideMage's defaults."""
    return {**DEFAULT_COLORS, **(getattr(page, "colors", None) or {})}


def color_label(name: str) -> str:
    """A menu label for a LaTeX color name: "c_primary_highlight" -> "Primary highlight"."""
    return (name[2:] if name.startswith("c_") else name).replace("_", " ").capitalize()


def color_choices(page) -> list[tuple[str, str, str]]:
    """The color menu: (name, "#rrggbb", label), the marker red and black first, then the page's colors in the
    order SlideMage lists them (role colors, then the palette), backgrounds left out."""
    colors = page_colors(page)
    first = [(name, colors[name], label) for name, label in FIRST]
    order = list(getattr(page, "colors", None) or {}) or list(DEFAULT_COLORS)
    rest = [(name, colors[name], color_label(name)) for name in order
            if name not in dict(FIRST) and name not in NOT_OFFERED and name != "white"]
    return first + rest


def paint_color(name: str | None, drawing: Drawing, fallback: str, page=None) -> QColor:
    """The color to paint a shape of color `name` (None: the default) in: the deck's value of a theme color."""
    name = name or DEFAULT_COLOR
    rgb = page_colors(page).get(name) or dict(drawing.colors).get(name)
    if rgb:
        return QColor(rgb if rgb.startswith("#") else "#" + rgb)
    color = QColor(name)        # plain names TikZ shares with SVG: red, blue, ...
    return color if color.isValid() else QColor(fallback)


def new_shape(kind: type, x1: float, y1: float, x2: float, y2: float, style: Style,
              tips: tuple[str, str] = NO_TIPS):
    """The shape a drag from (x1, y1) to (x2, y2) makes (mm); a line gets `tips` (start, end). Of `style`, a shape
    takes what it can show: no fill on a line, rounded corners only on a rectangle or block arrow."""
    if kind not in FILLED:
        style = replace(style, fill=None, fill_opacity=None)
    if kind not in ROUNDED:
        style = replace(style, rounded=None)
    if kind is Ellipse:
        return Ellipse((x1 + x2) / 2, (y1 + y2) / 2, abs(x2 - x1) / 2, abs(y2 - y1) / 2, style)
    if kind is Arrow:
        return Arrow(x1, y1, x2, y2, style, start=tips[0], end=tips[1])
    if kind is BlockArrow:
        return BlockArrow(x1, y1, x2, y2, style=style)
    return Rect(*Rect(x1, y1, x2, y2).box, style)


def pinned_handles(side_pins) -> list[str]:
    """The handles of a box to mark as pinned: a corner whose two sides are on the same node, else the middle of
    each pinned side."""
    corners = [c for c in ("nw", "ne", "se", "sw")
               if side_pins[g.HANDLE_SIDES[c][0]] is not None
               and side_pins[g.HANDLE_SIDES[c][0]] == side_pins[g.HANDLE_SIDES[c][1]]]
    covered = {k for c in corners for k in g.HANDLE_SIDES[c]}
    return corners + [s for s, k in (("w", 0), ("n", 1), ("e", 2), ("s", 3))
                      if side_pins[k] is not None and k not in covered]


def tool_shape(tool: str, shape):
    """The shape a tool draws, from what new_shape made of its kind: a diamond or triangle outline."""
    return replace(shape, outline=tool) if tool in ("diamond", "triangle") and isinstance(shape, Rect) else shape


def word_pinnable(shape) -> bool:
    """Whether a box's sides pin to words: an upright rectangle's and ellipse's do, a diamond's, a triangle's or a
    turned shape's not."""
    return ((isinstance(shape, Ellipse) or (isinstance(shape, Rect) and shape.outline == "rectangle"))
            and not shape.rotate)


def default_shape(kind: type, x: float, y: float, style: Style, tips: tuple[str, str] = NO_TIPS):
    """The shape a click at (x, y) makes: 30 x 15 mm from there, a line 20 mm long to the right."""
    if kind is Arrow:
        return new_shape(Arrow, x, y, x + ARROW_LENGTH, y, style, tips)
    if kind is BlockArrow:
        return new_shape(BlockArrow, x, y, x + DEFAULT_SIZE[0], y, style)
    return new_shape(kind, x, y, x + DEFAULT_SIZE[0], y + DEFAULT_SIZE[1], style)


def clipboard_text(shape, drawing: Drawing) -> str:
    """A shape as the clipboard gets it: the \\definecolor of its custom color, then its line as the block writes it."""
    line = write_line(shape)
    colors = [f"\\definecolor{{{name}}}{{HTML}}{{{rgb}}}" for name, rgb in drawing.colors
              if name == shape.style.color]
    return "\n".join(colors + [line])


def read_clipboard(text: str) -> tuple[list, list[tuple[str, str]]]:
    """The shapes and custom colors (name, RRGGBB) in clipboard text; the other lines are left out."""
    shapes, colors = [], []
    for line in text.splitlines():
        line = line.strip()
        match = DEFINECOLOR_RE.match(line)
        if match:
            colors.append((match.group(1), match.group(2).upper()))
        elif line:
            item = read_line(line)
            if is_shape(item):
                shapes.append(item)
    return shapes, colors


def guide_box(shape) -> tuple[float, float, float, float]:
    """The box whose edges and middle line up with others while dragging: a text's point only (its box is a guess
    at what LaTeX sets), all a turned shape covers."""
    return (shape.x, shape.y, shape.x, shape.y) if isinstance(shape, TextNote) else g.outer_box(shape)


def pasted(drawing: Drawing, shapes: list, colors: list[tuple[str, str]], keep_reveal: bool) -> Drawing:
    """`drawing` with `shapes` added on top, moved right and down while a copy lies in the same place, and the custom
    colors they use defined. `keep_reveal`: keep their reveal steps (pasted on the slide they were copied from)."""
    for name, rgb in colors:
        if any(shape.style.color == name for shape in shapes) and name not in dict(drawing.colors):
            if name.startswith(CUSTOM_PREFIX) and name[len(CUSTOM_PREFIX):] == rgb:
                drawing = with_custom_color(drawing, rgb)[0]
            else:
                drawing = replace(drawing, colors=drawing.colors + ((name, rgb),))

    def bare(shape):
        return replace(shape, reveal=None, line=None)
    taken = {bare(shape) for _, shape in drawing.shapes}
    for shape in shapes:
        shape = replace(shape, line=None, reveal=shape.reveal if keep_reveal else None)
        for _ in range(50):
            if bare(shape) not in taken:
                break
            shape = g.moved(shape, PASTE_OFFSET_MM, PASTE_OFFSET_MM)
        taken.add(bare(shape))
        drawing = drawing.adding(shape)
    return drawing


def rounded_path(points: list[QPointF], radius: float) -> QPainterPath:
    """A closed outline through `points` with each corner rounded off `radius` px back along both of its sides (at
    most half a side), as TikZ's rounded corners do."""
    path = QPainterPath()
    count = len(points)
    for k in range(count):
        before, corner, after = points[k - 1], points[k], points[(k + 1) % count]

        def toward(target: QPointF) -> QPointF:
            dx, dy = target.x() - corner.x(), target.y() - corner.y()
            length = math.hypot(dx, dy)
            r = min(radius, length / 2)
            return QPointF(corner.x() + dx / length * r, corner.y() + dy / length * r) if length else corner
        enter, leave = toward(before), toward(after)
        if k == 0:
            path.moveTo(enter)
        else:
            path.lineTo(enter)
        path.quadTo(corner, leave)
    path.closeSubpath()
    return path


def step_button_style(theme, shown: bool, on_show: bool) -> str:
    """A step button's look: filled in the selection color on a step the shape shows on, an empty dashed box with
    struck-through faint text on a step it is hidden on; the step the page shows has a thicker border."""
    accent = getattr(theme, "selection", "#0078d7")
    border = 2 if on_show else 1
    if shown:
        look = (f"background: {accent}; color: {getattr(theme, 'on_solid', '#ffffff')};"
                f" border: {border}px solid {theme.text if on_show else accent};")
    else:
        look = (f"background: transparent; color: {theme.text_3}; text-decoration: line-through;"
                f" border: {border}px dashed {theme.text if on_show else theme.line};")
    weight = "bold" if on_show else "normal"
    return (f"QToolButton {{ {look} border-radius: {theme.radius_sm}px; min-width: 18px; padding: 1px 4px;"
            f" font-weight: {weight}; }}")


def _tip_path(tip_commands, at: QPointF, ux: float, uy: float, scale: float) -> QPainterPath:
    """The tip's path (tips.py, points, pointing along +x) placed at `at` pointing along (ux, uy), `scale` px per pt."""
    transform = QTransform(ux * scale, uy * scale, -uy * scale, ux * scale, at.x(), at.y())
    path = QPainterPath()
    for command in tip_commands:
        if command[0] == "M":
            path.moveTo(*command[1:])
        elif command[0] == "L":
            path.lineTo(*command[1:])
        elif command[0] == "C":
            path.cubicTo(*command[1:])
        else:
            path.closeSubpath()
    return transform.map(path)


def paint_arrow(painter: QPainter, start: QPointF, end: QPointF, scale: float, width_pt: float, start_tip: str,
                end_tip: str, color: QColor, dash: list[float] | None = None,
                controls: tuple[QPointF, QPointF] | None = None, via: tuple[QPointF, ...] = (),
                rounding: float = 0.0) -> None:
    """A line as TikZ draws it: `width_pt` points wide (at least 1 px), flat ends, stopping under its tips, and the
    tips (start_tip at `start`, end_tip at `end`) at their TikZ size. `scale`: pixels per point. `controls`: a bent
    line's two control points (px), its tips along the curve's ends. Line and tips are one outline, filled once, so
    a see-through color is even where they meet. `via`: a kinked line's kinks (px), the line running through them,
    its tips along its first and last segments."""
    if via:
        return _paint_polyline(painter, [start, *via, end], scale, width_pt, start_tip, end_tip, color, dash, rounding)
    dx, dy = end.x() - start.x(), end.y() - start.y()
    length = math.hypot(dx, dy)
    shapes = (tip_shape(start_tip, width_pt), tip_shape(end_tip, width_pt))
    ux, uy = (dx / length, dy / length) if length else (1.0, 0.0)
    out_x, out_y, in_x, in_y = -ux, -uy, ux, uy         # the tips' directions, away from the line
    cut_start, cut_end = (-shape.line_end * scale if shape is not None else 0.0 for shape in shapes)
    outline = QPainterPath()
    line = None
    if controls is not None and length:
        curve = QPainterPath(start)
        curve.cubicTo(controls[0], controls[1], end)
        for which, (frm, to) in enumerate(((controls[0], start), (controls[1], end))):
            vx, vy = to.x() - frm.x(), to.y() - frm.y()
            norm = math.hypot(vx, vy)
            if norm:
                if which == 0:
                    out_x, out_y = vx / norm, vy / norm
                else:
                    in_x, in_y = vx / norm, vy / norm
        total = curve.length()
        if total > cut_start + cut_end:     # the curve between the tips, as a fine polyline
            first, last = curve.percentAtLength(cut_start), curve.percentAtLength(total - cut_end)
            line = QPainterPath(curve.pointAtPercent(first))
            for k in range(1, 65):
                line.lineTo(curve.pointAtPercent(first + (last - first) * k / 64))
    elif length > cut_start + cut_end:
        line = QPainterPath(QPointF(start.x() + ux * cut_start, start.y() + uy * cut_start))
        line.lineTo(QPointF(end.x() - ux * cut_end, end.y() - uy * cut_end))
    if line is not None:
        stroker = QPainterPathStroker()
        stroker.setWidth(max(1.0, width_pt * scale))
        stroker.setCapStyle(Qt.PenCapStyle.FlatCap)
        if dash is not None:            # in multiples of the line's width, as Qt takes it
            stroker.setDashPattern(dash)
        outline = stroker.createStroke(line)
    if length:
        for shape, at, vx, vy in ((shapes[0], start, out_x, out_y), (shapes[1], end, in_x, in_y)):
            if shape is None:
                continue
            path = _tip_path(shape.path, at, vx, vy, scale)
            if not shape.filled:
                stroker = QPainterPathStroker()
                stroker.setWidth(max(1.0, shape.stroke * scale))
                stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
                stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                path = stroker.createStroke(path)
            outline = outline.united(path)
    outline.setFillRule(Qt.FillRule.WindingFill)
    painter.fillPath(outline, color)


def rounded_open_path(points: list[QPointF], radius: float) -> QPainterPath:
    """An open path through `points` with each corner rounded off `radius` px back along both sides (at most half a
    side), as TikZ's rounded corners do; sharp for no radius."""
    path = QPainterPath(points[0])
    for k in range(1, len(points) - 1):
        before, corner, after = points[k - 1], points[k], points[k + 1]

        def toward(target: QPointF) -> QPointF:
            dx, dy = target.x() - corner.x(), target.y() - corner.y()
            length = math.hypot(dx, dy)
            r = min(radius, length / 2)
            return QPointF(corner.x() + dx / length * r, corner.y() + dy / length * r) if length else corner
        if radius > 0:
            path.lineTo(toward(before))
            path.quadTo(corner, toward(after))
        else:
            path.lineTo(corner)
    path.lineTo(points[-1])
    return path


def _direction(frm: QPointF, to: QPointF, default: tuple[float, float]) -> tuple[float, float]:
    """The unit vector from `frm` to `to`; `default` for the same point."""
    dx, dy = to.x() - frm.x(), to.y() - frm.y()
    norm = math.hypot(dx, dy)
    return (dx / norm, dy / norm) if norm else default


def _paint_polyline(painter: QPainter, points: list[QPointF], scale: float, width_pt: float, start_tip: str,
                    end_tip: str, color: QColor, dash: list[float] | None, rounding: float = 0.0) -> None:
    """paint_arrow for a line through its kinks: mitered corners as TikZ draws them, the tips along the first and last
    segment (the nearest segment that has a length, when the first or last has none)."""
    shapes = (tip_shape(start_tip, width_pt), tip_shape(end_tip, width_pt))
    cut_start, cut_end = (-shape.line_end * scale if shape is not None else 0.0 for shape in shapes)
    start, end = points[0], points[-1]
    ahead = next((p for p in points[1:] if p != start), None)
    behind = next((p for p in reversed(points[:-1]) if p != end), None)
    out = _direction(ahead, start, (-1.0, 0.0)) if ahead is not None else (-1.0, 0.0)      # away from the line
    inward = _direction(behind, end, (1.0, 0.0)) if behind is not None else (1.0, 0.0)
    lengths = [math.hypot(b.x() - a.x(), b.y() - a.y()) for a, b in zip(points, points[1:])]
    outline = QPainterPath()
    if sum(lengths) > cut_start + cut_end and ahead is not None:
        first = QPointF(start.x() - out[0] * cut_start, start.y() - out[1] * cut_start)
        last = QPointF(end.x() - inward[0] * cut_end, end.y() - inward[1] * cut_end)
        line = rounded_open_path([first, *points[1:-1], last], rounding)
        stroker = QPainterPathStroker()
        stroker.setWidth(max(1.0, width_pt * scale))
        stroker.setCapStyle(Qt.PenCapStyle.FlatCap)
        stroker.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        if dash is not None:
            stroker.setDashPattern(dash)
        outline = stroker.createStroke(line)
    for shape, at, (vx, vy) in ((shapes[0], start, out), (shapes[1], end, inward)):
        if shape is None:
            continue
        path = _tip_path(shape.path, at, vx, vy, scale)
        if not shape.filled:
            stroker = QPainterPathStroker()
            stroker.setWidth(max(1.0, shape.stroke * scale))
            stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
            stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            path = stroker.createStroke(path)
        outline = outline.united(path)
    outline.setFillRule(Qt.FillRule.WindingFill)
    painter.fillPath(outline, color)


class DrawOverlay(QWidget):
    """The widget build(context) returns. `host` is the plugin's Host."""

    copied: tuple[str, object] | None = None     # (clipboard text, slide) of the last copy, for pasting in place
    pin_words = True        # whether a line's end dropped on a word is pinned to it; kept while SlideMage runs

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
        self._picked_picture = False            # the press selected a described picture (a click keeps it)
        self._selected: int | None = None       # the shape with handles; `selected` (setting it drops `also`)
        self.also: set[int] = set()             # the other selected shapes (Shift-click, a frame dragged around them)
        self.band: QRectF | None = None         # the frame being dragged, in px
        self.group_preview: dict = {}           # {index: shape} while several shapes are dragged
        self.guides: list[tuple[str, float]] = []      # alignment guides while dragging: ("x" or "y", mm)
        self.drag: tuple | None = None          # (what, ...) while the mouse button is down
        self.preview = None                     # (index or None, shape) while dragging
        self.hover_word = None                  # the page word under a dragged arrow end (PageWord), to pin it to
        self.hover_image = None                 # the image point a dragged end would be pinned to (image_at)
        self.pin_waits = False                  # a dragged end could be pinned, but the page's words are not in yet
        self.pin_loop = None                    # the shape under a dragged end that is pinned to the dragged one
        self.hover_spot = None                  # (index, x code, y code, (x, y)): the shape point under a dragged end
        self.spot_targets: list = []            # [(x, y)] the shape points a dragged end can be pinned to
        self.pointer: QPointF | None = None     # where the pointer is while dragging (px)
        self.press: tuple[float, float] | None = None   # where the mouse button went down (mm)
        self.pin_boxes: dict[str, tuple[float, float, float, float]] = {}   # node name -> its box on the page, mm
        self._pins_slide = None                 # the slide pin_boxes belong to
        self._held: tuple | None = None         # (slide, selected) while the Preview shows no page between renders
        self._rendering = False                 # a render the overlay asked for is on its way
        self._page_rect = (0.0, 0.0, 0.0, 0.0)  # where the page was last shown (kept while the Preview shows none)
        self.style = Style(thickness=NEW_THICKNESS)    # the color and thickness new shapes get
        self.tips: tuple[str, str] = NO_TIPS      # the tips (start, end) new lines get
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
            if not icon:                    # the icon font has no ellipse or rhombus: the shape, drawn
                button.setIcon(self._tool_icon(key))
                button.setIconSize(QSize(TOOL_ICON_PX, TOOL_ICON_PX))
            button.clicked.connect(lambda _=False, key=key: self.set_tool(key))
            row.addWidget(button)
            self.tool_buttons[key] = button
        self.color_button = self.host.IconButton("palette", "Line color")
        self.color_button.clicked.connect(self._color_menu)
        self.width_button = self.host.IconButton("line_weight", "Thickness")
        self.width_button.clicked.connect(self._width_menu)
        self.fill_button = self.host.IconButton("format_color_fill", "Fill and transparency")
        self.fill_button.clicked.connect(self._fill_menu)
        self.round_button = self.host.IconButton("rounded_corner", "Corner rounding")
        self.round_button.clicked.connect(self._round_menu)
        self.dash_button = self.host.IconButton("line_style", "Line style: solid, dashed or dotted")
        self.dash_button.clicked.connect(self._dash_menu)
        self.text_button = self.host.IconButton("text_fields", "Text in the shape or on the line (or double-click it)")
        self.text_button.clicked.connect(self.edit_text)
        self.tip_button = self.host.IconButton("arrow_right_alt", "Arrow tips")
        self.tip_button.clicked.connect(self._tip_menu)
        self.pin_button = self.host.IconButton("push_pin", PIN_TIP)
        self.pin_button.clicked.connect(self.toggle_pinning)
        self.picture_button = self.host.IconButton("image", PICTURE_TIP)
        self.picture_button.clicked.connect(self.toggle_picture)
        self.layer_button = self.host.IconButton("flip_to_front", "Drawing order (PgUp, PgDn)")
        self.layer_button.clicked.connect(self._layer_menu)
        self.delete_button = self.host.IconButton("delete", "Delete (Del)")
        self.delete_button.clicked.connect(self.delete_selected)
        done = self.host.IconButton("close", "Close drawing (Esc)")
        done.clicked.connect(self.context.close)
        self.close_button = done
        for widget in (self.color_button, self.width_button, self.dash_button, self.fill_button, self.round_button,
                       self.text_button, self.tip_button,
                       self.pin_button, self.picture_button, self.layer_button, self.delete_button, done):
            row.addWidget(widget)
        # The selected shape's reveal steps: one button per step of the slide, pressed where the shape shows; above
        # the tools (user, 2026-12-09), so the tools stay put when the palette sits above the page.
        self.steps_box = QWidget()
        self.steps_row = QHBoxLayout(self.steps_box)
        self.steps_row.setContentsMargins(0, 0, 0, 0)
        self.steps_row.setSpacing(theme.space_2xs)
        self.step_buttons: list[QToolButton] = []
        self._steps_key = None
        self.steps_box.hide()
        outer.addWidget(self.steps_box)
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
        for widget in (self.color_button, self.width_button, self.dash_button, self.fill_button, self.round_button,
                       self.text_button, self.tip_button):
            widget.setEnabled(editable)
        # A button only for the shapes it applies to: the selected one, else the one the tool draws (with Select and
        # nothing selected, all of them: they set what new shapes get).
        kind = type(selected) if selected is not None else KINDS.get(self.tool)
        self.tip_button.setVisible(kind in (None, Arrow))
        self.pin_button.setVisible(isinstance(selected, (Arrow, BlockArrow)) or word_pinnable(selected))     # only for a shape that can be pinned
        if hasattr(self.pin_button, "set_active"):
            self.pin_button.set_active(DrawOverlay.pin_words)
        self.pin_button.setToolTip(PIN_TIP if DrawOverlay.pin_words else PIN_OFF_TIP)
        self.width_button.setVisible(kind is not TextNote)      # text on its own has only a color
        self.dash_button.setVisible(kind is not TextNote)
        self.fill_button.setVisible(kind is None or kind in FILLED)
        self.round_button.setVisible(kind is None or kind in ROUNDED)
        self.text_button.setVisible(isinstance(selected, TEXTED))       # text belongs to a shape that is there
        self.delete_button.setEnabled(editable and selected is not None)
        self.picture_button.setVisible(selected is not None)
        self.picture_button.setEnabled(editable)
        picture = self.selected_picture()
        if hasattr(self.picture_button, "set_active"):
            self.picture_button.set_active(picture is not None)
        self.picture_button.setToolTip(PICTURE_TIP if picture is None else
                                       f"In the picture tikz:{picture} (described on the Images page); click to take "
                                       f"the selected shapes out of it")
        self.layer_button.setEnabled(editable and selected is not None and len(self.drawing.shapes) > 1)
        self._sync_steps(selected if editable else None)
        message = self.error or (self.page.reason if self.page is not None and not self.page.editable else "")
        if self.page is None and not message:
            message = "Waiting for the slide's preview."
        self.reason.setText(message)
        self.reason.setVisible(bool(message))
        self._fit_palette()

    def _fit_palette(self) -> None:
        """Size the palette to its rows and place it. The step row's buttons may be new: their layout is worked out
        first (else the palette keeps its old height until the next change and the step row overlaps the tools)."""
        self.steps_box.layout().activate()
        self.palette_box.layout().activate()
        self.palette_box.adjustSize()
        self._place_palette()

    def _place_palette(self) -> None:
        x, y, w, h = self.context.page_rect()
        if not (w > 0 and h > 0) and self._rendering:      # stays put while the render is on its way
            x, y = self._page_rect[:2]
        self.palette_box.move(int(x) + 8, max(0, int(y) - self.palette_box.height() - 4) if y > 40 else int(y) + 8)
        self.palette_box.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_palette()

    def current_style(self) -> Style:
        """The style the menus tick: the selected shape's, else the one new shapes get."""
        shape = self.selected_shape()
        return shape.style if shape is not None else self.style

    def _menu(self) -> QMenu:
        """A menu that shows its entries' tooltips (Qt hides them in menus unless told)."""
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        return menu

    def color_menu(self) -> QMenu:
        """The color menu, the current color ticked."""
        menu = self._menu()
        current = self.current_style().color or DEFAULT_COLOR
        entries = color_choices(self.page) + [(name, "#" + rgb, f"Custom #{rgb}") for name, rgb in self.drawing.colors]
        for name, rgb, label in entries:
            action = menu.addAction(self.host.icon("circle", rgb), label, lambda name=name: self.set_color(name))
            action.setCheckable(True)
            action.setChecked(name == current)
            action.setToolTip(f"{name} ({rgb})")
        menu.addSeparator()
        menu.addAction("Custom…", self._custom_color).setToolTip("Pick any color")
        return menu

    def _color_menu(self) -> None:
        self.color_menu().exec(self.color_button.mapToGlobal(self.color_button.rect().bottomLeft()))

    def _custom_color(self) -> None:
        color = QColorDialog.getColor(parent=self, title="Shape color")
        if color.isValid():
            self.set_color(color.name()[1:].upper(), custom=True)

    def _line_icon(self, pt: float) -> QIcon:
        """A short line `pt` points thick (2 px per pt, at least 1 px), in the text color."""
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
        menu = self._menu()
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
            action.setToolTip(f"{pt:g} pt ({thickness})")
        menu.addSeparator()
        menu.addAction("Other…", self._other_width).setToolTip("Any thickness, in points")
        return menu

    def _width_menu(self) -> None:
        self.width_menu().exec(self.width_button.mapToGlobal(self.width_button.rect().bottomLeft()))

    def fill_menu(self) -> QMenu:
        """The fill menu: No fill, the colors of the color menu, Custom…, and the fill's transparency."""
        menu = self._menu()
        style = self.current_style()
        action = menu.addAction("No fill", lambda: self.set_fill(None))
        action.setToolTip("Only the outline")
        action.setCheckable(True)
        action.setChecked(style.fill is None)
        entries = color_choices(self.page) + [(name, "#" + rgb, f"Custom #{rgb}") for name, rgb in self.drawing.colors]
        for name, rgb, label in entries:
            action = menu.addAction(self.host.icon("circle", rgb), label, lambda name=name: self.set_fill(name))
            action.setCheckable(True)
            action.setChecked(name == style.fill)
            action.setToolTip(f"Fill with {name} ({rgb})")
        menu.addAction("Custom…", self._custom_fill).setToolTip("Fill with any color")
        menu.addSeparator()
        menu.addSection("Transparency")
        current = round((1 - (style.fill_opacity if style.fill_opacity is not None else 1)) * 100)
        choices = list(TRANSPARENCIES) + ([current] if current not in TRANSPARENCIES else [])
        for percent in sorted(choices):
            action = menu.addAction(f"{percent} %", lambda percent=percent: self.set_transparency(percent))
            action.setCheckable(True)
            action.setChecked(percent == current)
            action.setEnabled(style.fill is not None)
            action.setToolTip("Opaque" if percent == 0 else f"The fill lets {percent} % of what is behind show through")
        action = menu.addAction("Other…", self._other_transparency)
        action.setToolTip("Any transparency, in per cent")
        action.setEnabled(style.fill is not None)
        return menu

    def _fill_menu(self) -> None:
        self.fill_menu().exec(self.fill_button.mapToGlobal(self.fill_button.rect().bottomLeft()))

    def _custom_fill(self) -> None:
        color = QColorDialog.getColor(parent=self, title="Fill color")
        if color.isValid():
            self.set_fill(color.name()[1:].upper(), custom=True)

    def _other_transparency(self) -> None:
        opacity = self.current_style().fill_opacity
        percent, ok = QInputDialog.getInt(self, "Fill transparency", "Transparency in per cent:",
                                          round((1 - (opacity if opacity is not None else 1)) * 100), 0, 100)
        if ok:
            self.set_transparency(percent)

    def round_menu(self) -> QMenu:
        """The corner menu: sharp, a few radii, Other… for any."""
        menu = self._menu()
        current = self.current_style().rounded
        choices = list(ROUNDINGS) + ([current] if current is not None and current not in ROUNDINGS else [])
        action = menu.addAction("Sharp corners", lambda: self.set_rounded(None))
        action.setToolTip("Corners not rounded")
        action.setCheckable(True)
        action.setChecked(current is None)
        for radius in sorted(choices):
            action = menu.addAction(f"Rounded, {radius:g} mm", lambda radius=radius: self.set_rounded(radius))
            action.setCheckable(True)
            action.setChecked(radius == current)
            action.setToolTip(f"Corners rounded with a radius of {radius:g} mm")
        menu.addSeparator()
        menu.addAction("Other…", self._other_rounding).setToolTip("Any corner radius, in mm")
        return menu

    def _tool_icon(self, tool: str) -> QIcon:
        """A tool's shape as its button's icon, an outline in the text color like the icon font's glyphs: a flat
        ellipse, or a diamond standing on its point."""
        scale = 3                           # drawn large, so it stays sharp on high-density screens
        side = TOOL_ICON_PX * scale
        pixmap = QPixmap(side, side)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(self.host.theme().text), 1.8 * scale, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.MiterJoin))
        m = 2.0 * scale                     # the margin, as the font's glyphs leave one
        if tool == "ellipse":
            painter.drawEllipse(QRectF(m, side * 0.25, side - 2 * m, side * 0.5))
        else:
            c = side / 2
            painter.drawPolygon([QPointF(c, m), QPointF(side - m, c), QPointF(c, side - m), QPointF(m, c)])
        painter.end()
        return QIcon(pixmap)

    def _dash_icon(self, dash: str | None) -> QIcon:
        """A short line in the pattern `dash`, in the text color."""
        pixmap = QPixmap(48, 16)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(self.host.theme().text), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
        pattern = dash_pattern(dash, 1.0)
        if pattern is not None:
            pen.setDashPattern([v * 1.5 for v in pattern])
        painter.setPen(pen)
        painter.drawLine(QPointF(4, 8), QPointF(44, 8))
        painter.end()
        return QIcon(pixmap)

    def dash_menu(self) -> QMenu:
        """The line style menu: solid and TikZ's dashed and dotted patterns, each drawn, the current one ticked."""
        menu = self._menu()
        current = self.current_style().dash
        for dash in (None, *DASHES):
            action = menu.addAction(self._dash_icon(dash), DASH_LABELS[dash], lambda dash=dash: self.set_dash(dash))
            action.setCheckable(True)
            action.setChecked(dash == current)
            action.setToolTip("A solid line" if dash is None else f"TikZ's {dash} line")
        return menu

    def _dash_menu(self) -> None:
        self.dash_menu().exec(self.dash_button.mapToGlobal(self.dash_button.rect().bottomLeft()))

    def _round_menu(self) -> None:
        self.round_menu().exec(self.round_button.mapToGlobal(self.round_button.rect().bottomLeft()))

    def _other_rounding(self) -> None:
        radius, ok = QInputDialog.getDouble(self, "Corner rounding", "Corner radius in mm:",
                                            self.current_style().rounded or 2.0, 0.1, 50.0, 1, step=0.5)
        if ok:
            self.set_rounded(round(radius, 1))

    def current_tips(self) -> tuple[str, str]:
        """The tips (start, end) the tip menu ticks: the selected line's, else the ones new lines get."""
        shape = self.selected_shape()
        return (shape.start, shape.end) if isinstance(shape, Arrow) else self.tips

    def _tip_icon(self, tip: str, at_start: bool) -> QIcon:
        """The tip `tip` as TikZ draws it on a short stub of line, large enough to tell the tips apart, pointing left
        for a start tip and right for an end tip, in the text color."""
        size = TIP_ICON_PX
        icon = QIcon()
        for ratio in (1, 2):
            pixmap = QPixmap(size * ratio, size * ratio)
            pixmap.setDevicePixelRatio(ratio)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            color = QColor(self.host.theme().text)
            tips = (tip, "none") if at_start else ("none", tip)
            paint_arrow(painter, QPointF(3, size / 2), QPointF(size - 3, size / 2), 2.6, 1.0, *tips, color)
            painter.end()
            icon.addPixmap(pixmap)
        return icon

    def tip_menu(self) -> QMenu:
        """The tip menu: a row for the line's start and one for its end, each with every tip drawn large enough to see
        its shape (its name in the tooltip), the current ones pressed. `menu.choices`: {("start" | "end", tip): button}."""
        theme = self.host.theme()
        accent = getattr(theme, "selection", "#0078d7")
        menu = self._menu()
        panel = QWidget(menu)
        grid = QGridLayout(panel)
        grid.setContentsMargins(theme.space_xs * 2, theme.space_xs, theme.space_xs * 2, theme.space_xs)
        grid.setHorizontalSpacing(theme.space_2xs)
        panel.setStyleSheet(f"QToolButton {{ border: 1px solid transparent; border-radius: {theme.radius_sm}px;"
                            f" padding: 2px; }} QToolButton:hover {{ background: {getattr(theme, 'hover', theme.line)}; }}"
                            f" QToolButton:checked {{ border: 2px solid {accent}; }}")
        menu.choices = {}
        for row, (end, current) in enumerate(zip(("start", "end"), self.current_tips())):
            label = QLabel(end.capitalize())
            label.setStyleSheet(f"color: {theme.text_2}; font-size: {theme.font_small}px;")
            grid.addWidget(label, row, 0)
            for column, tip in enumerate(TIPS, 1):
                button = QToolButton()
                button.setIcon(self._tip_icon(tip, end == "start"))
                button.setIconSize(QSize(TIP_ICON_PX, TIP_ICON_PX))
                button.setCheckable(True)
                button.setChecked(tip == current)
                button.setToolTip(f"{end.capitalize()}: {TIP_LABELS[tip]}")
                button.clicked.connect(lambda _=False, end=end, tip=tip: (menu.close(), self.set_tip(**{end: tip})))
                grid.addWidget(button, row, column)
                menu.choices[(end, tip)] = button
        action = QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)
        return menu

    def _tip_menu(self) -> None:
        self.tip_menu().exec(self.tip_button.mapToGlobal(self.tip_button.rect().bottomLeft()))

    def layer_menu(self) -> QMenu:
        """Moving the selected shape in the drawing order (later shapes are drawn on top)."""
        menu = self._menu()
        for where, label, key, shift in LAYERS:
            action = menu.addAction(label, lambda where=where: self.restack(where))
            action.setShortcut(("Shift+" if shift else "") + ("PgUp" if key == Qt.Key.Key_PageUp else "PgDown"))
            action.setToolTip(LAYER_TIPS[where])
        return menu

    def _layer_menu(self) -> None:
        self.layer_menu().exec(self.layer_button.mapToGlobal(self.layer_button.rect().bottomLeft()))

    def _other_width(self) -> None:
        pt, ok = QInputDialog.getDouble(self, "Line thickness", "Thickness in points:",
                                        width_pt(self.current_style().thickness), 0.1, 20.0, 1, step=0.1)
        if ok:
            self.set_thickness(line_width(round(pt, 1)))

    # -- state -----------------------------------------------------------------------------------------------------

    def editable(self) -> bool:
        return self.page is not None and self.page.editable and not self.error

    def resolved(self, shape, depth: int = 0):
        """The shape as the page shows it: an arrow's pinned ends and a box's pinned sides where their words are;
        None when a word is not on the page (not rendered yet, or a node the editor cannot find)."""
        if isinstance(shape, (Rect, Ellipse)) and any(shape.side_pins):
            sides = list(shape.box) if isinstance(shape, Ellipse) else [shape.x1, shape.y1, shape.x2, shape.y2]
            for k, pin in enumerate(shape.side_pins):
                if pin is not None:
                    box = self.pin_boxes.get(pin.name)
                    if box is None:
                        return None
                    sides[k] = pins.anchor_point(box, pin.anchor)[k % 2]
            if isinstance(shape, Rect):
                return replace(shape, x1=sides[0], y1=sides[1], x2=sides[2], y2=sides[3])
            return g.with_box(shape, *sides)
        if not isinstance(shape, (Arrow, BlockArrow)) or (shape.pin1 is None and shape.pin2 is None):
            return shape
        for pin, keys in ((shape.pin1, ("x1", "y1")), (shape.pin2, ("x2", "y2"))):
            if pin is None:
                continue
            if isinstance(pin, Spot):       # a point of another shape, where that shape is shown
                target = next((s for _, s in self.drawing.shapes if getattr(s, "name", None) == pin.name), None)
                target = self.resolved(target, depth + 1) if target is not None and depth < 8 else None
                if target is None:
                    return None
                x, y = pin.point(*spots.points(target))
            else:
                box = self.pin_boxes.get(pin.name)
                if box is None:
                    return None
                x, y = pins.anchor_point(box, pin.anchor)
            shape = replace(shape, **{keys[0]: x, keys[1]: y})
        return shape

    def spot_at(self, index: int, x: float, y: float):
        """The point of another shape nearest (x, y) mm within SPOT_REACH_MM that the end of the shape at `index` can
        be pinned to: (target index, x code, y code, (x, y)); None without one. Also notes all such points
        (spot_targets) for painting, and a shape at the point that cannot be pinned to because it is (through others)
        pinned to the dragged one (pin_loop)."""
        found, self.spot_targets = [], []
        for k, target in self.drawing.shapes:
            if k == index:
                continue
            shown = self.resolved(target)
            if shown is None:
                continue
            if spots.depends_on(self.drawing, index, k):
                points = [spots.spot_point(shown, *code) for code in spots.codes(shown)]
                if g.hit(shown, x, y, SPOT_REACH_MM) == "edge" or any(math.hypot(px - x, py - y) <= SPOT_REACH_MM for px, py in points):
                    if self.pin_loop is None or spots.directly_pinned(self.drawing, k, index):
                        self.pin_loop = k           # of several there, one pinned to it directly: the plainer note
                continue
            for cx, cy in spots.codes(shown):
                point = spots.spot_point(shown, cx, cy)
                self.spot_targets.append(point)
                found.append((math.hypot(point[0] - x, point[1] - y), (k, cx, cy, point)))
        near = [f for f in found if f[0] <= SPOT_REACH_MM]
        return min(near, key=lambda f: f[0])[1] if near else None

    def pin_to_spot(self, index: int, original, shape, handle: str, spot) -> bool:
        """Commit `shape` (the line or block arrow at `index` with its `handle` end dragged) with that end pinned to
        the point `spot` (from spot_at) of another shape, which gets a name if it has none; the pinned shape is put
        after it in the drawing order (see spots.tidy)."""
        target, cx, cy, (x, y) = spot
        made = {}

        def change(drawing):
            if index >= len(drawing.items) or drawing.items[index] != original or target >= len(drawing.items):
                return drawing
            name = drawing.items[target].name or spots.new_name(drawing)
            drawing = drawing.with_item(target, replace(drawing.items[target], name=name))
            pin = Spot(name, cx, cy)
            pinned = g.tied(replace(shape, x1=x, y1=y, pin1=pin) if handle == "start"
                            else replace(shape, x2=x, y2=y, pin2=pin))
            made["shape"] = pinned
            return drawing.with_item(index, pinned)

        def select(drawing):
            pinned = made.get("shape")
            return next((k for k, s in drawing.shapes if pinned is not None and getattr(s, "pins", None) == pinned.pins
                         and type(s) is type(pinned)), index)
        return self.commit(change, select)

    def shown_shapes(self, step: int | None) -> list:
        """(index, shape as the page shows it) of the shapes on reveal step `step` that can be shown."""
        found = [(i, self.resolved(s)) for i, s in self.drawing.visible_at(step)]
        return [(i, s) for i, s in found if s is not None]

    def words_ready(self) -> bool:
        """Whether the page's words are in, to pin to: False while the words of a new render are still being read,
        and while the page on show is one whose source text is not known (a page from the render store before the
        slide is rendered again): its words have no place in the text to pin to. True on a SlideMage without page
        words, where waiting does not help."""
        if self.page is None:
            return False
        if not hasattr(self.page, "words"):
            return True
        if hasattr(self.page, "images") and self.page.images is None:
            return False
        return self.page.words is not None and self.page.rendered_text is not None

    def _own_word(self, index: int):
        """word -> whether it is part of the text (or label) of the shape at `index`, to which the shape itself is
        never pinned."""
        rendered = getattr(self.page, "rendered_text", None) if self.page is not None else None
        span = shape_span(rendered, self.drawing, index) if rendered and index < len(self.drawing.items) else None
        return lambda word: span is not None and span[0] <= word.source[0] and word.source[1] <= span[1]

    def _loop_word(self, index: int, word) -> bool:
        """Whether the word (or image) stands in the text of a shape that is (through others) pinned to the one at
        `index`; notes that shape (pin_loop)."""
        rendered = getattr(self.page, "rendered_text", None) if self.page is not None else None
        try:
            holder = shape_at(rendered, self.drawing, *word.source) if rendered else None
        except BlockError:
            return False
        if holder is None or holder == index or not spots.depends_on(self.drawing, index, holder):
            return False
        self.pin_loop = holder
        return True

    def loop_tip(self, index: int) -> str:
        """Why the shape at `index` cannot be pinned to the one under the pointer (pin_loop)."""
        direct = spots.directly_pinned(self.drawing, self.pin_loop, index)
        return PIN_LOOP_TIP if direct else PIN_LOOP_THROUGH_TIP

    def word_at(self, x: float, y: float, index: int):
        """The page word an end or side of the shape at `index` dragged to the point (mm) is pinned to: the one
        under it, else the nearest within PIN_REACH_MM (an arrow's tip is usually dropped just below or beside its
        word), of those whose place in the slide's text is known and that are not the shape's own text; None without
        one or on a SlideMage without page words."""
        words = getattr(self.page, "words", None) if self.page is not None else None
        if not words:
            find = getattr(self.context, "word_at", None)
            try:
                word = find(g.mm_to_pt(x), g.mm_to_pt(y)) if find is not None else None
            except Exception:
                return None
            return word if word is not None and word.source is not None and not self._own_word(index)(word) \
                and not self._loop_word(index, word) else None
        px, py = g.mm_to_pt(x), g.mm_to_pt(y)
        reach = g.mm_to_pt(PIN_REACH_MM)

        def gap(word) -> float:
            x0, y0, x1, y1 = word.box
            return math.hypot(max(x0 - px, 0, px - x1), max(y0 - py, 0, py - y1))

        near = [(gap(w), w) for w in words if w.source is not None]
        near = [(d, w) for d, w in near if d <= reach]
        if near:
            own = self._own_word(index)
            near = [(d, w) for d, w in near if not own(w)]
        word = min(near, key=lambda pair: pair[0])[1] if near else None
        return word if word is not None and not self._loop_word(index, word) else None

    def image_at(self, x: float, y: float, index: int):
        """The point of a page image nearest (x, y) mm within SPOT_REACH_MM that an end or side of the shape at `index`
        can be pinned to: (image, anchor, (x, y)); None without one, or where the pointer is on a word (a caption under
        an image). Only images whose command is known. Adds all such points to spot_targets for painting."""
        images = [i for i in getattr(self.page, "images", None) or () if i.source is not None]
        if not images:
            return None
        own, near = self._own_word(index), []
        for image in images:
            if own(image) or self._loop_word(index, image):
                continue
            box = tuple(g.pt_to_mm(v) for v in image.box)
            for anchor in ANCHORS:
                point = pins.anchor_point(box, anchor)
                self.spot_targets.append(point)
                distance = math.hypot(point[0] - x, point[1] - y)
                if distance <= SPOT_REACH_MM:
                    near.append((distance, (image, anchor, point)))
        px, py = g.mm_to_pt(x), g.mm_to_pt(y)
        if not near or any(w.source is not None and w.box[0] <= px <= w.box[2] and w.box[1] <= py <= w.box[3]
                           for w in getattr(self.page, "words", None) or ()):
            return None
        return min(near, key=lambda pair: pair[0])[1]

    def pin_end(self, index: int, original, shape, handle: str, word, point: tuple[float, float],
                image_anchor: str | None = None) -> bool:
        """Commit `shape` (the arrow at `index` with its `handle` end dragged) with that end pinned to the page word
        `word`: the word is wrapped in \\SMTikzword (or the wrapper it is in reused), the end is the node at the
        anchor nearest `point` (mm), and an arrow without reveal steps shows from the word's first step on. With
        `image_anchor`, `word` is an image of the page, its node is named (pins.name_image) and that is the anchor."""
        rendered = self.page.rendered_text or ""
        box_mm = tuple(g.pt_to_mm(v) for v in word.box)
        anchor = image_anchor or pins.nearest_anchor(box_mm, *point)
        chosen: dict = {}

        def text_change(text: str) -> str:
            span = pins.same_place(rendered, text, *word.source)
            if span is None:
                raise ValueError(f"\"{word.path if image_anchor else word.text}\" is no longer in the slide's text; render the slide first.")
            wrapper = pins.wrapper_at(text, *span)
            if image_anchor is not None:
                chosen["name"], chosen["position"] = pins.image_node(text, *span), span[0]
                if chosen["name"] is None:
                    chosen["name"] = pins.new_name(text)
                    text = pins.name_image(text, *span, chosen["name"])
            elif wrapper is None:
                chosen["name"] = pins.new_name(text)
                text = pins.wrap(text, span[0], span[1], chosen["name"])
                chosen["position"] = span[0]
            else:
                chosen["name"], chosen["position"] = wrapper.name, wrapper.start
            chosen["step"] = pins.first_step(text, chosen["position"])
            return text

        def change(drawing):
            if index >= len(drawing.items) or drawing.items[index] != original:
                return drawing
            x, y = pins.anchor_point(box_mm, anchor)
            pin = Pin(chosen["name"], anchor)
            if isinstance(shape, (Rect, Ellipse)):      # the sides the handle moved, on the word's anchor
                moved = g.HANDLE_SIDES[g.landed_handle(original, handle, x, y)]     # turned over: the other sides
                pinned = replace(shape, side_pins=tuple(pin if k in moved else old
                                                        for k, old in enumerate(shape.side_pins)))
            else:
                pinned = g.tied(replace(shape, x1=x, y1=y, pin1=pin) if handle == "start"
                                else replace(shape, x2=x, y2=y, pin2=pin))
                # A line's first pin to a word leaves a little room between line and word, as a line's or block arrow's
                # to an image does. One pinned already keeps what it has: its gap is in its TikZ, none written means
                # none chosen.
                if (isinstance(pinned, Arrow) or image_anchor is not None) and not pinned.gap and shape.pin1 is None and shape.pin2 is None:
                    pinned = replace(pinned, gap=WORD_GAP_MM)
            pinned = replace(pinned, reveal=pins.inherited_reveal(pinned.reveal, chosen["step"]))
            chosen["shape"] = pinned
            return drawing.with_item(index, pinned)

        def select(drawing):        # pinned to a word in another shape's text, it now comes after that shape
            pinned = chosen.get("shape")
            held = (getattr(pinned, "pins", None), getattr(pinned, "side_pins", None))
            return next((k for k, s in drawing.shapes if type(s) is type(pinned)
                         and (getattr(s, "pins", None), getattr(s, "side_pins", None)) == held), index)

        if self.commit(change, select, text_change):
            self.pin_boxes.setdefault(chosen["name"], box_mm)
            return True
        return False

    @property
    def selected(self) -> int | None:
        """The index of the selected shape (the one with handles); setting it selects only that one."""
        return self._selected

    @selected.setter
    def selected(self, index: int | None) -> None:
        self._selected = index
        self.also = set()

    def selection(self) -> list[int]:
        """Every selected shape's index: the one with handles first, then the others in drawing order."""
        found = ([] if self._selected is None else [self._selected]) + sorted(self.also - {self._selected})
        return [i for i in found if i < len(self.drawing.items) and is_shape(self.drawing.items[i])]

    def select_more(self, indices, toggle: bool = False) -> None:
        """Add the shapes at `indices` to the selection (`toggle`: one already in it leaves it)."""
        chosen = set(self.selection())
        for index in indices:
            if toggle and index in chosen:
                chosen.discard(index)
            else:
                chosen.add(index)
        primary = self._selected if self._selected in chosen else (max(chosen) if chosen else None)
        self._selected, self.also = primary, chosen - {primary}
        self._sync_palette()
        self.update()

    def _commit_all(self, change, before=None) -> bool:
        """Commit `change(shape) -> shape` for every selected shape (`before(drawing)` first), keeping the selection."""
        indices = self.selection()
        if not indices:
            return False
        primary, others = self._selected, set(self.also)

        def apply(drawing):
            if before is not None:
                drawing = before(drawing)
            for i in indices:
                if i < len(drawing.items) and is_shape(drawing.items[i]):
                    drawing = drawing.with_item(i, change(drawing.items[i]))
            return drawing
        done = self.commit(apply, lambda d: primary)
        if done:
            self.also = {i for i in others if i < len(self.drawing.items)}
        return done

    def selected_shape(self):
        if self.selected is None or self.selected >= len(self.drawing.items):
            return None
        shape = self.drawing.items[self.selected]
        return shape if is_shape(shape) else None

    def page_map(self) -> g.PageMap | None:
        if self.page is None:
            return None
        rect = self.context.page_rect()
        if rect[2] > 0 and rect[3] > 0:
            self._page_rect = rect
        elif self._rendering:           # no page on show while the render is on its way: where it was
            rect = self._page_rect
        return g.PageMap(rect, self.page.size_pt) if rect[2] > 0 and rect[3] > 0 else None

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        self.setCursor(Qt.CursorShape.ArrowCursor if tool == "select" else Qt.CursorShape.CrossCursor)
        if tool != "select":
            self.selected = None
        self._sync_palette()
        self.update()

    def _page_changed(self, page) -> None:
        # While a render the overlay asked for is on its way the Preview may show no page for a moment: the overlay
        # keeps the last page, its drawing and the selection, so several changes (fill, then thickness, ...) can be
        # made in a row without waiting (user, 2026-12-06). Otherwise the selection waits for the same slide to come
        # back; another slide drops it.
        if page is None and self.page is not None and self._rendering:
            self._sync_palette()
            self.update()
            return
        self._rendering = False
        if self.page is not None and (page is None or page.slide != self.page.slide):
            self._cancel_drag()         # a drag belongs to the slide it began on
        if page is None:
            if self.page is not None:
                self._held = (self.page.slide, self.selected)
        else:
            held, self._held = self._held, None
            if self.page is None:
                self.selected = held[1] if held is not None and held[0] == page.slide else None
            elif page.slide != self.page.slide:
                self.selected = None
        self.page = page
        self.reload()

    def _cancel_drag(self) -> None:
        """Drop a drag in progress and everything painted for it, changing nothing."""
        self.drag = self.preview = self.band = None
        self.group_preview, self.guides, self.spot_targets = {}, [], []
        self.hover_word = self.hover_spot = self.hover_image = self.pointer = self.pin_loop = None
        self.pin_waits = False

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
        # Where the pinned words are: the page's words, once a render has them; until then (a render after a pin
        # arrives first without its words) the places known so far, so a pinned line stays shown and clickable.
        if self.page is None or self.page.slide != self._pins_slide:
            self.pin_boxes = {}
            self._pins_slide = self.page.slide if self.page is not None else None
        if self.page is not None:
            found = pins.boxes(self.page.rendered_text, getattr(self.page, "words", None),
                               getattr(self.page, "images", None))
            self.pin_boxes.update({name: tuple(g.pt_to_mm(v) for v in box) for name, box in found.items()})
        if self.selected is not None and self.selected_shape() is None:
            self.selected = None
        self._sync_palette()
        self.update()

    # -- changing the slide ----------------------------------------------------------------------------------------

    def _ends_shown(self, drawing: Drawing) -> Drawing:
        """The drawing with the ends pinned to other shapes' points where they are shown now, so an end freed when
        its shape is deleted stays where it was (the coordinates are not written while it is pinned)."""
        old, self.drawing = self.drawing, drawing
        try:
            items = list(drawing.items)
            for k, item in enumerate(items):
                if spots.spot_pins(item):
                    shown = self.resolved(item)
                    if shown is not None:
                        items[k] = shown
            return replace(drawing, items=tuple(items))
        finally:
            self.drawing = old

    def _loops_shown(self, drawing: Drawing) -> Drawing:
        """The drawing with the shapes whose pins make a loop (written by hand) where they are shown now, so an end
        that spots.tidy frees stays there."""
        items = list(drawing.items)
        for k in spots.looped(drawing):
            items[k] = self.resolved(items[k]) or items[k]
        return replace(drawing, items=tuple(items))

    def commit(self, change, select=None, text_change=None) -> bool:
        """Apply `change(drawing) -> drawing` to the slide's drawing as one edit; `select(drawing)` picks the shape to
        select afterwards. `text_change(text) -> text` changes the slide's text first (wrapping a word to pin to). A
        word the plugin wrapped and nothing refers to any more is unwrapped. A refusal is shown, nothing changes."""
        if not self.editable():
            return False

        def edit(text: str) -> str:
            if text_change is not None:
                text = text_change(text)
            return pins.unwrap_unused(with_drawing(text, spots.tidy(self._loops_shown(change(self._ends_shown(drawing_of(text)))))))

        try:
            text = self.host.edit_slide_text(self.page.slide, edit)
            self.drawing = drawing_of(text)
        except Exception as exc:        # a refused edit (frozen, protected, stale file, block changed by hand)
            self.host.show_message(str(exc) or type(exc).__name__, error=True)
            self.reload()
            return False
        if select is not None:
            self.selected = select(self.drawing)
        self._sync_palette()
        self.update()
        render = getattr(self.context, "render", None)      # SlideMage 1.2.2-beta.2: show the change on the page soon
        if render is not None:
            self.page_map()             # notes where the page is, for while none is on show
            try:
                render()
                self._rendering = True
            except Exception as exc:
                self.host.log(f"asking for a render failed: {exc!r}", "warning")
        return True

    def _restyle(self, change) -> None:
        """Apply `change(shape) -> shape` to every selected shape, as one edit."""
        self._commit_all(change)

    def set_color(self, name: str, custom: bool = False) -> None:
        if custom:
            rgb = name
            name = with_custom_color(Drawing(), rgb)[1]
        color = None if name == DEFAULT_COLOR else name
        self.style = replace(self.style, color=color)
        self._commit_all(lambda shape: replace(shape, style=replace(shape.style, color=color)),
                         (lambda d: with_custom_color(d, rgb)[0]) if custom else None)

    def _restyle_kinds(self, kinds: tuple, **changes) -> None:
        """Change the style of new shapes and of the selected ones of `kinds`."""
        self.style = replace(self.style, **changes)
        if any(isinstance(self.drawing.items[i], kinds) for i in self.selection()):
            self._restyle(lambda shape: replace(shape, style=replace(shape.style, **changes))
                          if isinstance(shape, kinds) else shape)
        else:
            self._sync_palette()

    def set_fill(self, name: str | None, custom: bool = False) -> None:
        """Fill the selected rectangle, ellipse or block arrow (and new ones) with color `name` (a custom RRGGBB with
        `custom`); None: no fill."""
        if not custom:
            changes = {"fill": name} if name is not None else {"fill": None, "fill_opacity": None}
            self._restyle_kinds(FILLED, **changes)
            return
        rgb, name = name, with_custom_color(Drawing(), name)[1]
        self.style = replace(self.style, fill=name)
        index = self.selected
        if not isinstance(self.selected_shape(), FILLED):
            self._sync_palette()
            return

        def change(drawing):
            drawing = with_custom_color(drawing, rgb)[0]
            if index >= len(drawing.items):
                return drawing
            shape = drawing.items[index]
            return drawing.with_item(index, replace(shape, style=replace(shape.style, fill=name)))
        self.commit(change, lambda d: index)

    def set_transparency(self, percent: int) -> None:
        """The fill's transparency in per cent (0: opaque)."""
        percent = max(0, min(100, int(percent)))
        self._restyle_kinds(FILLED, fill_opacity=None if percent == 0 else round(1 - percent / 100, 2))

    def set_dash(self, dash: str | None) -> None:
        """The line style of the selected shape (and the shapes drawn from now on): None solid, else one of DASHES."""
        self.style = replace(self.style, dash=dash)
        if self.selected_shape() is not None:
            self._restyle(lambda shape: shape if isinstance(shape, TextNote)
                          else replace(shape, style=replace(shape.style, dash=dash)))
        else:
            self._sync_palette()

    def set_text(self, text: str, **style) -> bool:
        """The text in the selected rectangle, ellipse or block arrow, as typed (lines kept, a bare %, # or & escaped;
        LaTeX allowed); empty removes it. `style`: as set_text_style. False when it was refused (unbalanced braces)."""
        if not isinstance(self.selected_shape(), TEXTED):
            return False
        tex = text_to_tex(text) or None
        depth = 0
        for ch in tex or "":
            depth += {"{": 1, "}": -1}.get(ch, 0)
            if depth < 0:
                break
        if depth != 0:
            self.host.show_message("The text's braces { } do not match: nothing was changed.", error=True)
            return False
        self.set_text_style(text=tex, **style)
        return True

    def set_text_style(self, custom: bool = False, **changes) -> None:
        """Change the selected shape's text: any of text, color (None: the outline's; an RRGGBB with `custom`), size
        (None or a TEXT_SIZES name), wrap, spread (None or a line spacing factor)."""
        index = self.selected
        if not isinstance(self.selected_shape(), TEXTED):
            return
        names = {"text": "text", "color": "text_color", "size": "text_size", "wrap": "text_wrap",
                 "spread": "text_spread", "side": "label"}
        fields = {names[k]: v for k, v in changes.items()}
        note = isinstance(self.selected_shape(), TextNote)
        if isinstance(self.selected_shape(), Arrow):
            fields.pop("text_wrap", None)           # a label never wraps
        else:
            fields.pop("label", None)
        if note:
            fields.pop("text_wrap", None)
        rgb = None
        if custom and fields.get("text_color") is not None:
            rgb = fields["text_color"]
            fields["text_color"] = with_custom_color(Drawing(), rgb)[1]

        def change(drawing):
            if rgb is not None:
                drawing = with_custom_color(drawing, rgb)[0]
            if index >= len(drawing.items):
                return drawing
            item = drawing.items[index]
            if not isinstance(item, TextNote):
                if isinstance(item, Arrow) and item.kinks and fields.get("text") and not item.text:
                    fields["label_segment"] = item.longest_segment()    # a new label: on the longest segment
                return drawing.with_item(index, replace(item, **fields))
            if "text" in fields and not fields["text"]:
                return drawing.without(index)          # a text note emptied is gone
            changes = dict(fields)
            if "text_color" in changes:                 # a note's text color is its color
                changes["style"] = replace(item.style, color=changes.pop("text_color"))
            return drawing.with_item(index, replace(item, **changes))
        self.commit(change, lambda d: index if index < len(d.items) else None)

    def add_note(self, x: float, y: float) -> None:
        """Ask for a text and put it centered on (x, y) mm, in the color new shapes get (the Text tool)."""
        if not self.editable():
            return
        dialog = TextDialog(self, "", self._color_entries(), lambda rgb: self.host.icon("circle", rgb),
                            self.style.color, None, None)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        text, color, size, _, spread = dialog.values()
        tex = text_to_tex(text)
        if not tex:
            return
        if tex.count("{") != tex.count("}"):
            self.host.show_message("The text's braces { } do not match: nothing was added.", error=True)
            return
        rgb = color[1] if isinstance(color, tuple) else None
        name = with_custom_color(Drawing(), rgb)[1] if rgb is not None else color

        def change(drawing):
            if rgb is not None:
                drawing = with_custom_color(drawing, rgb)[0]
            return drawing.adding(TextNote(x, y, tex, Style(name), text_size=size, text_spread=spread))
        self.set_tool("select")
        self.commit(change, lambda d: len(d.items) - 1)

    def edit_text(self) -> None:
        """Ask for the selected shape's text (the Text button, a double-click)."""
        shape = self.selected_shape()
        if not isinstance(shape, TEXTED) or not self.editable():
            return
        dialog = TextDialog(self, tex_to_text(shape.text) if shape.text else "", self._color_entries(),
                            lambda rgb: self.host.icon("circle", rgb), shape.text_color, shape.text_size,
                            None if isinstance(shape, TextNote) else shape.text_wrap, shape.text_spread,
                            shape.label if isinstance(shape, Arrow) else None)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        text, color, size, wrap, spread = dialog.values()
        custom = color[1] if isinstance(color, tuple) else None
        extra = {"side": dialog.side()} if isinstance(shape, Arrow) else {} if isinstance(shape, TextNote) \
            else {"wrap": wrap}
        self.set_text(text, color=custom or color, custom=custom is not None, size=size, spread=spread, **extra)

    def set_rounded(self, radius: float | None) -> None:
        """Round the corners of the selected rectangle or block arrow (and new ones) by `radius` mm; None: sharp."""
        self._restyle_kinds(ROUNDED, rounded=radius)

    def set_thickness(self, thickness: str) -> None:
        value = None if thickness == DEFAULT_THICKNESS else thickness
        self.style = replace(self.style, thickness=value)
        self._restyle(lambda shape: shape if isinstance(shape, TextNote)
                      else replace(shape, style=replace(shape.style, thickness=value)))

    def set_tip(self, start: str | None = None, end: str | None = None) -> None:
        """Give the selected line (and the lines drawn from now on) the tip `start` at its start and/or `end` at its
        end; None keeps that end's tip."""
        current = self.current_tips()
        start = current[0] if start is None else start
        end = current[1] if end is None else end
        self.tips = (start, end)
        if isinstance(self.selected_shape(), Arrow):
            self._restyle(lambda shape: replace(shape, start=start, end=end) if isinstance(shape, Arrow) else shape)
        else:
            self._sync_palette()

    def restack(self, where: str) -> None:
        """Move the selected shape in the drawing order: "forward", "backward", "front" or "back"."""
        index = self.selected
        if index is None or self.selected_shape() is None:
            return
        moved = {}

        def change(drawing):
            if index >= len(drawing.items):
                return drawing
            drawing, moved["index"] = drawing.restacked(index, where)
            return drawing
        self.commit(change, lambda d: moved.get("index", index))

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
        label = QLabel("Shown on steps")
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
            button.setStyleSheet(step_button_style(theme, k in shown, k == on_show))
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
        # Qt would show widgets added to a shown row only on its next pass, and size the palette without them.
        for widget in (label, *self.step_buttons, more):
            widget.show()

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
        indices = self.selection()
        if not indices:
            return
        self.selected = None

        def change(drawing):
            for index in sorted(indices, reverse=True):
                if index < len(drawing.items):
                    drawing = drawing.without(index)
            return drawing
        self.commit(change)

    def copy_selected(self) -> bool:
        """Put the selected shapes on the clipboard as their TikZ lines, in drawing order; False without one or when
        the clipboard did not take them."""
        return self._copy("copied")

    def _copy(self, done: str) -> bool:
        indices = sorted(self.selection())
        if not indices:
            return False
        parts = [clipboard_text(self.drawing.items[i], self.drawing) for i in indices]
        lines = []
        for line in "\n".join(parts).splitlines():
            if line not in lines or not line.startswith("\\definecolor"):
                lines.append(line)
        text = "\n".join(lines)
        clipboard = QGuiApplication.clipboard()
        clipboard.setText(text)
        # A clipboard another program holds open (Windows) refuses the text and Qt only logs a warning. Reading it back
        # tells: ownsClipboard() cannot, as it is False after a good copy on some platforms (offscreen).
        if clipboard.text() != text:
            self.host.show_message("The clipboard is in use by another program: nothing was " + done + ". "
                                   "Try again in a moment.", error=True)
            return False
        DrawOverlay.copied = (text, self.page.slide if self.page is not None else None)
        return True

    def cut_selected(self) -> None:
        """Copy the selected shapes, then delete them; they stay when the copy failed."""
        if self.editable() and self._copy("cut"):
            self.delete_selected()

    def paste(self) -> None:
        """Add the shapes on the clipboard (TikZ lines, from this plugin or typed) on top and select the last one. On
        the slide they were copied from they keep their reveal steps and move aside from the original; on another slide
        they show on every step, in the same place."""
        if not self.editable():
            return
        text = QGuiApplication.clipboard().text()
        shapes, colors = read_clipboard(text)
        if not shapes:
            self.host.show_message("The clipboard holds no shape to paste.")
            return
        keep = DrawOverlay.copied == (text, self.page.slide)
        self.set_tool("select")
        before = []

        def change(drawing):
            before.append(len(drawing.items))
            return pasted(drawing, shapes, colors, keep)
        if self.commit(change, lambda d: len(d.items) - 1) and len(shapes) > 1:     # all of them stay selected
            self.select_more(i for i in range(before[-1], len(self.drawing.items)) if is_shape(self.drawing.items[i]))

    def lined_up(self) -> dict:
        """{index: box} of the selected shapes that Align and Distribute move: not those with a pinned end or side,
        which stay where their pins put them."""
        found = {}
        for index in self.selection():
            shape = self.drawing.items[index]
            if isinstance(shape, (Arrow, BlockArrow)) and (shape.pin1 is not None or shape.pin2 is not None):
                continue
            if isinstance(shape, (Rect, Ellipse)) and any(shape.side_pins):
                continue
            shown = self.resolved(shape)
            if shown is not None:
                found[index] = guide_box(shown)
        return found

    def _shift_each(self, shifts: dict) -> None:
        """Move each shape by its own (dx, dy), as one edit, keeping the selection."""
        shifts = {i: d for i, d in shifts.items() if abs(d[0]) > 1e-9 or abs(d[1]) > 1e-9}
        if not shifts:
            return
        originals = {i: self.drawing.items[i] for i in shifts}
        primary, others = self._selected, set(self.also)

        def change(drawing):
            for index, (dx, dy) in shifts.items():
                if index < len(drawing.items) and drawing.items[index] == originals[index]:
                    drawing = drawing.with_item(index, g.moved(drawing.items[index], dx, dy))
            return drawing
        if self.commit(change, lambda d: primary):
            self.also = {i for i in others if i < len(self.drawing.items)}
        self.update()

    def align(self, how: str) -> None:
        """Line the selected shapes up: "left", "center", "right" (of all of them together), "top", "middle",
        "bottom"."""
        boxes = self.lined_up()
        if len(boxes) > 1:
            self._shift_each(g.aligned(boxes, how))

    def distribute(self, axis: int) -> None:
        """Space the selected shapes evenly across (0) or down (1); the outermost two stay."""
        boxes = self.lined_up()
        if len(boxes) > 2:
            self._shift_each(g.distributed(boxes, axis))

    def align_menu(self) -> QMenu:
        """Align and distribute the selected shapes."""
        menu = self._menu()
        count = len(self.lined_up())
        tips = {"left": "Left edges on the leftmost one's", "center": "Middles on the middle of them all, across",
                "right": "Right edges on the rightmost one's", "top": "Top edges on the topmost one's",
                "middle": "Middles on the middle of them all, down", "bottom": "Bottom edges on the lowest one's"}
        for how in g.ALIGNS:
            action = menu.addAction(f"Align {how}", lambda how=how: self.align(how))
            action.setToolTip(tips[how] + " (shapes with a pinned end or side stay)")
            action.setEnabled(count > 1)
            if how == "right":
                menu.addSeparator()
        menu.addSeparator()
        for axis, label, tip in ((0, "Distribute horizontally", "Equal gaps across; the leftmost and rightmost stay"),
                                 (1, "Distribute vertically", "Equal gaps down; the topmost and lowest stay")):
            action = menu.addAction(label, lambda axis=axis: self.distribute(axis))
            action.setToolTip(tip)
            action.setEnabled(count > 2)
        return menu

    def turn_by(self, degrees: float | None) -> None:
        """Turn the selected shapes that can turn by `degrees` (counterclockwise as seen) about their centers; None
        sets them upright. A turned shape's pinned sides come off (lines pinned to its other points too, by tidy)."""
        def change(shape):
            if not isinstance(shape, (Rect, Ellipse, TextNote)):
                return shape
            if isinstance(shape, (Rect, Ellipse)) and degrees is not None:
                shape = replace(shape, side_pins=(None,) * 4)
            return replace(shape, rotate=0.0 if degrees is None else turn_angle(shape.rotate + degrees))
        self._commit_all(change)

    def rotate_menu(self) -> QMenu:
        """Turn the selected shapes: a quarter turn either way, or upright again."""
        menu = self._menu()
        for label, degrees, tip in (("Turn left 90°", 90.0, "A quarter turn counterclockwise"),
                                    ("Turn right 90°", -90.0, "A quarter turn clockwise"),
                                    ("Upright", None, "Not turned (rotate around removed)")):
            action = menu.addAction(label, lambda degrees=degrees: self.turn_by(degrees))
            action.setToolTip(tip + "; or drag the round handle above the shape (Shift: in steps of 15°)")
        return menu

    def selected_picture(self) -> str | None:
        """The described picture every selected shape is in, None when they are not all in one."""
        names = {getattr(self.drawing.items[i], "illustration", None) for i in self.selection()}
        return names.pop() if len(names) == 1 and None not in names else None

    def make_picture(self) -> None:
        """Combine the selected shapes into one described picture (with those of a picture one of them is in)."""
        indices = self.selection()
        if not indices or not self.editable():
            return
        name = illustrations.target(self.drawing, indices) or illustrations.new_id(
            illustrations.slide_id(self.page.slide.stem), self.host.slide_text(self.page.slide), self.drawing)
        if self.commit(lambda drawing: illustrations.combined(drawing, indices, name)):
            members = illustrations.members(self.drawing, name)
            self._selected = members[-1] if members else None
            self.also = set(members) - {self._selected}
            self._sync_palette()
            self.update()
            self.host.show_message(f"The shapes are one picture now, tikz:{name}. Describe it on the Images page "
                                   f"(the AI can draft the description from it).")

    def leave_picture(self) -> None:
        """Take the selected shapes out of their described picture."""
        indices = self.selection()
        if indices and self.editable():
            self.commit(lambda drawing: illustrations.taken_out(drawing, indices))
            self.selected = None
            self._sync_palette()

    def toggle_picture(self) -> None:
        """The picture button: combine the selected shapes, or take them out of the picture they are in."""
        if self.selected_picture() is not None:
            self.leave_picture()
        else:
            self.make_picture()

    MAX_KINKS = 2           # kinks a line is given from the menu (a hand-written one may have more)
    menu_point: tuple[float, float] | None = None       # where the right-click that opened the menu was (mm)

    def _edit_line(self, change) -> bool:
        """Apply `change(line as shown) -> line` to the selected line as one edit."""
        index, shape = self.selected, self.selected_shape()
        shown = self.resolved(shape) if isinstance(shape, Arrow) else None
        if shown is None or not self.editable():
            return False
        new = change(shown)
        if new == shape:
            return False
        return self.commit(lambda d: d.with_item(index, new) if index < len(d.items) and d.items[index] == shape else d,
                           lambda d: index)

    def add_kink(self, at: tuple[float, float] | None = None) -> None:
        """Give the selected line a kink at the point of it nearest `at` (mm); without one, in the middle of its longest
        segment."""
        def change(line):
            if len(line.kinks) >= self.MAX_KINKS:
                return line
            point = at
            if point is None:
                (ax, ay), (bx, by) = line.points[line.longest_segment()], line.points[line.longest_segment() + 1]
                point = ((ax + bx) / 2, (ay + by) / 2)
            return g.with_kink_added(line, *point)
        self._edit_line(change)

    def remove_kink(self, k: int) -> None:
        self._edit_line(lambda line: g.with_kink_removed(line, k) if k < len(line.kinks) else line)

    def square_kinks(self) -> None:
        """Make the selected kinked line turn only at right angles, however many kinks it has (g.with_right_angles)."""
        self._edit_line(g.with_right_angles)

    def set_elbow(self, how: str) -> None:
        """Make the selected line a right-angle elbow (g.ELBOWS)."""
        self._edit_line(lambda line: g.with_elbow(line, how))

    def set_kink_rounding(self, radius: float | None) -> None:
        """Round the kinks of the selected kinked lines by `radius` mm; None: sharp."""
        self._restyle(lambda shape: replace(shape, style=replace(shape.style, rounded=radius))
                      if isinstance(shape, Arrow) and shape.kinks else shape)

    def kink_round_menu(self) -> QMenu:
        menu = self._menu()
        shape = self.selected_shape()
        current = shape.style.rounded if isinstance(shape, Arrow) else None
        choices = list(ROUNDINGS) + ([current] if current is not None and current not in ROUNDINGS else [])
        action = menu.addAction("Sharp kinks", lambda: self.set_kink_rounding(None))
        action.setCheckable(True)
        action.setChecked(current is None)
        for radius in sorted(choices):
            action = menu.addAction(f"Rounded, {radius:g} mm", lambda radius=radius: self.set_kink_rounding(radius))
            action.setCheckable(True)
            action.setChecked(radius == current)
            action.setToolTip(f"Kinks rounded with a radius of {radius:g} mm")
        return menu

    def _kink_actions(self, menu: QMenu, shape: Arrow) -> None:
        """The right-click entries for a line's kinks: add one where the click was, remove the one it was on, right-angle
        elbows, rounding, straighten."""
        page = self.page_map()
        tolerance = HIT_PX / page.px_per_mm if page is not None else 1.0
        shown = self.resolved(shape) or shape
        point, near = self.menu_point, None
        if point is not None:
            handle = g.handle_at(shown, *point, tolerance)
            near = int(handle[4:]) if handle is not None and handle.startswith("kink") else None
        on_line = point is not None and g.hit(shown, *point, tolerance) == "edge"
        add = menu.addAction("Add a kink here" if on_line else "Add a kink", lambda: self.add_kink(point if on_line else None))
        add.setEnabled(len(shape.kinks) < self.MAX_KINKS)
        add.setToolTip("The line bends there; drag the diamond handle to move the kink (a line has up to two kinks here)")
        if near is not None:
            menu.addAction("Remove this kink", lambda: self.remove_kink(near))
        sub = self._menu()
        sub.setTitle("Right-angle elbow")
        for how in g.ELBOWS:
            sub.addAction(how.capitalize().replace("Two, level", "Two kinks, level").replace("Two, upright", "Two kinks, upright")
                          .replace("One, level", "One kink, level").replace("One, upright", "One kink, upright"),
                          lambda how=how: self.set_elbow(how)).setToolTip(
                "Level and upright segments only; the right angles stay when you move an end (also one pinned to a word)")
        menu.addMenu(sub)
        if shape.kinks:
            square = menu.addAction("Right angles at the kinks", self.square_kinks)
            square.setEnabled(not g.right_angled(shown))
            square.setToolTip("Level and upright segments only, the ends and every kink kept (each kink moved as little "
                              "as it takes); the right angles stay when you move an end")
            sub = self.kink_round_menu()
            sub.setTitle("Kink rounding")
            menu.addMenu(sub)
        self._gap_action(menu, shape)
        if shape.bend or shape.kinks:
            menu.addAction("Straighten", self.straighten).setToolTip("Make the bent or kinked line straight again")

    def _gap_action(self, menu: QMenu, shape) -> None:
        """The right-click entry for the gap at a line's or block arrow's pinned ends, when it has one."""
        if shape.pin1 is not None or shape.pin2 is not None:
            sub = self.gap_menu()
            sub.setTitle("Gap at pinned ends")
            menu.addMenu(sub)

    def set_gap(self, gap: float) -> None:
        """Leave `gap` mm between the selected lines and block arrows and what their pinned ends are pinned to (0: none)."""
        self._restyle(lambda shape: replace(shape, gap=gap) if isinstance(shape, (Arrow, BlockArrow)) else shape)

    def gap_menu(self) -> QMenu:
        """The gap at the selected line's or block arrow's pinned ends: none, a few sizes, Other… for any."""
        menu = self._menu()
        shape = self.selected_shape()
        current = (shape.gap or 0.0) if isinstance(shape, (Arrow, BlockArrow)) else 0.0
        choices = sorted(set(GAPS) | ({current} if current else set()))
        action = menu.addAction("None", lambda: self.set_gap(0.0))
        action.setCheckable(True)
        action.setChecked(not current)
        action.setToolTip("It touches the word, image or shape it is pinned to")
        for gap in choices:
            action = menu.addAction(f"{gap:g} mm", lambda gap=gap: self.set_gap(gap))
            action.setCheckable(True)
            action.setChecked(gap == current)
            action.setToolTip(f"It stops {gap:g} mm short of what it is pinned to")
        menu.addSeparator()
        menu.addAction("Other…", self._other_gap).setToolTip("Any gap, in mm")
        return menu

    def _other_gap(self) -> None:
        shape = self.selected_shape()
        current = (shape.gap or 0.0) if isinstance(shape, (Arrow, BlockArrow)) else WORD_GAP_MM
        gap, ok = QInputDialog.getDouble(self, "Gap at pinned ends", "Gap in mm:", current, 0.0, 20.0, 1)
        if ok:
            self.set_gap(round(gap, 1))

    def straighten(self) -> None:
        """Make the selected bent or kinked line straight."""
        self._restyle(lambda shape: replace(shape, bend=0.0, looseness=1.0, kinks=(), label_segment=0)
                      if isinstance(shape, Arrow) else shape)

    def context_menu(self) -> QMenu:
        """Right-click on the page: cut, copy, paste, delete and the drawing order of the selected shape."""
        menu = self._menu()
        selected = self.selected_shape() is not None and self.editable()
        for label, slot, keys, enabled in (
                ("Cut", self.cut_selected, QKeySequence.StandardKey.Cut, selected),
                ("Copy", self.copy_selected, QKeySequence.StandardKey.Copy, selected),
                ("Paste", self.paste, QKeySequence.StandardKey.Paste, self.editable()),
                ("Delete", self.delete_selected, QKeySequence.StandardKey.Delete, selected)):
            action = menu.addAction(label, slot)
            action.setShortcut(QKeySequence(keys))
            action.setEnabled(enabled)
        if selected and len(self.drawing.shapes) > 1:
            menu.addSeparator()
            for action in self.layer_menu().actions():
                menu.addAction(action)
        if selected:
            menu.addSeparator()
            menu.addAction("Make one picture with a description", self.make_picture).setToolTip(PICTURE_TIP)
            if any(getattr(self.drawing.items[i], "illustration", None) for i in self.selection()):
                menu.addAction("Take out of the picture", self.leave_picture).setToolTip(
                    "The selected shapes are no longer part of their described picture")
        if selected and len(self.selection()) > 1:
            sub = self.align_menu()
            sub.setTitle("Align and distribute")
            menu.addMenu(sub)
        shape = self.selected_shape() if selected else None
        if shape is not None:       # what this shape can carry, as the palette sets it
            menu.addSeparator()
            entries = ([("Color", self.color_menu)] if isinstance(shape, TextNote) else
                       [("Line color", self.color_menu), ("Thickness", self.width_menu), ("Line style", self.dash_menu)])
            if isinstance(shape, Arrow):
                entries.append(("Arrow tips", self.tip_menu))
            if isinstance(shape, FILLED):
                entries.append(("Fill and transparency", self.fill_menu))
            if isinstance(shape, ROUNDED):
                entries.append(("Corner rounding", self.round_menu))
            for label, build in entries:
                sub = build()
                sub.setTitle(label)
                menu.addMenu(sub)
            if isinstance(shape, Arrow):
                self._kink_actions(menu, shape)
            if isinstance(shape, BlockArrow):
                self._gap_action(menu, shape)
            if isinstance(shape, (Rect, Ellipse, TextNote)):
                sub = self.rotate_menu()
                sub.setTitle("Rotate")
                menu.addMenu(sub)
            if isinstance(shape, TEXTED):
                menu.addSeparator()
                menu.addAction("Text…", self.edit_text).setToolTip("The text, its color, size, wrapping and spacing")
                if shape.text:
                    texts = (("Text color", self.text_color_menu), ("Text size", self.text_size_menu),
                             ("Line spacing", self.text_spread_menu))
                    for label, build in texts[1:] if isinstance(shape, TextNote) else texts:
                        sub = build()
                        sub.setTitle(label)
                        menu.addMenu(sub)
                    if isinstance(shape, TextNote):
                        pass                # its color is the Color menu's; it breaks only at its line breaks
                    elif isinstance(shape, Arrow):
                        sub = self.label_side_menu()
                        sub.setTitle("Label place")
                        menu.addMenu(sub)
                    else:
                        wrap = menu.addAction("Wrap text at the shape's width",
                                              lambda: self.set_text_style(wrap=not shape.text_wrap))
                        wrap.setCheckable(True)
                        wrap.setChecked(shape.text_wrap)
        return menu

    def label_side_menu(self) -> QMenu:
        """Where the selected line's label sits: above it, below it, or on the line."""
        menu = self._menu()
        shape = self.selected_shape()
        current = shape.label if isinstance(shape, Arrow) else None
        tips = {"above": "Turned to the line's slope, above it (sloped, above)",
                "below": "Turned to the line's slope, below it (sloped, below)",
                "on": "Across the line, over a patch of the slide's background"}
        for side, label in LABEL_SIDE_LABELS.items():
            action = menu.addAction(label, lambda side=side: self.set_text_style(side=side))
            action.setCheckable(True)
            action.setChecked(side == current)
            action.setToolTip(tips[side])
        return menu

    def _color_entries(self) -> list:
        """The color menu's (name, "#rrggbb", label), the drawing's custom colors last."""
        return color_choices(self.page) + [(name, "#" + rgb, f"Custom #{rgb}") for name, rgb in self.drawing.colors]

    def text_color_menu(self) -> QMenu:
        """The selected shape's text color: like the outline, the color menu's colors, Custom…."""
        menu = self._menu()
        shape = self.selected_shape()
        current = shape.text_color if isinstance(shape, TEXTED) else None
        action = menu.addAction("Like the outline", lambda: self.set_text_style(color=None))
        action.setCheckable(True)
        action.setChecked(current is None)
        action.setToolTip("The text takes the shape's outline color")
        for name, rgb, label in self._color_entries():
            action = menu.addAction(self.host.icon("circle", rgb), label,
                                    lambda name=name: self.set_text_style(color=name))
            action.setCheckable(True)
            action.setChecked(name == current)
            action.setToolTip(f"{name} ({rgb})")
        menu.addAction("Custom…", self._custom_text_color).setToolTip("Pick any color for the text")
        return menu

    def _custom_text_color(self) -> None:
        color = QColorDialog.getColor(parent=self, title="Text color")
        if color.isValid():
            self.set_text_style(color=color.name()[1:].upper(), custom=True)

    def text_size_menu(self) -> QMenu:
        """The selected shape's text size: the slide's, or one of LaTeX's sizes."""
        menu = self._menu()
        shape = self.selected_shape()
        current = shape.text_size if isinstance(shape, TEXTED) else None
        for name, label in ((None, "The slide's size"), *((n, l) for n, l, _ in TEXT_SIZES)):
            action = menu.addAction(label, lambda name=name: self.set_text_style(size=name))
            action.setCheckable(True)
            action.setChecked(name == current)
            action.setToolTip("As the slide's text" if name is None else f"LaTeX's \\{name}")
        return menu

    def text_spread_menu(self) -> QMenu:
        """The selected shape's line spacing: the font's own, or one of LINE_SPREADS."""
        menu = self._menu()
        shape = self.selected_shape()
        current = shape.text_spread if isinstance(shape, TEXTED) else None
        for spread, label in ((None, "Normal"), *LINE_SPREADS):
            action = menu.addAction(label, lambda spread=spread: self.set_text_style(spread=spread))
            action.setCheckable(True)
            action.setChecked(spread == current)
            action.setToolTip("The font's own line spacing" if spread is None
                              else f"The lines {spread:g} times as far apart (\\linespread{{{spread:g}}})")
        return menu

    def contextMenuEvent(self, event) -> None:
        page = self.page_map()
        if page is None or not self.editable():
            event.ignore()
            return
        x, y = page.to_mm(event.pos().x(), event.pos().y())
        self.menu_point = (x, y)
        visible = self.shown_shapes(self.page.step if self.page else None)
        index = g.topmost(visible, x, y, HIT_PX / page.px_per_mm)
        if index is not None:
            self.set_tool("select")
            self.selected = index
            self._sync_palette()
            self.update()
        self.context_menu().exec(event.globalPos())

    def nudge(self, dx: float, dy: float) -> None:
        self._commit_all(lambda shape: g.moved(shape, dx, dy))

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
        self.press = point
        if self.tool == "select":
            shape = self.selected_shape()
            shape = self.resolved(shape) if shape is not None else None
            group = self.group_frame()
            handle = None
            if group is not None:               # several: the frame around them has the handles
                frame, shown = group
                handle = g.handle_at(Rect(*frame), x, y, tolerance)
            elif shape is not None:
                handle = g.handle_at(shape, x, y, tolerance)
            shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if handle is not None and group is not None:
                self.drag = ("frame", handle, shown, frame)
            elif handle is not None:
                self.drag = ("handle", self.selected, handle, shape)
            else:
                visible = self.shown_shapes(self.page.step if self.page else None)
                index = g.topmost(visible, x, y, tolerance)
                chosen = self.selection()
                if shift and index is not None:         # Shift-click: in or out of the selection
                    self.select_more([index], toggle=True)
                    self.drag = None
                elif index is None:                     # on the page: drag a frame around shapes to select them
                    if not shift:
                        self.selected = None
                    self.drag = ("band", (x, y), shift)
                elif index in chosen and len(chosen) > 1:     # one of several: they move together
                    self._selected, self.also = index, set(chosen) - {index}
                    shown = {i: self.resolved(self.drawing.items[i]) for i in chosen}
                    self.drag = ("group", (x, y), {i: s for i, s in shown.items() if s is not None})
                elif (members := illustrations.members(self.drawing, getattr(self.drawing.items[index],
                                                                              "illustration", None))) \
                        and len(members) > 1 and chosen != [index]:      # its picture, as one (a click again: it alone)
                    self._selected, self.also = index, set(members) - {index}
                    shown = {i: self.resolved(self.drawing.items[i]) for i in members}
                    self.drag = ("group", (x, y), {i: s for i, s in shown.items() if s is not None})
                    self._picked_picture = True
                else:
                    self.selected = index
                    self.drag = ("move", index, (x, y), dict(visible)[index])
            self._sync_palette()
        else:
            if self.tool == "text":         # text goes where the click is, once it is typed
                self.drag = None
                free = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
                self.add_note(x, y) if free else self.add_note(g.snap(x), g.snap(y))
                return
            self.drag = ("create", KINDS[self.tool], (x, y), self.tool)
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
        if what in ("handle", "move") and self.press is not None and self._is_click(x, y):
            # A click selects: the shape stays as it is (a click on a pinned line or its end must not unpin it).
            self.hover_word = self.hover_spot = self.hover_image = self.pin_loop = None
            self.spot_targets = []
            return self.drag[1], self.drag[-1]
        if what == "create":
            kind, (x1, y1), tool = self.drag[1], self.drag[2], self.drag[3]
            if shift:
                x, y = g.constrained(x1, y1, x, y, kind)
            shape = tool_shape(tool, new_shape(kind, x1, y1, x, y, self.style, self.tips))
            return None, shape if free else g.snapped(shape)
        if what == "handle" and self.drag[2] == "rotate":       # Shift: in steps of 15 degrees
            index, _, shape = self.drag[1:]
            return index, replace(shape, rotate=g.rotation_for(shape, x, y, TURN_STEP if shift else 1.0))
        if what == "handle":
            index, handle, shape = self.drag[1:]
            self.hover_word = None
            ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            pinning = DrawOverlay.pin_words != ctrl         # Ctrl does the opposite of the pin button
            can_pin = ((isinstance(shape, (Arrow, BlockArrow)) and handle in ("start", "end"))
                       or word_pinnable(shape))
            self.hover_spot, self.hover_image, self.pin_loop, self.spot_targets = None, None, None, []
            if pinning and not shift and isinstance(shape, (Arrow, BlockArrow)) and handle in ("start", "end"):
                self.hover_spot = self.spot_at(index, x, y)
                if self.hover_spot is not None:     # the end sits on the other shape's point
                    return index, g.drag_handle(shape, handle, *self.hover_spot[3])
            self.pin_waits = can_pin and pinning and not shift and not self.words_ready()
            if can_pin and pinning and not shift:
                self.hover_image = self.image_at(x, y, index)
                if self.hover_image is not None:    # the end sits on the image's point
                    return index, g.drag_handle(shape, handle, *self.hover_image[2])
                self.hover_word = self.word_at(x, y, index)
            if self.hover_word is not None:     # the end sits on the word's anchor nearest the pointer
                box = tuple(g.pt_to_mm(v) for v in self.hover_word.box)
                ax, ay = pins.anchor_point(box, pins.nearest_anchor(box, x, y))
                return index, g.drag_handle(shape, handle, ax, ay)
            if shift and isinstance(shape, (Arrow, BlockArrow)) and handle in ("start", "end"):
                fixed = (shape.x2, shape.y2) if handle == "start" else (shape.x1, shape.y1)
                x, y = g.constrained(fixed[0], fixed[1], x, y, Arrow)
            moved = g.drag_handle(shape, handle, x, y, free=shift)       # Shift: a kink leaves its right angle
            turned = bool(getattr(shape, "rotate", 0))      # its corners are off the grid anyway
            return index, moved if free or turned else g.snapped(moved)
        index, (x0, y0), shape = self.drag[1:]
        dx, dy = x - x0, y - y0
        if not free:
            dx, dy = g.snap(dx), g.snap(dy)
            gx, gy = self._guide(guide_box(shape), dx, dy, {index})
            dx, dy = dx + gx, dy + gy
        return index, g.moved(shape, dx, dy)

    def _guide(self, box, dx: float, dy: float, skip: set) -> tuple[float, float]:
        """The extra shift that lines `box` moved by (dx, dy) up with another shape's edge or middle, or the page's,
        when one is close; sets the guides to paint."""
        page = self.page_map()
        if page is None:
            self.guides = []
            return 0.0, 0.0
        width, height = page.size_mm
        others = [guide_box(shown) for i, shown in self.shown_shapes(self.page.step if self.page else None) if i not in skip]
        moved = (box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)
        gx, gy, self.guides = g.guided(moved, others + [(0.0, 0.0, width, height)], g.GUIDE_PX / page.px_per_mm)
        return gx, gy

    def toggle_pinning(self) -> None:
        """Turn pinning line ends to words off or on (the pin button, P)."""
        DrawOverlay.pin_words = not DrawOverlay.pin_words
        self._sync_palette()

    def _is_click(self, x: float, y: float) -> bool:
        """Whether the pointer is still within a click's wobble of where the button went down."""
        page = self.page_map()
        return page is not None and math.hypot(x - self.press[0], y - self.press[1]) * page.px_per_mm < CLICK_PX

    def group_frame(self):
        """(the frame around the selected shapes as shown (mm), {index: shape as shown}) when several are selected,
        else None."""
        chosen = self.selection()
        if len(chosen) < 2:
            return None
        shown = {i: s for i in chosen if (s := self.resolved(self.drawing.items[i])) is not None}
        return (g.framed(shown.values()), shown) if shown else None

    def _group_changed(self, event) -> dict:
        """{index: shape} of the selected shapes so far: moved together, or resized or turned by their frame's
        handles (Shift: a corner keeps the proportions, a turn goes in steps of 15 degrees)."""
        if self.drag[0] == "group":
            return self._group_moved(event)
        handle, shapes, frame = self.drag[1:]
        point = self._mm(event)
        if point is None:
            return dict(shapes)
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if handle == "rotate":
            angle = g.rotation_for(Rect(*frame), *point, TURN_STEP if shift else 1.0)
            middle = g.center(Rect(*frame))
            changed = {i: g.turned_about(s, middle, angle) for i, s in shapes.items()}
        else:
            after = g.framed_to(frame, handle, *point, keep_shape=shift)
            changed = {i: g.scaled_into(s, frame, after) for i, s in shapes.items()}
        return self._pins_kept(shapes, changed)

    def _pins_kept(self, shapes: dict, changed: dict) -> dict:
        """The changed shapes with the ends pinned to another of the shapes pinned again."""
        names = {s.name for s in shapes.values() if getattr(s, "name", None)}
        for index, shape in shapes.items():
            if isinstance(shape, (Arrow, BlockArrow)):
                keep = {key: pin for key, pin in (("pin1", shape.pin1), ("pin2", shape.pin2))
                        if isinstance(pin, Spot) and pin.name in names}
                changed[index] = g.tied(replace(changed[index], **keep))
        return changed

    def _group_moved(self, event) -> dict:
        """{index: shape} of the selected shapes dragged together so far. Pins to words come off, as when one shape
        moves; an end pinned to another shape that moves along stays pinned."""
        point = self._mm(event)
        (x0, y0), shapes = self.drag[1], self.drag[2]
        if point is None:
            return dict(shapes)
        dx, dy = point[0] - x0, point[1] - y0
        if not event.modifiers() & Qt.KeyboardModifier.AltModifier:
            dx, dy = g.snap(dx), g.snap(dy)
            boxes = [guide_box(s) for s in shapes.values()]
            union = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
            gx, gy = self._guide(union, dx, dy, set(shapes))
            dx, dy = dx + gx, dy + gy
        names = {s.name for s in shapes.values() if getattr(s, "name", None)}
        moved = {}
        for index, shape in shapes.items():
            done = g.moved(shape, dx, dy)
            if isinstance(shape, (Arrow, BlockArrow)):
                keep = {key: pin for key, pin in (("pin1", shape.pin1), ("pin2", shape.pin2))
                        if isinstance(pin, Spot) and pin.name in names}
                done = g.tied(replace(done, **keep))
            moved[index] = done
        return moved

    def _band_rect(self, event) -> QRectF | None:
        page = self.page_map()
        if page is None:
            return None
        start = QPointF(*page.to_px(*self.drag[1]))
        return QRectF(start, event.position()).normalized()

    def mouseMoveEvent(self, event) -> None:
        if self.drag is not None and self.drag[0] == "band":
            self.band = self._band_rect(event)
            self.update()
            return
        if self.drag is not None and self.drag[0] in ("group", "frame"):
            point = self._mm(event)
            if point is not None and not self._is_click(*point):
                self.group_preview = self._group_changed(event)
            self.update()
            return
        if self.drag is not None:
            self.pointer = event.position()
            self.preview = self._dragged(event)
            self.update()

    def _release_band(self, event, add: bool) -> None:
        """Select the shapes the frame holds whole (with Shift: as well as those selected)."""
        rect, page = self._band_rect(event), self.page_map()
        self.band = None
        if rect is None or page is None:
            return
        left, top = page.to_mm(rect.left(), rect.top())
        right, bottom = page.to_mm(rect.right(), rect.bottom())
        inside = [i for i, s in self.shown_shapes(self.page.step if self.page else None)
                  if (shown := self.resolved(s)) is not None and left <= g.outer_box(shown)[0]
                  and top <= g.outer_box(shown)[1] and g.outer_box(shown)[2] <= right
                  and g.outer_box(shown)[3] <= bottom]
        if not add:
            self.selected = None
        if inside:
            self.select_more(inside)
        self._sync_palette()
        self.update()

    def _release_group(self, event) -> None:
        point = self._mm(event)
        if point is None or self._is_click(*point):
            if self.drag[0] == "group" and not self._picked_picture:    # a click on one of several: only that one
                self.selected = self._selected
            self._picked_picture = False
            self.group_preview = {}
            self._sync_palette()
            self.update()
            return
        moved, self.group_preview = self._group_changed(event), {}
        originals = {i: self.drawing.items[i] for i in moved}
        primary, others = self._selected, set(self.also)

        def change(drawing):
            for index, shape in moved.items():
                if index < len(drawing.items) and drawing.items[index] == originals[index]:
                    drawing = drawing.with_item(index, shape)
            return drawing
        if self.commit(change, lambda d: primary):
            self.also = {i for i in others if i < len(self.drawing.items)}
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self.drag is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self._release(event)
        self.guides = []
        self.update()

    def _release(self, event) -> None:
        if self.drag[0] in ("band", "group", "frame"):
            if self.drag[0] == "band":
                self._release_band(event, self.drag[2])
            else:
                self._release_group(event)
            self.drag = None
            return
        result, drag = self._dragged(event), self.drag
        word, self.hover_word = self.hover_word, None
        spot, self.hover_spot, self.spot_targets = self.hover_spot, None, []
        image, self.hover_image = self.hover_image, None
        self.pin_waits, self.pin_loop, self.pointer = False, None, None
        self.drag = self.preview = None
        if result is None:
            self.update()
            return
        index, shape = result
        if spot is not None and drag[0] == "handle" and index < len(self.drawing.items):
            self.pin_to_spot(index, drag[-1], shape, drag[2], spot)
            self.update()
            return
        if image is not None and drag[0] == "handle" and index < len(self.drawing.items):
            self.pin_end(index, drag[-1], shape, drag[2], image[0], image[2], image[1])
            self.update()
            return
        if word is not None and drag[0] == "handle" and index < len(self.drawing.items):
            self.pin_end(index, drag[-1], shape, drag[2], word, self._mm(event) or (0.0, 0.0))
            self.update()
            return
        if drag[0] == "create":
            x1, y1 = drag[2]
            point = self._mm(event)
            if point is None or math.hypot(point[0] - x1, point[1] - y1) < CLICK_MM:
                shape = g.snapped(tool_shape(drag[3], default_shape(drag[1], x1, y1, self.style, self.tips)))
            self.commit(lambda d: d.adding(shape), lambda d: len(d.items) - 1)
        elif shape != self.drawing.items[index]:
            original = drag[-1]
            self.commit(lambda d: d.with_item(index, shape) if index < len(d.items) and d.items[index] == original
                        else d, lambda d: index)
        self.update()

    CLIPBOARD_KEYS = (QKeySequence.StandardKey.Copy, QKeySequence.StandardKey.Cut, QKeySequence.StandardKey.Paste)

    def event(self, event) -> bool:
        # Copy, cut and paste belong to the drawing while it has the focus, before any shortcut of the window.
        if event.type() == QEvent.Type.ShortcutOverride and any(event.matches(k) for k in self.CLIPBOARD_KEYS):
            event.accept()
            return True
        return super().event(event)

    def mouseDoubleClickEvent(self, event) -> None:
        """A double-click on a rectangle, ellipse or block arrow with Select edits its text."""
        point = self._mm(event)
        page = self.page_map()
        shape = self.selected_shape()
        shown = self.resolved(shape) if shape is not None else None
        if self.tool == "select" and point is not None and page is not None and isinstance(shown, TEXTED) \
                and g.hit(shown, *point, HIT_PX / page.px_per_mm) is not None:
            self.edit_text()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event) -> None:
        key, mods = event.key(), event.modifiers()
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy_selected()
            return
        if event.matches(QKeySequence.StandardKey.Cut):
            self.cut_selected()
            return
        if event.matches(QKeySequence.StandardKey.Paste):
            self.paste()
            return
        if event.matches(QKeySequence.StandardKey.SelectAll):
            self.set_tool("select")
            self.selected = None
            self.select_more([i for i, _ in self.shown_shapes(self.page.step if self.page else None)])
            return
        for tool, _, _, shortcut in TOOLS:
            if key == shortcut and not mods & ~Qt.KeyboardModifier.ShiftModifier:
                self.set_tool(tool)
                return
        if key == Qt.Key.Key_P and not mods:
            self.toggle_pinning()
            return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected()
            return
        if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown) and self.selected_shape() is not None:
            shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
            self.restack(next(where for where, _, k, sh in LAYERS if k == key and sh == shift))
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
            if index == dragged or index in self.group_preview:
                continue
            later = step is not None and shape.reveal is not None and not shape.reveal.shows(step)
            if self._shown_by_image(shape) and not later:
                continue
            shown = self.resolved(shape)
            if shown is not None:
                self._paint_shape(painter, page, shown, 70 if later else 200)
        if self.hover_word is not None:
            self._paint_word(painter, page, self.hover_word)
        if self.spot_targets:
            self._paint_spots(painter, page)
        hint = self.pin_hint()
        if hint and self.pointer is not None:
            self._paint_hint(painter, self.pointer, hint)
        if self.preview is not None:
            self._paint_shape(painter, page, self.preview[1], 230)
        for moved in self.group_preview.values():
            self._paint_shape(painter, page, moved, 230)
        several = len(self.selection()) > 1
        if self.tool == "select":           # the other selected shapes (all of several): a dashed frame each
            for index in self.selection():
                if index == self.selected and not several:
                    continue
                shown = self.group_preview.get(index) or self.resolved(self.drawing.items[index])
                if shown is not None:
                    self._paint_frame(painter, page, shown)
        shape = self.preview[1] if self.preview is not None and self.preview[0] == self.selected else \
            self.group_preview.get(self.selected) or self.selected_shape()
        shape = self.resolved(shape) if shape is not None else None
        if shape is not None and self.tool == "select" and several:
            shown = [self.group_preview.get(i) or self.resolved(self.drawing.items[i]) for i in self.selection()]
            shown = [s for s in shown if s is not None]
            if shown:
                self._paint_group_handles(painter, page, g.framed(shown))
        elif shape is not None and self.tool == "select":
            self._paint_handles(painter, page, shape)
        if self.tool == "select":
            self._paint_pictures(painter, page)
        if self.guides:
            painter.setPen(QPen(QColor(GUIDE_COLOR), 1, Qt.PenStyle.DashLine))
            width, height = page.size_mm
            for axis, value in self.guides:
                start = page.to_px(value, 0) if axis == "x" else page.to_px(0, value)
                end = page.to_px(value, height) if axis == "x" else page.to_px(width, value)
                painter.drawLine(QPointF(*start), QPointF(*end))
        if self.band is not None:
            color = QColor(self.host.theme().selection)
            painter.setPen(QPen(color, 1, Qt.PenStyle.DashLine))
            color.setAlpha(30)
            painter.setBrush(color)
            painter.drawRect(self.band)
        painter.end()

    def _paint_pictures(self, painter: QPainter, page: g.PageMap) -> None:
        """A dotted frame, with its name, around each described picture a selected shape is in."""
        theme = self.host.theme()
        chosen = self.selection()
        for name in illustrations.ids(self.drawing):
            members = illustrations.members(self.drawing, name)
            if not set(members) & set(chosen):
                continue
            shown = [self.group_preview.get(i) or self.resolved(self.drawing.items[i]) for i in members]
            shown = [s for s in shown if s is not None and is_shape(s)]
            if not shown:
                continue
            left, top, right, bottom = g.framed(shown)
            x1, y1 = page.to_px(left, top)
            x2, y2 = page.to_px(right, bottom)
            box = QRectF(x1, y1, x2 - x1, y2 - y1).adjusted(-PICTURE_MARGIN_PX, -PICTURE_MARGIN_PX,
                                                            PICTURE_MARGIN_PX, PICTURE_MARGIN_PX)
            painter.setPen(QPen(QColor(theme.selection), 1, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(box)
            font = painter.font()
            font.setPixelSize(max(9, theme.font_small))
            painter.setFont(font)
            painter.drawText(QPointF(box.left(), box.top() - 3), f"Picture tikz:{name}")

    def _turning(self, painter: QPainter, page: g.PageMap, shape) -> bool:
        """For a turned shape: save the painter and turn it about the shape's center (the caller paints the shape
        upright, then restores); False for an upright one."""
        if not getattr(shape, "rotate", 0):
            return False
        cx, cy = page.to_px(*g.center(shape))
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(-shape.rotate)       # Qt turns clockwise as seen, TikZ counterclockwise
        painter.translate(-cx, -cy)
        return True

    def _paint_frame(self, painter: QPainter, page: g.PageMap, shape) -> None:
        """A dashed frame around a selected shape that is not the one with handles."""
        if self._turning(painter, page, shape):
            self._paint_frame(painter, page, g.upright(shape))
            painter.restore()
            return
        left, top, right, bottom = shape.box
        x1, y1 = page.to_px(left, top)
        x2, y2 = page.to_px(right, bottom)
        painter.setPen(QPen(QColor(self.host.theme().selection), 1, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(x1 - 3, y1 - 3, x2 - x1 + 6, y2 - y1 + 6))

    def _paint_shape(self, painter: QPainter, page: g.PageMap, shape, alpha: int) -> None:
        if self._turning(painter, page, shape):
            self._paint_shape(painter, page, g.upright(shape), alpha)
            painter.restore()
            return
        theme = self.host.theme()
        color = paint_color(shape.style.color, self.drawing, theme.text, self.page)
        color.setAlpha(alpha)
        line_pt = width_pt(shape.style.thickness)
        pen = QPen(color, max(1.0, line_pt * page.rect[2] / page.size_pt[0]))
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        pattern = dash_pattern(shape.style.dash, line_pt)
        if pattern is not None:
            pen.setDashPattern(pattern)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        style = shape.style
        if style.fill is not None and isinstance(shape, FILLED):
            fill = paint_color(style.fill, self.drawing, theme.text, self.page)
            fill.setAlpha(round(alpha * (style.fill_opacity if style.fill_opacity is not None else 1)))
            painter.setBrush(fill)
        radius = (style.rounded or 0) * page.px_per_mm if isinstance(shape, ROUNDED) else 0
        if isinstance(shape, TextNote):
            self._paint_note(painter, page, shape, color)
            return
        if isinstance(shape, BlockArrow):
            points = [QPointF(*page.to_px(x, y)) for x, y in shape.corners]
            if radius:
                painter.drawPath(rounded_path(points, radius))
            else:
                painter.drawPolygon(points)
            self._paint_text(painter, page, shape, color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            for pin, at in ((shape.pin1, (shape.x1, shape.y1)), (shape.pin2, (shape.x2, shape.y2))):
                if pin is not None:
                    painter.drawEllipse(QPointF(*page.to_px(*at)), PIN_DOT_PX / 2, PIN_DOT_PX / 2)
            return
        if isinstance(shape, Arrow):
            start, end = QPointF(*page.to_px(shape.x1, shape.y1)), QPointF(*page.to_px(shape.x2, shape.y2))
            points, controls = shape.drawn()            # shortened by the gaps at pinned ends, as TikZ draws it
            controls = tuple(QPointF(*page.to_px(*c)) for c in controls) if controls is not None else None
            points = [QPointF(*page.to_px(*p)) for p in points]
            rounding = (shape.style.rounded or 0) * page.px_per_mm if shape.kinks else 0.0
            paint_arrow(painter, points[0], points[-1], page.rect[2] / page.size_pt[0], line_pt, shape.start,
                        shape.end, color, pattern, controls, tuple(points[1:-1]), rounding)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            for pin, at in ((shape.pin1, start), (shape.pin2, end)):
                if pin is not None:
                    painter.drawEllipse(at, PIN_DOT_PX / 2, PIN_DOT_PX / 2)
            self._paint_label(painter, page, shape, color)
            return
        left, top, right, bottom = shape.box
        x1, y1 = page.to_px(left, top)
        x2, y2 = page.to_px(right, bottom)
        rect = QRectF(x1, y1, x2 - x1, y2 - y1)
        if isinstance(shape, Ellipse):
            painter.drawEllipse(rect)
        elif shape.corners is not None:         # a diamond or triangle
            points = [QPointF(*page.to_px(x, y)) for x, y in shape.corners]
            painter.drawPath(rounded_path(points, radius)) if radius else painter.drawPolygon(points)
        elif radius:
            painter.drawRoundedRect(rect, radius, radius)
        else:
            painter.drawRect(rect)
        self._paint_text(painter, page, shape, color)
        dots = pinned_handles(shape.side_pins)
        if dots:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            places = g.handles(shape)
            for name in dots:
                painter.drawEllipse(QPointF(*page.to_px(*places[name])), PIN_DOT_PX / 2, PIN_DOT_PX / 2)

    def _paint_text(self, painter: QPainter, page: g.PageMap, shape, color: QColor) -> None:
        """A shape's text in its middle, wrapped at its width, until the render shows it as LaTeX sets it."""
        if not getattr(shape, "text", None):
            return
        (ax, ay), (bx, by) = spots.points(shape)
        cx, cy = page.to_px((ax + bx) / 2, (ay + by) / 2)
        w = wrap_width(shape) * page.px_per_mm
        if not shape.text_wrap:
            w = page.rect[2]                # wide enough: only the line breaks break it
        font = painter.font()
        size_pt = next((pt for name, _, pt in TEXT_SIZES if name == shape.text_size), TEXT_PT)
        font.setPixelSize(max(6, round(size_pt * page.rect[2] / page.size_pt[0])))
        if shape.text_color is not None:
            color = QColor(paint_color(shape.text_color, self.drawing, self.host.theme().text, self.page))
        layout = QTextLayout(tex_to_text(shape.text).replace("\n", " "), font)
        option = QTextOption(Qt.AlignmentFlag.AlignHCenter)
        option.setWrapMode(QTextOption.WrapMode.WordWrap)
        layout.setTextOption(option)
        pitch = QFontMetricsF(font).lineSpacing() * (shape.text_spread or 1.0)
        top = 0.0
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(w)
            line.setPosition(QPointF(0, top))
            top += pitch
        layout.endLayout()
        painter.save()
        painter.setPen(color)
        layout.draw(painter, QPointF(cx - w / 2, cy - top / 2))
        painter.restore()

    def label_box(self, page: g.PageMap, shape: Arrow, font) -> tuple[QRectF, float, list[str], float]:
        """Where a line's label is painted (px), the angle it is turned by (degrees, clockwise), its lines and their
        pitch. The box is the label's before turning, about its center: halfway along the line, turned to the line's
        slope as TikZ's "sloped" does (never upside down), its nearest edge TikZ's inner sep (a third of an em, on both
        sides of the text) above or below the line, or centered on the line."""
        lines = tex_to_text(shape.text).split("\n")
        metrics = QFontMetricsF(font)
        pitch = metrics.lineSpacing() * (shape.text_spread or 1.0)
        w = max(metrics.horizontalAdvance(line) for line in lines)
        h = pitch * (len(lines) - 1) + metrics.height()
        mx, my = page.to_px(*shape.middle)
        (ax, ay), (bx, by) = shape.label_ends
        x1, y1 = page.to_px(ax, ay)
        x2, y2 = page.to_px(bx, by)
        dx, dy = x2 - x1, y2 - y1
        if dx < 0:                                  # turned the other way round, so it reads left to right
            dx, dy = -dx, -dy
        angle = math.degrees(math.atan2(dy, dx)) if dx or dy else 0.0
        if shape.label != "on":
            up = (math.sin(math.radians(angle)), -math.cos(math.radians(angle)))    # the label's up, on the page
            reach = (h / 2 + font.pixelSize() / 3 * 2) * (1 if shape.label == "above" else -1)
            mx, my = mx + up[0] * reach, my + up[1] * reach
        return QRectF(mx - w / 2, my - h / 2, w, h), angle, lines, pitch

    def _text_font(self, painter: QPainter, page: g.PageMap, shape):
        font = painter.font()
        size_pt = next((pt for name, _, pt in TEXT_SIZES if name == shape.text_size), TEXT_PT)
        font.setPixelSize(max(6, round(size_pt * page.rect[2] / page.size_pt[0])))
        return font

    def note_box(self, page: g.PageMap, note: TextNote, font) -> tuple[QRectF, list[str], float]:
        """Where a text note is painted (px), its lines and their pitch: centered on its point."""
        lines = tex_to_text(note.text).split("\n")
        metrics = QFontMetricsF(font)
        pitch = metrics.lineSpacing() * (note.text_spread or 1.0)
        w = max(metrics.horizontalAdvance(line) for line in lines)
        h = pitch * (len(lines) - 1) + metrics.height()
        cx, cy = page.to_px(note.x, note.y)
        return QRectF(cx - w / 2, cy - h / 2, w, h), lines, pitch

    def _paint_note(self, painter: QPainter, page: g.PageMap, note: TextNote, color: QColor) -> None:
        """A text note, until the render shows it as LaTeX sets it."""
        font = self._text_font(painter, page, note)
        box, lines, pitch = self.note_box(page, note, font)
        self._paint_lines(painter, font, box, lines, pitch, color)

    def _paint_lines(self, painter: QPainter, font, box: QRectF, lines: list[str], pitch: float,
                     color: QColor) -> None:
        painter.save()
        painter.setFont(font)
        painter.setPen(color)
        metrics = QFontMetricsF(font)
        for k, line in enumerate(lines):
            x = box.center().x() - metrics.horizontalAdvance(line) / 2
            painter.drawText(QPointF(x, box.top() + k * pitch + metrics.ascent()), line)
        painter.restore()

    def _paint_label(self, painter: QPainter, page: g.PageMap, shape: Arrow, color: QColor) -> None:
        """A line's label, until the render shows it as LaTeX sets it."""
        if not shape.text:
            return
        font = painter.font()
        size_pt = next((pt for name, _, pt in TEXT_SIZES if name == shape.text_size), TEXT_PT)
        font.setPixelSize(max(6, round(size_pt * page.rect[2] / page.size_pt[0])))
        if shape.text_color is not None:
            color = QColor(paint_color(shape.text_color, self.drawing, self.host.theme().text, self.page))
        box, angle, lines, pitch = self.label_box(page, shape, font)
        painter.save()
        center = box.center()
        painter.translate(center)
        painter.rotate(angle)
        box = box.translated(-center)
        if shape.label == "on":             # the slide's background under the text, as fill=c_canvas
            pad = font.pixelSize() / 3
            painter.fillRect(box.adjusted(-pad, -pad, pad, pad),
                             paint_color("c_canvas", self.drawing, self.host.theme().surface, self.page))
        painter.setFont(font)
        painter.setPen(color)
        metrics = QFontMetricsF(font)
        for k, line in enumerate(lines):
            x = box.center().x() - metrics.horizontalAdvance(line) / 2
            painter.drawText(QPointF(x, box.top() + k * pitch + metrics.ascent()), line)
        painter.restore()

    def _paint_spots(self, painter: QPainter, page: g.PageMap) -> None:
        """The points of other shapes and of images a dragged end can be pinned to: small rings, the one it would be
        pinned to filled."""
        color = QColor(self.host.theme().selection)
        painter.setPen(QPen(color, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for point in self.spot_targets:
            painter.drawEllipse(QPointF(*page.to_px(*point)), SPOT_PX, SPOT_PX)
        chosen = self.hover_spot[3] if self.hover_spot is not None else self.hover_image[2] if self.hover_image else None
        if chosen is not None:
            painter.setBrush(color)
            painter.drawEllipse(QPointF(*page.to_px(*chosen)), SPOT_PX + 1, SPOT_PX + 1)

    def pin_hint(self) -> str:
        """The note beside the pointer while an end is dragged: why it is not pinned where it is; "" when it is, or
        when there is nothing to pin to."""
        if self.hover_spot is not None or self.hover_image is not None or self.hover_word is not None:
            return ""
        if self.pin_loop is not None and self.drag is not None and self.drag[0] == "handle":
            return self.loop_tip(self.drag[1])
        return PIN_WAIT_TIP if self.pin_waits else ""

    def _paint_hint(self, painter: QPainter, at: QPointF, text: str) -> None:
        """A small note beside the pointer."""
        theme = self.host.theme()
        metrics = painter.fontMetrics()
        box = QRectF(at.x() + 16, at.y() + 16, metrics.horizontalAdvance(text) + 12, metrics.height() + 6)
        box.moveLeft(max(0.0, min(box.left(), self.width() - box.width() - 1)))         # whole, also at the edges
        if box.bottom() > self.height() - 1:
            box.moveBottom(at.y() - 8)
        painter.setPen(QPen(QColor(theme.line), 1))
        painter.setBrush(QColor(theme.surface))
        painter.drawRoundedRect(box, 4, 4)
        painter.setPen(QColor(theme.text))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_word(self, painter: QPainter, page: g.PageMap, word) -> None:
        """The outline of the word a dragged arrow end would be pinned to."""
        x0, y0, x1, y1 = (g.pt_to_mm(v) for v in word.box)
        left, top = page.to_px(x0, y0)
        right, bottom = page.to_px(x1, y1)
        color = QColor(self.host.theme().selection)
        painter.setPen(QPen(color, 1.5))
        color.setAlpha(40)
        painter.setBrush(color)
        painter.drawRoundedRect(QRectF(left - 2, top - 1, right - left + 4, bottom - top + 2), 3, 3)

    def _paint_group_handles(self, painter: QPainter, page: g.PageMap, frame) -> None:
        """The frame around several selected shapes, with handles that resize and turn them together."""
        theme = self.host.theme()
        x1, y1 = page.to_px(frame[0], frame[1])
        x2, y2 = page.to_px(frame[2], frame[3])
        painter.setPen(QPen(QColor(theme.selection), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(x1, y1, x2 - x1, y2 - y1))
        self._paint_handles(painter, page, Rect(*frame))

    def _paint_handles(self, painter: QPainter, page: g.PageMap, shape) -> None:
        theme = self.host.theme()
        turn = g.rotate_handle(shape)
        if turn is not None:                    # the turning handle: a ring on a stem from the top's middle
            left, top, right, bottom = shape.box
            stem = g.turned_point(((left + right) / 2, top), shape)
            painter.setPen(QPen(QColor(theme.selection), 1))
            painter.drawLine(QPointF(*page.to_px(*stem)), QPointF(*page.to_px(*turn)))
            painter.setBrush(QColor(theme.surface))
            painter.drawEllipse(QPointF(*page.to_px(*turn)), HANDLE_PX / 2 + 1, HANDLE_PX / 2 + 1)
        if isinstance(shape, TextNote):         # no other handles: a dashed frame says it is selected
            pen = QPen(QColor(theme.selection), 1, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            turning = self._turning(painter, page, shape)
            box = self.note_box(page, shape, self._text_font(painter, page, shape))[0]
            painter.drawRect(box.adjusted(-3, -2, 3, 2))
            if turning:
                painter.restore()
            return
        painter.setPen(QPen(QColor(theme.selection), 1))
        painter.setBrush(QColor(theme.surface))
        for name, (hx, hy) in g.handles(shape).items():
            x, y = page.to_px(hx, hy)
            box = QRectF(x - HANDLE_PX / 2, y - HANDLE_PX / 2, HANDLE_PX, HANDLE_PX)
            if name == "bend":          # a round handle: it bends the line rather than moving a corner
                painter.drawEllipse(box)
            elif name.startswith("kink"):       # a diamond: where the line bends
                r = HANDLE_PX / 2 + 1
                painter.drawPolygon([QPointF(x, y - r), QPointF(x + r, y), QPointF(x, y + r), QPointF(x - r, y)])
            else:
                painter.drawRect(box)

    def closeEvent(self, event) -> None:
        self._stop()
        super().closeEvent(event)
