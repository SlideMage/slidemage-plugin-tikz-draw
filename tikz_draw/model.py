# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""A drawing as data: its shapes and the lines it keeps as they are. Pure Python, no Qt.

Coordinates are millimetres from the page's top-left corner, y downwards, as the TikZ block writes them
(x=1mm, y=-1mm, shift to the page's north-west corner). A shape's style is only what differs from the picture's
default (c_custom_red, thick, no fill); options the editor does not set are kept verbatim in `extra`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Union

DEFAULT_COLOR = "c_custom_red"
DEFAULT_THICKNESS = "thick"
# TikZ's named line widths and their widths in pt; the menu offers MENU_THICKNESSES, any number as "line width=Npt".
WIDTH_PT = {"ultra thin": 0.1, "very thin": 0.2, "thin": 0.4, "semithick": 0.6, "thick": 0.8, "very thick": 1.2,
            "ultra thick": 1.6}
THICKNESSES = tuple(WIDTH_PT)
MENU_THICKNESSES = ("thin", "thick", "very thick", "ultra thick")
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
REVEAL_MACROS = ("deckrevealfinal", "deckreveal", "visible")    # what may wrap a shape; the editor writes the first


@dataclass(frozen=True)
class Style:
    """What a shape changes against the picture's default: None keeps the default."""

    color: str | None = None
    thickness: str | None = None
    extra: tuple[str, ...] = ()     # other options as written ("dashed", "fill=blue!10"), kept in order

    def __post_init__(self) -> None:
        if self.thickness is not None and self.thickness not in THICKNESSES \
                and not LINE_WIDTH_RE.fullmatch(self.thickness):
            raise ValueError(f"unknown thickness {self.thickness!r}")
        object.__setattr__(self, "extra", tuple(self.extra))


@dataclass(frozen=True)
class Reveal:
    """A shape that appears at a reveal step: \\deckrevealfinal[step]{...} (or \\deckreveal, \\visible<step->)."""

    step: int
    macro: str = "deckrevealfinal"

    def __post_init__(self) -> None:
        if self.step < 1:
            raise ValueError("a reveal step counts from 1")
        if self.macro not in REVEAL_MACROS:
            raise ValueError(f"unknown reveal macro {self.macro!r}")


@dataclass(frozen=True)
class Rect:
    x1: float
    y1: float
    x2: float
    y2: float
    style: Style = field(default_factory=Style)
    reveal: Reveal | None = None
    line: str | None = field(default=None, compare=False)    # as read; written back while it still reads as this

    @property
    def box(self) -> tuple[float, float, float, float]:
        """(left, top, right, bottom)."""
        return min(self.x1, self.x2), min(self.y1, self.y2), max(self.x1, self.x2), max(self.y1, self.y2)


@dataclass(frozen=True)
class Ellipse:
    cx: float
    cy: float
    rx: float
    ry: float
    style: Style = field(default_factory=Style)
    reveal: Reveal | None = None
    line: str | None = field(default=None, compare=False)    # as read; written back while it still reads as this

    @property
    def box(self) -> tuple[float, float, float, float]:
        return self.cx - self.rx, self.cy - self.ry, self.cx + self.rx, self.cy + self.ry


@dataclass(frozen=True)
class Arrow:
    x1: float
    y1: float
    x2: float
    y2: float
    style: Style = field(default_factory=Style)
    reveal: Reveal | None = None
    line: str | None = field(default=None, compare=False)    # as read; written back while it still reads as this

    @property
    def box(self) -> tuple[float, float, float, float]:
        return min(self.x1, self.x2), min(self.y1, self.y2), max(self.x1, self.x2), max(self.y1, self.y2)


@dataclass(frozen=True)
class Unknown:
    """A line of the block the reader does not understand (a \\node, a comment, a shape written another way):
    written back unchanged and in place."""

    text: str


Shape = Union[Rect, Ellipse, Arrow]
Item = Union[Rect, Ellipse, Arrow, Unknown]


def is_shape(item: Item) -> bool:
    return isinstance(item, (Rect, Ellipse, Arrow))


@dataclass(frozen=True)
class Drawing:
    """The block's items in order, and the custom colours it defines (name -> RRGGBB)."""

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

    def visible_at(self, step: int | None) -> list[tuple[int, Shape]]:
        """The shapes the page shows at reveal step `step` (None: every shape, the whole slide)."""
        return [(i, s) for i, s in self.shapes if step is None or s.reveal is None or s.reveal.step <= step]
