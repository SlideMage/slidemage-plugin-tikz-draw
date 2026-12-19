# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""A drawing as data: its shapes and the lines it keeps as they are. Pure Python, no Qt.

Coordinates are millimeters from the page's top-left corner, y downwards, as the TikZ block writes them
(x=1mm, y=-1mm, shift to the page's north-west corner). A shape's style is only what differs from the picture's
default (c_custom_red, thick, no fill); options the editor does not set are kept verbatim in `extra`.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from typing import Union

DEFAULT_COLOR = "c_custom_red"
DEFAULT_THICKNESS = "thick"     # the picture's: a shape without a thickness of its own (written before 1 pt)
NEW_THICKNESS = "line width=1pt"   # what a new shape gets (user, 2026-12-06), one of the menu's steps
# TikZ's named line widths and their widths in pt; the menu offers MENU_THICKNESSES (0 to 2 pt in half points, user,
# 2026-12-06), any number as "line width=Npt".
WIDTH_PT = {"ultra thin": 0.1, "very thin": 0.2, "thin": 0.4, "semithick": 0.6, "thick": 0.8, "very thick": 1.2,
            "ultra thick": 1.6}
THICKNESSES = tuple(WIDTH_PT)
MENU_THICKNESSES = ("line width=0pt", "line width=0.5pt", "line width=1pt", "line width=1.5pt", "line width=2pt")
LINE_WIDTH_RE = re.compile(r"line width\s*=\s*(\d+(?:\.\d+)?|\.\d+)\s*pt")


def line_width(pt: float) -> str:
    """The thickness option of a line `pt` points wide: a named one when TikZ has that width, else "line width=Npt"."""
    for name, width in WIDTH_PT.items():
        if abs(width - pt) < 1e-9:
            return name
    return f"line width={pt:g}pt"


def width_pt(thickness: str | None) -> float:
    """How many points wide a thickness option (None: the default) draws."""
    thickness = thickness or DEFAULT_THICKNESS
    match = LINE_WIDTH_RE.fullmatch(thickness)
    return float(match.group(1)) if match else WIDTH_PT[thickness]


# Arrow tips, as TikZ names them (arrows.meta, which SlideMage's preamble loads): "to" is TikZ's own "->", "none" no
# tip. Each end of a line has its own. A new line has none (user, 2026-12-05); the menu offers Stealth first, the tip
# the IA2 deck's arrows use most.
TIPS = ("Stealth", "to", "Latex", "Triangle", "Kite", "Circle", "Bar", "none")
DEFAULT_TIP = "none"
TIP_LABELS = {"to": "TikZ default (to)", "Stealth": "Stealth", "Latex": "Latex", "Triangle": "Triangle",
              "Kite": "Kite", "Circle": "Filled circle", "Bar": "Bar across the line", "none": "No tip (a line)"}


# What may wrap a shape; the editor writes \deckrevealfinal (shown on the last step) and \deckonly (hidden there).
REVEAL_MACROS = ("deckrevealfinal", "deckreveal", "visible", "deckonly")


# TikZ's dash patterns: (on, off) in pt, on None for a dot as long as the line is wide (\pgflinewidth).
DASHES = {"dashed": (3.0, 3.0), "densely dashed": (3.0, 2.0), "loosely dashed": (3.0, 6.0),
          "dotted": (None, 2.0), "densely dotted": (None, 1.0), "loosely dotted": (None, 4.0)}
DASH_LABELS = {None: "Solid", "dashed": "Dashed", "densely dashed": "Densely dashed", "loosely dashed": "Loosely dashed",
               "dotted": "Dotted", "densely dotted": "Densely dotted", "loosely dotted": "Loosely dotted"}


def dash_pattern(dash: str | None, width_pt: float) -> list[float] | None:
    """The dash pattern as Qt takes it (on, off in multiples of the line's width), None for a solid line."""
    if dash is None:
        return None
    on, off = DASHES[dash]
    width = max(width_pt, 0.4)
    return [(on if on is not None else width) / width, off / width]


@dataclass(frozen=True)
class Style:
    """What a shape changes against the picture's default: None keeps the default."""

    color: str | None = None
    thickness: str | None = None
    extra: tuple[str, ...] = ()     # other options as written ("dashed", "rounded corners"), kept in order
    fill: str | None = None         # the fill color (fill=...), None: not filled
    fill_opacity: float | None = None   # 0 to 1 (fill opacity=...), None: opaque
    rounded: float | None = None    # the corners' radius in mm (rounded corners=...), None: sharp
    dash: str | None = None         # one of DASHES ("dashed", "densely dotted", ...), None: solid

    def __post_init__(self) -> None:
        if self.dash is not None and self.dash not in DASHES:
            raise ValueError(f"unknown dash pattern {self.dash!r}")
        if self.thickness is not None and self.thickness not in THICKNESSES \
                and not LINE_WIDTH_RE.fullmatch(self.thickness):
            raise ValueError(f"unknown thickness {self.thickness!r}")
        if self.fill_opacity is not None and not 0 <= self.fill_opacity <= 1:
            raise ValueError(f"fill opacity must be 0 to 1: {self.fill_opacity!r}")
        if self.rounded is not None and self.rounded <= 0:
            raise ValueError(f"a corner radius must be positive: {self.rounded!r}")
        object.__setattr__(self, "extra", tuple(self.extra))


Range = tuple[int, "int | None"]     # reveal steps first..last, last None: to the slide's end


@dataclass(frozen=True)
class Reveal:
    """The reveal steps a shape shows on, as ranges in order: Reveal(2) is "from step 2 on", Reveal(((1, 2), (4, None)))
    "steps 1-2 and from 4 on". How it is written:

    - shown on the slide's last step: \\deckrevealfinal[1-2,4]{...} (beamer's \\only<1-2,4->, instructor version
      only; every other version shows the shape at once). \\deckreveal and \\visible<...> are read and kept.
    - hidden on the last step: \\deckonly<1-2>[instructor]{...}, so versions that show only the final page
      (during-course, after-course) leave the shape out (user, 2026-12-05).
    """

    ranges: int | tuple[Range, ...]
    macro: str = "deckrevealfinal"

    def __post_init__(self) -> None:
        ranges = ((self.ranges, None),) if isinstance(self.ranges, int) else tuple(tuple(r) for r in self.ranges)
        object.__setattr__(self, "ranges", ranges)
        if not ranges:
            raise ValueError("a reveal needs at least one step")
        previous = 0
        for first, last in ranges:
            if first < 1:
                raise ValueError("a reveal step counts from 1")
            if first <= previous or (last is not None and last < first):
                raise ValueError(f"reveal ranges out of order: {ranges!r}")
            previous = last if last is not None else math.inf
        if self.macro not in REVEAL_MACROS:
            raise ValueError(f"unknown reveal macro {self.macro!r}")
        if self.macro in ("deckrevealfinal", "deckreveal") and ranges[-1][1] is not None:
            raise ValueError(f"\\{self.macro} shows a shape up to the slide's end")

    @property
    def step(self) -> int:
        """The first step the shape shows on."""
        return self.ranges[0][0]

    @property
    def open_ended(self) -> bool:
        """Whether the shape shows to the slide's end (so on its last step)."""
        return self.ranges[-1][1] is None

    def shows(self, step: int) -> bool:
        return any(first <= step and (last is None or step <= last) for first, last in self.ranges)

    def spec(self) -> str:
        """The overlay specification: "1-2,4-"."""
        return ",".join(str(a) if b == a else f"{a}-" if b is None else f"{a}-{b}" for a, b in self.ranges)

    def highest(self) -> int:
        """The highest step the ranges name."""
        return max(b if b is not None else a for a, b in self.ranges)


def reveal_for(steps: set[int], last: int, keep: Reveal | None = None) -> Reveal | None:
    """The reveal of a shape shown on `steps` of a slide with `last` steps: None when that is every step. `keep`, the
    shape's reveal so far, keeps its \\deckreveal or \\visible while the new steps can still be written with it."""
    steps = {s for s in steps if s >= 1}
    if not steps:
        raise ValueError("a shape shows on at least one step")
    if steps >= set(range(1, last + 1)) and max(steps) <= last:
        return None
    runs: list[list[int]] = []
    for step in sorted(steps):
        if runs and step == runs[-1][1] + 1:
            runs[-1][1] = step
        else:
            runs.append([step, step])
    if max(steps) >= last:
        runs[-1][1] = None
        macro = keep.macro if keep is not None and keep.macro in ("deckreveal", "visible") else "deckrevealfinal"
        return Reveal(tuple((a, b) for a, b in runs), macro)
    return Reveal(tuple((a, b) for a, b in runs), "deckonly")


NO_SIDE_PINS = (None, None, None, None)

# LaTeX's font sizes for a shape's text: (command, menu label, pt at a 10 pt body size, for the preview).
TEXT_SIZES = (("tiny", "Tiny", 5.0), ("scriptsize", "Script size", 7.0), ("footnotesize", "Footnote size", 8.0),
              ("small", "Small", 9.0), ("normalsize", "Normal size", 10.0), ("large", "Large", 12.0),
              ("Large", "Larger", 14.4), ("LARGE", "Even larger", 17.28), ("huge", "Huge", 20.74),
              ("Huge", "Largest", 24.88))
TEXT_SIZE_NAMES = tuple(name for name, _, _ in TEXT_SIZES)
# Line spacings for a shape's text: (factor for \linespread, menu label); None is the font's own.
LINE_SPREADS = ((0.8, "Tight (0.8)"), (0.9, "Close (0.9)"), (1.2, "Loose (1.2)"), (1.5, "One and a half (1.5)"),
                (2.0, "Double (2)"))


def text_key(shape) -> tuple:
    """What a shape's text adds to its equality: the text and, while there is text, its color, size, wrapping and
    line spacing."""
    if not shape.text:
        return (None,)
    return shape.text, shape.text_color, shape.text_size, shape.text_wrap, shape.text_spread


OUTLINES = ("rectangle", "diamond", "triangle")


def turned(point: tuple[float, float], about: tuple[float, float], angle: float) -> tuple[float, float]:
    """The point (mm, y down) turned `angle` degrees about `about`, counterclockwise as seen, as TikZ's rotate turns
    it (the picture's y axis points down the page)."""
    if not angle:
        return point
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    dx, dy = point[0] - about[0], point[1] - about[1]
    return about[0] + dx * c + dy * s, about[1] - dx * s + dy * c


def turn_angle(angle: float) -> float:
    """An angle in degrees as the editor keeps it: in (-180, 180], to 0.1 degree."""
    angle = round(angle % 360, 1)
    return angle - 360 if angle > 180 else angle + 0.0


def _check_turn(shape) -> None:
    if not -180 < shape.rotate <= 180:
        raise ValueError(f"a rotation must be in (-180, 180]: {shape.rotate!r}")
    if shape.rotate and any(getattr(shape, "side_pins", ())):
        raise ValueError("a turned shape's sides cannot be pinned")


@dataclass(frozen=True)
class Rect:
    """A rectangle between corners (x1, y1) and (x2, y2). `side_pins` (left, top, right, bottom) pins a side to a
    node: x1, y1, x2, y2 are then the left, top, right and bottom sides, and a pinned one is only where the editor
    last showed it (not compared, not written). `outline` "diamond" or "triangle" draws that shape in the box instead
    (corners in the middles of its sides; a triangle's point at the top middle), as a closed path of its corners; such
    a shape has no pinned sides. `rotate` turns it about its center (degrees, counterclockwise as seen; TikZ's
    rotate around), its text with it; a turned shape has no pinned sides either."""

    x1: float
    y1: float
    x2: float
    y2: float
    style: Style = field(default_factory=Style)
    reveal: Reveal | None = None
    line: str | None = field(default=None, compare=False)    # as read; written back while it still reads as this
    side_pins: tuple = NO_SIDE_PINS
    text: str | None = None       # the text in the middle of the shape, as LaTeX (lines joined by \\\\ in TeX)
    text_color: str | None = None  # the text's color (text=...), None: the outline's
    text_size: str | None = None   # one of TEXT_SIZES (font=\\small), None: the slide's size
    text_wrap: bool = True         # wrap at the shape's width (text width=...), else only at line breaks
    text_spread: float | None = None  # line spacing (\linespread{1.5}), None: the font's own
    name: str | None = None       # set while another shape's end is pinned to one of its points: "tds1"
    outline: str = "rectangle"    # one of OUTLINES
    rotate: float = 0.0           # degrees about the center, counterclockwise as seen
    illustration: str | None = None  # the described picture it belongs to (tikzillustration's id), None: none

    def __post_init__(self) -> None:
        if self.outline not in OUTLINES:
            raise ValueError(f"unknown outline {self.outline!r}")
        if self.outline != "rectangle" and any(self.side_pins):
            raise ValueError("only a rectangle's sides can be pinned")
        _check_turn(self)

    def _sides(self) -> tuple[float, float, float, float]:
        return self.x1, self.y1, self.x2, self.y2

    def _key(self) -> tuple:
        free = tuple(None if pin is not None else value for value, pin in zip(self._sides(), self.side_pins))
        return (free, self.style, self.reveal, self.side_pins, self.name, self.outline, self.rotate, self.illustration,
                *text_key(self))

    @property
    def corners(self) -> list[tuple[float, float]] | None:
        """A diamond's or triangle's corners (mm), clockwise from the top; None for a rectangle."""
        left, top, right, bottom = self.box
        mx, my = (left + right) / 2, (top + bottom) / 2
        if self.outline == "diamond":
            return [(mx, top), (right, my), (mx, bottom), (left, my)]
        if self.outline == "triangle":
            return [(mx, top), (right, bottom), (left, bottom)]
        return None

    def __eq__(self, other) -> bool:
        """Equal when written alike: a pinned side's place does not count, a free side's does."""
        if type(other) is not type(self):
            return NotImplemented
        return self._key() == other._key()

    def __hash__(self) -> int:
        return hash((self.style, self.reveal, self.side_pins, self.name))

    @property
    def box(self) -> tuple[float, float, float, float]:
        """(left, top, right, bottom)."""
        return min(self.x1, self.x2), min(self.y1, self.y2), max(self.x1, self.x2), max(self.y1, self.y2)


@dataclass(frozen=True)
class Ellipse:
    """An ellipse around (cx, cy). `side_pins` (left, top, right, bottom) pins a side of its box to a node; a pinned
    side is only where the editor last showed it (not compared, not written). `rotate` turns it about its center, as
    a Rect's does."""

    cx: float
    cy: float
    rx: float
    ry: float
    style: Style = field(default_factory=Style)
    reveal: Reveal | None = None
    line: str | None = field(default=None, compare=False)    # as read; written back while it still reads as this
    side_pins: tuple = NO_SIDE_PINS
    text: str | None = None       # the text in the middle of the shape, as LaTeX (lines joined by \\\\ in TeX)
    text_color: str | None = None  # the text's color (text=...), None: the outline's
    text_size: str | None = None   # one of TEXT_SIZES (font=\\small), None: the slide's size
    text_wrap: bool = True         # wrap at the shape's width (text width=...), else only at line breaks
    text_spread: float | None = None  # line spacing (\linespread{1.5}), None: the font's own
    name: str | None = None       # set while another shape's end is pinned to one of its points: "tds1"
    rotate: float = 0.0           # degrees about the center, counterclockwise as seen
    illustration: str | None = None  # the described picture it belongs to (tikzillustration's id), None: none

    def __post_init__(self) -> None:
        _check_turn(self)

    def _sides(self) -> tuple[float, float, float, float]:
        return self.box

    def _key(self) -> tuple:
        free = tuple(None if pin is not None else value for value, pin in zip(self._sides(), self.side_pins))
        return free, self.style, self.reveal, self.side_pins, self.name, self.rotate, self.illustration, *text_key(self)

    def __eq__(self, other) -> bool:
        """Equal when written alike: a pinned side's place does not count, a free side's does."""
        if type(other) is not type(self):
            return NotImplemented
        return self._key() == other._key()

    def __hash__(self) -> int:
        return hash((self.style, self.reveal, self.side_pins, self.name))

    @property
    def box(self) -> tuple[float, float, float, float]:
        return self.cx - self.rx, self.cy - self.ry, self.cx + self.rx, self.cy + self.ry


# Where a line's label sits, turned to the line's slope (TikZ's "sloped", never upside down): above the line, below
# it, or on the line, over a patch of the slide's background ("fill=c_canvas").
LABEL_SIDES = ("above", "below", "on")
LABEL_SIDE_LABELS = {"above": "Above the line", "below": "Below the line", "on": "On the line"}


# Where on a named node an arrow end may sit: TikZ's compass anchors and "center". An end pinned to a node with no
# anchor ("(tdw1)") meets the node's border, as TikZ draws it.
ANCHORS = ("north", "south", "east", "west", "north east", "north west", "south east", "south west", "center")
NAME_RE = re.compile(r"[A-Za-z][\w-]*\Z")


@dataclass(frozen=True)
class Pin:
    """An arrow end pinned to a named node: a word the plugin wrapped in \\SMTikzword{name}{...}, or any node the
    author named. It follows the word when the text reflows."""

    name: str
    anchor: str | None = None

    def __post_init__(self) -> None:
        if not NAME_RE.match(self.name):
            raise ValueError(f"not a node name the editor writes: {self.name!r}")
        if self.anchor is not None and self.anchor not in ANCHORS:
            raise ValueError(f"unknown anchor {self.anchor!r}")

    def ref(self) -> str:
        """The end as TikZ writes it: "(tdw1.south)", "(tdw1)"."""
        return f"({self.inner()})"

    def inner(self) -> str:
        """The node without parentheses, as in "(tdw1.east |- 0,30)": "tdw1.east", "tdw1"."""
        return f"{self.name}.{self.anchor}" if self.anchor else self.name


SPOT_NAME_RE = re.compile(r"tds\d+\Z")
SPOT_CODES = ("a", "m", "b")


@dataclass(frozen=True)
class Spot:
    """A line's or block arrow's end pinned to a point of another shape: the shape named `name` ("tds1") writes its
    two points as the coordinates (tds1-a) and (tds1-b) (a box's first and second corner, a line's start and end),
    and the point takes its x from `x` and its y from `y`: "a", "b", or "m" halfway between them. A box has nine
    such points (corners, middles of the sides, center), a line or block arrow three (its ends and its middle)."""

    name: str
    x: str
    y: str

    def __post_init__(self) -> None:
        if not SPOT_NAME_RE.match(self.name) or self.x not in SPOT_CODES or self.y not in SPOT_CODES:
            raise ValueError(f"not a shape point: {self!r}")

    def ref(self) -> str:
        """As TikZ writes it: "(tds1-a)", "(tds1-a |- tds1-b)" (x of a, y of b), "($(tds1-a)!0.5!(tds1-b |- tds1-a)$)"
        (the middle of the side through a)."""
        if "m" not in (self.x, self.y):
            return f"({self._point(self.x, self.y)})"
        first = self._point(*("a" if c == "m" else c for c in (self.x, self.y)))
        second = self._point(*("b" if c == "m" else c for c in (self.x, self.y)))
        return f"($({first})!0.5!({second})$)"

    def _point(self, x: str, y: str) -> str:
        return f"{self.name}-{x}" if x == y else f"{self.name}-{x} |- {self.name}-{y}"

    def point(self, a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
        """The point (mm), given the shape's points a and b."""
        def pick(code: str, k: int) -> float:
            return a[k] if code == "a" else b[k] if code == "b" else (a[k] + b[k]) / 2
        return pick(self.x, 0), pick(self.y, 1)


@dataclass(frozen=True)
class Kink:
    """A point where a line bends (a polyline's interior point), at (x, y) mm. `x_end` 1 or 2 ties x to the x of the
    line's start or end (that end must be pinned), `y_end` likewise for y: written with TikZ's let path
    ("let \\p1 = (tdw1.south) in (\\p1) -- (\\x1,60) -- (80,60)"), so a right angle survives the pinned end moving
    with its word. A tied coordinate is only where the editor last showed it (not compared, not written)."""

    x: float
    y: float
    x_end: int | None = None
    y_end: int | None = None

    def __post_init__(self) -> None:
        if self.x_end not in (None, 1, 2) or self.y_end not in (None, 1, 2):
            raise ValueError(f"a kink follows the start (1) or the end (2): {self!r}")

    def key(self) -> tuple:
        return (None if self.x_end else self.x, self.x_end, None if self.y_end else self.y, self.y_end)

    @property
    def tied(self) -> bool:
        return bool(self.x_end or self.y_end)


@dataclass(frozen=True)
class Arrow:
    """A line from (x1, y1) to (x2, y2), through its `kinks` if it has any (a polyline, written "(x1,y1) -- (kx,ky) --
    (x2,y2)"; a line is bent or kinked, never both). An end with a pin (`pin1` at the start, `pin2` at the end) is
    written as the node, and its coordinates are only where the editor last showed it (not compared, not written)."""

    x1: float = field(compare=False)
    y1: float = field(compare=False)
    x2: float = field(compare=False)
    y2: float = field(compare=False)
    style: Style = field(default_factory=Style)
    reveal: Reveal | None = None
    line: str | None = field(default=None, compare=False)    # as read; written back while it still reads as this
    start: str = DEFAULT_TIP    # the tip at (x1, y1), one of TIPS
    end: str = DEFAULT_TIP      # the tip at (x2, y2)
    pin1: "Pin | Spot | None" = None     # the start pinned to a node or to a point of another shape
    pin2: "Pin | Spot | None" = None     # the end pinned to a node or to a point of another shape
    name: str | None = None       # set while another shape's end is pinned to one of its points: "tds1"
    bend: float = 0.0             # degrees, TikZ's "bend left" (positive) or "bend right" (negative); 0: straight
    looseness: float = 1.0        # TikZ's looseness of the bend (above 1 bulges further than a 90 degree bend)
    text: str | None = None       # a label halfway along the line, as LaTeX (lines joined by \\\\ in TeX)
    text_color: str | None = None  # the label's color (text=...), None: the line's
    text_size: str | None = None   # one of TEXT_SIZES (font=\\small), None: the slide's size
    text_wrap: bool = False        # a label never wraps: it breaks only at its line breaks (kept for the text dialog)
    text_spread: float | None = None  # line spacing (\linespread{1.5}), None: the font's own
    label: str = "above"          # where the label sits: one of LABEL_SIDES
    illustration: str | None = None  # the described picture it belongs to (tikzillustration's id), None: none
    kinks: tuple[Kink, ...] = ()  # the points between its ends where it bends, in order from the start
    label_segment: int = 0        # the segment (0: the first) a kinked line's label sits on, halfway along it
    gap: float | None = None      # mm left free at a pinned end (TikZ's shorten); None: not chosen yet, written as none

    def __post_init__(self) -> None:
        if self.gap is not None and self.gap < 0:
            raise ValueError(f"a gap cannot be negative: {self.gap!r}")
        for tip in (self.start, self.end):
            if tip not in TIPS:
                raise ValueError(f"unknown arrow tip {tip!r}")
        if self.label not in LABEL_SIDES:
            raise ValueError(f"unknown label side {self.label!r}")
        if not -180 < self.bend < 180:
            raise ValueError(f"a bend is between -180 and 180 degrees: {self.bend!r}")
        if self.looseness <= 0:
            raise ValueError(f"a looseness must be positive: {self.looseness!r}")
        if self.kinks and self.bend:
            raise ValueError("a line is bent or kinked, not both")
        # A kink follows only an end that is pinned, and sits where that end is.
        kinks = tuple(self._followed(k) for k in self.kinks)
        object.__setattr__(self, "kinks", kinks)
        object.__setattr__(self, "label_segment", max(0, min(self.label_segment, len(kinks))))

    def _followed(self, kink: Kink) -> Kink:
        ends = {1: (self.pin1, self.x1, self.y1), 2: (self.pin2, self.x2, self.y2)}
        x_end = kink.x_end if kink.x_end and ends[kink.x_end][0] is not None else None
        y_end = kink.y_end if kink.y_end and ends[kink.y_end][0] is not None else None
        x = ends[x_end][1] if x_end else kink.x
        y = ends[y_end][2] if y_end else kink.y
        return kink if (x, y, x_end, y_end) == (kink.x, kink.y, kink.x_end, kink.y_end) else Kink(x, y, x_end, y_end)

    def __eq__(self, other) -> bool:
        """Equal when written alike: a pinned end's coordinates do not count, a free end's do."""
        if not isinstance(other, Arrow):
            return NotImplemented
        free = [(p is None, c) for p, c in ((self.pin1, (self.x1, self.y1)), (self.pin2, (self.x2, self.y2)))]
        other_free = [(p is None, c) for p, c in ((other.pin1, (other.x1, other.y1)),
                                                  (other.pin2, (other.x2, other.y2)))]
        mine = [c if is_free else None for is_free, c in free]
        theirs = [c if is_free else None for is_free, c in other_free]
        return mine == theirs and self._key() == other._key()

    def _key(self) -> tuple:
        bend = (self.bend, self.looseness) if self.bend else (0.0, 1.0)
        label = (self.label, self.label_segment) if self.text else ()
        return (self.style, self.reveal, self.start, self.end, self.pin1, self.pin2, self.name, bend, self.illustration,
                tuple(k.key() for k in self.kinks), self.gaps, *text_key(self), *label)

    @property
    def gaps(self) -> tuple[float, float]:
        """The gap (mm) TikZ leaves at the start and at the end: the line's gap at a pinned end, none at a free one."""
        gap = self.gap or 0.0
        return (gap if self.pin1 is not None else 0.0), (gap if self.pin2 is not None else 0.0)

    def drawn(self) -> tuple[list[tuple[float, float]], tuple | None]:
        """(the corner points, the control points or None) of the line as TikZ draws it, shortened by its gaps: the
        first and last segment (or the curve) start and end that far along it, never past its middle."""
        start, end = self.gaps
        controls = self.controls
        if controls is not None:
            p0, (p1, p2), p3 = (self.x1, self.y1), controls, (self.x2, self.y2)
            if not (start or end):
                return [p0, p3], controls
            lengths = [0.0]
            samples = [cubic_point(p0, p1, p2, p3, k / 200) for k in range(201)]
            for a, b in zip(samples, samples[1:]):
                lengths.append(lengths[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
            total = lengths[-1]

            def at(length: float) -> float:
                length = max(0.0, min(total / 2, length))
                k = next((i for i, v in enumerate(lengths) if v >= length), 200)
                return k / 200
            t0, t1 = at(start), 1 - at(end)
            return _sub_cubic(p0, p1, p2, p3, t0, t1)
        original = self.points
        points = list(original)
        if start:
            points[0] = _toward(original[0], original[1:], start)
        if end:
            points[-1] = _toward(original[-1], original[-2::-1], end)
        return points, None

    def __hash__(self) -> int:
        return hash(self._key())

    @property
    def pins(self) -> tuple["Pin | None", "Pin | None"]:
        return self.pin1, self.pin2

    @property
    def controls(self) -> tuple[tuple[float, float], tuple[float, float]] | None:
        """The control points (mm) of the cubic curve TikZ draws for a bent line (`to[bend left=30]`), None for a
        straight one. TikZ leaves the start `bend` degrees left of the line's direction and comes into the end as
        much from the same side, its control points looseness * 0.3915 of the line's length from the ends."""
        if not self.bend or self.kinks:
            return None
        dx, dy = self.x2 - self.x1, self.y2 - self.y1
        length = math.hypot(dx, dy)
        if not length:
            return None
        ux, uy = dx / length, dy / length
        nx, ny = uy, -ux                                    # the left side (y grows downwards)
        k = BEND_DISTANCE * self.looseness * length
        c, s = math.cos(math.radians(self.bend)), math.sin(math.radians(self.bend))
        return ((self.x1 + k * (c * ux + s * nx), self.y1 + k * (c * uy + s * ny)),
                (self.x2 + k * (-c * ux + s * nx), self.y2 + k * (-c * uy + s * ny)))

    @property
    def points(self) -> list[tuple[float, float]]:
        """The line's corner points (mm): its start, its kinks, its end."""
        return [(self.x1, self.y1), *((k.x, k.y) for k in self.kinks), (self.x2, self.y2)]

    def longest_segment(self) -> int:
        """The index of the longest segment (the first of equals), 0 for a line without kinks."""
        points = self.points
        lengths = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:])]
        return lengths.index(max(lengths))

    @property
    def label_ends(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """The two points (mm) the label's segment runs between: the label is sloped to it and halfway along it."""
        points = self.points
        return points[self.label_segment], points[self.label_segment + 1]

    def curve(self, segments: int = 48) -> list[tuple[float, float]]:
        """Points (mm) along the line as TikZ draws it: its corner points when straight or kinked, else `segments` + 1
        points."""
        controls = self.controls
        if controls is None:
            return self.points
        return [cubic_point((self.x1, self.y1), *controls, (self.x2, self.y2), k / segments)
                for k in range(segments + 1)]

    @property
    def middle(self) -> tuple[float, float]:
        """The point halfway along the line (mm): on a bent line, the top of its bulge; on a kinked one, halfway along
        the segment its label sits on."""
        controls = self.controls
        if controls is None:
            (ax, ay), (bx, by) = self.label_ends
            return (ax + bx) / 2, (ay + by) / 2
        return cubic_point((self.x1, self.y1), *controls, (self.x2, self.y2), 0.5)

    @property
    def box(self) -> tuple[float, float, float, float]:
        xs, ys = zip(*self.curve())
        return min(xs), min(ys), max(xs), max(ys)


BEND_DISTANCE = 0.3915      # TikZ's control point distance for out/in (bend) curves, per unit of length, looseness 1


def _toward(point: tuple[float, float], others: list[tuple[float, float]], by: float) -> tuple[float, float]:
    """`point` moved `by` mm towards the first of `others` it is not on, at most half way there."""
    target = next((p for p in others if p != point), None)
    if target is None:
        return point
    dx, dy = target[0] - point[0], target[1] - point[1]
    length = math.hypot(dx, dy)
    by = min(by, length / 2)
    return point[0] + dx / length * by, point[1] + dy / length * by


def _sub_cubic(p0, p1, p2, p3, t0: float, t1: float):
    """([start, end], (control 1, control 2)) of the part of the cubic curve between t0 and t1."""
    def split(a, b, c, d, t):         # the part from t to 1 (de Casteljau)
        lerp = lambda p, q: (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)     # noqa: E731
        ab, bc, cd = lerp(a, b), lerp(b, c), lerp(c, d)
        abc, bcd = lerp(ab, bc), lerp(bc, cd)
        return lerp(abc, bcd), bcd, cd, d
    a, b, c, d = split(p0, p1, p2, p3, t0)
    u = (t1 - t0) / (1 - t0) if t0 < 1 else 1.0
    # The part from 0 to u of the remaining curve: split the reversed curve at 1 - u.
    d2, c2, b2, a2 = split(d, c, b, a, 1 - u)
    return [a2, d2], (b2, c2)


def cubic_point(p0, p1, p2, p3, t: float) -> tuple[float, float]:
    """The point at `t` (0 to 1) of the cubic Bezier curve p0 .. p1 and p2 .. p3."""
    u = 1 - t
    a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
    return (a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1])


def _free_ends(shape) -> list:
    """The coordinates of a line's or block arrow's ends that are not pinned (None for a pinned one)."""
    return [None if pin is not None else at
            for pin, at in ((shape.pin1, (shape.x1, shape.y1)), (shape.pin2, (shape.x2, shape.y2)))]


def _block_key(shape) -> tuple:
    return (shape.shaft, shape.head, shape.head_length, shape.style, shape.reveal, shape.pin1, shape.pin2, shape.name,
            shape.illustration, shape.gaps, *text_key(shape))


@dataclass(frozen=True)
class BlockArrow:
    """A broad arrow drawn as one outline that can be filled: a shaft `shaft` mm wide from (x1, y1) and a head
    `head` mm wide and `head_length` mm long whose point is (x2, y2). Written as a closed path of its seven corners;
    with an end pinned to a node (`pin1` the tail, `pin2` the point) as a "let" path that works them out from the
    ends, whose pinned coordinates are only where the editor last showed them (not compared, not written). With a
    `gap` a pinned end stops that many mm short of its node, on the way to the other end."""

    x1: float = field(compare=False)
    y1: float = field(compare=False)
    x2: float = field(compare=False)
    y2: float = field(compare=False)
    shaft: float = 8.0
    head: float = 16.0
    head_length: float = 8.0
    style: Style = field(default_factory=Style)
    reveal: Reveal | None = None
    line: str | None = field(default=None, compare=False)    # as read; written back while it still reads as this
    pin1: "Pin | Spot | None" = None     # the tail pinned to a node or to a point of another shape
    pin2: "Pin | Spot | None" = None     # the point pinned to a node or to a point of another shape
    text: str | None = None       # the text in the middle of the shape, as LaTeX (lines joined by \\\\ in TeX)
    text_color: str | None = None  # the text's color (text=...), None: the outline's
    text_size: str | None = None   # one of TEXT_SIZES (font=\\small), None: the slide's size
    text_wrap: bool = True         # wrap at the shape's width (text width=...), else only at line breaks
    text_spread: float | None = None  # line spacing (\linespread{1.5}), None: the font's own
    name: str | None = None       # set while another shape's end is pinned to one of its points: "tds1"
    illustration: str | None = None  # the described picture it belongs to (tikzillustration's id), None: none
    gap: float | None = None      # mm left free at a pinned end; None: not chosen yet, written as none

    def __post_init__(self) -> None:
        if self.gap is not None and self.gap < 0:
            raise ValueError(f"a gap cannot be negative: {self.gap!r}")

    def __eq__(self, other) -> bool:
        """Equal when written alike: a pinned end's coordinates do not count, a free end's do."""
        if not isinstance(other, BlockArrow):
            return NotImplemented
        return _free_ends(self) == _free_ends(other) and _block_key(self) == _block_key(other)

    def __hash__(self) -> int:
        return hash(_block_key(self))

    @property
    def pins(self) -> tuple["Pin | None", "Pin | None"]:
        return self.pin1, self.pin2

    @property
    def gaps(self) -> tuple[float, float]:
        """The gap (mm) at the tail and at the point: the arrow's gap at a pinned end, none at a free one."""
        gap = self.gap or 0.0
        return (gap if self.pin1 is not None else 0.0), (gap if self.pin2 is not None else 0.0)

    @property
    def ends(self) -> tuple[float, float, float, float]:
        """(x1, y1, x2, y2) of the arrow as drawn, its gaps taken off."""
        (start, end), dx, dy = self.gaps, self.x2 - self.x1, self.y2 - self.y1
        length = math.hypot(dx, dy)
        if not length or not (start or end):
            return self.x1, self.y1, self.x2, self.y2
        ux, uy = dx / length, dy / length
        return self.x1 + ux * start, self.y1 + uy * start, self.x2 - ux * end, self.y2 - uy * end

    @property
    def corners(self) -> list[tuple[float, float]]:
        """The outline's seven corners (mm): from the shaft's end on the left of the direction of travel, round by
        the head's point, back to the shaft's end on the right. A head longer than the arrow takes all of it."""
        x1, y1, x2, y2 = self.ends
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        ux, uy = (dx / length, dy / length) if length else (1.0, 0.0)
        nx, ny = uy, -ux                                    # the left side (y grows downwards)
        neck = max(0.0, length - self.head_length)
        bx, by = x1 + ux * neck, y1 + uy * neck   # where shaft meets head
        s, h = self.shaft / 2, self.head / 2
        return [(x1 + nx * s, y1 + ny * s), (bx + nx * s, by + ny * s), (bx + nx * h, by + ny * h),
                (x2, y2), (bx - nx * h, by - ny * h), (bx - nx * s, by - ny * s),
                (x1 - nx * s, y1 - ny * s)]

    @property
    def box(self) -> tuple[float, float, float, float]:
        xs, ys = zip(*self.corners)
        return min(xs), min(ys), max(xs), max(ys)


def outline_from(points: list[tuple[float, float]], tolerance: float = 0.01):
    """(left, top, right, bottom, outline) of the diamond or triangle with these corners (clockwise from the top, as
    Rect.corners has them), None when they are not one (within `tolerance` mm)."""
    if len(points) not in (3, 4):
        return None
    xs, ys = [x for x, _ in points], [y for _, y in points]
    box = (min(xs), min(ys), max(xs), max(ys))
    if box[2] - box[0] < tolerance or box[3] - box[1] < tolerance:
        return None
    outline = "diamond" if len(points) == 4 else "triangle"
    corners = Rect(*box, outline=outline).corners
    if any(math.hypot(px - cx, py - cy) > tolerance for (px, py), (cx, cy) in zip(points, corners)):
        return None
    return (*box, outline)


def block_arrow_from(points: list[tuple[float, float]], tolerance: float = 0.01):
    """(x1, y1, x2, y2, shaft, head, head_length) of the block arrow with these seven corners, None when they are not
    one (within `tolerance` mm)."""
    if len(points) != 7:
        return None
    (ax, ay), (gx, gy) = points[0], points[6]
    x1, y1 = (ax + gx) / 2, (ay + gy) / 2
    x2, y2 = points[3]
    neck = ((points[2][0] + points[4][0]) / 2, (points[2][1] + points[4][1]) / 2)
    shaft = math.hypot(ax - gx, ay - gy)
    head = math.hypot(points[2][0] - points[4][0], points[2][1] - points[4][1])
    head_length = math.hypot(x2 - neck[0], y2 - neck[1])
    if math.hypot(x2 - x1, y2 - y1) < tolerance or shaft < tolerance or head < tolerance:
        return None
    # The corners are written to 0.001 mm: the sizes they give back are rounded to that.
    x1, y1, x2, y2, shaft, head, head_length = (round(v, 3) for v in (x1, y1, x2, y2, shaft, head, head_length))
    candidate = BlockArrow(x1, y1, x2, y2, shaft, head, head_length)
    if any(math.hypot(px - cx, py - cy) > tolerance for (px, py), (cx, cy) in zip(points, candidate.corners)):
        return None
    return x1, y1, x2, y2, shaft, head, head_length


@dataclass(frozen=True)
class Unknown:
    """A line of the block the reader does not understand (a \\node, a comment, a shape written another way):
    written back unchanged and in place."""

    text: str
    illustration: str | None = None  # the described picture it belongs to (tikzillustration's id), None: none


@dataclass(frozen=True)
class TextNote:
    """Text on its own, centered on (x, y): written as "\\node[align=center] at (x,y) {Text};". Its color is the
    style's (the color menu's, like a line's); it breaks only at its line breaks. `rotate` turns it about its point
    (rotate=..., degrees, counterclockwise as seen). Named (a line pinned to it), the node is named too and its
    corners are its points: "\\node[align=center] (tds1) at (x,y) {Text} (tds1.north west) coordinate (tds1-a)
    (tds1.south east) coordinate (tds1-b);", so a pinned line meets the text where TikZ sets it."""

    x: float
    y: float
    text: str
    style: Style = field(default_factory=Style)     # only the color is written
    reveal: Reveal | None = None
    line: str | None = field(default=None, compare=False)    # as read; written back while it still reads as this
    text_size: str | None = None   # one of TEXT_SIZES (font=\small), None: the slide's size
    text_spread: float | None = None  # line spacing (\linespread{1.5}), None: the font's own
    rotate: float = 0.0           # degrees about its point, counterclockwise as seen
    illustration: str | None = None  # the described picture it belongs to (tikzillustration's id), None: none
    name: str | None = None       # "tds1" when a line is pinned to one of its points (model.Spot), else None

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise ValueError("a text note needs text")
        if self.name is not None and not SPOT_NAME_RE.match(self.name):
            raise ValueError(f"not a shape name: {self.name!r}")
        _check_turn(self)

    @property
    def text_color(self) -> str | None:
        """The text's color: the style's (the text menus read it as for other shapes)."""
        return self.style.color

    text_wrap = False               # it breaks only at its line breaks

    @property
    def box(self) -> tuple[float, float, float, float]:
        """About where its node lies (mm), for picking it and for the points lines pin to: 0.53 em per character, an em
        for the first line and 1.2 em for each further one, at its size, with TikZ's inner sep (a third of an em) all
        round (measured against LuaLaTeX: within about a millimeter for Fira Sans)."""
        size = next((pt for name, _, pt in TEXT_SIZES if name == self.text_size), 10.0)
        em = size * 25.4 / 72
        lines = [line.strip() for line in self.text.split("\\\\")]
        pad = 2 * em / 3
        width = max(2.0, max(len(line) for line in lines) * 0.53 * em) + pad
        height = (em + (len(lines) - 1) * 1.2 * em) * (self.text_spread or 1.0) + pad
        return self.x - width / 2, self.y - height / 2, self.x + width / 2, self.y + height / 2


Shape = Union[Rect, Ellipse, Arrow, BlockArrow, TextNote]
Item = Union[Rect, Ellipse, Arrow, BlockArrow, TextNote, Unknown]
SHAPES = (Rect, Ellipse, Arrow, BlockArrow, TextNote)
FILLED = (Rect, Ellipse, BlockArrow)        # the shapes that can be filled
ROUNDED = (Rect, BlockArrow)                # the shapes that can have rounded corners


def is_shape(item: Item) -> bool:
    return isinstance(item, SHAPES)


@dataclass(frozen=True)
class Drawing:
    """The block's items in order, and the custom colors it defines (name -> RRGGBB)."""

    items: tuple[Item, ...] = ()
    colors: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "items", tuple(self.items))
        object.__setattr__(self, "colors", tuple(self.colors))

    @property
    def shapes(self) -> list[tuple[int, Shape]]:
        """(index in items, shape) of every shape, in order."""
        return [(i, item) for i, item in enumerate(self.items) if is_shape(item)]

    def with_item(self, index: int, item: Item) -> "Drawing":
        items = list(self.items)
        items[index] = item
        return replace(self, items=tuple(items))

    def adding(self, item: Item) -> "Drawing":
        return replace(self, items=self.items + (item,))

    def without(self, index: int) -> "Drawing":
        return replace(self, items=self.items[:index] + self.items[index + 1:])

    def restacked(self, index: int, where: str) -> tuple["Drawing", int]:
        """The drawing with the shape at `index` moved in the drawing order, and its new index. Later shapes are drawn
        on top. `where`: "forward" (above the next shape), "backward" (below the previous one), "front" (above all),
        "back" (below all). The other lines (comments, nodes the editor does not read) keep their places; the shapes
        trade the places they had."""
        slots = [i for i, item in enumerate(self.items) if is_shape(item)]
        if index not in slots:
            raise ValueError(f"item {index} is not a shape")
        order = [self.items[i] for i in slots]
        k = slots.index(index)
        target = {"forward": min(k + 1, len(order) - 1), "backward": max(k - 1, 0), "front": len(order) - 1,
                  "back": 0}[where]
        order.insert(target, order.pop(k))
        items = list(self.items)
        for slot, shape in zip(slots, order):
            items[slot] = shape
        return replace(self, items=tuple(items)), slots[target]

    def visible_at(self, step: int | None) -> list[tuple[int, Shape]]:
        """The shapes the page shows at reveal step `step` (None: every shape, the whole slide)."""
        return [(i, s) for i, s in self.shapes if step is None or s.reveal is None or s.reveal.shows(step)]
