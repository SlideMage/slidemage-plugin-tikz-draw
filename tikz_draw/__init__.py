# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""TikZ drawing: draw rectangles, ellipses and arrows on the slide preview; the slide gets one plain TikZ block.

model.py and geometry.py are pure Python; the preview tool (the overlay) is registered here once it exists.
"""


def activate(host) -> None:
    """Register the preview tool with SlideMage through host (see slidemage.plugin_api)."""
