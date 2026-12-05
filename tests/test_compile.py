# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The block through real LuaLaTeX, rendered by SlideMage's own preview in a copy of its example project: every shape
lands where its millimetres say, in its colour and line width, a later reveal step shows only from that step, and the
block takes no room on the slide (its text sits where it sat without it).

Needs latexmk and lualatex; slow (two renders). Run against a SlideMage checkout:
PYTHONPATH=<SlideMage>/src:. python -m pytest -q tests/test_compile.py
"""
from __future__ import annotations

import shutil

import pytest

pytestmark = pytest.mark.skipif(shutil.which("latexmk") is None or shutil.which("lualatex") is None,
                                reason="needs a TeX installation")
preview_target = pytest.importorskip("slidemage.preview_target")
import pymupdf  # noqa: E402

from slidemage import project  # noqa: E402

from tikz_draw.model import Arrow, Drawing, Ellipse, Rect, Reveal, Style  # noqa: E402
from tikz_draw.source_block import with_drawing  # noqa: E402

SLIDE = "\\setSlideVersion{1-0-0}\n\\begin{standardframe}{Title}\n\tSome text.\n\\end{standardframe}\n"
MM = 25.4 / 72
RED = (0.8, 0.0, 0.0)                 # c_custom_red
BLUE = (0x33 / 255, 0x66 / 255, 0xCC / 255)
THICK, VERY_THICK = 0.8, 1.2         # pt: TikZ thick and very thick


@pytest.fixture(scope="module")
def render(tmp_path_factory):
    root = tmp_path_factory.mktemp("tikz") / "example"
    shutil.copytree(project.template_dir("example"), root, ignore=project._ignore_template_build_output)
    ctx = project.ProjectContext.at(root)
    path = ctx.slides_dir / "zz1-EN-Draw-current.tex"

    def render(text, version="instructor"):
        path.write_text(text, encoding="utf-8")
        log = []
        pdf = preview_target.render_text(preview_target.for_path(ctx, path), text, version, "EN",
                                         log=log.append, all_steps=True)
        assert pdf is not None, "\n".join(log[-30:])
        with pymupdf.open(pdf) as doc:
            return [(page.get_drawings(), page.get_text("words")) for page in doc]

    return render


def near(color, expected):
    return all(abs(a - b) < 0.01 for a, b in zip(color, expected))


def test_the_shapes_land_where_their_millimetres_say_and_the_slide_text_does_not_move(render):
    drawing = Drawing((Rect(20, 30, 60, 50),
                       Ellipse(95, 40, 15, 8, Style(thickness="very thick")),
                       Arrow(60, 40, 80, 40, Style(color="black"), Reveal(2)),
                       Rect(120, 60, 150, 80, Style(color="tdraw-3366CC"))), colors=(("tdraw-3366CC", "3366CC"),))
    pages = render(with_drawing(SLIDE, drawing))
    assert len(pages) == 2                                 # the arrow is revealed on step 2

    def ours(drawings):
        return [(kind, rect, width) for kind, rect, color, width in
                ((d["items"][0][0], tuple(round(v * MM, 1) for v in d["rect"]), d.get("color"), d.get("width") or 0)
                 for d in drawings)
                if color and (near(color, RED) or near(color, BLUE) or (color == (0.0, 0.0, 0.0) and rect[1] > 20))]

    first, second = (ours(drawings) for drawings, _ in pages)
    rect, ellipse, blue = ("l", (20.0, 30.0, 60.0, 50.0)), ("c", (80.0, 32.0, 110.0, 48.0)), ("l", (120.0, 60.0, 150.0, 80.0))
    assert [shape[:2] for shape in first] == [rect, ellipse, blue]
    assert [round(width, 2) for *_, width in first] == [THICK, VERY_THICK, THICK]
    arrow = [shape for shape in second if shape not in first]
    assert [shape for shape in second if shape in first] == first
    shaft = arrow[0][:2]                                   # then its tip
    assert shaft[0] == "l" and shaft[1][0] == 60.0 and shaft[1][1] == shaft[1][3] == 40.0 and 79 <= shaft[1][2] <= 80

    plain = render(SLIDE)
    assert len(plain) == 1

    def placed(words):
        return [(round(w[0], 1), round(w[1], 1), w[4]) for w in words]

    assert placed(pages[0][1]) == placed(plain[0][1])     # the block takes no room on the slide


def test_steps_with_gaps_and_a_shape_hidden_on_the_last_step(render):
    """Red shows on steps 1 and 3 (\\deckrevealfinal[1,3]), blue only on step 2 (\\deckonly<2>[instructor]): the
    instructor deck has three pages; a version that shows only the final page has red and leaves blue out."""
    drawing = Drawing((Rect(20, 30, 60, 50, reveal=Reveal(((1, 1), (3, None)))),
                       Rect(120, 60, 150, 80, Style(color="tdraw-3366CC"), Reveal(((2, 2),), "deckonly"))),
                      colors=(("tdraw-3366CC", "3366CC"),))
    text = with_drawing(SLIDE, drawing)
    assert "\\deckrevealfinal[1,3]{" in text and "\\deckonly<2>[instructor]{" in text

    def colours(drawings):
        found = set()
        for d in drawings:
            color = d.get("color")
            if color and near(color, RED):
                found.add("red")
            elif color and near(color, BLUE):
                found.add("blue")
        return found

    pages = render(text)
    assert [colours(drawings) for drawings, _ in pages] == [{"red"}, {"blue"}, {"red"}]
    for version in ("during-course", "after-course"):
        final = render(text, version)
        assert [colours(drawings) for drawings, _ in final] == [{"red"}], version
