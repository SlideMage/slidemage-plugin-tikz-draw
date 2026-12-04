# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Points between the overlay's pixels, PDF points and the drawing's millimetres; snapping, hit tests and handles.
Pure Python, no Qt.

The page maps linearly: the overlay knows where the page lies in its pixels (PreviewToolContext.page_rect) and its
size in PDF points (PreviewPage.size_pt); the drawing counts millimetres from the page's top-left corner, y down.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .model import Arrow, Ellipse, Rect, Shape

MM_PER_PT = 25.4 / 72      # a PDF point (TeX's bp) is 1/72 in
SNAP_MM = 0.5
HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")
MIN_SIZE_MM = 1.0           # a rectangle or ellipse is never dragged smaller than this


def pt_to_mm(pt: float) -> float:
    return pt * MM_PER_PT


def mm_to_pt(mm: float) -> float:
    return mm / MM_PER_PT


def snap(value: float, step: float = SNAP_MM) -> float:
    """`value` rounded to the nearest multiple of `step` (halves away from zero, so 0.25 -> 0.5), without -0.0."""
    snapped = math.floor(abs(value) / step + 0.5) * step
    return math.copysign(snapped, value) if snapped else 0.0


@dataclass(frozen=True)
class PageMap:
    """The page as the overlay shows it: `rect` (x, y, width, height) in the overlay's pixels, `size_pt` its size."""

    rect: tuple[float, float, float, float]
    size_pt: tuple[float, float]

    @property
    def size_mm(self) -> tuple[float, float]:
        return pt_to_mm(self.size_pt[0]), pt_to_mm(self.size_pt[1])

    @property
    def px_per_mm(self) -> float:
        return self.rect[2] / self.size_mm[0]

    def to_mm(self, px: float, py: float) -> tuple[float, float]:
        x, y, w, h = self.rect
        width, height = self.size_mm
        return (px - x) / w * width, (py - y) / h * height

    def to_px(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        x, y, w, h = self.rect
        width, height = self.size_mm
        return x + x_mm / width * w, y + y_mm / height * h

    def contains(self, x_mm: float, y_mm: float) -> bool:
        width, height = self.size_mm
        return 0 <= x_mm <= width and 0 <= y_mm <= height


# -- hit tests ---------------------------------------------------------------------------------------------------

def _segment_distance(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    length = dx * dx + dy * dy
    t = 0.0 if length == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / length))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def hit(shape: Shape, x: float, y: float, tolerance: float) -> str | None:
    """Where the point (mm) is on the shape: "edge" within `tolerance` (mm) of its outline, "inside" within its
    area (rectangles and ellipses), else None. An arrow has only an edge."""
    if isinstance(shape, Arrow):
        return "edge" if _segment_distance(x, y, shape.x1, shape.y1, shape.x2, shape.y2) <= tolerance else None
    if isinstance(shape, Rect):
        left, top, right, bottom = shape.box
        if left - tolerance <= x <= right + tolerance and top - tolerance <= y <= bottom + tolerance:
            if min(abs(x - left), abs(x - right)) <= tolerance or min(abs(y - top), abs(y - bottom)) <= tolerance:
                return "edge"
            return "inside"
        return None
    if isinstance(shape, Ellipse):
        rx, ry = max(shape.rx, 1e-9), max(shape.ry, 1e-9)
        dx, dy = x - shape.cx, y - shape.cy
        if dx == 0 and dy == 0:
            return "inside" if min(rx, ry) > tolerance else "edge"
        # Where the ray from the centre through the point meets the outline: its distance from the point is the
        # radial distance, close to the true one for the ellipses people draw.
        scale = 1 / math.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)
        outline = math.hypot(dx, dy) * scale
        gap = math.hypot(dx, dy) - outline
        if abs(gap) <= tolerance:
            return "edge"
        return "inside" if gap < 0 else None
    raise TypeError(f"not a shape: {shape!r}")


def topmost(shapes: list[tuple[int, Shape]], x: float, y: float, tolerance: float) -> int | None:
    """The index of the shape the point picks: the last (topmost) whose edge is hit, else the last it lies inside."""
    inside = None
    for index, shape in reversed(shapes):
        where = hit(shape, x, y, tolerance)
        if where == "edge":
            return index
        if where == "inside" and inside is None:
            inside = index
    return inside


# -- handles -----------------------------------------------------------------------------------------------------

def handles(shape: Shape) -> dict[str, tuple[float, float]]:
    """The shape's handles (mm): an arrow's "start" and "end"; the eight compass points of a rectangle's or an
    ellipse's box."""
    if isinstance(shape, Arrow):
        return {"start": (shape.x1, shape.y1), "end": (shape.x2, shape.y2)}
    left, top, right, bottom = shape.box
    mx, my = (left + right) / 2, (top + bottom) / 2
    return {"nw": (left, top), "n": (mx, top), "ne": (right, top), "e": (right, my),
            "se": (right, bottom), "s": (mx, bottom), "sw": (left, bottom), "w": (left, my)}


def handle_at(shape: Shape, x: float, y: float, tolerance: float) -> str | None:
    """The handle within `tolerance` (mm) of the point, the nearest one if several."""
    near = [(math.hypot(x - hx, y - hy), name) for name, (hx, hy) in handles(shape).items()
            if math.hypot(x - hx, y - hy) <= tolerance]
    return min(near)[1] if near else None


def _with_box(shape: Shape, left: float, top: float, right: float, bottom: float) -> Shape:
    if isinstance(shape, Ellipse):
        return replace(shape, cx=(left + right) / 2, cy=(top + bottom) / 2, rx=(right - left) / 2,
                       ry=(bottom - top) / 2)
    return replace(shape, x1=left, y1=top, x2=right, y2=bottom)


def drag_handle(shape: Shape, handle: str, x: float, y: float) -> Shape:
    """The shape with `handle` moved to the point (mm). A box handle moves its sides; the opposite sides stay. A box
    is kept at least MIN_SIZE_MM: dragging past the opposite side stops there."""
    if isinstance(shape, Arrow):
        if handle == "start":
            return replace(shape, x1=x, y1=y)
        if handle == "end":
            return replace(shape, x2=x, y2=y)
        raise ValueError(f"an arrow has no handle {handle!r}")
    if handle not in HANDLES:
        raise ValueError(f"unknown handle {handle!r}")
    left, top, right, bottom = shape.box
    if "w" in handle:
        left = min(x, right - MIN_SIZE_MM)
    if "e" in handle:
        right = max(x, left + MIN_SIZE_MM)
    if handle.startswith("n"):
        top = min(y, bottom - MIN_SIZE_MM)
    if handle.startswith("s"):
        bottom = max(y, top + MIN_SIZE_MM)
    return _with_box(shape, left, top, right, bottom)


def moved(shape: Shape, dx: float, dy: float) -> Shape:
    """The shape moved by (dx, dy) mm."""
    if isinstance(shape, Ellipse):
        return replace(shape, cx=shape.cx + dx, cy=shape.cy + dy)
    return replace(shape, x1=shape.x1 + dx, y1=shape.y1 + dy, x2=shape.x2 + dx, y2=shape.y2 + dy)


def snapped(shape: Shape, step: float = SNAP_MM) -> Shape:
    """Every coordinate of the shape snapped to `step`."""
    if isinstance(shape, Ellipse):
        return replace(shape, cx=snap(shape.cx, step), cy=snap(shape.cy, step), rx=snap(shape.rx, step),
                       ry=snap(shape.ry, step))
    return replace(shape, x1=snap(shape.x1, step), y1=snap(shape.y1, step), x2=snap(shape.x2, step),
                   y2=snap(shape.y2, step))


def constrained(x1: float, y1: float, x2: float, y2: float, kind: type) -> tuple[float, float]:
    """The drag's end point with Shift held: a square box (rectangles, ellipses), or an arrow at a multiple of 45
    degrees, keeping its length."""
    dx, dy = x2 - x1, y2 - y1
    if kind is Arrow:
        length = math.hypot(dx, dy)
        if length == 0:
            return x2, y2
        angle = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
        return x1 + length * math.cos(angle), y1 + length * math.sin(angle)
    side = max(abs(dx), abs(dy))
    return x1 + math.copysign(side, dx or 1), y1 + math.copysign(side, dy or 1)
