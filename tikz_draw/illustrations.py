# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Described pictures: shapes combined into one picture that SlideMage's Images page lists for a description (user,
2026-12-08). Pure Python, no Qt.

Such a picture is written as a `tikzillustration` (SlideMage_base.tex) of its own, with an id "<slide id>-tikz"
("-tikz2", ... for more on the slide), and SlideMage treats it as an image "tikz:<id>": it gets a description, the AI
drafts one from a rendering of it, and the transcript and the PDF's tags use it. A shape belongs to one by its
`illustration` field.

A picture is rendered on its own for the AI, so it is self-contained: its shapes pin only to each other (an end
pinned to a word or to a shape outside it comes free where it is shown). The slide's other shapes may pin to it, since
the pictures are written before the slide's other shapes.
"""
from __future__ import annotations

import re
from dataclasses import replace

from .model import Arrow, BlockArrow, Drawing, Ellipse, Pin, Rect, Spot

SUFFIX = "-tikz"
ILLUSTRATION_RE = re.compile(r"\\begin\{tikzillustration\}\s*(?:\[[^\]]*\])?\s*\{([^{}]*)\}")


def ids(drawing: Drawing) -> list[str]:
    """The drawing's pictures, in the order of their first shape."""
    found: list[str] = []
    for item in drawing.items:
        name = getattr(item, "illustration", None)
        if name and name not in found:
            found.append(name)
    return found


def members(drawing: Drawing, name: str | None) -> list[int]:
    """The indices of the picture's items (none for None)."""
    return [i for i, item in enumerate(drawing.items) if name and getattr(item, "illustration", None) == name]


def slide_id(stem: str) -> str:
    """A slide file's id: "1pn" of "1pn-EN-Describing-Diagrams-current"."""
    return stem.split("-", 1)[0]


def new_id(slide: str, text: str, drawing: Drawing) -> str:
    """A picture id the slide does not use yet: "<slide>-tikz", then "<slide>-tikz2", ... (the slide's own
    tikzillustrations count too)."""
    taken = set(ids(drawing)) | {m.group(1).strip() for m in ILLUSTRATION_RE.finditer(text)}
    k = 1
    while (name := slide + SUFFIX + (str(k) if k > 1 else "")) in taken:
        k += 1
    return name


def combined(drawing: Drawing, indices, name: str) -> Drawing:
    """The shapes at `indices` in the picture `name` (a picture left without shapes is gone)."""
    items = list(drawing.items)
    for i in indices:
        items[i] = replace(items[i], illustration=name)
    return replace(drawing, items=tuple(items))


def taken_out(drawing: Drawing, indices) -> Drawing:
    """The shapes at `indices` in no picture."""
    items = list(drawing.items)
    for i in indices:
        items[i] = replace(items[i], illustration=None)
    return replace(drawing, items=tuple(items))


def target(drawing: Drawing, indices) -> str | None:
    """The picture that combining the shapes at `indices` adds them to: the first picture one of them is in."""
    for i in sorted(indices):
        name = getattr(drawing.items[i], "illustration", None)
        if name:
            return name
    return None


def self_contained(drawing: Drawing) -> Drawing:
    """The drawing with every picture's ends pinned to words or to shapes outside it free (where they were shown),
    and its sides pinned to words free."""
    where = {item.name: getattr(item, "illustration", None) for item in drawing.items if getattr(item, "name", None)}
    items = list(drawing.items)
    for k, item in enumerate(items):
        own = getattr(item, "illustration", None)
        if not own:
            continue
        if isinstance(item, (Arrow, BlockArrow)):
            changes = {key: None for key, pin in (("pin1", item.pin1), ("pin2", item.pin2))
                       if isinstance(pin, Pin) or (isinstance(pin, Spot) and where.get(pin.name) != own)}
            if changes:
                items[k] = replace(item, **changes)
        elif isinstance(item, (Rect, Ellipse)) and any(item.side_pins):
            items[k] = replace(item, side_pins=(None,) * 4)
    return replace(drawing, items=tuple(items))


def ordered(drawing: Drawing) -> Drawing:
    """The drawing in the order it is written: each picture's items (pictures in the order of their first shape),
    then the slide's other items; each in the order it had."""
    names = ids(drawing)
    rank = {name: k for k, name in enumerate(names)}
    keyed = sorted(enumerate(drawing.items),
                   key=lambda pair: (rank.get(getattr(pair[1], "illustration", None), len(names)), pair[0]))
    return replace(drawing, items=tuple(item for _, item in keyed))


def part(drawing: Drawing, name: str | None) -> Drawing:
    """The items of the picture `name` (None: the items in no picture), with the drawing's colors."""
    return replace(drawing, items=tuple(item for item in drawing.items
                                        if getattr(item, "illustration", None) == name))
