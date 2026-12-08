# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Make the manual slides' pictures (manual/media/): each toolbar button as a small button picture, an example of what
each tool draws (typeset by SlideMage with LuaLaTeX, as the slide gets it), the toolbar, and a described picture as
the editor shows it; and their descriptions (manual/media/alt-text.json).

    PYTHONPATH=<SlideMage>/src;. QT_QPA_PLATFORM=offscreen python tools/manual_images.py

Needs SlideMage's sources and a TeX installation, as the compile tests do."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from readme_images import Context, Host, typeset  # noqa: E402
from slidemage.ui.kit.fonts import load_fonts  # noqa: E402
from slidemage.ui.kit.widgets import draw_glyph  # noqa: E402

from tikz_draw.model import Arrow, BlockArrow, Drawing, Ellipse, Rect, Spot, Style, TextNote  # noqa: E402
from tikz_draw.overlay import DrawOverlay  # noqa: E402
from tikz_draw.source_block import with_drawing  # noqa: E402

MEDIA = ROOT / "manual" / "media"
PROJECT_PATH = "media/extensions/plugin-tikz-draw/"
SOURCE = "Own illustration (TikZ drawing plugin, tools/manual_images.py)."
DRAFTED = "claude-opus-5.5 (manual build)"
PAGE_WIDTH_PX = 2000                # the typeset page's width: 12.5 px per mm
PX_PER_MM = PAGE_WIDTH_PX / 160
BUTTON_PX, GLYPH_PX = 72, 44
PLAIN = "\\setSlideVersion{1-0-0}\n\\begin{frame}[plain]\n\t\\mbox{}\n\\end{frame}\n"
CELL = (38.0, 26.0)                 # mm: one example


def cell(k: int) -> tuple[float, float]:
    """The top-left corner (mm) of example k: four in a row, three rows."""
    return 2.0 + (k % 4) * 39.5, 3.0 + (k // 4) * 29.0


BLUE = Style("c_secondary_blue", fill="c_secondary_blue", fill_opacity=0.15)
BLACK = Style("black")

# (file stem, slide id, short description, the shapes at the cell's corner (x, y))
EXAMPLES = (
    ("example-rectangle", "3hd", "A blue rectangle with a light blue fill and the word Box in its middle.",
     lambda x, y: [Rect(x + 4, y + 5, x + 34, y + 21, BLUE, text="Box")]),
    ("example-ellipse", "3hd", "A red ellipse, wider than high, and a red circle beside it.",
     lambda x, y: [Ellipse(x + 12, y + 13, 9, 6), Ellipse(x + 29, y + 13, 6, 6)]),
    ("example-diamond", "3hd", "A blue diamond standing on its point, with a question mark in its middle.",
     lambda x, y: [Rect(x + 6, y + 2, x + 32, y + 24, BLUE, outline="diamond", text="?")]),
    ("example-triangle", "3hd", "A red triangle with its point at the top and a light red fill.",
     lambda x, y: [Rect(x + 8, y + 3, x + 30, y + 23, Style(fill="c_custom_red", fill_opacity=0.15),
                        outline="triangle")]),
    ("example-line", "3he", "Two black arrows from left to right: a straight one, and below it one bent "
                            "upwards with the label yes above its middle.",
     lambda x, y: [Arrow(x + 3, y + 6, x + 35, y + 6, BLACK, end="Stealth"),
                   Arrow(x + 3, y + 22, x + 35, y + 22, BLACK, end="Stealth", bend=25, text="yes")]),
    ("example-block-arrow", "3he", "A broad blue arrow pointing right, with a light blue fill.",
     lambda x, y: [BlockArrow(x + 3, y + 13, x + 35, y + 13, 7, 15, 9, BLUE)]),
    ("example-text", "3he", "The words Free text in red italics, on their own.",
     lambda x, y: [TextNote(x + 19, y + 13, "\\textit{Free text}", Style("c_custom_red"), text_size="large")]),
    ("example-rotated", "3hf", "A red rectangle with the word Turned, rotated 25 degrees counterclockwise.",
     lambda x, y: [Rect(x + 8, y + 7, x + 30, y + 19, text="Turned", rotate=25.0)]),
    ("example-styles", "3hb", "Three red lines of growing thickness: solid, dashed and dotted; the dotted one has a "
                              "filled circle at its start and a Latex arrow tip at its end.",
     lambda x, y: [Arrow(x + 3, y + 5, x + 35, y + 5, Style(thickness="line width=0.5pt")),
                   Arrow(x + 3, y + 13, x + 35, y + 13, Style(thickness="line width=1pt", dash="dashed")),
                   Arrow(x + 3, y + 21, x + 35, y + 21, Style(thickness="line width=2pt", dash="dotted"),
                         start="Circle", end="Latex")]),
    ("example-pinned", "3hc", "Two small blue boxes, A at the left and B at the right and lower; a black arrow runs "
                              "from the right side of A to the top of B.",
     lambda x, y: [Rect(x + 2, y + 3, x + 14, y + 11, BLUE, text="A", name="tds1"),
                   Rect(x + 24, y + 15, x + 36, y + 23, BLUE, text="B", name="tds2"),
                   Arrow(0, 0, 0, 0, BLACK, end="Stealth", pin1=Spot("tds1", "b", "m"), pin2=Spot("tds2", "m", "a"))]),
    ("example-aligned", "3hf", "Three blue boxes of different heights in a row, their tops on one line and equal "
                               "gaps between them.",
     lambda x, y: [Rect(x + 2, y + 4, x + 11, y + 12, BLUE), Rect(x + 14.5, y + 4, x + 23.5, y + 20, BLUE),
                   Rect(x + 27, y + 4, x + 36, y + 16, BLUE)]),
)

# (button, icon name in the toolbar's own icon set or a tool key, file stem)
BUTTONS = (("tool", "select"), ("tool", "rect"), ("tool", "ellipse"), ("tool", "diamond"), ("tool", "triangle"),
           ("tool", "line"), ("tool", "block"), ("tool", "text"),
           ("palette", "color_button"), ("palette", "width_button"), ("palette", "dash_button"),
           ("palette", "fill_button"), ("palette", "round_button"), ("palette", "text_button"),
           ("palette", "tip_button"), ("palette", "pin_button"), ("palette", "picture_button"),
           ("palette", "layer_button"), ("palette", "close_button"))


def save(image: QImage, stem: str) -> str:
    MEDIA.mkdir(parents=True, exist_ok=True)
    path = MEDIA / f"{stem}.png"
    image.save(str(path))
    print(path)
    return PROJECT_PATH + path.name


def button_picture(button) -> QImage:
    """A toolbar button as a picture: its icon on a light rounded key, readable on light and dark slides."""
    image = QImage(BUTTON_PX, BUTTON_PX, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#b8b8b8"), 2))
    painter.setBrush(QColor("#f4f4f4"))
    painter.drawRoundedRect(QRectF(2, 2, BUTTON_PX - 4, BUTTON_PX - 4), 12, 12)
    offset = (BUTTON_PX - GLYPH_PX) // 2
    if button.text():               # a glyph of the icon font, by its name
        painter.drawImage(offset, offset, draw_glyph(button.text(), "#1e1e1e", GLYPH_PX, GLYPH_PX, 1))
    else:                           # a drawn icon (the ellipse, the diamond)
        painter.drawPixmap(offset, offset, button.icon().pixmap(GLYPH_PX, GLYPH_PX))
    painter.end()
    return image


def overlay_for(text: str, width: int, height: int, size_pt, margin: int) -> DrawOverlay:
    """The editor over a page `width` x `height` px (logical) with `margin` px above it."""
    page = SimpleNamespace(slide=Path("slides/zz1-EN-Draw-current.tex"), editable=True, reason="", size_pt=size_pt,
                           rendered_text=text, step=None, colors={}, steps=None)
    rect = (0.0, float(margin), float(width), float(height - margin))
    widget = DrawOverlay(Host(text), Context(page, rect))
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    widget.resize(width, height)
    widget.show()
    return widget


def buttons(entries: dict) -> None:
    """Every toolbar button, the tools' and the others'."""
    widget = overlay_for(PLAIN, 800, 450, (453.54, 255.12), 0)
    for kind, key in BUTTONS:
        button = widget.tool_buttons[key] if kind == "tool" else getattr(widget, key)
        stem = ("tool-" + key) if kind == "tool" else "button-" + key.removesuffix("_button").replace("_", "-")
        entries[save(button_picture(button), stem)] = decorative()
    widget.close()


def decorative() -> dict:
    return {"role": "decorative", "status": "auto", "short": "", "long": "", "source": SOURCE,
            "takeaway_default": "", "drafted_by": DRAFTED, "used_on": {}}


def informative(short: str, slide: str, long: str = "") -> dict:
    return {"role": "informative", "status": "auto", "short": short, "long": long, "source": SOURCE,
            "takeaway_default": "", "drafted_by": DRAFTED, "used_on": {slide: {}}}


def examples(entries: dict) -> None:
    """Every example on one plain page, typeset once, each cut out."""
    shapes = []
    for k, (*_, make) in enumerate(EXAMPLES):
        shapes += make(*cell(k))
    image, _ = typeset(with_drawing(PLAIN, Drawing(tuple(shapes))), MEDIA / "page", PAGE_WIDTH_PX)
    for k, (stem, slide, short, _) in enumerate(EXAMPLES):
        x, y = cell(k)
        cut = image.copy(round(x * PX_PER_MM), round(y * PX_PER_MM), round(CELL[0] * PX_PER_MM),
                         round(CELL[1] * PX_PER_MM))
        entries[save(cut, stem)] = informative(short, slide)


def described_picture(entries: dict) -> None:
    """A described picture selected in the editor: its dotted frame with its name, and the toolbar above it."""
    drawing = Drawing((Rect(30, 40, 60, 54, BLUE, text="Plan", name="tds1", illustration="zz1-tikz"),
                       Rect(90, 40, 120, 54, BLUE, text="Do", name="tds2", illustration="zz1-tikz"),
                       Arrow(0, 0, 0, 0, BLACK, end="Stealth", pin1=Spot("tds1", "b", "m"),
                             pin2=Spot("tds2", "a", "m"), illustration="zz1-tikz")))
    text = with_drawing(PLAIN, drawing)
    margin, width, scale = 110, 1280, 2
    page_image, size_pt = typeset(text, MEDIA / "page", width * scale)
    height = page_image.height() // scale + margin
    image = QImage(width * scale, height * scale, QImage.Format.Format_ARGB32)
    image.setDevicePixelRatio(scale)
    image.fill(QColor("#e4e4e4"))
    painter = QPainter(image)
    painter.drawImage(QRectF(0, margin, width, height - margin), page_image)
    painter.end()
    widget = overlay_for(text, width, height, size_pt, margin)
    widget.selected = 0
    widget.select_more([1, 2])
    widget._sync_palette()
    QApplication.processEvents()
    widget.steps_box.hide()
    widget.palette_box.adjustSize()
    widget._place_palette()
    QApplication.processEvents()
    box = widget.palette_box
    toolbar = QImage(box.width() * 3, box.height() * 3, QImage.Format.Format_ARGB32)
    toolbar.setDevicePixelRatio(3)
    toolbar.fill(Qt.GlobalColor.transparent)
    box.render(toolbar)
    entries[save(toolbar, "toolbar")] = informative(
        "The drawing toolbar.", "3ha",
        "A row of buttons: Select, Rectangle, Ellipse, Diamond, Triangle, Line, Block arrow and Text; then Line "
        "color, Thickness, Line style, Fill, Corner rounding, Text, the picture button, Drawing order, Delete and "
        "Close.")
    painter = QPainter(image)
    widget.render(painter, QPointF(0, 0).toPoint())
    painter.end()
    page = widget.page_map()
    left, top = page.to_px(24, 32)
    right, bottom = page.to_px(126, 58)
    top -= 34                       # the picture's name above its frame, the turning handle
    cut = image.copy(round(left * scale), round(top * scale), round((right - left) * scale),
                     round((bottom - top) * scale))
    entries[save(cut, "described-picture")] = informative(
        "Two blue boxes, Plan and Do, joined by an arrow, selected as one picture.", "3hf",
        "The boxes and the arrow each have a dashed selection frame; a dotted frame around all three is labeled "
        "Picture tikz:zz1-tikz, and the frame around the selection has handles at its corners and sides and a "
        "round rotation handle above.")
    widget.close()


def main() -> None:
    app = QApplication.instance() or QApplication([])
    load_fonts()
    app.setFont(QFont("Roboto"))       # the app's UI font, as the editor's labels have it there
    entries: dict = {}
    buttons(entries)
    examples(entries)
    described_picture(entries)
    for path, entry in entries.items():      # the slides that show it
        entry["used_on"] = {slide.name.split("-", 1)[0]: {} for slide in sorted((ROOT / "manual" / "slides").glob("*.tex"))
                            if path in slide.read_text(encoding="utf-8")}
    store = {"version": 2, "images": dict(sorted(entries.items()))}
    (MEDIA / "alt-text.json").write_text(json.dumps(store, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                                         newline="\n")
    del app


if __name__ == "__main__":
    main()
