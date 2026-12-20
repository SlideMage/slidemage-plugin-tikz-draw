# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Points between the overlay's pixels, PDF points and the drawing's millimeters; snapping, hit tests and handles.
Pure Python, no Qt.

The page maps linearly: the overlay knows where the page lies in its pixels (PreviewToolContext.page_rect) and its
size in PDF points (PreviewPage.size_pt); the drawing counts millimeters from the page's top-left corner, y down.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .model import BEND_DISTANCE, Arrow, BlockArrow, Ellipse, Kink, Rect, Shape, TextNote, turn_angle, turned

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


def _inside_polygon(x: float, y: float, points: list[tuple[float, float]]) -> bool:
    inside = False
    for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


def _axis(shape: BlockArrow) -> tuple[float, float, float, float]:
    """The block arrow's direction (ux, uy) and its left side (nx, ny), unit vectors."""
    dx, dy = shape.x2 - shape.x1, shape.y2 - shape.y1
    length = math.hypot(dx, dy)
    ux, uy = (dx / length, dy / length) if length else (1.0, 0.0)
    return ux, uy, uy, -ux


def center(shape: Shape) -> tuple[float, float]:
    """What a shape turns about (mm): its box's middle, a text note's point."""
    if isinstance(shape, TextNote):
        return shape.x, shape.y
    left, top, right, bottom = shape.box
    return (left + right) / 2, (top + bottom) / 2


def turnable(shape: Shape) -> bool:
    """Whether the shape can be turned: a box with no pinned side, or a text note."""
    return isinstance(shape, TextNote) or (isinstance(shape, (Rect, Ellipse)) and not any(shape.side_pins))


def upright(shape: Shape) -> Shape:
    """The shape not turned."""
    return replace(shape, rotate=0.0) if getattr(shape, "rotate", 0) else shape


def outer_box(shape: Shape) -> tuple[float, float, float, float]:
    """(left, top, right, bottom) of all the shape covers, turned as it is (mm)."""
    angle = getattr(shape, "rotate", 0)
    if not angle:
        return shape.box
    middle = center(shape)
    if isinstance(shape, Ellipse):
        c, s = abs(math.cos(math.radians(angle))), abs(math.sin(math.radians(angle)))
        w, h = math.hypot(shape.rx * c, shape.ry * s), math.hypot(shape.rx * s, shape.ry * c)
        return middle[0] - w, middle[1] - h, middle[0] + w, middle[1] + h
    left, top, right, bottom = shape.box
    points = (shape.corners if isinstance(shape, Rect) and shape.corners is not None
              else [(left, top), (right, top), (right, bottom), (left, bottom)])
    xs, ys = zip(*(turned(p, middle, angle) for p in points))
    return min(xs), min(ys), max(xs), max(ys)


def turned_point(point: tuple[float, float], shape: Shape) -> tuple[float, float]:
    """A point of the upright shape (mm) where it is shown, the shape turned."""
    return turned(point, center(shape), getattr(shape, "rotate", 0))


ROTATE_HANDLE_MM = 6.0      # the turning handle's distance above the shape's top


def rotate_handle(shape: Shape) -> tuple[float, float] | None:
    """Where the handle that turns the shape is (mm): above the middle of its top, turned with it; None for a shape
    that does not turn."""
    if not turnable(shape):
        return None
    left, top, right, bottom = shape.box
    return turned(((left + right) / 2, top - ROTATE_HANDLE_MM), center(shape), shape.rotate)


def rotation_for(shape: Shape, x: float, y: float, step: float = 1.0) -> float:
    """The shape's turn (degrees, counterclockwise as seen) that puts its turning handle toward the point (mm), to
    `step` degrees."""
    cx, cy = center(shape)
    angle = math.degrees(math.atan2(-(x - cx), -(y - cy)))
    return turn_angle(round(angle / step) * step)


def hit(shape: Shape, x: float, y: float, tolerance: float) -> str | None:
    """Where the point (mm) is on the shape: "edge" within `tolerance` (mm) of its outline, "inside" within its
    area (rectangles and ellipses), else None. An arrow has only an edge; a text note is all edge (its text is
    picked before a shape it lies in). A turned shape is hit where it is shown."""
    if getattr(shape, "rotate", 0):
        x, y = turned((x, y), center(shape), -shape.rotate)
        shape = upright(shape)
    if isinstance(shape, TextNote):
        left, top, right, bottom = shape.box
        inside = left - tolerance <= x <= right + tolerance and top - tolerance <= y <= bottom + tolerance
        return "edge" if inside else None
    if isinstance(shape, Arrow):
        points = shape.curve()
        near = any(_segment_distance(x, y, *a, *b) <= tolerance for a, b in zip(points, points[1:]))
        return "edge" if near else None
    if isinstance(shape, BlockArrow) or (isinstance(shape, Rect) and shape.corners is not None):
        points = shape.corners
        if any(_segment_distance(x, y, *a, *b) <= tolerance for a, b in zip(points, points[1:] + points[:1])):
            return "edge"
        return "inside" if _inside_polygon(x, y, points) else None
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
        # Where the ray from the center through the point meets the outline: its distance from the point is the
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
    """The shape's handles (mm): a line's "start", "end" and "bend" (halfway along it, dragged sideways to bend it) or,
    with kinks, "kink0", "kink1", ... (where it bends);
    the eight compass points of a rectangle's or an ellipse's box; none for a text note (its size is its text's)."""
    if isinstance(shape, TextNote):
        return {}
    if isinstance(shape, Arrow):
        found = {"start": (shape.x1, shape.y1), "end": (shape.x2, shape.y2)}
        if shape.kinks:             # a kinked line is not bent: its kinks are its middle handles
            return found | {f"kink{k}": (kink.x, kink.y) for k, kink in enumerate(shape.kinks)}
        return found | {"bend": shape.middle}
    if isinstance(shape, BlockArrow):
        corners = shape.corners
        shaft = ((corners[0][0] + corners[1][0]) / 2, (corners[0][1] + corners[1][1]) / 2)
        return {"start": (shape.x1, shape.y1), "end": (shape.x2, shape.y2), "head": corners[2], "shaft": shaft}
    left, top, right, bottom = shape.box
    mx, my = (left + right) / 2, (top + bottom) / 2
    found = {"nw": (left, top), "n": (mx, top), "ne": (right, top), "e": (right, my),
             "se": (right, bottom), "s": (mx, bottom), "sw": (left, bottom), "w": (left, my)}
    if shape.rotate:
        middle = center(shape)
        found = {name: turned(point, middle, shape.rotate) for name, point in found.items()}
    return found


def handle_at(shape: Shape, x: float, y: float, tolerance: float) -> str | None:
    """The handle within `tolerance` (mm) of the point, the nearest one if several; "rotate" for the turning
    handle."""
    places = dict(handles(shape))
    if (turn := rotate_handle(shape)) is not None:
        places["rotate"] = turn
    near = [(math.hypot(x - hx, y - hy), name) for name, (hx, hy) in places.items()
            if math.hypot(x - hx, y - hy) <= tolerance]
    return min(near)[1] if near else None


OPPOSITE = {"nw": "se", "n": "s", "ne": "sw", "e": "w", "se": "nw", "s": "n", "sw": "ne", "w": "e"}


# The sides of a box (left, top, right, bottom) each box handle moves.
HANDLE_SIDES = {"nw": (0, 1), "n": (1,), "ne": (2, 1), "e": (2,), "se": (2, 3), "s": (3,), "sw": (0, 3), "w": (0,)}


def with_box(shape: Shape, left: float, top: float, right: float, bottom: float) -> Shape:
    """A rectangle or ellipse with this box (mm), its side pins kept."""
    return _with_box(shape, left, top, right, bottom)


def _with_box(shape: Shape, left: float, top: float, right: float, bottom: float) -> Shape:
    if isinstance(shape, Ellipse):
        return replace(shape, cx=(left + right) / 2, cy=(top + bottom) / 2, rx=(right - left) / 2,
                       ry=(bottom - top) / 2)
    return replace(shape, x1=left, y1=top, x2=right, y2=bottom)


def drag_handle(shape: Shape, handle: str, x: float, y: float, free: bool = False) -> Shape:
    """The shape with `handle` moved to the point (mm). A box handle moves its sides; the opposite sides stay. A box
    handle dragged past the opposite side turns the box over (user, 2026-12-06); it is kept at least MIN_SIZE_MM.
    `free`: a kink of a right-angled line goes where the pointer is (else the line stays right-angled)."""
    if isinstance(shape, Arrow):         # a dragged end leaves its word (the overlay pins it again on one)
        if handle in ("start", "end"):
            return with_end_moved(shape, handle, x, y)
        if handle == "bend" and not shape.kinks:        # the ends and their pins stay
            bend, looseness = bend_for(shape, x, y)
            return replace(shape, bend=bend, looseness=looseness)
        if handle.startswith("kink") and handle[4:].isdigit() and int(handle[4:]) < len(shape.kinks):
            return tied(with_kink_moved(shape, int(handle[4:]), x, y, free))
        raise ValueError(f"an arrow has no handle {handle!r}")
    if isinstance(shape, BlockArrow):
        ux, uy, nx, ny = _axis(shape)
        if handle == "start":
            return replace(shape, x1=x, y1=y, pin1=None)
        if handle == "end":
            return replace(shape, x2=x, y2=y, pin2=None)
        if handle == "head":        # the head's corner: its length back from the point and its width
            tip_x, tip_y = shape.ends[2:]
            along = (tip_x - x) * ux + (tip_y - y) * uy
            across = abs((x - tip_x) * nx + (y - tip_y) * ny)
            return replace(shape, head_length=max(MIN_SIZE_MM, along), head=max(MIN_SIZE_MM, 2 * across))
        if handle == "shaft":       # the shaft's side: its width
            across = abs((x - shape.x1) * nx + (y - shape.y1) * ny)
            return replace(shape, shaft=max(MIN_SIZE_MM, 2 * across))
        raise ValueError(f"a block arrow has no handle {handle!r}")
    if handle == "rotate":
        return replace(shape, rotate=rotation_for(shape, x, y))
    if handle not in HANDLES:
        raise ValueError(f"unknown handle {handle!r}")
    if getattr(shape, "rotate", 0):
        # Sized as if upright, about the pointer turned back; then moved so the opposite handle stays where it is
        # shown (the middle, which it turns about, moves).
        middle, angle = center(shape), shape.rotate
        plain = upright(shape)
        fixed = handles(plain)[OPPOSITE[handle]]
        sized = drag_handle(plain, handle, *turned((x, y), middle, -angle))
        before, after = turned(fixed, middle, angle), turned(fixed, center(sized), angle)
        return replace(moved(sized, before[0] - after[0], before[1] - after[1]), rotate=angle)
    # The sides the handle moves leave their words (the overlay pins them again on one); the others stay pinned.
    pins = [None if k in HANDLE_SIDES[handle] else pin for k, pin in enumerate(shape.side_pins)]
    sides = list(shape.box)
    for k in HANDLE_SIDES[handle]:
        sides[k], crossed = _side_to(sides, k, x if k % 2 == 0 else y)
        if crossed:             # dragged past the opposite side: the box turns over, the sides swap
            o = (k + 2) % 4
            sides[k], sides[o] = sides[o], sides[k]
            pins[k], pins[o] = pins[o], pins[k]
    return _with_box(replace(shape, side_pins=tuple(pins)), *sides)


STRAIGHT_MM = 1.0           # a bend handle dragged this close to the straight line straightens it
MAX_LOOSENESS = 5.0


def bend_for(shape: Arrow, x: float, y: float) -> tuple[float, float]:
    """(bend in degrees, looseness) of the line bent so that its middle lies as far to the side as the point (mm):
    a bend up to 90 degrees, then a looseness above 1 for a wider bulge. Whole degrees and a looseness to 0.1;
    (0, 1), straight, within STRAIGHT_MM of the straight line or for a line with no length."""
    dx, dy = shape.x2 - shape.x1, shape.y2 - shape.y1
    length = math.hypot(dx, dy)
    if not length:
        return 0.0, 1.0
    nx, ny = dy / length, -dx / length                     # the left side (y grows downwards)
    mx, my = (shape.x1 + shape.x2) / 2, (shape.y1 + shape.y2) / 2
    side = (x - mx) * nx + (y - my) * ny                   # how far left of the line's middle
    if abs(side) < STRAIGHT_MM:
        return 0.0, 1.0
    reach = 0.75 * BEND_DISTANCE * length                  # the middle's distance at 90 degrees, looseness 1
    if abs(side) <= reach:
        bend = round(math.degrees(math.asin(side / reach)))
        return (float(bend), 1.0) if bend else (math.copysign(1.0, side), 1.0)
    return math.copysign(90.0, side), min(MAX_LOOSENESS, round(abs(side) / reach, 1))


def _side_to(sides: list, k: int, value: float) -> tuple[float, bool]:
    """Side `k` of the box `sides` moved to `value`, at least MIN_SIZE_MM from the opposite side, and whether it
    crossed that side."""
    opposite, before = sides[(k + 2) % 4], k < 2           # left and top come before their opposite sides
    if abs(value - opposite) < MIN_SIZE_MM:
        value = opposite - MIN_SIZE_MM if before else opposite + MIN_SIZE_MM
    return value, (value > opposite) == before


def landed_handle(shape: Shape, handle: str, x: float, y: float) -> str:
    """The handle a box's `handle` is once dragged to the point (mm): "se" dragged above and left of the box's other
    corner is its "nw", and so on."""
    if handle not in HANDLE_SIDES:
        return handle
    sides = list(shape.box)
    flip = {"n": "s", "s": "n", "e": "w", "w": "e"}
    return "".join(flip[c] if _side_to(sides, k, x if k % 2 == 0 else y)[1] else c
                   for c, k in zip(handle, HANDLE_SIDES[handle] if len(handle) == 1
                                   else (HANDLE_SIDES[handle][1], HANDLE_SIDES[handle][0])))


def moved(shape: Shape, dx: float, dy: float) -> Shape:
    """The shape moved by (dx, dy) mm. Pinned ends and sides leave their words: it moves as a whole."""
    if isinstance(shape, TextNote):
        return replace(shape, x=shape.x + dx, y=shape.y + dy)
    if isinstance(shape, Ellipse):
        return replace(shape, cx=shape.cx + dx, cy=shape.cy + dy, side_pins=(None,) * 4)
    if isinstance(shape, Rect):
        shape = replace(shape, side_pins=(None,) * 4)
    if isinstance(shape, (Arrow, BlockArrow)):
        shape = replace(shape, pin1=None, pin2=None)
    if isinstance(shape, Arrow) and shape.kinks:
        shape = replace(shape, kinks=tuple(Kink(k.x + dx, k.y + dy) for k in shape.kinks))
    return replace(shape, x1=shape.x1 + dx, y1=shape.y1 + dy, x2=shape.x2 + dx, y2=shape.y2 + dy)


# -- several shapes together ----------------------------------------------------------------------------------------

def framed(shapes) -> Box:
    """The frame around all the shapes cover (mm): their outer boxes together."""
    boxes = [outer_box(s) for s in shapes]
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def framed_to(frame: Box, handle: str, x: float, y: float, keep_shape: bool = False) -> Box:
    """The frame with its `handle` dragged to the point (mm); the opposite side or corner stays. It does not turn
    over, and is kept at least MIN_SIZE_MM. With `keep_shape`, a corner keeps the frame's proportions."""
    left, top, right, bottom = frame
    sides = [left, top, right, bottom]
    for k in HANDLE_SIDES[handle]:
        value = x if k % 2 == 0 else y
        opposite = sides[(k + 2) % 4]
        sides[k] = min(value, opposite - MIN_SIZE_MM) if k < 2 else max(value, opposite + MIN_SIZE_MM)
    if keep_shape and len(handle) == 2:
        w, h = right - left, bottom - top
        scale = max((sides[2] - sides[0]) / w if w else 1, (sides[3] - sides[1]) / h if h else 1)
        if "w" in handle:
            sides[0] = right - w * scale
        else:
            sides[2] = left + w * scale
        if "n" in handle:
            sides[1] = bottom - h * scale
        else:
            sides[3] = top + h * scale
    return tuple(sides)


def scaled_into(shape: Shape, before: Box, after: Box) -> Shape:
    """The shape stretched with the frame `before` into `after` (mm): its points go where they lie in the frame,
    its sizes stretch with it (a turned shape's along its own sides); a text keeps its size. Pins come off."""
    sx = (after[2] - after[0]) / (before[2] - before[0]) if before[2] > before[0] else 1.0
    sy = (after[3] - after[1]) / (before[3] - before[1]) if before[3] > before[1] else 1.0

    def at(x: float, y: float) -> tuple[float, float]:
        return after[0] + (x - before[0]) * sx, after[1] + (y - before[1]) * sy
    shape = moved(shape, 0, 0)                  # unpinned, as when it moves
    if isinstance(shape, TextNote):
        return replace(shape, x=at(shape.x, shape.y)[0], y=at(shape.x, shape.y)[1])
    if isinstance(shape, (Arrow, BlockArrow)):
        (x1, y1), (x2, y2) = at(shape.x1, shape.y1), at(shape.x2, shape.y2)
        shape = replace(shape, x1=x1, y1=y1, x2=x2, y2=y2)
        if isinstance(shape, Arrow) and shape.kinks:
            shape = replace(shape, kinks=tuple(Kink(*at(k.x, k.y)) for k in shape.kinks))
        if isinstance(shape, BlockArrow):
            k = math.sqrt(sx * sy)
            shape = replace(shape, shaft=max(MIN_SIZE_MM, shape.shaft * k), head=max(MIN_SIZE_MM, shape.head * k),
                            head_length=max(MIN_SIZE_MM, shape.head_length * k))
        return shape
    left, top, right, bottom = shape.box
    cx, cy = at((left + right) / 2, (top + bottom) / 2)
    c, s = abs(math.cos(math.radians(shape.rotate))), abs(math.sin(math.radians(shape.rotate)))
    w = (right - left) * math.hypot(sx * c, sy * s)
    h = (bottom - top) * math.hypot(sx * s, sy * c)
    return _with_box(shape, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def turned_about(shape: Shape, about: tuple[float, float], angle: float) -> Shape:
    """The shape turned `angle` degrees (counterclockwise as seen) about the point `about` (mm): its middle goes round
    the point and it turns as much; a line's or block arrow's ends go round the point. Pins come off."""
    shape = moved(shape, 0, 0)
    if isinstance(shape, (Arrow, BlockArrow)):
        (x1, y1), (x2, y2) = turned((shape.x1, shape.y1), about, angle), turned((shape.x2, shape.y2), about, angle)
        if isinstance(shape, Arrow) and shape.kinks:
            shape = replace(shape, kinks=tuple(Kink(*turned((k.x, k.y), about, angle)) for k in shape.kinks))
        return replace(shape, x1=x1, y1=y1, x2=x2, y2=y2)
    middle = center(shape)
    x, y = turned(middle, about, angle)
    return replace(moved(shape, x - middle[0], y - middle[1]), rotate=turn_angle(shape.rotate + angle))


def snapped(shape: Shape, step: float = SNAP_MM) -> Shape:
    """Every coordinate of the shape snapped to `step`."""
    if isinstance(shape, TextNote):
        return replace(shape, x=snap(shape.x, step), y=snap(shape.y, step))
    if isinstance(shape, Ellipse):
        return replace(shape, cx=snap(shape.cx, step), cy=snap(shape.cy, step), rx=snap(shape.rx, step),
                       ry=snap(shape.ry, step))
    if isinstance(shape, BlockArrow):
        shape = replace(shape, shaft=max(step, snap(shape.shaft, step)), head=max(step, snap(shape.head, step)),
                        head_length=max(step, snap(shape.head_length, step)))
    if isinstance(shape, (Arrow, BlockArrow)):     # a pinned end is where its word is: not snapped
        x1, y1 = (shape.x1, shape.y1) if shape.pin1 else (snap(shape.x1, step), snap(shape.y1, step))
        x2, y2 = (shape.x2, shape.y2) if shape.pin2 else (snap(shape.x2, step), snap(shape.y2, step))
        if isinstance(shape, Arrow) and shape.kinks:       # a kink tied to a pinned end stays where that end is
            shape = replace(shape, kinks=tuple(
                Kink(k.x if k.x_end else snap(k.x, step), k.y if k.y_end else snap(k.y, step), k.x_end, k.y_end)
                for k in shape.kinks))
        return replace(shape, x1=x1, y1=y1, x2=x2, y2=y2)
    return replace(shape, x1=snap(shape.x1, step), y1=snap(shape.y1, step), x2=snap(shape.x2, step),
                   y2=snap(shape.y2, step))


def constrained(x1: float, y1: float, x2: float, y2: float, kind: type) -> tuple[float, float]:
    """The drag's end point with Shift held: a square box (rectangles, ellipses), or an arrow at a multiple of 45
    degrees, keeping its length."""
    dx, dy = x2 - x1, y2 - y1
    if kind in (Arrow, BlockArrow):
        length = math.hypot(dx, dy)
        if length == 0:
            return x2, y2
        angle = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
        return x1 + length * math.cos(angle), y1 + length * math.sin(angle)
    side = max(abs(dx), abs(dy))
    return x1 + math.copysign(side, dx or 1), y1 + math.copysign(side, dy or 1)


# -- lining shapes up ---------------------------------------------------------------------------------------------

GUIDE_PX = 6                # an edge or middle this close (in screen pixels) to another shape's snaps to it
ALIGNS = ("left", "center", "right", "top", "middle", "bottom")

Box = tuple[float, float, float, float]


def _marks(box: Box, axis: int) -> tuple[float, float, float]:
    """A box's start, middle and end along `axis` (0: x, 1: y)."""
    start, end = box[axis], box[axis + 2]
    return start, (start + end) / 2, end


def guided(box: Box, others: list[Box], tolerance: float) -> tuple[float, float, list[tuple[str, float]]]:
    """(dx, dy, guides): the shift that lines the dragged `box`'s edges or middle up with those of one of `others`
    where one is within `tolerance` mm, per axis, and the lines ("x" or "y", mm) it lines up on."""
    shift, guides = [0.0, 0.0], []
    for axis, name in ((0, "x"), (1, "y")):
        best = None
        for other in others:
            for mine in _marks(box, axis):
                for theirs in _marks(other, axis):
                    gap = theirs - mine
                    if abs(gap) <= tolerance and (best is None or abs(gap) < abs(best)):
                        best = gap
        if best is not None:
            shift[axis] = best
            moved = [m + best for m in _marks(box, axis)]
            lines = {round(t, 6) for other in others for t in _marks(other, axis)
                     if any(abs(t - m) < 1e-6 for m in moved)}
            guides += [(name, value) for value in sorted(lines)]
    return shift[0], shift[1], guides


def aligned(boxes: dict[int, Box], how: str) -> dict[int, tuple[float, float]]:
    """{index: (dx, dy)} that lines the boxes up on the left, center or right (of all of them together), or the top,
    middle or bottom."""
    axis = 0 if how in ("left", "center", "right") else 1
    which = {"left": 0, "top": 0, "center": 1, "middle": 1, "right": 2, "bottom": 2}[how]
    starts = [b[axis] for b in boxes.values()]
    ends = [b[axis + 2] for b in boxes.values()]
    target = (min(starts), (min(starts) + max(ends)) / 2, max(ends))[which]
    shifts = {}
    for index, box in boxes.items():
        delta = target - _marks(box, axis)[which]
        shifts[index] = (delta, 0.0) if axis == 0 else (0.0, delta)
    return shifts


def distributed(boxes: dict[int, Box], axis: int) -> dict[int, tuple[float, float]]:
    """{index: (dx, dy)} that spaces the boxes evenly along `axis` (0: across, 1: down): the outermost two stay, the
    gaps between neighbors become equal."""
    order = sorted(boxes, key=lambda i: _marks(boxes[i], axis)[1])
    first, last = boxes[order[0]], boxes[order[-1]]
    sizes = sum(boxes[i][axis + 2] - boxes[i][axis] for i in order)
    gap = (last[axis + 2] - first[axis] - sizes) / max(1, len(order) - 1)
    shifts, at = {}, first[axis]
    for index in order:
        box = boxes[index]
        delta = at - box[axis] if index not in (order[0], order[-1]) else 0.0
        shifts[index] = (delta, 0.0) if axis == 0 else (0.0, delta)
        at += box[axis + 2] - box[axis] + gap
    return shifts


# -- kinks: right angles kept, kinks added, removed and tied -------------------------------------------------------

RIGHT_MM = 0.01             # a segment this close to level or upright counts as a right-angle one


def _upright(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return abs(a[0] - b[0]) < RIGHT_MM and abs(a[1] - b[1]) >= RIGHT_MM


def _level(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return abs(a[1] - b[1]) < RIGHT_MM and abs(a[0] - b[0]) >= RIGHT_MM


def right_angled(shape: Shape) -> bool:
    """Whether a kinked line turns only at right angles: its segments are level and upright by turns (so its right
    angles are worth keeping; a kink in a straight run is not a corner)."""
    if not isinstance(shape, Arrow) or not shape.kinks:
        return False
    points = shape.points
    segments = list(zip(points, points[1:]))
    return all((_upright(a, b) and _level(c, d)) or (_level(a, b) and _upright(c, d))
               for (a, b), (c, d) in zip(segments, segments[1:]))


def _kept_right(old: list[tuple[float, float]], new_first: tuple[float, float]) -> list[tuple[float, float]]:
    """The kinks of the line whose points were `old` (start, kinks, end), the start now at `new_first`, each kink
    moved along so a segment that ran level or upright still does."""
    found, before = [], new_first
    for k in range(1, len(old) - 1):
        x, y = old[k]
        if _upright(old[k - 1], old[k]):
            x = before[0]
        elif _level(old[k - 1], old[k]):
            y = before[1]
        before = (x, y)
        found.append(before)
    return found


def with_end_moved(shape: Arrow, handle: str, x: float, y: float) -> Arrow:
    """The line with its "start" or "end" at the point (mm), unpinned there; the kinks next to it move along so the
    segments that ran level or upright still do (user, 2026-12-09: the right angle is retained)."""
    points = shape.points
    if handle == "start":
        kinks = _kept_right(points, (x, y))
        moved = replace(shape, x1=x, y1=y, pin1=None)
    else:
        kinks = _kept_right(points[::-1], (x, y))[::-1]
        moved = replace(shape, x2=x, y2=y, pin2=None)
    return replace(moved, kinks=tuple(Kink(kx, ky) for kx, ky in kinks)) if shape.kinks else moved


def with_kink_moved(shape: Arrow, k: int, x: float, y: float, free: bool = False) -> Arrow:
    """The line with kink `k` dragged to the point (mm). A line that runs only level and upright with one or two kinks
    stays so unless `free`: its one kink takes the corner nearer the point, the middle segment of two slides across.
    Any other kink just goes to the point."""
    kinks = list(shape.kinks)
    points = shape.points
    if not free and right_angled(shape) and len(kinks) <= 2:
        if len(kinks) == 1:
            corners = [(points[0][0], points[2][1]), (points[2][0], points[0][1])]
            kinks[0] = Kink(*min(corners, key=lambda c: math.hypot(c[0] - x, c[1] - y)))
        elif _upright(points[1], points[2]):
            kinks = [Kink(x, points[1][1]), Kink(x, points[2][1])]
        else:
            kinks = [Kink(points[1][0], y), Kink(points[2][0], y)]
    else:
        kinks[k] = Kink(x, y)
    return replace(shape, kinks=tuple(kinks))


def tied(shape: Shape) -> Shape:
    """The line with its kinks tied to the pinned ends they stand level or upright with (the kink next to a pinned end:
    its x to the end's when the segment is upright, its y when level), so TikZ keeps the right angle when the end's
    word moves. A line without pins or kinks is as it was."""
    if not isinstance(shape, Arrow) or not shape.kinks or (shape.pin1 is None and shape.pin2 is None):
        return shape
    kinks, last = list(shape.kinks), len(shape.kinks) - 1
    for end, pin, j, point in ((1, shape.pin1, 0, (shape.x1, shape.y1)), (2, shape.pin2, last, (shape.x2, shape.y2))):
        if pin is None:
            continue
        kink = kinks[j]
        if abs(kink.x - point[0]) < RIGHT_MM and not kink.x_end and abs(kink.y - point[1]) >= RIGHT_MM:
            kinks[j] = replace(kink, x_end=end)
        elif abs(kink.y - point[1]) < RIGHT_MM and not kink.y_end and abs(kink.x - point[0]) >= RIGHT_MM:
            kinks[j] = replace(kink, y_end=end)
    return replace(shape, kinks=tuple(kinks))


def with_right_angles(shape: Arrow) -> Arrow:
    """The kinked line (any number of kinks) turning only at right angles: its segments level and upright by turns,
    the ends where they are, each kink moved as little as it takes (of the two ways to start, upright or level, the
    one that moves the kinks less). Kinks next to a pinned end are tied to it (see tied)."""
    if not isinstance(shape, Arrow) or not shape.kinks:
        return shape
    points = shape.points
    start, end, old = points[0], points[-1], points[1:-1]

    def laid(upright_first: bool) -> list[tuple[float, float]]:
        found, before = [], start
        for k, (x, y) in enumerate(old):
            upright = upright_first == (k % 2 == 0)         # the segment that ends in this kink
            x, y = (before[0], y) if upright else (x, before[1])
            found.append((x, y))
            before = (x, y)
        # The last segment runs the other way from the one before it: the last kink's free coordinate meets the end.
        last_upright = upright_first == (len(old) % 2 == 0)
        x, y = found[-1]
        found[-1] = (end[0], y) if last_upright else (x, end[1])
        return found

    def moved(found):
        return sum(math.dist(a, b) for a, b in zip(found, old))
    upright, level = laid(True), laid(False)
    if abs(moved(upright) - moved(level)) > 1e-6:
        found = upright if moved(upright) < moved(level) else level
    else:                                               # as far either way: as the first segment runs now
        found = upright if abs(old[0][1] - start[1]) >= abs(old[0][0] - start[0]) else level
    kinks = tuple(Kink(snap(x, 0.001), snap(y, 0.001)) for x, y in found)
    return tied(replace(shape, kinks=kinks))


KINK_OFF_MM = 5.0   # how far a new kink stands off the line, so it, the ends and other kinks can be picked (user, 2026-12-09)
KINK_NEAR_MM = 4.0  # nearer than this, two of a line's points are hard to pick apart


def _off_line(a: tuple[float, float], b: tuple[float, float], at: tuple[float, float], x: float, y: float):
    """`at` (on the segment a-b) moved KINK_OFF_MM off it: to the side of (x, y), or up (left on an upright
    segment) when (x, y) is on the line."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if not length:
        return at[0], at[1] - KINK_OFF_MM
    nx, ny = dy / length, -dx / length                  # one normal of the segment
    side = (x - at[0]) * nx + (y - at[1]) * ny
    if abs(side) < 0.5:                                 # on the line: up, or left on an upright segment
        side = -ny if abs(ny) > 1e-9 else -nx
    if side < 0:
        nx, ny = -nx, -ny
    return snap(at[0] + nx * KINK_OFF_MM), snap(at[1] + ny * KINK_OFF_MM)


def with_kink_added(shape: Arrow, x: float, y: float) -> Arrow:
    """The line with a kink by the point of it nearest (x, y) mm, in that segment, KINK_OFF_MM off it (to the side of
    (x, y)) so it can be picked apart from the line's ends and other kinks; any bend goes (a line is bent or kinked).
    A label stays on the half of its segment that holds its middle."""
    points = shape.points
    best = None
    for i, (a, b) in enumerate(zip(points, points[1:])):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length2 = dx * dx + dy * dy
        t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / length2)) if length2 else 0.5
        at = (a[0] + t * dx, a[1] + t * dy)
        gap = math.hypot(x - at[0], y - at[1])
        if best is None or gap < best[0]:
            best = (gap, i, t, at)
    _, i, t, at = best
    label = shape.label_segment
    if i < label or (i == label and t <= 0.5):
        label += 1
    kinks = shape.kinks[:i] + (Kink(*_off_line(points[i], points[i + 1], at, x, y)),) + shape.kinks[i:]
    return tied(replace(shape, bend=0.0, looseness=1.0, kinks=kinks, label_segment=label))


def with_kink_removed(shape: Arrow, k: int) -> Arrow:
    """The line without kink `k`; its label stays on the segment that took over."""
    label = shape.label_segment - 1 if shape.label_segment > k else shape.label_segment
    return replace(shape, kinks=shape.kinks[:k] + shape.kinks[k + 1:], label_segment=label)


def _apart(shape: Arrow, count: int) -> tuple[Kink, ...]:
    """The kinks of an elbow whose kinks would fall on its ends or on each other (its ends nearly level or upright):
    one kink KINK_OFF_MM off the middle of the line; two as a bracket standing KINK_OFF_MM off it (up from a level
    line, left of an upright one), its middle segment level or upright, so the right angles stay."""
    (x1, y1), (x2, y2) = (shape.x1, shape.y1), (shape.x2, shape.y2)
    if count == 1:
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        return (Kink(*_off_line((x1, y1), (x2, y2), (mx, my), mx, my)),)
    if abs(x2 - x1) >= abs(y2 - y1):
        top = snap(min(y1, y2) - KINK_OFF_MM)
        return Kink(x1, top), Kink(x2, top)
    left = snap(min(x1, x2) - KINK_OFF_MM)
    return Kink(left, y1), Kink(left, y2)


ELBOWS = ("one, level first", "one, upright first", "two, level first", "two, upright first")


def with_elbow(shape: Arrow, how: str) -> Arrow:
    """The line as a right-angle elbow: one kink (level first: the kink above or below the end, else beside the start) or two
    kinks with the middle segment halfway across, `how` one of ELBOWS; any bend goes."""
    (x1, y1), (x2, y2) = (shape.x1, shape.y1), (shape.x2, shape.y2)
    if how == "one, level first":
        kinks = (Kink(x2, y1),)
    elif how == "one, upright first":
        kinks = (Kink(x1, y2),)
    elif how == "two, level first":
        mid = snap((x1 + x2) / 2)
        kinks = (Kink(mid, y1), Kink(mid, y2))
    elif how == "two, upright first":
        mid = snap((y1 + y2) / 2)
        kinks = (Kink(x1, mid), Kink(x2, mid))
    else:
        raise ValueError(f"unknown elbow {how!r}")
    points = [(x1, y1), *((k.x, k.y) for k in kinks), (x2, y2)]
    if any(math.dist(a, b) < KINK_NEAR_MM for a, b in zip(points, points[1:])):
        kinks = _apart(shape, len(kinks))
    label = min(shape.label_segment, len(kinks))
    return tied(replace(shape, bend=0.0, looseness=1.0, kinks=kinks, label_segment=label))
