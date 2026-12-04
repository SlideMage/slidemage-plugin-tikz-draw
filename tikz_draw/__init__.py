# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""TikZ drawing: draw rectangles, ellipses and arrows on the slide preview; the slide gets one plain TikZ block.

Everything but overlay.py is pure Python: model, geometry, tikz_write/tikz_read and source_block.
"""


def activate(host) -> None:
    """Register the preview tool: a button above the Preview's page that lays the drawing overlay over it."""
    from .overlay import DrawOverlay

    host.add_preview_tool("draw", "Draw on the slide", "draw", lambda context: DrawOverlay(host, context))
