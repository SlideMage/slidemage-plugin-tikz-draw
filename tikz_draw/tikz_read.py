# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The slide's TikZ block back into a Drawing, leniently. Pure Python, no Qt.

A body line is a shape when it is one of the writer's three forms (spaces, option order, units mm/cm/pt/bp/in, the
"ellipse (a and b)" and "circle" spellings and a line's "to[bend left=30]" allowed), with or without \\deckrevealfinal[spec]{...}, \\deckreveal[spec]{...},
\\visible<spec>{...} or \\deckonly<spec>[instructor]{...} around it (spec: steps and ranges, "1-2,4"). Any other line becomes an Unknown item, written back unchanged: the editor never
loses what it does not understand. A comment after a shape's line is kept with the shape. A coordinate with a unit is TikZ's own: y counts upwards then.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .model import (ANCHORS, DASHES, TEXT_SIZE_NAMES, LINE_WIDTH_RE, THICKNESSES, TIPS, line_width, Arrow, BlockArrow, Drawing, Ellipse, Item,
                    Kink, Pin, Rect, Reveal, Spot, Style, TextNote, Unknown, block_arrow_from, outline_from)
from .tikz_write import block_corners, draw_command, label_node, note_command

TO_MM = {"": 1.0, "mm": 1.0, "cm": 10.0, "in": 25.4, "bp": 25.4 / 72, "pt": 25.4 / 72.27}
NUMBER = r"-?(?:\d+\.?\d*|\.\d+)"
LENGTH = rf"({NUMBER})\s*(mm|cm|in|bp|pt)?"
POINT = rf"\(\s*{LENGTH}\s*,\s*{LENGTH}\s*\)"
RECT_RE = re.compile(r"(\([^()]*\))\s*rectangle\s*(\([^()]*\))\s*\Z")
# The ellipse tikz_write writes for one with a side on a node.
LET_ELLIPSE_RE = re.compile(r"let\s*\\p1\s*=\s*(\([^()]*\))\s*,\s*\\p2\s*=\s*(\([^()]*\))\s*in\s*"
                            r"\(\$\(\\p1\)!0?\.5!\(\\p2\)\$\)\s*ellipse\s*\[\s*x radius\s*=\s*"
                            r"\{abs\(\\x2-\\x1\)/2\}\s*,\s*y radius\s*=\s*\{abs\(\\y2-\\y1\)/2\}\s*\]\s*\Z")
# The block arrow tikz_write writes for one with an end on a node (its corners: tikz_write.block_corners).
# An end with a gap: "($ (tdw1.east) !1mm! (tdw2.west) $)", the gap's length along the way to the other end.
_INNER = r"\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)"
GAP_END_RE = re.compile(rf"\(\$\s*({_INNER})\s*!\s*({NUMBER})mm\s*!\s*({_INNER})\s*\$\)\Z")
LET_BLOCK_RE = re.compile(rf"let\s*\\p1\s*=\s*({_INNER})\s*,\s*\\p2\s*=\s*({_INNER})\s*,\s*"
                          r"\\n1\s*=\s*\{atan2\(\\y2-\\y1,\\x2-\\x1\)\}\s*,\s*"
                          rf"\\n2\s*=\s*\{{min\(({NUMBER})mm,veclen\(\\x2-\\x1,\\y2-\\y1\)\)\}}\s*in\s*(.*)\Z")
BLOCK_HALF_RE = re.compile(rf"\(\\n1\+90:({NUMBER})mm\)")
ARROW_RE = re.compile(rf"{POINT}\s*--\s*{POINT}\s*\Z")
# A point in parentheses, which may hold one level of parentheses itself: "($(tds1-a)!0.5!(tds1-b)$)".
NESTED = r"\((?:[^()]|\([^()]*\))*\)"
# A shape's named points (model.Spot): written inline after a point, or before the outline of an ellipse or block arrow.
COORDINATE_RE = re.compile(r"\s*coordinate\s*\((tds\d+)-([ab])\)")
NAMED_FIRST_RE = re.compile(rf"(let\s.*?\bin\s+)?({NESTED})\s*coordinate\s*\((tds\d+)-a\)\s*({NESTED})\s*"
                            r"coordinate\s*\(\3-b\)\s+(?!--|rectangle)(.*)\Z")
SPOT_POINT = r"(tds\d+)-([ab])(?:\s*\|-\s*(tds\d+)-([ab]))?"
SPOT_RE = re.compile(rf"\(\s*{SPOT_POINT}\s*\)\Z")
SPOT_MID_RE = re.compile(rf"\(\s*\$\s*\(\s*{SPOT_POINT}\s*\)\s*!\s*0?\.5\s*!\s*\(\s*{SPOT_POINT}\s*\)\s*\$\s*\)\Z")
# A line with an end on a named node: "(tdw1.south) -- (80,40)", "(a) -- (b.north east)".
ENDS_RE = re.compile(r"(\((?:[^()]|\([^()]*\))*\))\s*(?:--|to\s*\[([^\[\]]*)\])\s*(\((?:[^()]|\([^()]*\))*\))\s*\Z")
# A text note: "\node[black, align=center, font=\small] at (40,30) {Text};".
NOTE_RE = re.compile(rf"\\node\s*\[([^\[\]]*)\]\s*(?:\((tds\d+)\)\s*)?at\s*{POINT}\s*\{{(.*)\}}"
                     r"(\s*\(\2\.north\s+west\)\s*coordinate\s*\(\2-a\)\s*\(\2\.south\s+east\)\s*"
                     r"coordinate\s*\(\2-b\))?\s*;\s*\Z")
# A line with a label: "(a) -- node[midway, sloped, above, align=center] {Text} (b)", the connector may be a "to[...]".
LABEL_RE = re.compile(r"(\((?:[^()]|\([^()]*\))*\))\s*(--|to\s*\[[^\[\]]*\])\s*node\s*\[([^\[\]]*)\]\s*\{(.*)\}\s*"
                      r"(\((?:[^()]|\([^()]*\))*\))\s*\Z")
# A bent line's options: "bend left", "bend right=45", "looseness=1.5".
BEND_RE = re.compile(rf"bend\s+(left|right)\s*(?:=\s*({NUMBER}))?\Z")
LOOSENESS_RE = re.compile(rf"looseness\s*=\s*({NUMBER})\Z")
DEFAULT_BEND = 30.0         # TikZ's "bend left" without an angle
NODE_RE = re.compile(r"\(\s*([A-Za-z][\w-]*)\s*(?:\.\s*(" + "|".join(sorted(ANCHORS, key=len, reverse=True))
                     + r"))?\s*\)\Z")
POINT_RE = re.compile(rf"{POINT}\Z")
# A turned shape's option: "rotate around={30:(50,40)}"; a text note's or a shape text's: "rotate=30".
TURN_AROUND_RE = re.compile(rf"rotate around\s*=\s*\{{\s*({NUMBER})\s*:\s*{POINT}\s*\}}\Z")
TURN_RE = re.compile(rf"rotate\s*=\s*({NUMBER})\Z")
ELLIPSE_OPTS_RE = re.compile(rf"{POINT}\s*ellipse\s*\[(.*)\]\s*\Z")
ELLIPSE_AND_RE = re.compile(rf"{POINT}\s*ellipse\s*\(\s*{LENGTH}\s+and\s+{LENGTH}\s*\)\s*\Z")
CIRCLE_OPTS_RE = re.compile(rf"{POINT}\s*circle\s*\[\s*radius\s*=\s*{LENGTH}\s*\]\s*\Z")
CIRCLE_PAREN_RE = re.compile(rf"{POINT}\s*circle\s*\(\s*{LENGTH}\s*\)\s*\Z")
RADIUS_RE = re.compile(rf"\s*(x radius|y radius|radius)\s*=\s*{LENGTH}\s*\Z")
WRAP_RE = re.compile(r"\\(deckrevealfinal|deckreveal)\s*\[([\d,\s-]+)\]\s*\{(.*)\}\s*\Z")
VISIBLE_RE = re.compile(r"\\visible\s*<([\d,\s-]+)>\s*\{(.*)\}\s*\Z")
DECKONLY_RE = re.compile(r"\\deckonly\s*<([\d,\s-]+)>\s*\[\s*instructor\s*\]\s*\{(.*)\}\s*\Z")
SPEC_PART_RE = re.compile(r"\s*(\d+)\s*(?:(-)\s*(\d+)?)?\s*\Z")
DEFINECOLOR_RE = re.compile(r"\\definecolor\s*\{([^}]+)\}\s*\{HTML\}\s*\{([0-9A-Fa-f]{6})\}\s*\Z")
COLOR_RE = re.compile(r"[A-Za-z][\w-]*(?:!\d+(?:![A-Za-z][\w-]*)?)*\Z")
# An arrow option: "->", "<->", "-{Stealth}", "{Latex}-{Latex}", "-Kite" (sides "<", ">", a tip name or one in braces).
POLYGON_RE = re.compile(r"\s*--\s*".join([POINT] * 7) + r"\s*--\s*cycle\s*\Z")
FILL_RE = re.compile(r"fill\s*=\s*(.+)\Z")
FILL_OPACITY_RE = re.compile(rf"fill opacity\s*=\s*({NUMBER})\s*\Z")
ROUNDED_RE = re.compile(rf"rounded corners\s*=\s*{LENGTH}\s*\Z")
TIP_OPTION_RE = re.compile(r"(<|>|\{[^{}]*\}|[A-Z]\w*)?-(<|>|\{[^{}]*\}|[A-Z]\w*)?\Z")
NOT_COLORS = {"dashed", "dotted", "solid", "double", "transform", "draw", "fill", "ultra", "very", "rounded",
              "sharp", "smooth", "overlay", "help", "lines"}


def _mm(value: str, unit: str | None) -> float:
    return float(value) * TO_MM[unit or ""]


def _point(groups: tuple, start: int) -> tuple[float, float]:
    """A coordinate's (x, y) in the block's mm: a length with a unit is TikZ's own, upwards."""
    xv, xu, yv, yu = groups[start:start + 4]
    x = _mm(xv, xu)
    y = -_mm(yv, yu) if yu else _mm(yv, yu)
    return x, y


def split_options(text: str) -> list[str]:
    """Comma-separated options at brace/bracket depth 0, stripped; empty ones dropped."""
    parts, depth, current = [], 0, []
    for char in text:
        if char in "{[(":
            depth += 1
        elif char in "}])":
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    parts.append("".join(current).strip())
    return [p for p in parts if p]


def _draw_parts(command: str) -> tuple[list[str], str] | None:
    """(options, path) of a "\\draw[...] path;" command, None if it is not one."""
    match = re.match(r"\\draw\b\s*", command)
    if not match or not command.rstrip().endswith(";"):
        return None
    rest = command[match.end():].rstrip()[:-1]
    opts: list[str] = []
    if rest.startswith("["):
        depth = 0
        for i, char in enumerate(rest):
            depth += char == "["
            depth -= char == "]"
            if depth == 0:
                opts, rest = split_options(rest[1:i]), rest[i + 1:]
                break
        else:
            return None
    if ";" in rest:
        return None         # two commands on one line
    return opts, rest.strip()


def _side(text: str | None, arrow: str) -> str:
    """The tip one side of an arrow option names: "none" for nothing, "to" for `arrow` ("<" at the start, ">" at the
    end) or "To", else the arrows.meta name; "?" for one the editor cannot show (unknown, with options)."""
    if text is None:
        return "none"
    if text == arrow:
        return "to"
    if text in "<>":
        return "?"
    name = text.strip("{} ")
    name = "to" if name == "To" else name
    return name if name in TIPS and name != "none" else "?"


def read_tip(option: str) -> tuple[str, str] | None:
    """(start tip, end tip) of an arrow option the editor writes or reads ("->", "<-", "{Latex}-{Kite}"); None for
    any other option; a "?" side for a tip it cannot show (unknown, or one with options)."""
    match = TIP_OPTION_RE.match(option)
    if match is None:
        return None
    return _side(match.group(1), "<"), _side(match.group(2), ">")


def _style(opts: list[str], arrow: bool) -> tuple[Style, tuple[str, str]] | None:
    """The Style of the options and the line's tips (start, end), ("none", "none") without any; None when they do not
    fit the kind (only a line may have tips, at most one tip option, tips the editor can show)."""
    color = thickness = fill = opacity = opacity_text = rounded = dash = None
    extra = []
    tips = [found for opt in opts if (found := read_tip(opt)) is not None]
    if len(tips) > 1 or (tips and (not arrow or "?" in tips[0])):
        return None
    for opt in opts:
        if read_tip(opt) is not None:
            continue
        if opt in THICKNESSES and thickness is None:
            thickness = opt
        elif thickness is None and (width := LINE_WIDTH_RE.fullmatch(opt)):
            thickness = line_width(float(width.group(1)))
        elif color is None and COLOR_RE.match(opt) and opt not in NOT_COLORS:
            color = opt
        elif fill is None and (match := FILL_RE.match(opt)) and COLOR_RE.match(match.group(1).strip()):
            fill = match.group(1).strip()
        elif opacity is None and (match := FILL_OPACITY_RE.match(opt)) and 0 <= float(match.group(1)) <= 1:
            opacity, opacity_text = float(match.group(1)), opt
        elif rounded is None and (match := ROUNDED_RE.match(opt)) and float(match.group(1)) > 0:
            rounded = _mm(match.group(1), match.group(2))
        elif dash is None and opt in DASHES:
            dash = opt
        else:
            extra.append(opt)
    if opacity is not None and fill is None:
        extra.append(opacity_text)       # an opacity without a fill: kept as written, not shown
        opacity = None
    style = Style(color, thickness, tuple(extra), fill, opacity, rounded, dash)
    return style, (tips[0] if tips else ("none", "none"))


def _spot_point(groups) -> tuple[str, str, str] | None:
    """(name, x code, y code) of "tds1-a" or "tds1-a |- tds1-b" (groups: name, code, name or None, code or None)."""
    name, x, other, y = groups
    if other is not None and other != name:
        return None
    return name, x, (y if other is not None else x)


def _spot(text: str) -> Spot | None:
    """A point of another shape as Spot.ref writes it, else None."""
    spot = None
    if match := SPOT_RE.match(text):
        found = _spot_point(match.groups())
        spot = Spot(*found) if found else None
    elif match := SPOT_MID_RE.match(text):
        first, second = _spot_point(match.groups()[:4]), _spot_point(match.groups()[4:])
        if first and second and first[0] == second[0]:
            codes = [p if p == q else "m" if {p, q} == {"a", "b"} else None
                     for p, q in zip(first[1:], second[1:])]
            spot = Spot(first[0], *codes) if None not in codes else None
    if spot is None or re.sub(r"\s+", "", spot.ref()) != re.sub(r"\s+", "", text):
        return None              # only the forms the editor writes
    return spot


def _end(text: str) -> tuple[float, float, Pin | Spot | None] | None:
    """A line's end: (x, y, None) for a coordinate, (0, 0, pin) for a named node or a point of another shape (Spot),
    None for anything else."""
    if match := POINT_RE.match(text):
        x, y = _point(match.groups(), 0)
        return x, y, None
    if text.lstrip().startswith(("(tds", "($")):
        spot = _spot(text)
        return (0.0, 0.0, spot) if spot is not None else None
    if match := NODE_RE.match(text):
        return 0.0, 0.0, Pin(match.group(1), match.group(2))
    return None


def _corner(text: str):
    """A box corner: (x, x pin, y, y pin), a pin None for a number; None for anything else. "(20,30)", "(tdw1.south
    east)", "(tdw1.east |- 0,30)", "(20,0 |- tdw1.south)", "(tdw1.east |- tdw2.south)"."""
    inner = text.strip()[1:-1]
    if "|-" not in inner:
        end = _end(text)
        if end is None or isinstance(end[2], Spot):
            return None
        return end[0], end[2], end[1], end[2]
    first, second = (_end(f"({part.strip()})") for part in inner.split("|-", 1))
    if first is None or second is None or isinstance(first[2], Spot) or isinstance(second[2], Spot):
        return None      # a box's side is not pinned to another shape's point
    return first[0], first[2], second[1], second[2]


# The node with a shape's text, at the end of its path (tikz_write.text_tail).
TEXT_NODE_RE = re.compile(r"\s+(?:let\s+\\p1\s*=[^;$]*?\s+in\s+)?\(\$[^$]*\$\)\s*node\s*\[([^\]]*)\]\s*\{")
SPREAD_RE = r"\\linespread\{(\d+(?:\.\d+)?)\}\\selectfont"


def _text(path: str) -> tuple[str, str, str | None, str]:
    """(the path without its text node, the node as written, the text, the node's options) for a path ending in a
    shape's text node, else (path, "", None, ""). The text's braces must balance."""
    for match in TEXT_NODE_RE.finditer(path):
        rest = path[match.end():].rstrip()
        if not rest.endswith("}"):
            continue
        text, depth = rest[:-1], 0
        for ch in text:
            depth += {"{": 1, "}": -1}.get(ch, 0)
            if depth < 0:
                break
        if depth == 0:
            return path[:match.start()], path[match.start():], text, match.group(1)
    return path, "", None, ""


def _text_options(options: str) -> dict:
    """The text's color, size, wrapping and line spacing from its node's options (the writer checks the rest)."""
    found = {"text_color": None, "text_size": None, "text_wrap": False, "text_spread": None}
    for opt in split_options(options):
        if opt.startswith("text width"):
            found["text_wrap"] = True
        elif (match := re.fullmatch(r"text\s*=\s*(.+)", opt)) and COLOR_RE.match(match.group(1).strip()):
            found["text_color"] = match.group(1).strip()
        elif match := re.fullmatch(r"font\s*=\s*(?:\\([a-zA-Z]+))?(?:" + SPREAD_RE + r")?", opt):
            if match.group(1) in TEXT_SIZE_NAMES:
                found["text_size"] = match.group(1)
            if match.group(2):
                found["text_spread"] = float(match.group(2))
    return found


def _named(path: str) -> tuple[str, str | None] | None:
    """The path without the coordinates that name a shape's points, and the name (None without); None when they are
    not written the editor's way."""
    found = COORDINATE_RE.findall(path)
    if not found:
        return path, None
    if len(found) != 2 or found[0][0] != found[1][0] or [c for _, c in found] != ["a", "b"]:
        return None
    if match := NAMED_FIRST_RE.match(path):      # an ellipse or block arrow: its points before its outline
        return (match.group(1) or "") + match.group(5), match.group(3)
    return COORDINATE_RE.sub("", path), found[0][0]


def _note(command: str, reveal: Reveal | None, line: str) -> TextNote | None:
    """A text note as tikz_write.note_command writes it (spaces, units and option order aside), else None."""
    match = NOTE_RE.match(command.strip())
    if match is None:
        return None
    text = match.group(7)
    name = match.group(2)
    if (name is None) != (match.group(8) is None):
        return None             # a named node without its points, or the other way round: kept as written
    depth = 0
    for ch in text:
        depth += {"{": 1, "}": -1}.get(ch, 0)
        if depth < 0:
            return None
    if depth != 0 or not text.strip():
        return None
    options = split_options(match.group(1))
    colors = [o for o in options if COLOR_RE.match(o) and o not in NOT_COLORS]
    if len(colors) > 1:
        return None
    found = _text_options(match.group(1))
    x, y = _point(match.groups(), 2)
    turns = [float(m.group(1)) for o in options if (m := TURN_RE.fullmatch(o))]
    if len(turns) > 1 or (turns and not -180 < turns[0] <= 180):
        return None
    note = TextNote(x, y, text, Style(colors[0] if colors else None), reveal, line, text_size=found["text_size"],
                    text_spread=found["text_spread"], rotate=turns[0] if turns else 0.0, name=name)
    if sorted(_squeezed(o) for o in options) != sorted(_squeezed(o) for o in split_options(
            _draw_parts_note(note_command(note)))):
        return None             # options the editor does not write: kept as written
    return note


def _draw_parts_note(command: str) -> str:
    """The options of a note command as note_command writes it."""
    return NOTE_RE.match(command).group(1)


def _shape(command: str, reveal: Reveal | None, line: str) -> Item | None:
    if command.lstrip().startswith("\\node"):
        return _note(command, reveal, line)
    parts = _draw_parts(command)
    if parts is None:
        return None
    opts, path = parts
    path, tail, text, text_opts = _text(path)
    named = _named(path)
    if named is None:
        return None
    path, name = named
    shape = _turned(opts, path, reveal, line)
    if shape is None:
        shape = _unnamed_shape(opts, path, reveal, line)
    if shape is not None and name is not None:
        shape = replace(shape, name=name)
    if shape is not None and text is not None:
        if not isinstance(shape, (Rect, Ellipse, BlockArrow)):
            return None
        found = _text_options(text_opts)
        shape = replace(shape, text=text, **found)
        if _squeezed(draw_command(shape)).find(_squeezed(tail)) < 0:
            return None             # a node not where or how the editor writes it: kept as written
    return shape


def _turned(opts: list[str], path: str, reveal: Reveal | None, line: str) -> Item | None:
    """A box turned about its center (tikz_write.turn_option), None when it is not one: without the option, turned
    about another point, or a shape that does not turn (its option is then kept as written)."""
    turns = [(k, m) for k, o in enumerate(opts) if (m := TURN_AROUND_RE.fullmatch(o))]
    if len(turns) != 1:
        return None
    k, match = turns[0]
    angle = float(match.group(1))
    shape = _unnamed_shape(opts[:k] + opts[k + 1:], path, reveal, line)
    if not isinstance(shape, (Rect, Ellipse)) or any(shape.side_pins) or not -180 < angle <= 180:
        return None
    left, top, right, bottom = shape.box
    about = _point(match.groups(), 1)
    if abs(about[0] - (left + right) / 2) > 0.001 or abs(about[1] - (top + bottom) / 2) > 0.001:
        return None
    return replace(shape, rotate=angle)


def _squeezed(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _outline(path: str):
    """(left, top, right, bottom, outline) of a diamond's or triangle's closed path, as tikz_write writes it."""
    points = re.findall(POINT, path)
    if len(points) not in (3, 4):
        return None
    expected = r"\s*--\s*".join([POINT] * len(points)) + r"\s*--\s*cycle\s*\Z"
    if not re.match(expected, path.strip()):
        return None
    corners = [_point(groups, 0) for groups in points]
    return outline_from(corners)


def _bend(options: str) -> tuple[float, float] | None:
    """(bend in degrees, positive to the left; looseness) of a "to[...]" with one bend option and at most a
    looseness; None for any other "to" (kept as written)."""
    bend = looseness = None
    for opt in split_options(options):
        if bend is None and (match := BEND_RE.match(opt)):
            angle = float(match.group(2)) if match.group(2) is not None else DEFAULT_BEND
            bend = angle if match.group(1) == "left" else -angle
        elif looseness is None and (match := LOOSENESS_RE.match(opt)) and float(match.group(1)) > 0:
            looseness = float(match.group(1))
        else:
            return None
    if bend is None or not -180 < bend < 180:
        return None
    return bend, looseness if looseness is not None else 1.0


def _labeled(opts: list[str], path: str, reveal: Reveal | None, line: str) -> Item | None:
    """A line with a label node between its connector and its end (tikz_write.label_node), None when it is not
    written the editor's way."""
    match = LABEL_RE.match(path)
    text = match.group(4)
    depth = 0
    for ch in text:
        depth += {"{": 1, "}": -1}.get(ch, 0)
        if depth < 0:
            return None
    if depth != 0 or not text.strip():
        return None
    arrow = _unnamed_shape(opts, f"{match.group(1)} {match.group(2)} {match.group(5)}", reveal, line)
    if not isinstance(arrow, Arrow):
        return None
    options = split_options(match.group(3))
    side = "on" if "fill=c_canvas" in options else "below" if "below" in options else "above"
    found = _text_options(match.group(3))
    found["text_wrap"] = False
    arrow = replace(arrow, text=text, label=side, **found)
    written = f"node[{match.group(3)}] {{{text}}}"
    if _squeezed(label_node(arrow)) != _squeezed(written):
        return None             # a node the editor does not write: the line is kept as written
    return arrow


# A polyline: "(a) -- (50,30) -- node[...] {Text} (b)"; with a kink tied to a pinned end, a let path
# ("let \\p1 = (tdw1.south), \\p2 = (b) in (\\p1) -- (\\x1,60) -- (\\p2)", tikz_write.arrow_path).
LET_LINE_RE = re.compile(rf"let\s*\\p1\s*=\s*({NESTED})\s*,\s*\\p2\s*=\s*({NESTED})\s+in\s+(.*)\Z", re.S)
KINK_RE = re.compile(rf"\(\s*(?:\\x([12])|{LENGTH})\s*,\s*(?:\\y([12])|{LENGTH})\s*\)\Z")
LABEL_START_RE = re.compile(r"node\s*\[([^\[\]]*)\]\s*\{")


SHORTEN_RE = re.compile(rf"shorten\s*([<>])=\s*{LENGTH}\s*\Z")


def _with_gap(arrow: Arrow) -> Arrow:
    """The line with its "shorten <=" and "shorten >=" options read as its gap (tikz_write.options): only at pinned
    ends, the same at both; else they stay among its other options, kept as written."""
    found, rest = {}, []
    for opt in arrow.style.extra:
        match = SHORTEN_RE.match(opt)
        if match is None or match.group(3) is None or match.group(1) in found:
            rest.append(opt)
        else:
            found[match.group(1)] = _mm(match.group(2), match.group(3))
    if not found or ("<" in found and arrow.pin1 is None) or (">" in found and arrow.pin2 is None) \
            or len(set(found.values())) > 1:
        return arrow
    return replace(arrow, style=replace(arrow.style, extra=tuple(rest)), gap=next(iter(found.values())))


def _without_gaps(first: str, second: str) -> tuple[tuple, tuple, float | None] | None:
    """(tail, point, gap) of a block arrow's ends as tikz_write.draw_command writes them, each pinned one a gap short of
    its node; the ends as _end reads them. None when they are no ends, or their gaps not such ones."""
    gapped = [GAP_END_RE.match(text) for text in (first, second)]
    bases = [m.group(1) if m else text for m, text in zip(gapped, (first, second))]
    ends = [_end(base) for base in bases]
    if None in ends:
        return None
    gaps = {float(m.group(2)) if m else 0.0 for m, end in zip(gapped, ends) if end[2] is not None}
    if not any(gapped):
        return ends[0], ends[1], None
    if len(gaps) != 1 or any(m and (end[2] is None or _squeezed(m.group(3)) != _squeezed(other))
                             for m, end, other in zip(gapped, ends, reversed(bases))):
        return None
    return ends[0], ends[1], gaps.pop()


def _chain(body: str) -> list[str]:
    """The pieces of a path between its "--" connectors outside any bracket or brace, stripped."""
    pieces, depth, current, k = [], 0, [], 0
    while k < len(body):
        char = body[k]
        depth += char in "([{"
        depth -= char in ")]}"
        if depth == 0 and body.startswith("--", k):
            pieces.append("".join(current).strip())
            current, k = [], k + 2
            continue
        current.append(char)
        k += 1
    pieces.append("".join(current).strip())
    return pieces


def _label_piece(piece: str) -> tuple[str, str, str] | None:
    """(node options, text, the point after it) of a piece that starts with a label node, else None."""
    match = LABEL_START_RE.match(piece)
    if match is None:
        return None
    depth = 1
    for k in range(match.end(), len(piece)):
        depth += {"{": 1, "}": -1}.get(piece[k], 0)
        if depth == 0:
            text = piece[match.end():k]
            return (match.group(1), text, piece[k + 1:].strip()) if text.strip() else None
    return None


def _kink(text: str, ends: tuple) -> Kink | None:
    """A kink's coordinate: a point, or (in a let path) with \\x1, \\x2, \\y1 or \\y2 for a coordinate tied to a pinned
    end; None for anything else."""
    match = KINK_RE.match(text)
    if match is None:
        return None
    x_end, xv, xu, y_end, yv, yu = match.groups()
    x_end, y_end = (int(x_end) if x_end else None), (int(y_end) if y_end else None)
    if any(e is not None and (not ends or ends[e - 1][2] is None) for e in (x_end, y_end)):
        return None
    x = 0.0 if x_end else _mm(xv, xu)
    y = 0.0 if y_end else (-_mm(yv, yu) if yu else _mm(yv, yu))
    return Kink(x, y, x_end, y_end)


def _polyline(opts: list[str], path: str, reveal: Reveal | None, line: str) -> Arrow | None:
    """A line through kinks (three or more points joined by "--"); None when the path is not one, or not written
    the editor's way (the line is then kept as written)."""
    let = LET_LINE_RE.match(path)
    pieces = _chain(let.group(3) if let else path)
    if len(pieces) < 3:
        return None
    label, points = None, []
    for k, piece in enumerate(pieces):
        if k and piece.startswith("node"):
            found = _label_piece(piece)
            if found is None or label is not None:
                return None
            label, piece = (k - 1, found[0], found[1]), found[2]
        points.append(piece)
    if let:
        if _squeezed(points[0]) != "(\\p1)" or _squeezed(points[-1]) != "(\\p2)":
            return None
        points[0], points[-1] = let.group(1), let.group(2)
    first, second = _end(points[0]), _end(points[-1])
    if first is None or second is None:
        return None
    kinks = [_kink(point, (first, second) if let else ()) for point in points[1:-1]]
    if None in kinks or bool(let) != any(k.x_end or k.y_end for k in kinks):
        return None
    found = _style(opts, arrow=True)
    if found is None:
        return None
    style, (start, end) = found
    arrow = _with_gap(Arrow(first[0], first[1], second[0], second[1], style, reveal, line, start=start, end=end,
                            pin1=first[2], pin2=second[2], kinks=tuple(kinks)))
    if label is not None:
        options = split_options(label[1])
        side = "on" if "fill=c_canvas" in options else "below" if "below" in options else "above"
        tidy = _text_options(label[1])
        tidy["text_wrap"] = False
        arrow = replace(arrow, text=label[2], label=side, label_segment=label[0], **tidy)
        if _squeezed(label_node(arrow)) != _squeezed(f"node[{label[1]}] {{{label[2]}}}"):
            return None
    return arrow


def _unnamed_shape(opts: list[str], path: str, reveal: Reveal | None, line: str) -> Item | None:
    if (polyline := _polyline(opts, path, reveal, line)) is not None:
        return polyline
    if LABEL_RE.match(path):
        return _labeled(opts, path, reveal, line)
    ends = ENDS_RE.match(path)
    if ends is not None:
        first, second = _end(ends.group(1)), _end(ends.group(3))
        bent = _bend(ends.group(2)) if ends.group(2) is not None else (0.0, 1.0)
        if first is not None and second is not None and bent is not None:
            found = _style(opts, arrow=True)
            if found is None:
                return None
            style, (start, end) = found
            return _with_gap(Arrow(first[0], first[1], second[0], second[1], style, reveal, line, start=start,
                                   end=end, pin1=first[2], pin2=second[2], bend=bent[0], looseness=bent[1]))
    found = _style(opts, arrow=False)
    if found is None:
        return None
    style = found[0]
    if match := LET_BLOCK_RE.match(path):
        found = _without_gaps(match.group(1), match.group(2))
        if found is None:
            return None
        first, second, gap = found
        halves = BLOCK_HALF_RE.findall(match.group(4))
        if len(halves) != 3:
            return None
        shaft, head = 2 * float(halves[0]), 2 * float(halves[2])
        if re.sub(r"\s+", "", match.group(4)) != re.sub(r"\s+", "", block_corners(shaft, head)):
            return None
        return BlockArrow(first[0], first[1], second[0], second[1], shaft, head, float(match.group(3)), style, reveal,
                          line, pin1=first[2], pin2=second[2], gap=gap)
    if (found := _outline(path)) is not None:
        return Rect(*found[:4], style, reveal, line, outline=found[4])
    if match := POLYGON_RE.match(path):
        points = [_point(match.groups(), 4 * k) for k in range(7)]
        found = block_arrow_from(points)
        return BlockArrow(*found, style, reveal, line) if found is not None else None
    if match := RECT_RE.match(path):
        first, second = _corner(match.group(1)), _corner(match.group(2))
        if first is None or second is None:
            return None
        return Rect(first[0], first[2], second[0], second[2], style, reveal, line,
                    side_pins=(first[1], first[3], second[1], second[3]))
    if match := LET_ELLIPSE_RE.match(path):
        first, second = _corner(match.group(1)), _corner(match.group(2))
        if first is None or second is None:
            return None
        left, top, right, bottom = first[0], first[2], second[0], second[2]
        # A pinned side has no place yet: it takes the opposite side's, so the free sides keep theirs in the box.
        left, right = (right if first[1] else left), (left if second[1] and not first[1] else right)
        top, bottom = (bottom if first[3] else top), (top if second[3] and not first[3] else bottom)
        return Ellipse((left + right) / 2, (top + bottom) / 2, abs(right - left) / 2, abs(bottom - top) / 2, style,
                       reveal, line, side_pins=(first[1], first[3], second[1], second[3]))
    radii = None
    if match := ELLIPSE_AND_RE.match(path):
        g = match.groups()
        radii = abs(_mm(g[4], g[5])), abs(_mm(g[6], g[7]))
    elif match := (CIRCLE_OPTS_RE.match(path) or CIRCLE_PAREN_RE.match(path)):
        g = match.groups()
        radii = (abs(_mm(g[4], g[5])),) * 2
    elif match := ELLIPSE_OPTS_RE.match(path):
        found = {}
        for opt in split_options(match.group(5)):
            radius = RADIUS_RE.match(opt)
            if radius is None:
                return None
            name, value, unit = radius.groups()
            for key in (("x radius", "y radius") if name == "radius" else (name,)):
                found[key] = abs(_mm(value, unit))
        if set(found) != {"x radius", "y radius"}:
            return None
        radii = found["x radius"], found["y radius"]
    if radii is None:
        return None
    cx, cy = _point(match.groups(), 0)
    return Ellipse(cx, cy, radii[0], radii[1], style, reveal, line)


def _ranges(spec: str, open_end: bool = False):
    """An overlay specification ("1-2,4-") as Reveal ranges; None when it is not one the editor writes or reads.
    `open_end`: \\deckrevealfinal's argument, whose last part runs to the end ("1-2,4" is \\only<1-2,4->)."""
    parts = spec.split(",")
    ranges = []
    for k, part in enumerate(parts):
        match = SPEC_PART_RE.match(part)
        if match is None:
            return None
        first, dash, last = int(match.group(1)), match.group(2), match.group(3)
        if open_end and k == len(parts) - 1:
            if dash:
                return None
            ranges.append((first, None))
        else:
            ranges.append((first, int(last) if last else None if dash else first))
    return tuple(ranges)


def _reveal(text: str) -> tuple[Reveal | None, str] | None:
    """(the reveal around the line's command, the command); (None, text) without one; None for a reveal the
    editor cannot read."""
    for regex, macro in ((WRAP_RE, None), (VISIBLE_RE, "visible"), (DECKONLY_RE, "deckonly")):
        match = regex.match(text)
        if match is None:
            continue
        name = macro or match.group(1)
        ranges = _ranges(match.group(1 if macro else 2), open_end=macro is None)
        try:
            return Reveal(ranges, name), match.group(2 if macro else 3).strip()
        except (TypeError, ValueError):
            return None
    return None, text


# A comment's "%": one after an even number of backslashes (none, or "\\" a line break), not an escaped "\%".
COMMENT_RE = re.compile(r"(?<!\\)(?:\\\\)*(%)")


def split_comment(text: str) -> tuple[str, str]:
    """(the line's code, its comment): "\\draw (0,0) -- (1,1);  % note" is ("\\draw (0,0) -- (1,1);", "  % note"),
    the comment with the spaces before it; "" without one. An escaped "\\%" is not a comment."""
    match = COMMENT_RE.search(text)
    if match is None:
        return text, ""
    code = text[:match.start(1)].rstrip()
    return code, text[len(code):]


def read_line(line: str) -> Item:
    """One body line (indentation ignored) as a shape, or as an Unknown line kept as written. A comment after the
    shape is kept with it: the shape's line is the whole line (tikz_write.write_line keeps the comment)."""
    text = line.strip()
    code = split_comment(text)[0]
    found = _reveal(code) if code else None
    if found is None:
        return Unknown(text)
    reveal, command = found
    shape = _shape(command, reveal, text)
    return shape if shape is not None else Unknown(text)


@dataclass(frozen=True)
class Block:
    """A block's text in three parts: `opening` up to and with the picture's options, `drawing` the body read,
    `closing` from \\end{tikzpicture} on; `indent` is the body's indentation. Opening and closing are kept as written
    (picture options changed by hand stay)."""

    opening: str
    drawing: Drawing
    closing: str
    indent: str


def read_block(text: str, environment: str = "tikzpicture") -> Block | None:
    """The block's parts, None when `text` has no \\begin{tikzpicture}[...] ... \\end{tikzpicture} to read (or the
    `environment` given: a described picture's tikzillustration, whose id after the options stays in the opening)."""
    begin = text.find(f"\\begin{{{environment}}}")
    end = text.rfind(f"\\end{{{environment}}}")
    if begin < 0 or end < begin:
        return None
    position = begin + len(f"\\begin{{{environment}}}")
    while position < len(text) and text[position] in " \t":
        position += 1
    if position < len(text) and text[position] == "[":
        depth = 0
        for i in range(position, end):
            depth += text[i] == "["
            depth -= text[i] == "]"
            if depth == 0:
                position = i + 1
                break
        else:
            return None
    newline = text.find("\n", position)
    body_start = newline + 1 if 0 <= newline < end else position
    line_start = text.rfind("\n", 0, end) + 1
    closing_start = line_start if not text[line_start:end].strip() else end
    body = text[body_start:closing_start]
    if not body.strip() and closing_start == end:
        body = text[position:end]
    items: list[Item] = []
    colors: list[tuple[str, str]] = []
    indent = None
    for raw in body.split("\n"):
        if not raw.strip():
            continue
        if indent is None:
            indent = raw[:len(raw) - len(raw.lstrip())]
        if match := DEFINECOLOR_RE.match(raw.strip()):
            colors.append((match.group(1), match.group(2).upper()))
            continue
        items.append(read_line(raw))
    opening_indent = text[:begin].rsplit("\n", 1)[-1]
    opening_indent = opening_indent[:len(opening_indent) - len(opening_indent.lstrip())]
    return Block(text[:body_start], Drawing(tuple(items), tuple(colors)), text[closing_start:],
                 indent if indent is not None else opening_indent + "\t")


def write_block(block: Block, drawing: Drawing) -> str:
    """`block`'s text with `drawing` as its body: the opening and closing as they were."""
    from .tikz_write import body_lines
    body = "".join(block.indent + line + "\n" for line in body_lines(drawing))
    opening = block.opening if block.opening.endswith("\n") else block.opening + "\n"
    return opening + body + block.closing
