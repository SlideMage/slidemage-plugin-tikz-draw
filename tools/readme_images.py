# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Make the README's pictures: a slide with a drawing, typeset by SlideMage (LuaLaTeX), with the editor's overlay
(palette, selection, handles) on top, as the Preview shows it.

    PYTHONPATH=<SlideMage>/src;. QT_QPA_PLATFORM=offscreen python tools/readme_images.py

Writes docs/images/*.png. Needs SlideMage's sources and a TeX installation, as the compile tests do."""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pymupdf
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from slidemage import preview_target, project
from slidemage.plugins.host import _theme_tokens
from slidemage.ui.kit.fonts import load_fonts
from slidemage.ui.kit.widgets import IconButton, glyph_icon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tikz_draw.model import Arrow, Drawing, Rect, Style, TextNote  # noqa: E402
from tikz_draw.overlay import DrawOverlay  # noqa: E402
from tikz_draw.source_block import with_drawing  # noqa: E402

WIDTH_PX = 1280             # the page's width in the picture
MARGIN_PX = 84              # room above the page for the palette, as the Preview leaves around the page
BACKGROUND = "#e4e4e4"
SLIDE = ("\\setSlideVersion{1-0-0}\n\\begin{standardframe}{From idea to release}\n"
         "\t\\vspace*{55mm}\n\\end{standardframe}\n")


def diagram() -> Drawing:
    """A small flow chart: boxes, a decision diamond, labeled and bent lines pinned to the shapes, a note."""
    from tikz_draw.model import Spot
    blue, fill = Style("c_secondary_blue", fill="c_secondary_blue", fill_opacity=0.15), Style("black")
    return Drawing((
        Rect(15, 40, 45, 54, blue, text="Idea", name="tds1"),
        Rect(62, 32, 98, 62, blue, outline="diamond", text="Tested?", name="tds2"),
        Rect(115, 40, 145, 54, blue, text="Release", name="tds3"),
        Arrow(0, 0, 0, 0, fill, end="Stealth", pin1=Spot("tds1", "b", "m"), pin2=Spot("tds2", "a", "m")),
        Arrow(0, 0, 0, 0, fill, end="Stealth", pin1=Spot("tds2", "b", "m"), pin2=Spot("tds3", "a", "m"), text="yes"),
        Arrow(0, 0, 0, 0, fill, end="Stealth", pin1=Spot("tds2", "m", "b"), pin2=Spot("tds1", "m", "b"),
              bend=40, text="no", label="below"),
        TextNote(130, 70, "\\textit{ship it}", Style("c_custom_red"), text_size="small"),
        Arrow(124, 68, 128, 55, Style("c_custom_red"), end="Stealth", bend=-30),
    ))


class Host:
    """Just enough of SlideMage's plugin host for the overlay to paint as it does in the app."""

    def __init__(self, text: str):
        self.text = text

    def theme(self):
        return _theme_tokens(False)

    def IconButton(self, icon, tip, faint=False):
        return IconButton(icon, tip, faint=faint)

    def icon(self, name, color, px=16):
        return glyph_icon(name, color, px)

    def slide_text(self, path):
        return self.text

    def edit_slide_text(self, path, change):
        self.text = change(self.text)
        return self.text

    def show_message(self, text, error=False):
        print(text)


class Context:
    def __init__(self, page, rect):
        self._page, self._rect = page, rect

    def page(self):
        return self._page

    def page_rect(self):
        return self._rect

    def on_page_changed(self, callback):
        return lambda: None

    def close(self):
        pass


def typeset(text: str, out: Path, width_px: int = WIDTH_PX) -> tuple[QImage, tuple[float, float]]:
    """The slide's last page as an image `width_px` wide, and its size in points."""
    root = Path(tempfile.mkdtemp()) / "example"
    shutil.copytree(project.template_dir("example"), root, ignore=project._ignore_template_build_output)
    ctx = project.ProjectContext.at(root)
    path = ctx.slides_dir / "zz1-EN-Draw-current.tex"
    path.write_text(text, encoding="utf-8")
    log = []
    pdf = preview_target.render_text(preview_target.for_path(ctx, path), text, "instructor", "EN", log=log.append,
                                     all_steps=True)
    if pdf is None:
        raise SystemExit("\n".join(log[-30:]))
    with pymupdf.open(pdf) as doc:
        page = doc[-1]
        zoom = width_px / page.rect.width
        png = out.with_suffix(".page.png")
        page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).save(png)
        size = (page.rect.width, page.rect.height)
    image = QImage(str(png))
    png.unlink()
    return image, size


def picture(name: str, drawing: Drawing, select: list[int]) -> None:
    out = ROOT / "docs" / "images" / f"{name}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    text = with_drawing(SLIDE, drawing)
    image, size_pt = typeset(text, out)
    page = SimpleNamespace(slide=Path("slides/zz1-EN-Draw-current.tex"), editable=True, reason="", size_pt=size_pt,
                           rendered_text=text, step=None, colors={}, steps=None)
    canvas = QImage(image.width(), image.height() + MARGIN_PX, QImage.Format.Format_ARGB32)
    canvas.fill(QColor(BACKGROUND))
    painter = QPainter(canvas)
    painter.drawImage(0, MARGIN_PX, image)
    painter.end()
    image = canvas
    rect = (0.0, float(MARGIN_PX), float(image.width()), float(image.height() - MARGIN_PX))
    widget = DrawOverlay(Host(text), Context(page, rect))
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    widget.resize(image.width(), image.height())
    widget.show()
    if select:
        widget.selected = select[0]
        widget.select_more(select[1:])
    widget._sync_palette()
    QApplication.processEvents()
    widget.steps_box.hide()         # offscreen, its row is laid out before its label has a size: left out
    widget.palette_box.adjustSize()
    widget._place_palette()
    QApplication.processEvents()
    painter = QPainter(image)
    widget.render(painter, QPointF(0, 0).toPoint())
    painter.end()
    image.save(str(out))
    print(out)


def main() -> None:
    app = QApplication.instance() or QApplication([])
    load_fonts()
    picture("drawing", diagram(), [1])
    del app


if __name__ == "__main__":
    main()
