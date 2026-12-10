"""A word pinned in math keeps its math font (user, 2026-12-10, slide hes: a pinned number in a formula got the text
font, since TikZ sets a node's content as text): it is wrapped as \\SMTikzword{tdw1}{$0.04$}."""
from __future__ import annotations

import pytest

from tikz_draw import pins

HES = "\\item $\\tilde{r}_P - r_f = 0.04 + 1.4\\left(\\tilde{r}_M-r_f\\right)$ and 0.04 in text"


@pytest.mark.parametrize("text, word, expected", [
    ("a $x = 5$ b", "5", True),
    ("a $x$ 5 b", "5", False),
    ("$$x = 5$$ 5", "5", True),
    ("\\(x = 5\\) b", "5", True),
    ("\\[x = 5\\] b", "5", True),
    ("\\begin{align*} x &= 5 \\end{align*}", "5", True),
    ("\\begin{itemize} 5 \\end{itemize}", "5", False),
    ("$x = \\text{5 apples}$", "5", False),
    ("\\$5 costs", "5", False),
    ("% $x\n5", "5", False),
])
def test_in_math(text, word, expected):
    assert pins.in_math(text, text.index(word)) is expected


def test_a_word_in_math_is_wrapped_in_dollars_and_unwrapped_as_it_was():
    start = HES.index("0.04")
    wrapped = pins.wrap(HES, start, start + 4, "tdw1")
    assert "= \\SMTikzword{tdw1}{$0.04$} + 1.4" in wrapped
    assert pins.unwrap(wrapped, "tdw1") == HES
    assert pins.unwrap_unused(wrapped) == HES
    text_start = HES.rindex("0.04")
    plain = pins.wrap(HES, text_start, text_start + 4, "tdw2")
    assert "\\SMTikzword{tdw2}{0.04} in text" in plain and pins.unwrap(plain, "tdw2") == HES


def test_wrappers_made_before_hold_their_math_word_in_dollars_once_the_text_changes():
    old = "$r = \\SMTikzword{tdw1}{0.04} + x$ (tdw1.south) and \\SMTikzword{mine}{0.04} $\\SMTikzword{tdw2}{$y$}$" \
          " (tdw2) (mine)"
    kept = pins.unwrap_unused(old)
    assert "\\SMTikzword{tdw1}{$0.04$}" in kept                 # in math: now in $...$
    assert "\\SMTikzword{mine}{0.04}" in kept                   # not in math, and the author's own
    assert "\\SMTikzword{tdw2}{$y$}" in kept                    # already in $...$
    assert pins.unwrap_unused(kept) == kept
