# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""A new block moves nothing on its slide (user, 2026-12-22): slides typeset by SlideMage's preview without and with a
drawing, their images, words and lines compared. Before, the block made a line of its own after text or an inline
picture, so the content of a centered slide moved up and a slide lost its source line.

Needs latexmk and lualatex; slow. Run against a SlideMage checkout as test_compile.py.
"""
from __future__ import annotations

import shutil

import pytest

pytestmark = pytest.mark.skipif(shutil.which("latexmk") is None or shutil.which("lualatex") is None,
                                reason="needs a TeX installation")
preview_target = pytest.importorskip("slidemage.preview_target")
import pymupdf  # noqa: E402

from slidemage import project  # noqa: E402

from tikz_draw.model import Arrow, Drawing, Ellipse, Rect, Style  # noqa: E402
from tikz_draw.source_block import with_drawing  # noqa: E402

RED = (0.8, 0.0, 0.0)                 # c_custom_red, the drawing's color; nothing else on these slides has it
PICTURE = "\\begin{tikzpicture}\n\t\t\\node[inner sep=0pt] {\\includegraphics[height=%s\\textheight]{media/shot.png}};\n\t\\end{tikzpicture}"
SOURCE = "\\source{Source: A book.}"
ITEMS = "\\begin{itemize}\n\t\t\\item One\n%s\t\t\\item Two\n\t\\end{itemize}"
HAND = "\\hbox{}\\par\\nointerlineskip  % by hand"

ONE = Drawing((Rect(20, 30, 60, 50),))
PICTURES = Drawing((Rect(20, 30, 60, 50, illustration="zz2-tikz"), Rect(20, 60, 60, 70, illustration="zz2-tikz2"),
                    Ellipse(95, 40, 15, 8), Arrow(60, 40, 80, 40)))


def _slide(body: str, frame: str = "standardframe", options: str = "") -> str:
    return f"\\setSlideVersion{{1-0-0}}\n\\begin{{{frame}}}{options}{{Title}}\n\t{body}\n\\end{{{frame}}}\n"


CASES = {
    "centered figure": (_slide("\\figurecenter\n\t" + PICTURE % "0.6", "figureframe"), ONE),
    "centered figure, no space after it": (_slide("\\figurecenter\n\t" + PICTURE % "0.6" + "%", "figureframe"), ONE),
    "centered figure and source": (_slide("\\figurecenter\n\t" + PICTURE % "0.7" + "\n\t" + SOURCE, "figureframe"), ONE),
    "middle of the slide, inline picture": (_slide(PICTURE % "0.6", options="[c]"), ONE),
    "middle of the slide, text": (_slide("A picture:\n\n\t" + PICTURE % "0.4" + "\n\n\tSome text.", options="[c]"), ONE),
    "middle of the slide, after a paragraph": (_slide(PICTURE % "0.4" + "\n\n\tSome text, gypsy.\\par", options="[c]"), ONE),
    "middle of the slide, after a list": (_slide(PICTURE % "0.3" + "\n\n\t" + ITEMS % "", options="[c]"), ONE),
    "list and source": (_slide(PICTURE % "0.3" + "\n\n\t" + ITEMS % "" + "\n\t" + SOURCE), ONE),
    "described pictures": (_slide("\\figurecenter\n\t" + PICTURE % "0.6", "figureframe", "[c]"), PICTURES),
    "after a pause": (_slide(PICTURE % "0.3" + "\n\n\t" + ITEMS % "\t\t\\pause\n" + "\n\n\tText.", options="[c]"), ONE),
    "a line by hand": (_slide("\\figurecenter\n\t" + PICTURE % "0.6" + "\n\t" + HAND, "figureframe"), ONE),
}


@pytest.fixture(scope="module")
def render(tmp_path_factory):
    root = tmp_path_factory.mktemp("tikz") / "example"
    shutil.copytree(project.template_dir("example"), root, ignore=project._ignore_template_build_output)
    ctx = project.ProjectContext.at(root)
    path = ctx.slides_dir / "zz2-EN-Place-current.tex"
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 30))
    pixmap.clear_with(90)
    pixmap.save(root / "media" / "shot.png")

    def render(text):
        path.write_text(text, encoding="utf-8")
        log = []
        pdf = preview_target.render_text(preview_target.for_path(ctx, path), text, "instructor", "EN",
                                         log=log.append, all_steps=True)
        assert pdf is not None, "\n".join(log[-30:])
        with pymupdf.open(pdf) as doc:
            return [_content(page) for page in doc]

    return render


def _content(page) -> tuple[dict, int]:
    """Where the page's images, words and lines are (points), without the drawing; and how many red lines it has."""
    images = [tuple(info["bbox"]) for info in page.get_image_info()]
    words = [(*word[:4], word[4]) for word in page.get_text("words")]
    drawings = page.get_drawings()
    red = [d for d in drawings if d.get("color") and all(abs(a - b) < 0.01 for a, b in zip(d["color"], RED))]
    lines = [tuple(d["rect"]) for d in drawings if d not in red]
    return {"images": images, "words": words, "lines": lines}, len(red)


def _same(before: list, after: list) -> bool:
    return len(before) == len(after) and all(
        a == b if isinstance(a, str) else abs(a - b) < 0.02
        for one, two in zip(before, after) for a, b in zip(one, two))


@pytest.mark.parametrize("name", CASES)
def test_a_new_block_moves_nothing_on_the_slide(render, name):
    slide, drawing = CASES[name]
    before, after = render(slide), render(with_drawing(slide, drawing))
    assert len(before) == len(after)
    for (plain, none), (drawn, red) in zip(before, after):
        assert none == 0 and red >= len(drawing.items)                  # the drawing is there, on every step
        assert plain["images"]
        for kind in plain:
            assert _same(plain[kind], drawn[kind]), (kind, plain[kind], drawn[kind])
