# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Line and block arrow ends pinned to points of other shapes (model.Spot): the shapes' points, the names they get,
and keeping the drawing valid TikZ. Pure Python, no Qt.

A shape another one is pinned to writes its two points as named coordinates, and TikZ knows a coordinate only once
the shape that names it has been drawn; so `tidy` puts every shape after the shapes it is pinned to, frees ends whose
shape is gone, drops names nothing uses, and keeps a pinned shape off the reveal steps its target is not drawn on.
"""
from __future__ import annotations

import re
from dataclasses import replace

from .illustrations import ordered, self_contained
from .model import Arrow, BlockArrow, Drawing, Ellipse, Rect, Reveal, Spot, TextNote, turned

BOX_CODES = tuple((x, y) for y in ("a", "m", "b") for x in ("a", "m", "b"))      # corners, middles, center
LINE_CODES = (("a", "a"), ("m", "m"), ("b", "b"))                                 # ends and middle
# A diamond's corners and center; a triangle's corners, the middle of its base and its box's center.
OUTLINE_CODES = {"diamond": (("m", "a"), ("b", "m"), ("m", "b"), ("a", "m"), ("m", "m")),
                 "triangle": (("m", "a"), ("b", "b"), ("m", "b"), ("a", "b"), ("m", "m"))}
# A turned rectangle's two named corners and its center (its other points are not where its corners' x and y
# meet), a turned ellipse's or other outline's center.
TURNED_CODES = (("a", "a"), ("m", "m"), ("b", "b"))
TURNED_CENTER = (("m", "m"),)
ENDS = (Arrow, BlockArrow)                                                         # what can be pinned to a spot


def points(shape) -> tuple[tuple[float, float], tuple[float, float]]:
    """A shape's points a and b (mm), as it writes them: a box's first and second corner, a line's start and end;
    a turned box's turned with it, as TikZ names them."""
    if isinstance(shape, (Ellipse, TextNote)):      # a text note's: its node's corners, as the editor guesses them
        left, top, right, bottom = shape.box
        a, b = (left, top), (right, bottom)
    elif isinstance(shape, BlockArrow):             # without its gaps, as it is drawn
        a, b = shape.ends[:2], shape.ends[2:]
    else:
        a, b = (shape.x1, shape.y1), (shape.x2, shape.y2)
    if getattr(shape, "rotate", 0):
        middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        a, b = turned(a, middle, shape.rotate), turned(b, middle, shape.rotate)
    return a, b


def codes(shape) -> tuple[tuple[str, str], ...]:
    """The (x, y) codes of the points another shape's end can be pinned to. A bent or kinked line offers only its
    ends: its middle, halfway between them, is off the line."""
    if isinstance(shape, Arrow) and (shape.controls is not None or shape.kinks):
        return LINE_CODES[::2]
    if isinstance(shape, TextNote):     # its node's corners, the middles of its sides and its center (user, 2026-12-10)
        return TURNED_CODES if shape.rotate else BOX_CODES
    if not isinstance(shape, (Rect, Ellipse, Arrow, BlockArrow)):
        return ()
    if isinstance(shape, (Rect, Ellipse)) and shape.rotate:
        return TURNED_CODES if isinstance(shape, Rect) and shape.outline == "rectangle" else TURNED_CENTER
    if isinstance(shape, Rect) and shape.outline != "rectangle":
        return OUTLINE_CODES[shape.outline]
    return BOX_CODES if isinstance(shape, (Rect, Ellipse)) else LINE_CODES


def spot_point(shape, x: str, y: str) -> tuple[float, float]:
    """Where the point (x, y) of `shape` (as shown) is, in mm."""
    return Spot("tds1", x, y).point(*points(shape))


def new_name(drawing: Drawing) -> str:
    """A shape name not used in the drawing yet: tds1, tds2, ..."""
    used = {int(m.group(1)) for _, s in drawing.shapes
            if (m := re.match(r"tds(\d+)\Z", getattr(s, "name", None) or ""))}
    k = 1
    while k in used:
        k += 1
    return f"tds{k}"


def spot_pins(shape) -> list[Spot]:
    return [p for p in getattr(shape, "pins", ()) if isinstance(p, Spot)]


def depends_on(drawing: Drawing, index: int, target: int) -> bool:
    """Whether the shape at `index` is (through other shapes) the one at `target` is pinned to: pinning `index`'s end
    to `target` would make a loop TikZ cannot draw."""
    names = {s.name: i for i, s in drawing.shapes if getattr(s, "name", None)}
    seen, todo = set(), [target]
    while todo:
        k = todo.pop()
        if k == index:
            return True
        if k in seen:
            continue
        seen.add(k)
        todo += [names[p.name] for p in spot_pins(drawing.items[k]) if p.name in names]
    return False


def _freed(shape, gone) -> object:
    """The shape with its ends pinned to a spot in `gone(spot)` free again, where the editor last showed them."""
    keys = {"pin1": None, "pin2": None}
    changes = {key: None for key, pin in zip(keys, shape.pins) if isinstance(pin, Spot) and gone(pin)}
    return replace(shape, **changes) if changes else shape


def _steps(reveal: Reveal | None, last: int) -> set[int]:
    return {k for k in range(1, last + 1) if reveal is None or reveal.shows(k)}


def tidy(drawing: Drawing) -> Drawing:
    """The drawing as valid TikZ for its pins to shapes (see the module's text), in the order it is written: the
    described pictures first, each pinned only within itself (illustrations.py)."""
    items = list(self_contained(drawing).items)
    shape_at = [i for i, item in enumerate(items) if hasattr(item, "name")]
    # A name used twice: the later shape loses it.
    seen = set()
    for i in shape_at:
        name = items[i].name
        if name is not None:
            if name in seen:
                items[i] = replace(items[i], name=None)
            seen.add(name)
    named = {items[i].name: items[i] for i in shape_at if items[i].name}
    names = set(named)
    # Ends pinned to a shape that is gone (deleted, or pasted from another slide), to the shape itself, or to a point
    # the shape no longer has (turned, its other points are gone).
    for i in shape_at:
        if isinstance(items[i], ENDS):
            own = items[i].name
            items[i] = _freed(items[i], lambda p: p.name not in names or p.name == own
                              or (p.x, p.y) not in codes(named[p.name]))
    # Every shape after the shapes it is pinned to; one caught in a loop is freed.
    for _ in range(len(items) ** 2 + 1):
        where = {item.name: k for k, item in enumerate(items) if getattr(item, "name", None)}
        late = next(((k, max(where[p.name] for p in spot_pins(item))) for k, item in enumerate(items)
                     if spot_pins(item) and max(where[p.name] for p in spot_pins(item)) > k), None)
        if late is None:
            break
        k, after = late
        items.insert(after, items.pop(k))           # just after the last shape it is pinned to
    else:
        for k, item in enumerate(items):
            if spot_pins(item):
                items[k] = _freed(item, lambda p: True)
    # A shape pinned to one that is not drawn on some of its steps takes that shape's steps.
    where = {item.name: k for k, item in enumerate(items) if getattr(item, "name", None)}
    last = 1 + max([n for item in items if getattr(item, "reveal", None) for r in item.reveal.ranges
                    for n in r if n is not None] or [1])
    for k, item in enumerate(items):
        for spot in spot_pins(item):
            target = items[where[spot.name]]
            if target.reveal is not None and target.reveal.macro != "visible" \
                    and not _steps(item.reveal, last) <= _steps(target.reveal, last):
                item = replace(item, reveal=target.reveal)
        items[k] = item
    # Names nothing is pinned to any more.
    used = {p.name for item in items for p in spot_pins(item)}
    items = [replace(item, name=None) if getattr(item, "name", None) and item.name not in used else item
             for item in items]
    return ordered(replace(drawing, items=tuple(items)))
