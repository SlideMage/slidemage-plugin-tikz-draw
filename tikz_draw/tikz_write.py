# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""A Drawing as the slide's TikZ block. Pure Python, no Qt.

    % TikZ drawing (the TikZ drawing plugin reads and writes this block; plain TikZ, edit freely)
    \\vbox to 0pt{\\vss\\begin{tikzpicture}[remember picture, overlay,
            shift={(current page.north west)}, x=1mm, y=-1mm, c_custom_red, thick]
        \\definecolor{tdraw-3366CC}{HTML}{3366CC}
        \\draw (20,30) rectangle (60,50);
        \\draw[very thick] (95,40) ellipse [x radius=15, y radius=8];
        \\deckrevealfinal[2]{\\draw[-{Stealth}, black] (60,40) -- (80,40);}
    \\end{tikzpicture}}

A shape read from the block and not changed since is written back as it was (its `line`); a custom color no shape
or kept line uses any more is dropped.
"""
from __future__ import annotations

import re
from dataclasses import replace

from .model import Arrow, BlockArrow, Drawing, Ellipse, Item, Rect, TextNote, Unknown

COMMENT = "% TikZ drawing (the TikZ drawing plugin reads and writes this block; plain TikZ, edit freely)"
OPTIONS = "remember picture, overlay,"
OPTIONS_2 = "shift={(current page.north west)}, x=1mm, y=-1mm, c_custom_red, thick]"
CUSTOM_PREFIX = "tdraw-"


def fmt(value: float) -> str:
    """A coordinate as the block writes it: at most three decimals, no trailing zeros, never "-0"."""
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def tip_option(arrow: Arrow) -> str | None:
    """The line's tip option, its start's tip left of the "-", its end's right: "->", "<-", "<->" with only TikZ's
    default tip, else arrows.meta names ("-{Stealth}", "{Latex}-{Kite}", "{To}-{Stealth}"); None without tips."""
    start, end = arrow.start, arrow.end
    if start == end == "none":
        return None
    if start in ("none", "to") and end in ("none", "to"):
        return ("<" if start == "to" else "") + "-" + (">" if end == "to" else "")

    def side(tip: str) -> str:
        return "" if tip == "none" else "{To}" if tip == "to" else f"{{{tip}}}"
    return f"{side(start)}-{side(end)}"


def options(item: Item) -> list[str]:
    style = item.style
    tip = tip_option(item) if isinstance(item, Arrow) else None
    found = [tip] if tip else []
    if style.color is not None:
        found.append(style.color)
    if style.thickness is not None:
        found.append(style.thickness)
    if style.dash is not None:
        found.append(style.dash)
    if style.fill is not None:
        found.append(f"fill={style.fill}")
        if style.fill_opacity is not None:
            found.append(f"fill opacity={fmt(style.fill_opacity)}")
    if style.rounded is not None:
        found.append(f"rounded corners={fmt(style.rounded)}mm")
    if isinstance(item, Arrow):         # the gap at a pinned end: the line stops short of its word
        start, end = item.gaps
        found += ([f"shorten <={fmt(start)}mm"] if start else []) + ([f"shorten >={fmt(end)}mm"] if end else [])
    return found + list(style.extra) + ([turn_option(item)] if getattr(item, "rotate", 0) else [])


def center(item: Item) -> tuple[float, float]:
    """The middle of a box (mm), a text note's point: what a shape turns about."""
    if isinstance(item, TextNote):
        return item.x, item.y
    left, top, right, bottom = item.box
    return (left + right) / 2, (top + bottom) / 2


def turn_option(item: Item) -> str:
    """A turned shape's option: "rotate around={30:(50,40)}", about its center."""
    cx, cy = center(item)
    return f"rotate around={{{fmt(item.rotate)}:({fmt(cx)},{fmt(cy)})}}"


# The ellipse between the corners \\p1 and \\p2 of a "let" path, its radii half the box (TeX points, with units).
ELLIPSE_BETWEEN = "($(\\p1)!0.5!(\\p2)$) ellipse [x radius={abs(\\x2-\\x1)/2}, y radius={abs(\\y2-\\y1)/2}]"


def block_corners(shaft: float, head: float) -> str:
    """The seven corners of a block arrow from \\p1 (its tail) to \\p2 (its point), \\n1 its direction and \\n2 the
    head's length (at most the arrow's), in the order of BlockArrow.corners (left of the direction of travel first)."""
    s, h = fmt(shaft / 2), fmt(head / 2)
    neck = "($(\\p2)+(\\n1:-\\n2)+(\\n1{side}90:{w}mm)$)"
    return " -- ".join([f"($(\\p1)+(\\n1+90:{s}mm)$)", neck.format(side="+", w=s), neck.format(side="+", w=h), "(\\p2)",
                        neck.format(side="-", w=h), neck.format(side="-", w=s), f"($(\\p1)+(\\n1-90:{s}mm)$)",
                        "cycle"])


def block_between(first: str, second: str, shaft: float, head: float, head_length: float, named: str = "") -> str:
    """A block arrow's path from the point `first` to `second` (nodes or coordinates), worked out by TikZ (calc);
    `named`: the coordinates naming its ends, before the outline."""
    return (f"let \\p1 = {first}, \\p2 = {second}, \\n1 = {{atan2(\\y2-\\y1,\\x2-\\x1)}}, "
            f"\\n2 = {{min({fmt(head_length)}mm,veclen(\\x2-\\x1,\\y2-\\y1))}} in {named}{block_corners(shaft, head)}")


def corner(x: float, x_pin, y: float, y_pin) -> str:
    """A box corner: "(20,30)"; on a node "(tdw1.south east)"; with only its x or its y on a node, TikZ's |- point:
    "(tdw1.east |- 0,30)" (x of the node, y 30), "(20,0 |- tdw1.south)" (x 20, y of the node)."""
    if x_pin is None and y_pin is None:
        return f"({fmt(x)},{fmt(y)})"
    if x_pin is not None and x_pin == y_pin:
        return x_pin.ref()
    first = x_pin.inner() if x_pin is not None else f"{fmt(x)},0"
    second = y_pin.inner() if y_pin is not None else f"0,{fmt(y)}"
    return f"({first} |- {second})"


TEXT_MARGIN_MM = 2.0     # the text's width: the shape's, less this on each side
MIN_TEXT_WIDTH_MM = 5.0
TEX_SPECIALS = "%#&"       # escaped in a shape's text (a bare % would end the block's line)


def text_to_tex(text: str) -> str:
    """The text typed for a shape as the LaTeX it is written as: lines joined by "\\\\", a bare %, # or & escaped;
    anything else (math, commands) as typed."""
    lines = [re.sub(r"(?<!\\)([%#&])", r"\\\1", line.strip()) for line in text.strip().splitlines()]
    return " \\\\ ".join(line for line in lines)


def tex_to_text(tex: str) -> str:
    """The text to edit for a shape's LaTeX: text_to_tex's inverse."""
    return "\n".join(re.sub(r"\\([%#&])", r"\1", line.strip()) for line in tex.split("\\\\"))


def pinned(item: Item) -> bool:
    """Whether a box has a pinned side or a block arrow a pinned end: its size is TikZ's to work out."""
    if isinstance(item, (Rect, Ellipse)):
        return any(item.side_pins)
    return isinstance(item, BlockArrow) and bool(item.pin1 or item.pin2)


def text_width(item: Item) -> float | None:
    """The width the text of a shape wraps at (mm), from where it is; None when it wraps only where the text has
    line breaks (wrapping turned off) or when TikZ works it out (a shape with a pinned side or end: pinned_width)."""
    if not item.text_wrap or pinned(item):
        return None
    return wrap_width(item)


def pinned_width(item: Item) -> str:
    """text_width for a shape with a pinned side or end, as TikZ works it out from the points \\p1 and \\p2 (and a
    block arrow's head length \\n2): "{max(5mm,abs(\\x2-\\x1)-4mm)}"."""
    margins = f"{fmt(2 * TEXT_MARGIN_MM)}mm"
    if isinstance(item, Rect):
        width = f"abs(\\x2-\\x1)-{margins}"
    elif isinstance(item, Ellipse):
        width = f"0.7*abs(\\x2-\\x1)-{margins}"
    else:
        width = f"veclen(\\x2-\\x1,\\y2-\\y1)-\\n2-{margins}"
    return f"{{max({fmt(MIN_TEXT_WIDTH_MM)}mm,{width})}}"


def wrap_width(item: Item) -> float:
    """The width (mm) the shape's text wraps at, from where the editor has it."""
    if isinstance(item, Rect):
        share = 1.0 if item.outline == "rectangle" else 0.5     # a diamond or triangle is half as wide at its middle
        width = share * abs(item.x2 - item.x1) - 2 * TEXT_MARGIN_MM
    elif isinstance(item, Ellipse):
        width = 2 * item.rx * 0.7 - 2 * TEXT_MARGIN_MM          # the widest box inside the ellipse, about
    else:
        x1, y1, x2, y2 = item.ends
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        width = length - item.head_length - 2 * TEXT_MARGIN_MM
    return round(max(MIN_TEXT_WIDTH_MM, width), 1)


def text_tail(item: Item, first: str, second: str) -> str:
    """The node with the shape's text, centered between its points `first` and `second` (as the path writes them):
    " ($(20,30)!0.5!(60,50)$) node[align=center, text width=36mm] {Text}"; "" without text. A see-through fill
    would make the text see-through too: it keeps text opacity=1. A pinned shape's text width is TikZ's to work out
    from its points: a rectangle's are put in \\p1 and \\p2 first (" let \\p1 = ..., \\p2 = ... in ($(\\p1)!..."),
    an ellipse's and a block arrow's path has them already."""
    if not getattr(item, "text", None):
        return ""
    opts, let = ["align=center"], ""
    width = text_width(item)
    if width is not None:
        opts.append(f"text width={fmt(width)}mm")
    elif item.text_wrap and pinned(item):
        opts.append(f"text width={pinned_width(item)}")
        if isinstance(item, Rect):
            let, first, second = f" let \\p1 = {first}, \\p2 = {second} in", "(\\p1)", "(\\p2)"
    if item.style.fill_opacity is not None:
        opts.append("text opacity=1")
    if item.text_color is not None:
        opts.append(f"text={item.text_color}")
    if getattr(item, "rotate", 0):              # the text turns with its shape
        opts.append(f"rotate={fmt(item.rotate)}")
    font = (f"\\{item.text_size}" if item.text_size is not None else "") \
        + (f"\\linespread{{{fmt(item.text_spread)}}}\\selectfont" if item.text_spread is not None else "")
    if font:
        opts.append(f"font={font}")
    node = f" ($ {first}!0.5!{second} $) node[{', '.join(opts)}] {{{item.text}}}".replace("$ (", "$(").replace(") $", ")$")
    return let + node


def connector(arrow: Arrow) -> str:
    """What joins a line's ends: "--" when straight, else TikZ's bend ("to[bend left=30]", "to[bend right=90,
    looseness=1.5]")."""
    if not arrow.bend:
        return "--"
    side = "left" if arrow.bend > 0 else "right"
    loose = f", looseness={fmt(arrow.looseness)}" if arrow.looseness != 1 else ""
    return f"to[bend {side}={fmt(abs(arrow.bend))}{loose}]"


LABEL_PLACES = {"above": ["sloped", "above"], "below": ["sloped", "below"], "on": ["sloped", "fill=c_canvas"]}


def font_option(item: Item) -> str | None:
    """The font option of a shape's text: "font=\\small\\linespread{1.5}\\selectfont"; None for the slide's own."""
    font = (f"\\{item.text_size}" if item.text_size is not None else "") \
        + (f"\\linespread{{{fmt(item.text_spread)}}}\\selectfont" if item.text_spread is not None else "")
    return f"font={font}" if font else None


def kink_point(kink) -> str:
    """A kink's coordinate: "(50,30)"; with x or y tied to a pinned end, that end's \\x1 or \\y2 ("(\\x1,60)")."""
    x = f"\\x{kink.x_end}" if kink.x_end else fmt(kink.x)
    y = f"\\y{kink.y_end}" if kink.y_end else fmt(kink.y)
    return f"({x},{y})"


def arrow_path(arrow: Arrow, a: str, b: str) -> str:
    """A line's path: its start, its kinks and its end joined by "--" (the connector, bent, when it has no kinks), the
    label after the connector of its segment; `a` and `b` name the points after the start and the end. A kink tied to
    a pinned end makes it a "let" path that works the ends out first (\\p1 the start, \\p2 the end), so TikZ keeps the
    kink in line with the end when the end moves."""
    first = arrow.pin1.ref() if arrow.pin1 else f"({fmt(arrow.x1)},{fmt(arrow.y1)})"
    second = arrow.pin2.ref() if arrow.pin2 else f"({fmt(arrow.x2)},{fmt(arrow.y2)})"
    let = ""
    if any(k.tied for k in arrow.kinks):
        let = f"let \\p1 = {first}, \\p2 = {second} in "
        first, second = "(\\p1)", "(\\p2)"
    points = [first + a, *(kink_point(k) for k in arrow.kinks), second + b]
    path = points[0]
    for k, point in enumerate(points[1:]):
        path += f" {connector(arrow)}{label_node(arrow) if k == arrow.label_segment else ''} {point}"
    return let + path


def label_node(arrow: Arrow) -> str:
    """A line's label, written between its connector and its end: " node[midway, sloped, above, align=center] {Text}"
    ("below" below the line; on the line, "fill=c_canvas" in place of "above"); "" without a label."""
    if not arrow.text:
        return ""
    opts = ["midway", *LABEL_PLACES[arrow.label], "align=center"]
    if arrow.text_color is not None:
        opts.append(f"text={arrow.text_color}")
    if (font := font_option(arrow)) is not None:
        opts.append(font)
    return f" node[{', '.join(opts)}] {{{arrow.text}}}"


def note_command(note: TextNote) -> str:
    """A text note's \\node: "\\node[black, align=center, font=\\small] at (40,30) {Text};"."""
    opts = ([note.style.color] if note.style.color is not None else []) + ["align=center"]
    if (font := font_option(note)) is not None:
        opts.append(font)
    if note.rotate:
        opts.append(f"rotate={fmt(note.rotate)}")
    if note.name is None:
        return f"\\node[{', '.join(opts)}] at ({fmt(note.x)},{fmt(note.y)}) {{{note.text}}};"
    n = note.name               # its corners name its points (model.Spot), as TikZ sets the text
    return (f"\\node[{', '.join(opts)}] ({n}) at ({fmt(note.x)},{fmt(note.y)}) {{{note.text}}}"
            f" ({n}.north west) coordinate ({n}-a) ({n}.south east) coordinate ({n}-b);")


def draw_command(item: Item) -> str:
    """The shape's \\draw command (a text note's \\node), without a reveal wrapper."""
    if isinstance(item, TextNote):
        return note_command(item)
    opts = options(item)
    head = "\\draw" + (f"[{', '.join(opts)}]" if opts else "")
    # A shape another one is pinned to names its two points: (name-a) and (name-b), see model.Spot.
    a, b = (f" coordinate ({item.name}-a)", f" coordinate ({item.name}-b)") if item.name else ("", "")
    if isinstance(item, Rect) and item.corners is not None:
        left, top, right, bottom = item.box
        first, second = f"({fmt(left)},{fmt(top)})", f"({fmt(right)},{fmt(bottom)})"
        named = f"{first}{a} {second}{b} " if a else ""
        path = (named + " -- ".join(f"({fmt(x)},{fmt(y)})" for x, y in item.corners) + " -- cycle"
                + text_tail(item, first, second))
    elif isinstance(item, Rect):
        p = item.side_pins
        first, second = corner(item.x1, p[0], item.y1, p[1]), corner(item.x2, p[2], item.y2, p[3])
        path = f"{first}{a} rectangle {second}{b}" + text_tail(item, first, second)
    elif isinstance(item, Ellipse) and any(item.side_pins):
        # A side on a node: the box's corners as points, the ellipse in their middle (calc, which SlideMage loads).
        (left, top, right, bottom), p = item.box, item.side_pins
        named = f"(\\p1){a} (\\p2){b} " if a else ""
        path = (f"let \\p1 = {corner(left, p[0], top, p[1])}, \\p2 = {corner(right, p[2], bottom, p[3])} in "
                f"{named}{ELLIPSE_BETWEEN}" + text_tail(item, "(\\p1)", "(\\p2)"))
    elif isinstance(item, Ellipse):
        left, top, right, bottom = item.box
        named = f"({fmt(left)},{fmt(top)}){a} ({fmt(right)},{fmt(bottom)}){b} " if a else ""
        path = (f"{named}({fmt(item.cx)},{fmt(item.cy)}) ellipse [x radius={fmt(item.rx)}, y radius={fmt(item.ry)}]"
                + text_tail(item, f"({fmt(left)},{fmt(top)})", f"({fmt(right)},{fmt(bottom)})"))
    elif isinstance(item, Arrow):
        path = arrow_path(item, a, b)
    elif isinstance(item, BlockArrow) and (item.pin1 or item.pin2):
        first = item.pin1.ref() if item.pin1 else f"({fmt(item.x1)},{fmt(item.y1)})"
        second = item.pin2.ref() if item.pin2 else f"({fmt(item.x2)},{fmt(item.y2)})"
        start, end = item.gaps              # each end that far along the way to the other one (calc)
        first, second = (f"($ {first} !{fmt(start)}mm! {second} $)" if start else first,
                         f"($ {second} !{fmt(end)}mm! {first} $)" if end else second)
        path = block_between(first, second, item.shaft, item.head, item.head_length,
                             f"(\\p1){a} (\\p2){b} " if a else "") + text_tail(item, "(\\p1)", "(\\p2)")
    elif isinstance(item, BlockArrow):
        named = f"({fmt(item.x1)},{fmt(item.y1)}){a} ({fmt(item.x2)},{fmt(item.y2)}){b} " if a else ""
        path = (named + " -- ".join(f"({fmt(x)},{fmt(y)})" for x, y in item.corners) + " -- cycle"
                + text_tail(item, f"({fmt(item.x1)},{fmt(item.y1)})", f"({fmt(item.x2)},{fmt(item.y2)})"))
    else:
        raise TypeError(f"not a shape: {item!r}")
    return f"{head} {path};"


def write_line(item: Item) -> str:
    """One line of the block's body (without indentation)."""
    if isinstance(item, Unknown):
        return item.text
    comment = ""
    if item.line is not None:
        from .tikz_read import read_line, split_comment     # the reader and writer use each other only here
        if read_line(item.line) == item:
            return item.line
        comment = split_comment(item.line)[1]               # a comment after the line stays after it
    return _revealed(item) + comment


def _revealed(item: Item) -> str:
    """A shape's command, in its reveal when it has one."""
    command = draw_command(item)
    reveal = item.reveal
    if reveal is None:
        return command
    if reveal.macro == "visible":
        return f"\\visible<{reveal.spec()}>{{{command}}}"
    if reveal.macro == "deckonly":
        return f"\\deckonly<{reveal.spec()}>[instructor]{{{command}}}"
    # \deckrevealfinal[1-2,4] is \only<1-2,4->: its argument is the spec without the last range's "-".
    return f"\\{reveal.macro}[{reveal.spec()[:-1]}]{{{command}}}"


def _uses(text: str, name: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text) is not None


def body_lines(drawing: Drawing) -> list[str]:
    """The body: the custom colors still in use, then one line per item."""
    lines = [write_line(item) for item in drawing.items]
    used = [(name, rgb) for name, rgb in drawing.colors if any(_uses(line, name) for line in lines)]
    return [f"\\definecolor{{{name}}}{{HTML}}{{{rgb}}}" for name, rgb in used] + lines


# The box around a new block's pictures. It has no size, and it leaves the list it stands in as it was: the space
# before it (an interword space in a paragraph, a list's skip between paragraphs) goes behind it, and between
# paragraphs it adds no line skip and gives back \prevdepth. The bare \vbox is as wide as the line, so after text or
# an inline picture it made a line of its own and moved the slide's content (user, 2026-12-22). Values are kept in
# macros, not registers: a "\skip0" would leave its 0 in SlideMage's transcript.
# "\relax" comes first because SlideMage copies a line that starts with a definition into the render of a described
# picture on its own (tikz_render.frame_definitions), where this box would never close.
BOX_OPENING = ("\\relax\\edef\\tdrawskip{\\the\\lastskip}\\unskip\\ifhmode\\nobreak\\else\\edef\\tdrawdepth{\\the\\prevdepth}"
               "\\nointerlineskip\\fi\\hbox to 0pt{%  a box without size: the drawing moves nothing on the slide")
BOX_CLOSING = "\\hss}\\ifhmode\\hskip\\tdrawskip\\else\\vskip\\tdrawskip\\prevdepth\\tdrawdepth\\fi\\ignorespaces"


def new_block(drawing: Drawing, indent: str = "\t") -> str:
    """The pictures' part of the block for a slide that has none: the comment line, the picture, the body (source_block.py puts
    BOX_OPENING and BOX_CLOSING around the pictures), indented by `indent`
    (the frame's content indentation); no line break at the end."""
    inner = indent + "\t"
    lines = [indent + COMMENT, f"{indent}\\vbox to 0pt{{\\vss\\begin{{tikzpicture}}[{OPTIONS}",
             f"{inner}\t{OPTIONS_2}"]
    lines += [inner + line for line in body_lines(drawing)]
    lines.append(f"{indent}\\end{{tikzpicture}}}}")
    return "\n".join(lines)


def new_illustration(drawing: Drawing, name: str, indent: str = "\t") -> str:
    """A described picture's block (illustrations.py): a tikzillustration with the id `name`, placed as the drawing's
    picture is, with `drawing`'s items as its body; no line break at the end."""
    inner = indent + "\t"
    lines = [f"{indent}\\vbox to 0pt{{\\vss\\begin{{tikzillustration}}[{OPTIONS}",
             f"{inner}\t{OPTIONS_2}{{{name}}}"]
    lines += [inner + line for line in body_lines(drawing)]
    lines.append(f"{indent}\\end{{tikzillustration}}}}")
    return "\n".join(lines)


def custom_color(rgb: str) -> str:
    """The name of the custom color RRGGBB ("3366CC" -> "tdraw-3366CC")."""
    if not re.fullmatch(r"[0-9A-Fa-f]{6}", rgb):
        raise ValueError(f"not an RRGGBB color: {rgb!r}")
    return CUSTOM_PREFIX + rgb.upper()


def with_custom_color(drawing: Drawing, rgb: str) -> tuple[Drawing, str]:
    """The drawing defining the custom color RRGGBB (unchanged if it does), and its name."""
    name = custom_color(rgb)
    if any(existing == name for existing, _ in drawing.colors):
        return drawing, name
    return replace(drawing, colors=drawing.colors + ((name, rgb.upper()),)), name
