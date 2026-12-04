# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The drawing's block in a slide's text: find it, read it, put a drawing in (inserting the block after the line that
opens the frame when the slide has none), take it out. Pure Python, no Qt; texts have "\\n" line ends
(Host.slide_text gives them so).

The block is found by its comment line ("% TikZ drawing ..."). From there it runs to the end of the line with the
first \\end{tikzpicture}. A comment line whose picture cannot be read (the \\vbox wrapper or the picture removed by
hand) makes the slide's drawing not editable here: BlockError, and nothing is written.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .model import Drawing
from .tikz_read import Block, read_block, write_block
from .tikz_write import new_block

COMMENT_PREFIX = "% TikZ drawing"
TOO_CHANGED = "This slide's drawing was changed by hand too much to edit here."
NO_FRAME = "This slide has no frame environment to draw in."
FRAME_RE = re.compile(r"^([ \t]*)\\begin\{(\w*frame)\}", re.MULTILINE)


class BlockError(Exception):
    """The slide's drawing cannot be edited here; str() is ready to show."""


@dataclass(frozen=True)
class Found:
    """The block's span in the text (from its comment line's start to after its last line's line break) and what
    was read from it."""

    start: int
    end: int
    block: Block


def _comment_line(text: str) -> int | None:
    for match in re.finditer(r"^[ \t]*" + re.escape(COMMENT_PREFIX), text, re.MULTILINE):
        return match.start()
    return None


def _line_end(text: str, position: int) -> int:
    """The offset after the line break of the line holding `position` (the text's end if it has none)."""
    newline = text.find("\n", position)
    return len(text) if newline < 0 else newline + 1


def find(text: str) -> Found | None:
    """The slide's block; None when it has none. BlockError when its comment line is there but its picture cannot
    be read."""
    start = _comment_line(text)
    if start is None:
        return None
    after_comment = _line_end(text, start)
    opening = re.match(r"\s*\\vbox\s+to\s+0pt\s*\{\s*\\vss\s*\\begin\{tikzpicture\}", text[after_comment:])
    end_tag = text.find("\\end{tikzpicture}", after_comment)
    if opening is None or end_tag < 0:
        raise BlockError(TOO_CHANGED)
    end = _line_end(text, end_tag)
    block = read_block(text[start:end])
    if block is None:
        raise BlockError(TOO_CHANGED)
    return Found(start, end, block)


def drawing_of(text: str) -> Drawing:
    """The slide's drawing; an empty one when it has no block. BlockError as find()."""
    found = find(text)
    return found.block.drawing if found is not None else Drawing()


def _skip_arguments(text: str, position: int) -> int:
    """After the frame's \\begin{...}: past its arguments ([...] and {...}, whitespace between them allowed)."""
    while True:
        rest = text[position:]
        stripped = len(rest) - len(rest.lstrip(" \t\n"))
        if not rest[stripped:stripped + 1] or rest[stripped] not in "[{":
            return position
        opener = rest[stripped]
        closer = "]" if opener == "[" else "}"
        depth, i = 0, position + stripped
        while i < len(text):
            char = text[i]
            if char == "\\":
                i += 2
                continue
            if char == opener:
                depth += 1
            elif char == closer:
                depth -= 1
                if depth == 0:
                    break
            i += 1
        else:
            return position         # unbalanced: stop before it
        position = i + 1


def insert_point(text: str) -> tuple[int, str]:
    """Where a new block goes: (the offset after the frame's opening line, its arguments included) and the frame's
    content indentation (its next non-empty line's, else the opening line's plus a tab). A commented-out frame line
    does not count. BlockError without a frame."""
    for match in FRAME_RE.finditer(text):
        after = _line_end(text, _skip_arguments(text, match.end()) - 1)
        indent = match.group(1) + "\t"
        for line in text[after:].split("\n"):
            if line.strip() and not line.lstrip().startswith("\\end{"):
                indent = line[:len(line) - len(line.lstrip())]
                break
        return after, indent
    raise BlockError(NO_FRAME)


def with_drawing(text: str, drawing: Drawing) -> str:
    """`text` with `drawing` as the slide's drawing: its block rewritten (opening and closing as they were), inserted
    after the frame's opening line when there is none, removed when the drawing is empty. BlockError as find() and
    insert_point()."""
    found = find(text)
    empty = not drawing.items
    if found is not None:
        if empty:
            return text[:found.start] + text[found.end:]
        block_text = write_block(found.block, drawing)
        if not block_text.endswith("\n") and found.end <= len(text) and text[found.end - 1:found.end] == "\n":
            block_text += "\n"
        return text[:found.start] + block_text + text[found.end:]
    if empty:
        return text
    position, indent = insert_point(text)
    prefix = "" if position == 0 or text[position - 1] == "\n" else "\n"
    return text[:position] + prefix + new_block(drawing, indent) + "\n" + text[position:]


def without_drawing(text: str) -> str:
    """`text` without the slide's block (unchanged when it has none). BlockError as find()."""
    return with_drawing(text, Drawing())
