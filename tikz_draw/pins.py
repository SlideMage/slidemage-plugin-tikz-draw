# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Arrow ends pinned to words: the slide's \\SMTikzword wrappers, where their words are on the page, and changing
the text to wrap or unwrap a word. Pure Python, no Qt; texts have "\\n" line ends.

The framework's \\SMTikzword{name}{text} (SlideMage_base.tex) typesets `text` as a TikZ node called `name` that other
pictures with `remember picture` can point at, so the drawing's block writes a pinned end as "(name.anchor)". The
plugin names the words it wraps "tdw1", "tdw2", ... and unwraps such a word once nothing in the slide refers to it;
a word the author wrapped under another name is never unwrapped.

Where a node is on the page comes from SlideMage's page words (PreviewPage.words, SlideMage 1.2.2-beta.2): each word
knows its place in the text the page was rendered from, so the words inside a wrapper's braces give its box.

Images work alike: the page's images (PreviewPage.images, SlideMage 1.3.7) know the command that places each. An
\\includegraphics is wrapped in \\SMTikzword like a word; \\cornerfigure, \\fitfigure and besidefigure load the file
themselves and set it as a TikZ node, which their option node={name=tdw1} names.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .model import ANCHORS, Reveal

PREFIX = "tdw"
MACRO = "\\SMTikzword"
WRAPPER_RE = re.compile(r"\\SMTikzword\s*\{\s*([A-Za-z][\w-]*)\s*\}\s*\{")
# An overlay specification around a word: \deckreveal[2]{...}, \deckrevealfinal[2]{...}, \visible<2->{...},
# \uncover<2->{...}, \only<2->{...}, and \item<2-> for the rest of its item.
REVEAL_OPENERS = (
    re.compile(r"\\(?:deckrevealfinal|deckreveal)\s*\[\s*(\d+)[^\]]*\]\s*\{"),
    re.compile(r"\\(?:visible|uncover|only|onslide)\s*<\s*(\d+)[^>]*>\s*\{"),
)
ITEM_RE = re.compile(r"\\item\s*<\s*(\d+)[^>]*>")
PAUSE_RE = re.compile(r"\\(?:pause|conditionalpause)\b")
FRAME_START_RE = re.compile(r"\\begin\s*\{\w*frame\}")
MARK_RE = re.compile(r"\\SMTikzmark\s*\{\s*([A-Za-z][\w-]*)\s*\}")
# The name the plugin gives an image's node in the options of the command that places it: an option of its own, or
# added to the node options the author wrote.
NODE_OPTION_RE = re.compile(rf"\[node=\{{name=({PREFIX}\d+)\}}\]|,\s*node=\{{name=({PREFIX}\d+)\}}|,\s*name=({PREFIX}\d+)(?=\}})")
NODE_KEY_RE = re.compile(r"(?:^|,)\s*node\s*=\s*")
NODE_NAME_RE = re.compile(r"(?:^|,)\s*name\s*=\s*([A-Za-z][\w-]*)\s*(?=,|\Z)")
BASELINE = 0.78     # where the baseline lies in a word's box, from its top: about the font's ascent


@dataclass(frozen=True)
class Wrapper:
    """One \\SMTikzword in a text: the whole macro is text[start:end], its word text[inner_start:inner_end]."""

    name: str
    start: int
    end: int
    inner_start: int
    inner_end: int


def _closing(text: str, open_brace: int) -> int | None:
    """The offset of the brace that closes the one at `open_brace`; None when it is not closed."""
    depth, i = 0, open_brace
    while i < len(text):
        char = text[i]
        if char == "\\":
            i += 2
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return i
        elif char == "%":
            newline = text.find("\n", i)
            i = len(text) if newline < 0 else newline
            continue
        i += 1
    return None


def wrappers(text: str) -> list[Wrapper]:
    """Every \\SMTikzword of `text` that is not in a comment, in order."""
    found = []
    for match in WRAPPER_RE.finditer(text):
        line_start = text.rfind("\n", 0, match.start()) + 1
        if re.search(r"(?<!\\)%", text[line_start:match.start()]):
            continue
        close = _closing(text, match.end() - 1)
        if close is not None:
            found.append(Wrapper(match.group(1), match.start(), close + 1, match.end(), close))
    return found


def wrapper_at(text: str, start: int, end: int) -> Wrapper | None:
    """The wrapper whose word holds text[start:end]."""
    return next((w for w in wrappers(text) if w.inner_start <= start and end <= w.inner_end), None)


def new_name(text: str) -> str:
    """A name the text does not use yet: tdw1, tdw2, ..."""
    used = set(re.findall(rf"\b{PREFIX}(\d+)\b", text))
    number = 1
    while str(number) in used:
        number += 1
    return f"{PREFIX}{number}"


MATH_ENVIRONMENTS = ("equation", "equation*", "align", "align*", "gather", "gather*", "multline", "multline*",
                     "eqnarray", "eqnarray*", "math", "displaymath", "flalign", "flalign*", "alignat", "alignat*")
TEXT_IN_MATH_RE = re.compile(r"\\(?:text|textrm|textbf|textit|mbox|hbox|intertext)\s*\{")


def in_math(text: str, position: int) -> bool:
    """Whether text[position] is in math mode: between $...$, $$...$$, \\(...\\), \\[...\\] or in a math environment
    (equation, align, ...), and not in a \\text{...} inside it. Comments are skipped."""
    math, i = False, 0
    while i < position:
        char = text[i]
        if char == "%":
            newline = text.find("\n", i)
            i = len(text) if newline < 0 else newline
            continue
        if char == "\\":
            two = text[i:i + 2]
            if two in ("\\(", "\\["):
                math = True
            elif two in ("\\)", "\\]"):
                math = False
            elif match := re.compile(r"\\(begin|end)\s*\{([^}]*)\}").match(text, i):
                if match.group(2).strip() in MATH_ENVIRONMENTS:
                    math = match.group(1) == "begin"
                i = match.end()
                continue
            elif math and (match := TEXT_IN_MATH_RE.match(text, i)):
                close = _closing(text, match.end() - 1)
                if close is not None and close >= position:
                    return False            # in text inside math
                i = (close + 1) if close is not None else match.end()
                continue
            i += 2
            continue
        if char == "$":
            math = not math
            i += 2 if text[i:i + 2] == "$$" else 1
            continue
        i += 1
    return math


def wrap(text: str, start: int, end: int, name: str) -> str:
    """`text` with text[start:end] wrapped as the node `name`. In math, the word goes in $...$ inside the node, whose
    content TikZ sets as text (user, 2026-12-10: a pinned number in a formula got the text font)."""
    word = text[start:end]
    if in_math(text, start):
        word = f"${word}$"
    return f"{text[:start]}{MACRO}{{{name}}}{{{word}}}{text[end:]}"


def _word(text: str, wrapper: Wrapper) -> str:
    """The wrapper's word as it was before wrap: without the $...$ wrap put around a word in math."""
    word = text[wrapper.inner_start:wrapper.inner_end]
    if len(word) > 2 and word[0] == "$" and word[-1] == "$" and "$" not in word[1:-1] and in_math(text, wrapper.start):
        return word[1:-1]
    return word


def math_kept(text: str) -> str:
    """`text` with the plugin's wrappers (tdw1, ...) in math holding their word in $...$, so it keeps its math font
    (wrappers made before 0.9.4 held the bare word)."""
    for wrapper in reversed(wrappers(text)):
        word = text[wrapper.inner_start:wrapper.inner_end]
        if re.fullmatch(rf"{PREFIX}\d+", wrapper.name) and word.strip() and "$" not in word \
                and in_math(text, wrapper.start):
            text = text[:wrapper.inner_start] + f"${word}$" + text[wrapper.inner_end:]
    return text


def _options(command: str) -> tuple[int, int] | None:
    """[start, end) of the content of the [...] of an image command, None without one."""
    match = re.match(r"\\(?:begin\s*\{\w+\}|[A-Za-z]+\*?)\s*\[", command)
    if match is None:
        return None
    depth, i = 0, match.end()
    while i < len(command):
        if command[i] == "\\":
            i += 1
        elif command[i] == "]" and depth == 0:
            return match.end(), i
        else:
            depth += (command[i] == "{") - (command[i] == "}")
        i += 1
    return None


def _node_options(command: str) -> tuple[int, int] | None:
    """[start, end) of what the node={...} option of an image command holds, None without one."""
    options = _options(command)
    if options is None:
        return None
    # Outside any braces: a node= in another option's value is not this one.
    flat, depth = [], 0
    for char in command[slice(*options)]:
        depth -= char == "}"
        flat.append(char if depth == 0 or (depth == 1 and char == "{") else " ")
        depth += char == "{"
    match = NODE_KEY_RE.search("".join(flat))
    if match is None:
        return None
    start = options[0] + match.end()
    if command[start:start + 1] == "{":
        close = _closing(command, start)
        return (start + 1, close) if close is not None else None
    end = re.compile(r"[,\]]").search(command, start)
    return start, end.start() if end is not None else options[1]


def image_node(text: str, start: int, end: int) -> str | None:
    """The name of the node that holds the image placed by the command text[start:end]: the \\SMTikzword around it, or
    the name its node options give; None without one."""
    wrapper = wrapper_at(text, start, end)
    if wrapper is not None:
        return wrapper.name
    node = _node_options(text[start:end])
    match = NODE_NAME_RE.search(text[start:end][slice(*node)]) if node is not None else None
    return match.group(1) if match is not None else None


def name_image(text: str, start: int, end: int, name: str) -> str:
    """`text` with the image placed by the command text[start:end] set as the node `name`."""
    command = text[start:end]
    if command.startswith("\\includegraphics"):
        return f"{text[:start]}{MACRO}{{{name}}}{{{command}}}{text[end:]}"
    options, node = _options(command), _node_options(command)
    if node is not None:
        inner = command[slice(*node)]
        braced = command[node[0] - 1] == "{"
        inner = f"{inner}, name={name}" if inner.strip() else f"name={name}"
        command = command[:node[0]] + (inner if braced else f"{{{inner}}}") + command[node[1]:]
    elif options is not None:
        comma = ", " if command[slice(*options)].strip() else ""
        command = f"{command[:options[1]]}{comma}node={{name={name}}}{command[options[1]:]}"
    else:
        head = re.match(r"\\(?:begin\s*\{\w+\}|[A-Za-z]+\*?)", command).end()
        command = f"{command[:head]}[node={{name={name}}}]{command[head:]}"
    return text[:start] + command + text[end:]


def unwrap(text: str, name: str) -> str:
    """`text` with the wrapper called `name` replaced by its word (unchanged when there is none)."""
    for w in wrappers(text):
        if w.name == name:
            return text[:w.start] + _word(text, w) + text[w.end:]
    return text


def _referred(text: str, name: str, start: int, end: int) -> bool:
    """Whether anything outside text[start:end], which names the node `name`, refers to it: "(tdw1)", "(tdw1.south)",
    "(20,0 |- tdw1.south)"."""
    return re.search(rf"[(|-]\s*{re.escape(name)}\s*[.)]", text[:start] + text[end:]) is not None


def unwrap_unused(text: str) -> str:
    """`text` without the plugin's wrappers and image names (tdw1, tdw2, ...) that nothing refers to any more."""
    for wrapper in reversed(wrappers(text)):
        if re.fullmatch(rf"{PREFIX}\d+", wrapper.name) and not _referred(text, wrapper.name, wrapper.start, wrapper.end):
            text = text[:wrapper.start] + _word(text, wrapper) + text[wrapper.end:]
    for match in reversed(list(NODE_OPTION_RE.finditer(text))):
        if not _referred(text, next(filter(None, match.groups())), *match.span()):
            text = text[:match.start()] + text[match.end():]
    return math_kept(text)


def same_place(rendered: str, current: str, start: int, end: int) -> tuple[int, int] | None:
    """Where rendered[start:end] (a word or an image command of the text the page was rendered from) is in `current`,
    the slide's text now: the same span when the texts are equal, else the same occurrence of it, a word as a whole word
    (the second "revenue" stays the second); None when the current text no longer has it."""
    if rendered == current:
        return start, end
    word = rendered[start:end]
    pattern = re.compile(re.escape(word) if word.startswith("\\") else rf"(?<!\w){re.escape(word)}(?!\w)")
    occurrence = sum(1 for m in pattern.finditer(rendered) if m.start() < start)
    for k, match in enumerate(pattern.finditer(current)):
        if k == occurrence:
            return match.start(), match.end()
    return None


# -- the page ------------------------------------------------------------------------------------------------------

def boxes(text: str | None, words, images=None) -> dict[str, tuple[float, float, float, float]]:
    """name -> the box (x0, y0, x1, y1, PDF points from the page's top left) of each wrapped word and named image on
    the page: the page words (and images) whose place in `text` (the text the page was rendered from) lies inside the
    wrapper's braces, and the images whose command names their node."""
    if not text or not (words or images):
        return {}
    words, images = words or (), [image for image in images or () if image.source is not None]
    found: dict[str, tuple[float, float, float, float]] = {}
    for wrapper in wrappers(text):
        inside = [w.box for w in (*words, *images) if w.source is not None
                  and wrapper.inner_start <= w.source[0] and w.source[1] <= wrapper.inner_end]
        if inside:
            found[wrapper.name] = (min(b[0] for b in inside), min(b[1] for b in inside),
                                   max(b[2] for b in inside), max(b[3] for b in inside))
    for image in images:
        name = image_node(text, *image.source)
        if name is not None:
            found.setdefault(name, image.box)
    # \SMTikzmark{name} is a point 2 pt above the baseline where the next word starts: a box of no size there.
    for match in MARK_RE.finditer(text):
        after = [w for w in words if w.source is not None and w.source[0] >= match.end()]
        if after and match.group(1) not in found:
            x0, y0, _, y1 = min(after, key=lambda w: w.source[0]).box
            baseline = y0 + BASELINE * (y1 - y0)
            found[match.group(1)] = (x0, baseline - 2, x0, baseline - 2)
    return found


def anchor_point(box: tuple[float, float, float, float], anchor: str | None) -> tuple[float, float]:
    """Where `anchor` of a node with this box is (same units, y down); the center for None."""
    x0, y0, x1, y1 = box
    x = x0 if "west" in (anchor or "") else x1 if "east" in (anchor or "") else (x0 + x1) / 2
    y = y0 if "north" in (anchor or "") else y1 if "south" in (anchor or "") else (y0 + y1) / 2
    return x, y


def nearest_anchor(box: tuple[float, float, float, float], x: float, y: float) -> str:
    """The anchor of the box nearest the point."""
    return min((a for a in ANCHORS if a != "center"),
               key=lambda a: (anchor_point(box, a)[0] - x) ** 2 + (anchor_point(box, a)[1] - y) ** 2)


def first_step(text: str, position: int) -> int | None:
    """The first reveal step the text at `position` shows on, when an overlay specification around it says so
    (\\deckreveal[2]{...}, \\visible<2->{...}, \\item<2->) or pauses come before it (\\pause,
    \\conditionalpause[...]: one step each); None when nothing limits it."""
    best = None
    frame = FRAME_START_RE.search(text, 0, position)
    pauses = 0
    for line in text[frame.end() if frame else 0:position].split("\n"):
        pauses += len(PAUSE_RE.findall(re.split(r"(?<!\\)%", line, maxsplit=1)[0]))
    if pauses:
        best = 1 + pauses
    for opener in REVEAL_OPENERS:
        for match in opener.finditer(text, 0, position):
            close = _closing(text, match.end() - 1)
            if close is not None and match.end() <= position < close:
                best = max(best or 0, int(match.group(1)))
    for match in ITEM_RE.finditer(text, 0, position):        # an item runs to the next \item or its list's end
        following = re.search(r"\\item\b|\\end\s*\{(?:itemize|enumerate|description)\}", text[match.end():position])
        if following is None:
            best = max(best or 0, int(match.group(1)))
    return best


def inherited_reveal(reveal: Reveal | None, step: int | None) -> Reveal | None:
    """The reveal of an arrow pinned to a word that shows from `step` on: the arrow's own when it has one (the user
    chose it) or the word shows from the start; else from that step on, as the editor writes reveals."""
    if reveal is not None or step is None or step <= 1:
        return reveal
    return Reveal(step)
