# TikZ drawing

Draw on the slide preview in [SlideMage](https://slidemage.org/): rectangles, ellipses and arrows, placed with the
mouse, moved and resized with handles. The plugin writes the drawing into the slide as one block of plain TikZ, in
millimetres from the page's top-left corner, which you can edit by hand; the next time you draw, your edits are kept.

- **Draw** with the button above the preview: pick Rectangle, Ellipse or Arrow and drag, or click for a default size.
  Positions snap to 0.5 mm.
- **Style:** SlideMage's marker red and `thick` by default, no fill; change colour (a custom colour too) and
  thickness per shape.
- **Reveal steps:** a shape can appear at a later step of the slide (`\deckrevealfinal`).
- Undo is the Source view's: every change is one undo step there.

Needs SlideMage 1.2 or later.
## Development` heading, with what your plugin does: the
   website shows that part as the plugin's description. Keep a `## Development` section; everything from
   there on stays on GitHub.
6. Replace `website/icon.svg` (an SVG without scripts, or `website/icon.png`, square, at least 128 px), and
   add up to 6 screenshots as `website/screenshots/*.png` (at most 1 MB each), if you like.
7. Start `CHANGELOG.md` with your first version, and check that the license (`LICENSE`, GPL-3.0-or-later
   here) is the one you want; it must be GPL-compatible.

Then release (below) and [submit the plugin](https://slidemage.org/plugins/submit/).

## Development

`python build.py --check` checks the plugin against the catalogue's conventions: `plugin.toml`, the package
and its `activate(host)`, the imports, no compiled files, and a `CHANGELOG.md` entry for the version. The
**Check** workflow runs it on every push.

`python build.py` checks and then builds `dist/<id>-<version>.smplugin` (a zip of `plugin.toml`, `LICENSE`
and the package) and its `.sha256`. The build is reproducible: the same files always give the same hash.

`tests/test_smoke.py` loads the plugin through SlideMage's own loader. Run it against a SlideMage checkout:
`PYTHONPATH=<SlideMage>/src:. python -m pytest -q`. Add your own tests beside it.

### Looking like SlideMage

Build your UI from the host's widgets (`host.Card`, `host.Chip(..., mono=True)`, `host.Label`,
`host.IconButton(..., faint=True)` with `set_faint`); they follow the app's theme by themselves. For
anything you style or paint yourself, read the values from `host.theme()` rather than writing numbers:

```python
t = host.theme()
layout.setContentsMargins(t.space_xl, t.space_xl, t.space_xl, t.space_xl)
layout.setSpacing(t.space_md)
title.setStyleSheet(f"QLabel#myTitle {{ font-size: {t.font_heading}px; color: {t.text}; }}")
button.setIcon(host.icon("refresh", t.text_2))
dot_color = t.accents["teal"]          # categories; red and amber mean error and warning
host.on_theme_changed(lambda tokens: restyle(tokens))   # repaint when the user switches light/dark
```

Style only your own object names (`setObjectName("myTitle")`); SlideMage's internal ones are not API.
These need `requires_slidemage = ">=0.14.36"`. SlideMage's plugin guide (`docs/PLUGIN_GUIDE.md`) has the
full list.
See the [SlideMage design handbook](https://github.com/SlideMage/SlideMage/tree/main/docs/design-handbook) for
colour roles, scales and themed widget examples.

### Logging

`host.log(message, level="info")` writes to SlideMage's own log, under the area `plugins.<id>`; `level` is
`"debug"`, `"info"`, `"warning"` or `"error"`. `host.debug_enabled()` says whether the user has turned the
debug log on. Both need `requires_slidemage = ">=0.13.5"`. Check `debug_enabled()` before building an
expensive debug line, so the plugin stays quiet while the user has it off:

```python
if host.debug_enabled():
    host.log(f"loaded {len(items)} items", level="debug")
```

### Releasing a version

1. Raise `version` in `plugin.toml` and add a line to the end of `CHANGELOG.md`:
   `v1.2.0 (2026-11-02, reason): What changed.`
2. Commit, then tag and push: `git tag v1.2.0 && git push origin v1.2.0`.
3. The **Release** workflow checks that the tag matches the version, builds the asset and publishes the
   GitHub release with it.

A published version never changes: never replace or delete its asset; a fix is a new version. Drafts and
pre-releases are not listed in the catalogue.
