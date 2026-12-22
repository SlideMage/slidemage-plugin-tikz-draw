# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""End to end in SlideMage (1.2 or later), LaTeX left out: SlideMage's loader loads the plugin, its button sits above a
real Preview pane, and a rectangle dragged over the shown page is saved into the slide's file by the real host.

Run against a SlideMage checkout: PYTHONPATH=<SlideMage>/src:. python -m pytest -q
"""
from __future__ import annotations

import gc
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

loader = pytest.importorskip("slidemage.plugins.loader")
pytest.importorskip("slidemage.ui.workspace.preview_tools")      # SlideMage 1.2: preview tools
import pymupdf  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from tikz_draw.tikz_write import BOX_CLOSING  # noqa: E402
from slidemage import background_renders, preview_target  # noqa: E402
from slidemage.plugins import session  # noqa: E402
from slidemage.plugins.manifest import read_manifest  # noqa: E402
from slidemage.project import ProjectContext  # noqa: E402
from slidemage.ui import app as app_module  # noqa: E402
from slidemage.ui.kit.theme import ThemeManager  # noqa: E402
from slidemage.ui.workspace import preview_view  # noqa: E402
from slidemage.ui.workspace.state import WorkspaceState  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SLIDE = "\\setSlideVersion{1-0-0}\n\\begin{standardframe}{T}\n\tText.\n\\end{standardframe}\n"
MM = 72 / 25.4


def wait_for(done, timeout=10.0):
    deadline = time.monotonic() + timeout
    while not done() and time.monotonic() < deadline:
        QTest.qWait(10)
    assert done()


@pytest.fixture
def pane(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    package = read_manifest(ROOT).id.replace("-", "_")
    for name in [n for n in sys.modules if n == package or n.startswith(package + ".")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(loader.project, "config_dir", lambda: tmp_path / "config")
    monkeypatch.setattr(loader, "plugins_dir", lambda: tmp_path / "plugins")
    monkeypatch.setenv(loader.PATH_ENV, str(ROOT))
    ctx = ProjectContext.at(tmp_path / "proj")
    path = ctx.slides_dir / "abc-EN-T-current.tex"
    path.parent.mkdir(parents=True)
    path.write_text(SLIDE, encoding="utf-8", newline="")
    app_module.load_plugins(ctx)
    assert [p.id for p in session.active()] == ["tikz-draw"]
    launched = []
    monkeypatch.setattr(preview_view, "Thread", lambda **kw: SimpleNamespace(start=lambda: launched.append(kw["args"])))
    app = SimpleNamespace(theme=ThemeManager(), log=lambda *_: None, project=ctx)
    view = preview_view.PreviewPane(app, WorkspaceState(ctx), lambda: None)
    view.resize(1000, 700)
    view.show()
    view.show_slide(preview_target.for_path(ctx, path), None, "T", "")
    yield view, path, launched, tmp_path
    view._dispose()
    view.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    session.set_loaded([])
    gc.collect()


def render(view, launched, tmp_path, monkeypatch):
    folder = tmp_path / "proj" / ".temp"
    folder.mkdir(exist_ok=True)
    pdf = folder / "slide.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=160 * MM, height=90 * MM)
        doc.save(pdf)
    pdf.with_suffix(".inputs.json").write_text("[]")
    monkeypatch.setattr(preview_target, "render_text", lambda *a, **kw: pdf)
    monkeypatch.setattr(background_renders, "RENDER_OTHER_VIEWS", False)
    view._renders.renderer(view.preview_target().context).gate.force()
    view.render_after_save()
    QTest.qWait(20)
    view._run(*launched[-1])
    assert view._last_request.done.wait(10)


def test_a_rectangle_drawn_over_the_preview_lands_in_the_slide(pane, monkeypatch):
    view, path, launched, tmp_path = pane
    button = view.tools.buttons[("tikz-draw", "draw")]
    assert button.toolTip() == "Draw on the slide"
    button.click()
    overlay = view.tools.overlay
    render(view, launched, tmp_path, monkeypatch)
    wait_for(lambda: overlay.page is not None and overlay.page.size_pt[0] == pytest.approx(160 * MM))
    assert overlay.editable(), overlay.reason.text()

    x, y, w, h = overlay.context.page_rect()

    def at(x_mm, y_mm):
        return QPoint(round(x + x_mm / 160 * w), round(y + y_mm / 90 * h))

    overlay.set_tool("rect")
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(20, 30))
    QTest.mouseMove(overlay, at(60, 50))
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(60, 50))
    text = path.read_text(encoding="utf-8")
    assert "\t\t\\draw[line width=1pt] (20,30) rectangle (60,50);" in text
    assert text.startswith("\\setSlideVersion{1-0-0+}\n\\begin{standardframe}{T}\n\tText.\n\t% TikZ drawing")
    assert text.endswith("\\end{tikzpicture}}\n\t" + BOX_CLOSING + "\n\\end{standardframe}\n")     # last in the frame: on top
