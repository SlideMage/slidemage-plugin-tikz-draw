# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The block through real LuaLaTeX, rendered by SlideMage's own preview in a copy of its example project: every shape
lands where its millimeters say, in its color and line width, a later reveal step shows only from that step, and the
block takes no room on the slide (its text sits where it sat without it).

Needs latexmk and lualatex; slow (two renders). Run against a SlideMage checkout:
PYTHONPATH=<SlideMage>/src:. python -m pytest -q tests/test_compile.py
"""
from __future__ import annotations

import math
import shutil

import pytest

pytestmark = pytest.mark.skipif(shutil.which("latexmk") is None or shutil.which("lualatex") is None,
                                reason="needs a TeX installation")
preview_target = pytest.importorskip("slidemage.preview_target")
import pymupdf  # noqa: E402

from slidemage import project  # noqa: E402

from tikz_draw import geometry as g  # noqa: E402
from tikz_draw.model import Arrow, Drawing, Ellipse, Rect, Reveal, Spot, Style  # noqa: E402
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

    def render(text, version="instructor", spans=False):
        path.write_text(text, encoding="utf-8")
        log = []
        pdf = preview_target.render_text(preview_target.for_path(ctx, path), text, version, "EN",
                                         log=log.append, all_steps=True)
        assert pdf is not None, "\n".join(log[-30:])
        with pymupdf.open(pdf) as doc:
            if spans:               # the text's runs, with their color and size
                return [[s for b in page.get_text("dict")["blocks"] for line in b.get("lines", ())
                         for s in line["spans"]] for page in doc]
            return [(page.get_drawings(), page.get_text("words")) for page in doc]

    render.ctx = ctx
    return render


def near(color, expected):
    return all(abs(a - b) < 0.01 for a, b in zip(color, expected))


def test_the_shapes_land_where_their_millimeters_say_and_the_slide_text_does_not_move(render):
    drawing = Drawing((Rect(20, 30, 60, 50),
                       Ellipse(95, 40, 15, 8, Style(thickness="very thick")),
                       Arrow(60, 40, 80, 40, Style(color="black"), Reveal(2), end="to"),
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

    def colors(drawings):
        found = set()
        for d in drawings:
            color = d.get("color")
            if color and near(color, RED):
                found.add("red")
            elif color and near(color, BLUE):
                found.add("blue")
        return found

    pages = render(text)
    assert [colors(drawings) for drawings, _ in pages] == [{"red"}, {"blue"}, {"red"}]
    for version in ("during-course", "after-course"):
        final = render(text, version)
        assert [colors(drawings) for drawings, _ in final] == [{"red"}], version


def test_every_tip_compiles_and_the_overlay_draws_it_where_tikz_does(tmp_path_factory):
    """One 5 pt arrow per tip, red, on its own row, rendered and rasterized (20 px per mm): the tip's front lands on
    the arrow's end, it reaches back as far as tips.tip_length says, and with tips at both ends the start is the
    same, so the overlay's ghost of an arrow has the size of the arrow the render will show."""
    from tikz_draw.model import TIPS
    from tikz_draw.tips import tip_length

    root = tmp_path_factory.mktemp("tips") / "example"
    shutil.copytree(project.template_dir("example"), root, ignore=project._ignore_template_build_output)
    ctx = project.ProjectContext.at(root)
    path = ctx.slides_dir / "zz2-EN-Tips-current.tex"
    tips = [tip for tip in TIPS if tip != "none"]
    rows = {tip: 12.0 + 10 * k for k, tip in enumerate(tips)}
    drawing = Drawing(tuple(Arrow(20, y, 120, y, Style(thickness="line width=5pt"), start=tip, end=tip)
                            for tip, y in rows.items())
                      + (Arrow(20, 85, 120, 85, start="to", end="Kite"), Arrow(20, 88, 120, 88, start="Latex")))
    text = with_drawing(SLIDE, drawing)
    path.write_text(text, encoding="utf-8")
    log = []
    pdf = preview_target.render_text(preview_target.for_path(ctx, path), text, "instructor", "EN", log=log.append)
    assert pdf is not None, "\n".join(log[-30:])
    px_mm = 20
    with pymupdf.open(pdf) as doc:
        pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(px_mm * 25.4 / 72, px_mm * 25.4 / 72))
    samples, stride, n = pix.samples, pix.stride, pix.n

    def red(x, y):
        k = y * stride + x * n
        return samples[k] > 150 and samples[k + 1] < 90 and samples[k + 2] < 90

    shaft = 5 / 72 * 25.4 * px_mm                           # 5 pt in px
    for tip, y_mm in rows.items():
        band = range(round((y_mm - 5.5) * px_mm), round((y_mm + 5.5) * px_mm))
        counts = {x: sum(red(x, y) for y in band) for x in range(0, pix.width)}
        inked = [x for x, count in counts.items() if count]
        start, front = min(inked) / px_mm, (max(inked) + 1) / px_mm
        wide = [x for x, count in counts.items() if count > shaft * 1.15]
        back = min(x for x in wide if x > 70 * px_mm) / px_mm
        start_back = (max(x for x in wide if x < 70 * px_mm) + 1) / px_mm
        length = tip_length(tip, 5.0) * 25.4 / 72.27         # TeX points
        assert front == pytest.approx(120, abs=0.4), tip       # a sharp point fades into the anti-aliasing
        assert start == pytest.approx(20, abs=0.4), tip
        # Kite's pointed back is thinner than the line, so the pixels find it about a tenth short.
        tolerance = 0.12 * length if tip == "Kite" else 0.25
        assert 120 - back == pytest.approx(length, abs=tolerance), (tip, 120 - back, length)
        assert start_back - 20 == pytest.approx(length, abs=tolerance), (tip, start_back - 20, length)


def test_fills_rounded_corners_and_a_block_arrow_compile_where_they_should(render):
    """A see-through blue rectangle with rounded corners and a red block arrow: both are filled in the PDF, in their
    color and opacity, within their millimeters."""
    from tikz_draw.model import BlockArrow
    drawing = Drawing((Rect(20, 30, 60, 50, Style(color="black", fill="tdraw-3366CC", fill_opacity=0.5, rounded=3)),
                       BlockArrow(80, 40, 120, 40, style=Style(fill="c_custom_red"))),
                      colors=(("tdraw-3366CC", "3366CC"),))
    (drawings, _), = render(with_drawing(SLIDE, drawing))
    fills = [(tuple(round(v * MM) for v in d["rect"]), d.get("fill"), d.get("fill_opacity")) for d in drawings
             if d.get("fill") and (near(d["fill"], BLUE) or near(d["fill"], RED))]
    assert ((20, 30, 60, 50), pytest.approx(BLUE, abs=0.01), 0.5) in fills
    assert ((80, 32, 120, 48), pytest.approx(RED, abs=0.01), 1.0) in fills


def test_an_arrow_pinned_to_a_word_follows_it_when_the_text_reflows(render):
    """P8: an arrow from a fixed point to (tdw1.south), the word "costs" wrapped by \\SMTikzword: its end sits under
    the word, and after words are added before it (the word moves right) the same block's end follows."""
    from tikz_draw import pins
    from tikz_draw.model import Pin

    def slide(before):
        text = SLIDE.replace("Some text.", f"The revenue rises {before}while the costs stay flat.")
        start = text.index("costs")
        text = pins.wrap(text, start, start + 5, "tdw1")
        return with_drawing(text, Drawing((Arrow(20, 70, 0, 0, pin2=Pin("tdw1", "south")),)))

    def end_and_word(text):
        (drawings, words), = render(text)
        lines = [d for d in drawings if d.get("color") and near(d["color"], RED)]
        assert len(lines) == 1, lines
        kind, start, end = lines[0]["items"][0]
        costs = next(w for w in words if w[4] == "costs")
        return (round(start.x * MM, 1), round(start.y * MM, 1)), (end.x * MM, end.y * MM), costs

    first = slide("")
    assert "(20,70) -- (tdw1.south)" in first
    start, end, costs = end_and_word(first)
    assert start == (20.0, 70.0)
    assert end[0] == pytest.approx((costs[0] + costs[2]) / 2 * MM, abs=0.3)
    assert costs[1] * MM < end[1] <= costs[3] * MM + 0.5           # at the word's foot

    start, moved, later = end_and_word(slide("and rises and rises "))
    assert later[0] > costs[0] + 20                                 # the word moved right
    assert moved[0] == pytest.approx((later[0] + later[2]) / 2 * MM, abs=0.3)


def test_a_rectangle_corner_and_an_ellipse_side_pinned_to_words_follow_them(render):
    """A rectangle from a fixed corner to (tdw1.south east) and an ellipse whose right side is on (tdw2.west), the
    words "costs" and "stay" wrapped: each pinned corner or side sits at its word, and after words are added before
    them (the words move right) they follow, the free corner and sides staying where they are."""
    from tikz_draw import pins
    from tikz_draw.model import Pin

    def slide(before):
        text = SLIDE.replace("Some text.", f"The revenue rises {before}while the costs stay flat.")
        start = text.index("costs")
        text = pins.wrap(text, start, start + 5, "tdw1")
        start = text.index("stay")
        text = pins.wrap(text, start, start + 4, "tdw2")
        a, b = Pin("tdw1", "south east"), Pin("tdw2", "west")
        return with_drawing(text, Drawing((Rect(10, 70, 0, 0, side_pins=(None, None, a, a), text="Box"),
                                           Ellipse(0, 50, 0, 5, side_pins=(None, None, b, None), text="Oval"))))

    def boxes_and_words(text):
        (drawings, words), = render(text)
        red = [d for d in drawings if d.get("color") and near(d["color"], RED)]
        assert len(red) == 2, red
        found = {w[4]: w for w in words}
        boxes = [tuple(v * MM for v in d["rect"]) for d in red]
        for name, (x0, y0, x1, y1) in zip(("Box", "Oval"), boxes):     # each text in the middle of its pinned shape
            assert (found[name][0] + found[name][2]) / 2 * MM == pytest.approx((x0 + x1) / 2, abs=0.5), name
            assert (found[name][1] + found[name][3]) / 2 * MM == pytest.approx((y0 + y1) / 2, abs=1.0), name
        return boxes, found["costs"], found["stay"]

    text = slide("")
    assert "(10,70) rectangle (tdw1.south east)" in text and "\\p2 = (tdw2.west |- 0,55)" in text
    for before in ("", "and rises and rises "):
        (rect, ellipse), costs, stay = boxes_and_words(slide(before))
        assert rect[0] == pytest.approx(10, abs=0.3) and rect[3] == pytest.approx(70, abs=0.3)   # the free corner
        assert rect[2] == pytest.approx(costs[2] * MM, abs=0.3)                                 # at the word's foot
        assert costs[1] * MM < rect[1] <= costs[3] * MM + 0.5
        assert ellipse[2] == pytest.approx(stay[0] * MM, abs=0.3)                               # right side at "stay"
        assert ellipse[1] == pytest.approx(45, abs=0.3) and ellipse[3] == pytest.approx(55, abs=0.3)


def test_a_block_arrow_pinned_to_a_word_points_at_it(render):
    """A block arrow from a fixed tail to (tdw1.south): TikZ works out its seven corners from the ends (the "let"
    path), and they are where the editor shows them, also after the word moves."""
    from tikz_draw import pins
    from tikz_draw.model import BlockArrow, Pin

    def slide(before):
        text = SLIDE.replace("Some text.", f"The revenue rises {before}while the costs stay flat.")
        start = text.index("costs")
        text = pins.wrap(text, start, start + 5, "tdw1")
        arrow = BlockArrow(20, 90, 0, 0, 6, 14, 7, Style(fill="c_custom_red"), pin2=Pin("tdw1", "south"))
        return with_drawing(text, Drawing((arrow,)))

    for before in ("", "and rises and rises "):
        (drawings, words), = render(slide(before))
        filled = [d for d in drawings if d.get("fill") and near(d["fill"], RED)]
        assert len(filled) == 1, filled
        points = [(p.x * MM, p.y * MM) for item in filled[0]["items"] for p in item[1:] if hasattr(p, "x")]
        costs = next(w for w in words if w[4] == "costs")
        tip = max(points, key=lambda p: math.hypot(p[0] - 20, p[1] - 90))
        assert tip[0] == pytest.approx((costs[0] + costs[2]) / 2 * MM, abs=0.3)          # under the word's middle
        assert costs[1] * MM < tip[1] <= costs[3] * MM + 0.5                             # at its foot
        for corner in BlockArrow(20, 90, *tip, 6, 14, 7).corners:
            assert min(math.hypot(x - corner[0], y - corner[1]) for x, y in points) < 0.4, (before, corner)


def test_ends_pinned_to_points_of_other_shapes_land_on_them(render):
    """A line from the rectangle's bottom middle, a filled block arrow from the rectangle's right middle to the
    ellipse's left middle, and a line from the first line's middle: each end sits on the point the editor shows."""
    from tikz_draw.model import BlockArrow, Spot
    drawing = Drawing((Rect(20, 30, 60, 50, name="tds1"), Ellipse(100, 40, 10, 6, name="tds2"),
                       Arrow(0, 0, 80, 70, pin1=Spot("tds1", "m", "b"), name="tds3"),
                       BlockArrow(0, 0, 0, 0, 4, 10, 6, Style(fill="c_custom_red"), pin1=Spot("tds1", "b", "m"),
                                  pin2=Spot("tds2", "a", "m")),
                       Arrow(0, 0, 60, 80, pin1=Spot("tds3", "m", "m"))))
    (drawings, _), = render(with_drawing(SLIDE, drawing))
    red = [d for d in drawings if (d.get("color") and near(d["color"], RED)) or (d.get("fill") and near(d["fill"], RED))]
    segments = [((a.x * MM, a.y * MM), (b.x * MM, b.y * MM)) for d in red for kind, a, b, *_ in d["items"] if kind == "l"]

    def has(p, q):
        return any(max(math.dist(p, s), math.dist(q, e)) < 0.3 or max(math.dist(p, e), math.dist(q, s)) < 0.3
                   for s, e in segments)
    assert has((40, 50), (80, 70))                  # from the rectangle's bottom middle
    assert has((60, 60), (60, 80))                  # from the first line's middle
    points = [p for s in segments for p in s]
    for corner in BlockArrow(60, 40, 90, 40, 4, 10, 6).corners:           # between the rectangle and the ellipse
        assert min(math.dist(corner, p) for p in points) < 0.3, corner


def test_dashes_and_text_in_shapes_compile_where_they_should(render):
    """A dashed rectangle with a long text that wraps inside it, a densely dotted line, and an ellipse whose text sits
    in its middle: the PDF has TikZ's dash patterns and the words inside their shapes."""
    words = "Revenue grows while the costs stay flat across the year"
    drawing = Drawing((Rect(20, 30, 60, 60, Style(dash="dashed"), text=words),
                       Arrow(70, 40, 110, 40, Style(dash="densely dotted")),
                       Ellipse(130, 45, 15, 10, text="Middle")))
    (drawings, found), = render(with_drawing(SLIDE, drawing))
    patterns = {tuple(round(float(v) * 72.27 / 72, 2) for v in d["dashes"].split("]")[0].strip("[ ").split())
                for d in drawings if d.get("dashes") and d.get("color") and near(d["color"], RED)}
    assert (3.0, 3.0) in patterns, patterns                    # dashed: 3pt on, 3pt off (the PDF has bp)
    assert (0.8, 1.0) in patterns, patterns                    # densely dotted: a dot the line's width, 1pt off
    inside = [w for w in found if w[4] in words.split()]
    assert len(inside) == len(words.split())
    assert all(22 / MM <= w[0] and w[2] <= 58 / MM for w in inside)                          # wrapped within the box
    assert len({round(w[1]) for w in inside}) >= 2                                           # on more than one line
    lines = sorted({round(w[1] * MM) for w in inside})
    assert 30 < lines[0] and lines[-1] < 60
    middle = next(w for w in found if w[4] == "Middle")
    assert (middle[0] + middle[2]) / 2 * MM == pytest.approx(130, abs=0.5)
    assert (middle[1] + middle[3]) / 2 * MM == pytest.approx(45, abs=1.0)



def test_text_color_and_size_compile(render):
    """A shape's text in its own color and a LaTeX size: the PDF's text has that color and is larger than the
    slide's size."""
    drawing = Drawing((Rect(20, 30, 60, 50, text="Bigger", text_color="black", text_size="LARGE", text_wrap=False),
                       Rect(70, 30, 110, 50, text="Plain")))
    spans, = render(with_drawing(SLIDE, drawing), spans=True)
    bigger = next(s for s in spans if s["text"].strip() == "Bigger")
    plain = next(s for s in spans if s["text"].strip() == "Plain")
    assert bigger["color"] == 0 and plain["color"] == 0xCC0000          # black, and the outline's marker red
    assert bigger["size"] > plain["size"] * 1.4


def test_a_pinned_box_wraps_its_text_and_line_spacing_spreads_it(render):
    """A rectangle with a corner on a word wraps its text at the width TikZ works out for it (user, 2026-12-06: the
    wrap setting held for pinned shapes too); \\linespread puts the lines further apart than the plain spacing."""
    from tikz_draw import pins
    from tikz_draw.model import Pin

    text = SLIDE.replace("Some text.", "The revenue rises while the costs stay flat.")
    start = text.index("costs")
    text = pins.wrap(text, start, start + 5, "tdw1")
    words = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda omicron"
    drawing = Drawing((Rect(10, 80, 0, 0, side_pins=(None, None, Pin("tdw1", "south east"), Pin("tdw1", "south east")),
                            text=words, text_spread=2.0),
                       Rect(100, 40, 140, 85, text=words)))
    (drawings, found), = render(with_drawing(text, drawing))
    red = sorted((tuple(v * MM for v in d["rect"]) for d in drawings if d.get("color") and near(d["color"], RED)))
    pinned_box, plain_box = red

    def lines(box):
        inside = [w for w in found if w[4] in words.split() and box[0] <= w[0] * MM <= box[2]]
        assert len(inside) == 12
        assert all(box[0] + 1.5 < w[0] * MM and w[2] * MM < box[2] - 1.5 for w in inside)     # within its margins
        return sorted({round(w[3] * MM, 1) for w in inside})
    spread, plain = lines(pinned_box), lines(plain_box)
    assert len(spread) > 1 and len(plain) > 1                                                 # both wrapped
    assert (spread[1] - spread[0]) > 1.6 * (plain[1] - plain[0])


def test_bent_lines_compile_along_the_curve_the_editor_shows(render):
    """A bent line, a looser one bent right, and one with an end on a word: TikZ draws each as the cubic curve the
    overlay paints (its middle where the bend handle sits)."""
    from tikz_draw import pins
    from tikz_draw.model import Pin, cubic_point

    text = SLIDE.replace("Some text.", "The revenue rises.")
    start = text.index("revenue")
    text = pins.wrap(text, start, start + 7, "tdw1")
    arrows = (Arrow(20, 60, 80, 60, bend=30), Arrow(90, 50, 140, 50, bend=-90, looseness=1.5),
              Arrow(30, 80, 0, 0, pin2=Pin("tdw1", "south"), bend=40))
    (drawings, _), = render(with_drawing(text, Drawing(arrows)))
    curves = [[(p.x * MM, p.y * MM) for p in item[1:5]] for d in drawings
              if d.get("color") and near(d["color"], RED) for item in d["items"] if item[0] == "c"]
    middles = [cubic_point(*c, 0.5) for c in curves]
    for arrow in arrows[:2]:
        assert min(math.dist(arrow.middle, m) for m in middles) < 0.3, arrow
    # The pinned one starts where it was drawn and bends towards its word, off the straight line.
    pinned = next(c for c in curves if math.dist(c[0], (30, 80)) < 0.3)
    word_end = pinned[3]
    shown = Arrow(30, 80, *word_end, bend=40)
    assert math.dist(cubic_point(*pinned, 0.5), shown.middle) < 0.3


def test_line_labels_compile_beside_the_middle_on_their_side(render):
    """A label beside a line (above one drawn left to right), on its other side, and on the line; a bent line's label
    beside the top of its bulge."""
    arrows = (Arrow(20, 40, 80, 40, text="Alpha"), Arrow(20, 60, 80, 60, text="Bravo", label="below"),
              Arrow(20, 80, 80, 80, text="Charlie", label="on"), Arrow(100, 60, 150, 60, bend=60, text="Delta"))
    (_, words), = render(with_drawing(SLIDE, Drawing(arrows)))
    found = {w[4]: tuple(v * MM for v in w[:4]) for w in words}
    x0, y0, x1, y1 = found["Alpha"]
    assert abs((x0 + x1) / 2 - 50) < 1 and 37 < y1 < 40
    x0, y0, x1, y1 = found["Bravo"]
    assert abs((x0 + x1) / 2 - 50) < 1 and 60 < y0 < 63
    x0, y0, x1, y1 = found["Charlie"]
    assert abs((x0 + x1) / 2 - 50) < 1 and y0 < 80 < y1
    x0, y0, x1, y1 = found["Delta"]
    top = arrows[3].middle[1]
    assert abs((x0 + x1) / 2 - 125) < 1 and top - 3 < y1 < top


def test_text_notes_compile_centered_on_their_point(render):
    """A text note sits centered on its point, in its color and size; a later step shows it only from that step."""
    from tikz_draw.model import TextNote
    notes = (TextNote(40, 30, "Echo"), TextNote(110, 50, "Foxtrot", Style("black"), text_size="Large"),
             TextNote(60, 70, "Golf", reveal=Reveal(2)))
    pages = render(with_drawing(SLIDE, Drawing(notes)), spans=True)
    first, last = pages[0], pages[-1]
    spans = {s["text"].strip(): s for s in last}
    for note in notes:
        x0, y0, x1, y1 = (v * MM for v in spans[note.text]["bbox"])
        assert abs((x0 + x1) / 2 - note.x) < 1 and abs((y0 + y1) / 2 - note.y) < 1.5, note
    assert spans["Echo"]["color"] == 0xCC0000 and spans["Foxtrot"]["color"] == 0
    assert spans["Foxtrot"]["size"] > spans["Echo"]["size"] * 1.3
    assert "Golf" not in {s["text"].strip() for s in first}


def test_diamonds_and_triangles_compile_with_their_corners_and_text(render):
    """A diamond and a filled triangle are drawn through the corners the editor shows, the text in the middle."""
    shapes = (Rect(20, 20, 60, 50, outline="diamond", text="India"),
              Rect(90, 20, 140, 60, Style(fill="c_custom_red"), outline="triangle"))
    (drawings, words), = render(with_drawing(SLIDE, Drawing(shapes)))
    points = [(p.x * MM, p.y * MM) for d in drawings if (d.get("color") and near(d["color"], RED))
              or (d.get("fill") and near(d["fill"], RED)) for item in d["items"] if item[0] == "l" for p in item[1:3]]
    for shape in shapes:
        for at in shape.corners:
            assert min(math.dist(at, p) for p in points) < 0.3, (shape.outline, at)
    found = {w[4]: tuple(v * MM for v in w[:4]) for w in words}
    x0, y0, x1, y1 = found["India"]
    assert math.dist(((x0 + x1) / 2, (y0 + y1) / 2), (40, 35)) < 1.5


def test_line_labels_compile_turned_to_the_slope_and_above_it(render):
    """A label on a slanting line, drawn right to left, is turned to the line's slope (TikZ's sloped: its box is taller
    than the same word's on a level line) and sits above the line's middle, as the editor paints it."""
    arrows = (Arrow(120, 70, 40, 30, text="Kilo"), Arrow(40, 80, 120, 80, text="Kilo", label="below"))
    (_, words), = render(with_drawing(SLIDE, Drawing(arrows)))
    boxes = sorted((tuple(v * MM for v in w[:4]) for w in words if w[4] == "Kilo"), key=lambda b: b[1])
    (x0, y0, x1, y1), (_, l0, _, l1) = boxes
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    assert cx > 80 and cy < 50 and math.dist((cx, cy), (80, 50)) < 6     # above the middle (80, 50): up and right
    assert y1 - y0 > 1.5 * (l1 - l0)
    assert 80 < l0 < 83                                                    # the level one below its line


def test_turned_shapes_compile_through_their_turned_corners_with_their_text_turned(render):
    """A turned rectangle is drawn through the corners the editor shows, its text in its middle turned with it; a
    turned text note reads along its turn."""
    from tikz_draw.model import TextNote
    rect = Rect(30, 30, 70, 50, rotate=30, text="Mike")
    (drawings, words), = render(with_drawing(SLIDE, Drawing((rect, TextNote(110, 50, "November", rotate=-30)))))
    points = [(p.x * MM, p.y * MM) for d in drawings if d.get("color") and near(d["color"], RED)
              for item in d["items"] if item[0] == "l" for p in item[1:3]]
    for name in ("nw", "ne", "se", "sw"):
        corner = g.handles(rect)[name]
        assert min(math.dist(corner, p) for p in points) < 0.3, name
    found = {w[4]: tuple(v * MM for v in w[:4]) for w in words}
    x0, y0, x1, y1 = found["Mike"]
    assert math.dist(((x0 + x1) / 2, (y0 + y1) / 2), (50, 40)) < 1
    assert y1 - y0 > 6                                  # turned: its box much taller than a line of text
    x0, y0, x1, y1 = found["November"]
    assert math.dist(((x0 + x1) / 2, (y0 + y1) / 2), (110, 50)) < 1 and y1 - y0 > 6


def test_a_described_picture_compiles_in_place_and_renders_on_its_own_for_the_ai(render):
    from slidemage import tikz_render
    from tikz_draw.model import TextNote
    drawing = Drawing((Rect(20, 30, 60, 50, name="tds1", illustration="zz1-tikz"),
                       Arrow(60, 40, 100, 40, pin1=Spot("tds1", "b", "m"), illustration="zz1-tikz"),
                       TextNote(40, 60, "Inside", illustration="zz1-tikz"),
                       Ellipse(130, 40, 10, 5, Style(color="black")),
                       Arrow(130, 50, 60, 50, Style(color="black"), pin2=Spot("tds1", "b", "b"))))
    (drawings, words), = render(with_drawing(SLIDE, drawing))
    red = sorted(tuple(round(v * MM, 1) for v in d["rect"]) for d in drawings if d.get("color") and near(d["color"], RED))
    assert (20.0, 30.0, 60.0, 50.0) in red and any(r[0] == 60.0 and r[2] >= 99.0 for r in red)
    black = [tuple(round(v * MM, 1) for v in d["rect"]) for d in drawings
             if d.get("color") == (0.0, 0.0, 0.0) and d["rect"][1] * MM > 20]
    assert (120.0, 35.0, 140.0, 45.0) in black                        # the slide's own shapes beside it
    assert any(abs(r[0] - 60.0) < 0.2 and abs(r[1] - 50.0) < 0.6 for r in black)    # pinned to the picture's box
    assert any(w[4] == "Inside" for w in words)
    png = tikz_render.ensure_rendered(render.ctx, "tikz:zz1-tikz")
    from PIL import Image
    with Image.open(png) as image:
        width, height = image.size
    assert width > height > 50                                     # the box, the line and the text, nothing else


def test_kinked_lines_compile_through_their_kinks_and_a_tied_kink_follows_its_word(render):
    """A polyline with two kinks and a tip, a hand-written one with units, and a line whose kink is tied to a word: the
    vertical leg stays under the word, which moves when the text reflows (the let path keeps the right angle)."""
    from tikz_draw import pins
    from tikz_draw.model import Kink, Pin

    text = SLIDE.replace("Some text.", "The revenue rises.")
    start = text.index("revenue")
    text = pins.wrap(text, start, start + 7, "tdw1")
    block = Drawing((Arrow(20, 100, 80, 130, kinks=(Kink(50, 100), Kink(50, 130)), end="Stealth"),
                     Arrow(100, 100, 150, 120, pin1=Pin("tdw1", "south"), kinks=(Kink(0, 120, 1, None),))))
    (drawings, _), = render(with_drawing(text, block))

    def segments():
        return [((item[1].x * MM, item[1].y * MM), (item[2].x * MM, item[2].y * MM)) for d in drawings
                if d.get("color") and near(d["color"], RED) for item in d["items"] if item[0] == "l"]

    found = segments()
    for a, b in (((20, 100), (50, 100)), ((50, 100), (50, 130))):
        assert any(math.dist(a, s) < 0.3 and math.dist(b, e) < 0.3 or math.dist(b, s) < 0.3 and math.dist(a, e) < 0.3
                   for s, e in found), (a, b)
    # The word's south is where the tied line starts: its first leg is vertical, its second runs level at y = 120.
    legs = [(s, e) for s, e in found if abs(s[0] - e[0]) < 0.2 and abs(e[1] - 120) < 0.3 and s[1] < 100]
    assert legs, found
    x = legs[0][0][0]
    assert any(abs(s[1] - 120) < 0.3 and abs(e[1] - 120) < 0.3 and abs(min(s[0], e[0]) - x) < 0.3 for s, e in found)


def test_a_gap_at_a_pinned_end_stops_the_line_that_far_from_its_word(render):
    """Two lines from the same word's south, one with a 3 mm gap: TikZ's shorten starts it 3 mm lower."""
    from tikz_draw import pins
    from tikz_draw.model import Kink, Pin

    text = SLIDE.replace("Some text.", "The revenue rises.")
    start = text.index("revenue")
    text = pins.wrap(text, start, start + 7, "tdw1")
    block = Drawing(tuple(Arrow(100, 100, 150, 120, pin1=Pin("tdw1", "south"), kinks=(Kink(0, 120, 1, None),), gap=gap)
                          for gap in (0, 3)))
    (drawings, _), = render(with_drawing(text, block))
    legs = [(item[1].y * MM, item[2].y * MM) for d in drawings if d.get("color") and near(d["color"], RED)
            for item in d["items"] if item[0] == "l" and abs(item[1].x - item[2].x) * MM < 0.2]
    tops = sorted(min(a, b) for a, b in legs)
    assert len(tops) == 2, legs
    assert tops[1] - tops[0] == pytest.approx(3, abs=0.2)


def test_a_line_pinned_to_a_text_note_meets_the_text_where_tikz_sets_it(render):
    """Free text offers points (user, 2026-12-10): a line pinned to the south of a named text note ends at its node's
    south, close to where the editor shows that point."""
    from tikz_draw import spots
    from tikz_draw.model import Spot, TextNote

    note = TextNote(60, 40, "Revenue rises", name="tds1")
    line = Arrow(60, 90, 0, 0, pin2=Spot("tds1", "m", "b"))
    side = Arrow(120, 40, 0, 0, pin2=Spot("tds1", "b", "m"))
    (drawings, _), = render(with_drawing(SLIDE, spots.tidy(Drawing((note, line, side)))))
    segments = [((item[1].x * MM, item[1].y * MM), (item[2].x * MM, item[2].y * MM)) for d in drawings
                if d.get("color") and near(d["color"], RED) for item in d["items"] if item[0] == "l"]
    upright = [(s, e) for s, e in segments if abs(s[0] - e[0]) < 0.2 and max(s[1], e[1]) > 85]
    assert upright, segments
    top = min(min(s[1], e[1]) for s, e in upright)
    shown = spots.spot_point(note, "m", "b")
    level = [(s, e) for s, e in segments if abs(s[1] - e[1]) < 0.2 and max(s[0], e[0]) > 115]
    assert level, segments
    east = min(min(s[0], e[0]) for s, e in level)
    print("TikZ south", top, "editor", shown, "TikZ east", east, "editor", spots.spot_point(note, "b", "m"))
    assert abs(upright[0][0][0] - 60) < 0.3 and 40 < top < 46
    assert abs(top - shown[1]) < 0.5 and abs(east - spots.spot_point(note, "b", "m")[0]) < 0.5


def test_a_line_with_three_kinks_made_right_angled_draws_only_level_and_upright_segments(render):
    """Slide hes's case (user, 2026-12-10): three kinks, the end pinned to a text's east, squared."""
    from tikz_draw import geometry as g
    from tikz_draw import spots
    from tikz_draw.model import Kink, Spot, TextNote

    note = TextNote(111, 52.5, "Alpha", name="tds1")
    line = Arrow(20, 30, 0, 0, pin2=Spot("tds1", "b", "m"),
                 kinks=(Kink(29.6, 34.6), Kink(153.5, 34.6), Kink(153.5, 50)))
    line = g.with_right_angles(line)
    (drawings, _), = render(with_drawing(SLIDE, spots.tidy(Drawing((note, line)))))
    segments = [((item[1].x * MM, item[1].y * MM), (item[2].x * MM, item[2].y * MM)) for d in drawings
                if d.get("color") and near(d["color"], RED) for item in d["items"] if item[0] == "l"]
    long = [(s, e) for s, e in segments if math.dist(s, e) > 3]
    assert len(long) >= 4, segments
    assert all(abs(s[0] - e[0]) < 0.1 or abs(s[1] - e[1]) < 0.1 for s, e in long), long


def test_a_drawing_after_pauses_is_in_place_on_every_step(render):
    """Slide hes (user, 2026-12-10): with \\conditionalpause steps before the block, a shape without steps shows on
    every step where its millimeters say, and one from step 2 on only from step 2."""
    slide = ("\\setSlideVersion{1-0-0}\n\\begin{standardframe}{T}\n\t\\begin{itemize}\n\t\t\\item One\n"
             "\t\t\\conditionalpause[instructor]\n\t\t\\item Two\n\t\t\\conditionalpause[instructor]\n"
             "\t\t\\item Three\n\t\\end{itemize}\n\\end{standardframe}\n")
    drawing = Drawing((Arrow(20, 60, 60, 60), Arrow(20, 70, 60, 70, reveal=Reveal(2))))
    pages = render(with_drawing(slide, drawing))
    found = [sorted(round(item[1].y * MM, 1) for d in drawings if d.get("color") and near(d["color"], RED)
                    for item in d["items"] if item[0] == "l") for drawings, _ in pages]
    assert found == [[60.0], [60.0, 70.0], [60.0, 70.0]], found


def test_a_number_pinned_in_a_formula_keeps_its_math_font(render):
    """Slide hes (user, 2026-12-10): the pinned 7 in "$x = 7 + 8$" is set in the same font as the 8 beside it, and an
    arrow points at it."""
    from tikz_draw import pins
    from tikz_draw.model import Pin

    text = SLIDE.replace("Some text.", "Then $x = 7 + 8$ holds.")
    start = text.index("7 +")
    text = pins.wrap(text, start, start + 1, "tdw1")
    assert "\\SMTikzword{tdw1}{$7$}" in text
    spans, = render(with_drawing(text, Drawing((Arrow(60, 90, 0, 0, pin2=Pin("tdw1", "south")),))), spans=True)
    fonts = {s["text"].strip(): s["font"] for s in spans if s["text"].strip() in ("7", "8")}
    assert set(fonts) == {"7", "8"} and fonts["7"] == fonts["8"], fonts


def test_shapes_pinned_to_images_meet_them_however_the_slide_places_them(render):
    """An \\includegraphics in the text and one in a node of another picture (placed relative to a node before it, as on
    the slide this was asked for), a \\cornerfigure and a \\fitfigure: naming their nodes moves nothing on the page, and
    a block arrow pinned to each stops its gap short of the image."""
    from tikz_draw import pins
    from tikz_draw.model import BlockArrow, Pin

    for name, size in (("zz-a.png", (300, 200)), ("zz-b.png", (200, 200)), ("zz-c.png", (100, 200)),
                       ("zz-d.png", (400, 200))):
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, *size), False)
        pixmap.clear_with(120)
        pixmap.save(render.ctx.root / "media" / name)
    commands = ["\\includegraphics[height=12mm]{media/zz-a.png}", "\\includegraphics[height=12mm]{media/zz-b.png}",
                "\\cornerfigure[corner=ne, width=15mm]{media/zz-c.png}", "\\fitfigure[top=here]{media/zz-d.png}"]
    plain = ("\\setSlideVersion{1-0-0}\n\\begin{standardframe}{Title}\n\tText " + commands[0] + " more text.\n\n"
             "\t\\begin{tikzpicture}\n\t\t\\node[inner sep=0pt] (one) {One};\n"
             "\t\t\\node[inner sep=0pt, right=1.1cm of one] (two) {" + commands[1] + "};\n\t\\end{tikzpicture}\n\n\t"
             + commands[2] + "\n\t" + commands[3] + "\n\\end{standardframe}\n")
    named = plain
    for k, command in enumerate(commands, 1):
        at = named.index(command)
        named = pins.name_image(named, at, at + len(command), f"tdw{k}")
    free = [(60, 25), (80, 40), (90, 45), (15, 85)]
    red = Style(fill="c_custom_red", thickness="line width=0pt")
    arrows = [BlockArrow(*at, 0, 0, 1, 3, 2, red, pin2=Pin(f"tdw{k}", "west"), gap=2) for k, at in enumerate(free, 1)]

    def boxes(text):
        render(text)
        pdf = preview_target.render_text(preview_target.for_path(render.ctx, render.ctx.slides_dir / "zz1-EN-Draw-current.tex"),
                                         text, "instructor", "EN", log=lambda _: None, all_steps=True)
        with pymupdf.open(pdf) as doc:
            images = {(i["width"], i["height"]): [v * MM for v in i["bbox"]] for i in doc[-1].get_image_info()}
            tips = [[p for item in d["items"] if item[0] == "l" for p in item[1:]] for d in doc[-1].get_drawings()
                    if d.get("fill") and near(d["fill"], RED)]
        return [images[size] for size in ((300, 200), (200, 200), (100, 200), (400, 200))], tips

    before, _ = boxes(plain)
    after, outlines = boxes(with_drawing(named, Drawing(tuple(arrows))))
    for a, b in zip(before, after):
        assert b == pytest.approx(a, abs=0.15)
    assert len(outlines) == 4
    for at, box, outline in zip(free, after, outlines):
        west = (box[0], (box[1] + box[3]) / 2)
        length = math.hypot(west[0] - at[0], west[1] - at[1])
        tip = [w + (a - w) * 2 / length for w, a in zip(west, at)]
        assert min(math.hypot(p.x * MM - tip[0], p.y * MM - tip[1]) for p in outline) < 0.3


def test_an_arrow_pinned_to_a_word_of_the_drawings_own_text_compiles_and_meets_it(render):
    """Slide yiz (user, 2026-12-22): written before the text, the arrow stopped TeX (no shape named tdw1)."""
    from tikz_draw import spots
    from tikz_draw.model import BlockArrow, Pin, TextNote
    red = Style(fill="c_custom_red", thickness="line width=0pt")
    drawing = spots.tidy(Drawing((
        BlockArrow(20, 70, 0, 0, 1, 3, 2, red, pin2=Pin("tdw1", "west")),
        TextNote(80, 55, "\\bfseries \\SMTikzword{tdw1}{Publish} or Perish", Style(color="black"), text_size="Large"))))
    (drawings, words), = render(with_drawing(SLIDE, drawing))
    (x0, y0, _, y1), = [[v * MM for v in w[:4]] for w in words if w[4] == "Publish"]
    points = [p for d in drawings if d.get("fill") and near(d["fill"], RED) for item in d["items"] if item[0] == "l"
              for p in item[1:]]
    tip = max(points, key=lambda p: p.x)
    assert abs(tip.x * MM - x0) < 1 and y0 < tip.y * MM < y1
