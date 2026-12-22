# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""The drawing's block in a slide's text: find it, read it, put a drawing in (inserting the block before the line that
closes the frame when the slide has none, so it is typeset last and lies on top), take it out. Pure Python, no Qt; texts have "\\n" line ends
(Host.slide_text gives them so).

The block is found by its comment line ("% TikZ drawing ...") with the pictures after it; another comment that starts
with these words, such as a slide's header, is not one (_block_start). From there it runs over the line that opens the
box without size around the pictures (tikz_write.BOX_OPENING; blocks written before 2026-12-22 have none and keep
their form), over the described pictures
(illustrations.py: one \\vbox{...tikzillustration...} each, if any) to the end of the line with the first
\\end{tikzpicture}, the picture of the slide's other shapes, and the line that closes the box. A comment line whose pictures cannot be read (the
\\vbox wrapper or the picture removed by hand) makes the slide's drawing not editable here: BlockError, and nothing is
written.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .illustrations import ids, part
from .model import Drawing
from .tikz_read import Block, read_block, read_line, write_block
from .tikz_write import BOX_CLOSING, BOX_OPENING, new_block, new_illustration

COMMENT_PREFIX = "% TikZ drawing"
COMMENT_RE = re.compile(r"^[ \t]*" + re.escape(COMMENT_PREFIX) + r"\b(?P<rest>[^\n]*)", re.MULTILINE)
# The comment as the plugin writes it (every build so far), or cut down to its first words: a drawing's even when no
# picture can be read after it.
OWN_COMMENT_RE = re.compile(r"\s*(?:\(the TikZ drawing plugin\b.*)?$")
TOO_CHANGED = "This slide's drawing was changed by hand too much to edit here."
NO_FRAME = "This slide has no frame environment to draw in."
FRAME_RE = re.compile(r"^([ \t]*)\\begin\{(\w*frame)\}", re.MULTILINE)
FRAME_MARK_RE = re.compile(r"\\(begin|end)\{\w*frame\}")
WRAPPER = r"\s*\\vbox\s+to\s+0pt\s*\{\s*\\vss\s*"
BOX_OPENING_RE = re.compile(r"[ \t]*(?:\\relax\s*)?\\edef\\tdrawskip\b[^\n]*\\hbox\s+to\s+0pt\s*\{[ \t]*(?:%[^\n]*)?\n")
BOX_CLOSING_RE = re.compile(r"\s*\\hss\s*\}[^\n]*(?:\n|$)")
ILLUSTRATION_OPENING_RE = re.compile(WRAPPER + r"\\begin\{tikzillustration\}")
ILLUSTRATION_ID_RE = re.compile(r"\\begin\{tikzillustration\}\s*(?:\[[^\]]*\])?\s*\{([^{}]*)\}")
ILLUSTRATION_END = "\\end{tikzillustration}"
# A pause before the block (\pause, \conditionalpause[...], or \onslide<...> without braces) would leave it to the
# last step and, on the steps before, misplace its remember-picture shapes; "\onslide<1->" before the pictures puts
# the block back on every step, its shapes' own reveals (\deckreveal[2]{...}) still working.
PAUSE_RE = re.compile(r"\\(?:pause|conditionalpause)\b|\\onslide\s*<[^>]*>(?!\s*\{)")
EVERY_STEP = "\\onslide<1->"
EVERY_STEP_RE = re.compile(r"[ \t]*\\onslide\s*<\s*1\s*-\s*>[^\n]*\n")
PICTURE_RE = re.compile(WRAPPER + r"\\begin\{(?:tikzpicture|tikzillustration)\}")


class BlockError(Exception):
    """The slide's drawing cannot be edited here; str() is ready to show."""


@dataclass(frozen=True)
class Found:
    """The block's span in the text (from its comment line's start to after its last line's line break) and what
    was read from it: the comment line, the described pictures (id, block) and the picture of the slide's other
    shapes (`block`); `box` is the line that opens the box around the pictures and `tail` the one that closes it (""
    in a block written before there was one)."""

    start: int
    end: int
    block: Block
    pictures: tuple[tuple[str, Block], ...] = ()
    comment: str = ""
    box: str = ""
    tail: str = ""

    @property
    def drawing(self) -> Drawing:
        """Every item: the described pictures' (each with its id), then the others; every custom color."""
        items, colors = [], list(self.block.drawing.colors)
        for name, block in self.pictures:
            items += [replace(item, illustration=name) for item in block.drawing.items]
            colors += [c for c in block.drawing.colors if c[0] not in {n for n, _ in colors}]
        return Drawing(tuple(items) + self.block.drawing.items, tuple(colors))


def _pictures_start(text: str, position: int) -> tuple[str, int]:
    """After the comment line that ends at `position`: the line that opens the box ("" without one), and the offset
    where the pictures start (past "\\onslide<1->")."""
    box = BOX_OPENING_RE.match(text, position)
    position = box.end() if box is not None else position
    every = EVERY_STEP_RE.match(text, position)
    return box.group(0) if box is not None else "", every.end() if every is not None else position


def _block_start(text: str) -> int | None:
    """The start of the block's comment line: the first one a picture follows, whatever its wording after "% TikZ
    drawing"; else (the pictures were changed by hand) the first in the plugin's own wording. A slide's header such as
    "% TikZ drawing plugin, manual slide ..." is neither."""
    comments = list(COMMENT_RE.finditer(text))
    for match in comments:
        if PICTURE_RE.match(text, _pictures_start(text, _line_end(text, match.end()))[1]):
            return match.start()
    return next((m.start() for m in comments if OWN_COMMENT_RE.match(m.group("rest"))), None)


def _line_end(text: str, position: int) -> int:
    """The offset after the line break of the line holding `position` (the text's end if it has none)."""
    newline = text.find("\n", position)
    return len(text) if newline < 0 else newline + 1


def find(text: str) -> Found | None:
    """The slide's block; None when it has none. BlockError when its comment line is there but its picture cannot
    be read."""
    start = _block_start(text)
    if start is None:
        return None
    after_comment = _line_end(text, start)
    pictures, (box, position) = [], _pictures_start(text, after_comment)
    while ILLUSTRATION_OPENING_RE.match(text, position):
        close = text.find(ILLUSTRATION_END, position)
        name = ILLUSTRATION_ID_RE.search(text, position, close if close >= 0 else len(text))
        if close < 0 or name is None or not name.group(1).strip():
            raise BlockError(TOO_CHANGED)
        stop = _line_end(text, close)
        block = read_block(text[position:stop], "tikzillustration")
        if block is None:
            raise BlockError(TOO_CHANGED)
        pictures.append((name.group(1).strip(), block))
        position = stop
    opening = re.compile(WRAPPER + r"\\begin\{tikzpicture\}").match(text, position)
    end_tag = text.find("\\end{tikzpicture}", position)
    if opening is None or end_tag < 0:
        raise BlockError(TOO_CHANGED)
    end = _line_end(text, end_tag)
    block = read_block(text[position:end])
    if block is None:
        raise BlockError(TOO_CHANGED)
    tail = ""
    if box:
        closing = BOX_CLOSING_RE.match(text, end)
        if closing is None:
            raise BlockError(TOO_CHANGED)
        tail, end = closing.group(0), closing.end()
    return Found(start, end, block, tuple(pictures), text[start:after_comment], box, tail)


def drawing_of(text: str) -> Drawing:
    """The slide's drawing; an empty one when it has no block. BlockError as find()."""
    found = find(text)
    return found.drawing if found is not None else Drawing()


def item_spans(text: str) -> list[tuple[int, int] | None]:
    """For each item of the slide's drawing, in order, the [start, end) of its line in `text`; None for one whose line
    is not found (written on the line that opens the picture). BlockError as find()."""
    found = find(text)
    if found is None:
        return []
    lines, position = [], found.start
    for raw in text[found.start:found.end].split("\n"):
        lines.append((read_line(raw), (position, position + len(raw))))
        position += len(raw) + 1
    spans, after = [], 0
    for item in found.drawing.items:
        plain = replace(item, illustration=None)
        at = next((k for k in range(after, len(lines)) if lines[k][0] == plain), None)
        spans.append(lines[at][1] if at is not None else None)
        after = at + 1 if at is not None else after
    return spans


def shape_at(rendered: str, drawing: Drawing, start: int, end: int) -> int | None:
    """The index of the shape of `drawing` (the slide's drawing now) whose line holds rendered[start:end] in the text
    the page on show was typeset from (shape_span); None for a place outside the drawing."""
    found = find(rendered) if COMMENT_PREFIX in rendered else None
    if found is None or not (found.start <= start and end <= found.end):
        return None
    old, lines = found.drawing.items, item_spans(rendered)         # read once: this runs while the pointer moves
    spans = ((k, _shape_span(old, lines, drawing, k)) for k, _ in drawing.shapes)
    return next((k for k, span in spans if span is not None and span[0] <= start and end <= span[1]), None)


def shape_span(rendered: str, drawing: Drawing, index: int) -> tuple[int, int] | None:
    """Where the line of the shape at `index` of `drawing` (the slide's drawing now) is in `rendered`, the text the
    page on show was typeset from, which may be older: the shape of the same kind and text there (the second of two
    alike stays the second), else (its text was changed since) the one at the same index; None without one."""
    try:
        old, spans = drawing_of(rendered).items, item_spans(rendered)
    except BlockError:
        return None
    return _shape_span(old, spans, drawing, index)


def _shape_span(old, spans, drawing: Drawing, index: int) -> tuple[int, int] | None:
    """shape_span for the items `old` of the older text and their lines `spans`."""
    shape = drawing.items[index]

    def alike(item) -> bool:
        return type(item) is type(shape) and getattr(item, "text", None) == getattr(shape, "text", None)

    rank = sum(1 for item in drawing.items[:index] if alike(item))
    same = [k for k, item in enumerate(old) if alike(item)]
    if rank < len(same):
        return spans[same[rank]]
    return spans[index] if index < len(old) and type(old[index]) is type(shape) else None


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




def _frame(text: str) -> tuple[re.Match, int] | None:
    """The first frame's \\begin match and the offset after its opening line (its arguments included); None
    without one. A commented-out frame line does not count."""
    for match in FRAME_RE.finditer(text):
        return match, _line_end(text, _skip_arguments(text, match.end()) - 1)
    return None


def _content_indent(text: str, match: re.Match, after: int) -> str:
    """The frame's content indentation: its first non-empty content line's, else the opening line's plus a tab."""
    for line in text[after:].split("\n"):
        if line.strip() and not line.lstrip().startswith("\\end{"):
            return line[:len(line) - len(line.lstrip())]
    return match.group(1) + "\t"


def _commented(text: str, position: int) -> bool:
    """Whether `position` is in a comment: an unescaped % comes before it on its line."""
    return re.search(r"(?<!\\)%", text[text.rfind("\n", 0, position) + 1:position]) is not None


def _closing(text: str, match: re.Match) -> int | None:
    """Where the frame opened by `match` closes: the start of its \\end{...frame}'s line, or of the \\end itself when
    something else comes before it on that line (`\\note{...}\\end{standardframe}`). None when it is missing."""
    for end in re.finditer(r"\\end\{" + re.escape(match.group(2)) + r"\}", text):
        if end.start() >= match.end() and not _commented(text, end.start()):
            line = text.rfind("\n", 0, end.start()) + 1
            return line if not text[line:end.start()].strip() else end.start()
    return None


def insert_point(text: str) -> tuple[int, str]:
    """Where a new block goes: just before what closes the frame (_closing), so the drawing is typeset last and lies
    on top of everything else on the slide; the text's end when the frame is not closed. Also the frame's content
    indentation. BlockError without a frame."""
    found = _frame(text)
    if found is None:
        raise BlockError(NO_FRAME)
    match, after = found
    closing = _closing(text, match)
    position = closing if closing is not None else len(text)
    return position, _content_indent(text[:position], match, after)


def _in_frame(text: str, position: int) -> bool:
    """Whether a frame is open at `position`."""
    marks = [m.group(1) for m in FRAME_MARK_RE.finditer(text, 0, position) if not _commented(text, m.start())]
    return marks.count("begin") > marks.count("end")


def _at_frame_end(text: str, found: Found) -> bool:
    """Whether only blank lines and comments lie between the block and the line that closes its frame (or the
    text's end). Not for a block after the frame, where v1.0.0 put it when \\end{...frame} did not start its line."""
    if not _in_frame(text, found.start):
        return False
    for line in text[found.end:].split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith("%"):
            continue
        return stripped.startswith("\\end{")
    return True


def _insert(text: str, position: int, block_text: str) -> str:
    prefix = "" if position == 0 or text[position - 1] == "\n" else "\n"
    return text[:position] + prefix + block_text + text[position:]


def _paused(text: str, position: int) -> bool:
    """Whether a pause comes before `position` in the text, outside comments."""
    for line in text[:position].split("\n"):
        if PAUSE_RE.search(re.split(r"(?<!\\)%", line, maxsplit=1)[0]):
            return True
    return False


def _written(drawing: Drawing, found: Found | None, indent: str, paused: bool = False) -> str:
    """The block's text for `drawing`: the comment line, the box around the rest (a found block keeps the form it has,
    with or without it), "\\onslide<1->" when a pause comes before the block
    (`paused`), a described picture for each of its pictures, the picture of its other shapes; the found block's
    openings and closings as they were. Ends with a line break."""
    if found is None:
        comment, main = (new_block(part(drawing, None), indent) + "\n").split("\n", 1)
        comment += "\n"
        box, tail = f"{indent}{BOX_OPENING}\n", f"{indent}{BOX_CLOSING}\n"
    else:
        box, tail = found.box, found.tail
        comment, main = found.comment, write_block(found.block, part(drawing, None))
        indent = re.match(r"[ \t]*", comment).group(0)
    have = dict(found.pictures) if found is not None else {}
    pictures = [write_block(have[name], part(drawing, name)) if name in have
                else new_illustration(part(drawing, name), name, indent) for name in ids(drawing)]
    every = f"{indent}{EVERY_STEP}  % on every step, whatever pauses come before (each shape's own steps apply)\n" \
        if paused else ""
    text = comment + box + every + "".join(p if p.endswith("\n") else p + "\n" for p in pictures) + main
    if tail and not text.endswith("\n"):
        text += "\n"
    text += tail
    return text if text.endswith("\n") else text + "\n"


def with_drawing(text: str, drawing: Drawing) -> str:
    """`text` with `drawing` as the slide's drawing: its block rewritten (opening and closing as they were), inserted
    before the line that closes the frame when there is none, removed when the drawing is empty. A block elsewhere in
    the frame (earlier builds wrote it after the frame's opening line, where the slide's content covered it)
    or after the frame (_at_frame_end) moves to the frame's end. Shapes in a described picture (illustrations.py) go into its tikzillustration, before
    the picture of the others. BlockError as find() and insert_point()."""
    found = find(text)
    empty = not drawing.items
    if found is not None:
        if empty:
            return text[:found.start] + text[found.end:]
        block_text = _written(drawing, found, "", _paused(text, found.start))
        if _at_frame_end(text, found):
            if not text[:found.end].endswith("\n"):
                block_text = block_text[:-1]
            return text[:found.start] + block_text + text[found.end:]
        text = text[:found.start] + text[found.end:]
        position, _ = insert_point(text)
        return _insert(text, position, _written(drawing, found, "", _paused(text, position)))
    if empty:
        return text
    position, indent = insert_point(text)
    return _insert(text, position, _written(drawing, None, indent, _paused(text, position)))


def without_drawing(text: str) -> str:
    """`text` without the slide's block (unchanged when it has none). BlockError as find()."""
    return with_drawing(text, Drawing())
