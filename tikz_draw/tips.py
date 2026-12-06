# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The arrow tips as TikZ draws them, for the overlay's ghosts. Pure Python, no Qt.

A tip is given in points, in its own frame: the line runs along the x axis towards the tip, whose front point lies
at the origin, so the tip lies at x <= 0. The sizes are TikZ's defaults for a line `width` points wide:

- to (TikZ's "->", with arrows.meta loaded its Computer Modern Rightarrow): a stroked hook, length 1.6pt + 2.2 w,
  width 2.096774 of the length, drawn w wide with round caps and joins, its point half a line width behind the end.
- Stealth, Latex: arrows.meta, length 3pt + 4.5 w, width 0.75 of the length; Stealth's inset 0.325 of the length.
- Triangle: arrows.meta's Stealth[inset=0, angle=60:2.7pt +3.6], equilateral with sides 2.7pt + 3.6 w.
- Kite: length 3.6pt + 5.4 w, width 0.5 and inset 0.25 of the length.
- Circle: a filled disc 2.39365pt + 3.191538 w across, ending at the end.
- Bar (arrows.meta's Tee Barb with length 0): a stroke across the line, 3pt + 4 w long and w wide, half a line width
  behind the end; the line stops three quarters of a line width behind the end (arrows.meta's line end).

The filled tips are given by their outer outline (arrows.meta fits the stroked outline into it).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# A path: ("M", x, y), ("L", x, y), ("C", x1, y1, x2, y2, x, y), ("Z",)
Command = tuple


@dataclass(frozen=True)
class TipShape:
    path: tuple[Command, ...]
    filled: bool              # fill the outline; else stroke it `stroke` points wide, round caps and joins
    stroke: float
    line_end: float           # where the line stops (x <= 0): under the tip, so no line shows through it


def tip_shape(tip: str, width: float) -> TipShape | None:
    """The tip `tip` (model.TIPS) on a line `width` points wide; None for "none"."""
    w = max(width, 0.0)
    if tip == "none":
        return None
    if tip == "to":
        length = 1.6 + 2.2 * w
        a, b = length - w, 2.096774 * length - w        # the inner length and width the stroke is drawn on
        o = -0.5 * w

        def p(fx: float, fy: float) -> tuple[float, float]:
            return o + fx * a, fy * b
        path = (("M", *p(-1, 0.5)), ("C", *p(-0.81731, 0.2), *p(-0.41019, 0.05833333), o, 0.0),
                ("C", *p(-0.41019, -0.05833333), *p(-0.81731, -0.2), *p(-1, -0.5)))
        return TipShape(path, False, w, o - 0.5 * w)
    if tip == "Circle":
        r = (2.39365 + 3.191538 * w) / 2
        k = 0.5522847 * r               # a quarter circle as a cubic curve
        c = -r
        path = (("M", 0.0, 0.0), ("C", 0.0, k, c + k, r, c, r), ("C", c - k, r, c - r, k, c - r, 0.0),
                ("C", c - r, -k, c - k, -r, c, -r), ("C", c + k, -r, 0.0, -k, 0.0, 0.0), ("Z",))
        return TipShape(path, True, 0.0, c)
    if tip == "Bar":
        half = (3 + 4 * w) / 2
        x = -0.5 * w
        return TipShape((("M", x, -half), ("L", x, half)), False, w, -0.75 * w)
    if tip in ("Stealth", "Latex"):
        length = 3 + 4.5 * w
        half = 0.75 * length / 2
    elif tip == "Triangle":
        side = 2.7 + 3.6 * w            # angle=60:<side>: an equilateral triangle with sides this long
        length = side * math.cos(math.radians(30))
        half = side / 2
    elif tip == "Kite":
        length = 3.6 + 5.4 * w
        half = 0.5 * length / 2
    else:
        raise ValueError(f"unknown arrow tip {tip!r}")
    back = -length
    if tip == "Latex":
        # arrows.meta's curve, from the front point to the back corners: the control points as fractions of the
        # length and the half width, measured from the back.
        def q(fx: float, fy: float) -> tuple[float, float]:
            return back + fx * length, fy * half
        path = (("M", 0.0, 0.0), ("C", *q(0.877192, 0.077922), *q(0.337381, 0.519480), back, half),
                ("L", back, -half), ("C", *q(0.337381, -0.519480), *q(0.877192, -0.077922), 0.0, 0.0), ("Z",))
    elif tip == "Stealth":
        inset = 0.325 * length
        path = (("M", 0.0, 0.0), ("L", back, half), ("L", back + inset, 0.0), ("L", back, -half), ("Z",))
    elif tip == "Triangle":
        path = (("M", 0.0, 0.0), ("L", back, half), ("L", back, -half), ("Z",))
    else:   # Kite: widest a quarter of the length from its back
        inset = 0.25 * length
        path = (("M", 0.0, 0.0), ("L", back + inset, half), ("L", back, 0.0), ("L", back + inset, -half), ("Z",))
    return TipShape(path, True, 0.0, -0.6 * length)


def tip_length(tip: str, width: float) -> float:
    """How far the tip reaches back from the end, in points (0 for "none")."""
    shape = tip_shape(tip, width)
    if shape is None:
        return 0.0
    xs = [value for command in shape.path for value in command[1::2]]
    return -min(xs) + shape.stroke / 2
