# TikZ drawing

Draw on the slide preview in [SlideMage](https://slidemage.org/): rectangles, ellipses, circles, diamonds, triangles,
lines, arrows, block arrows and text, placed with the mouse, moved and resized with handles. The plugin writes the
drawing into the slide as one block of plain TikZ, in millimeters from the page's top-left corner, which you can edit
by hand; the next time you draw, your edits are kept.

![A flow chart drawn on a slide: two boxes and a diamond joined by lines pinned to them, with labels and one bent below, and a bent red arrow with a note; the diamond is selected and the drawing palette is above the page](docs/images/drawing.png)

The picture is the slide as SlideMage typesets it, with the editor's palette and the selected diamond's handles on
top; `tools/readme_images.py` makes it again.

The plugin brings six slides for the SlideMage manual (`manual/`): the toolbar, each tool with its button and
an example of what it draws, style and steps, pinning, and turning, arranging and describing shapes.
`tools/manual_images.py` makes their pictures and descriptions (`manual/media/`) again, typeset by SlideMage.

- **Draw** with the button above the preview: pick Rectangle (R), Ellipse (E), Diamond (D), Triangle (A), Line (L)
  or Block arrow (B) and
  drag (a block arrow from its tail to its point), or click for a default size. Positions snap to 0.5 mm; hold Shift for a square, a circle or a straight line, Alt to place freely.
- **Change** a shape with Select (V): drag it to move it, drag a handle to resize it (past the opposite side
  it turns the box over), nudge it 1 mm with the arrow keys (5 mm with Shift), remove it with Delete.
- **Select several** shapes: Shift-click adds a shape to the selection or takes it out, dragging a frame over an
  empty part of the page selects the shapes it holds whole (with Shift, as well as those selected), Ctrl+A selects
  all. Drag one of them to move them all (a line pinned to a box that moves along stays pinned); the arrow keys,
  Delete, copy and cut, and the color, thickness, line style and fill menus act on all of them; a click on one
  selects only that one. A pasted group stays selected.
  Several selected shapes have one frame around them: drag its corner or side handles to resize them together (from
  the opposite corner or side; Shift keeps the proportions), or its round handle to turn them together about the
  frame's middle (Shift: in steps of 15°). Lines turn and stretch by their ends; text keeps its size; lines pinned
  between the shapes stay pinned.
- **Line up** shapes: while you drag a shape (or several), an edge or middle that comes within a few pixels of
  another shape's edge or middle, or the page's, snaps onto it and a magenta guide shows it (Alt drags freely; a
  text lines up by its point). With several shapes selected, Align and distribute in the right-click menu lines
  them up on the left, center, right, top, middle or bottom, or spaces three or more evenly across or down (the
  outermost two stay). Shapes with a pinned end or side stay where their pins put them.
- **Diamonds and triangles** fill their box (a triangle's point at the top middle) and are written as a closed path
  of their corners, `(20,10) -- (30,15) -- (20,20) -- (10,15) -- cycle`; they take a fill, rounded corners and
  text like a rectangle (the text wraps at half the width), and lines pin to their corners and center. Their sides
  do not pin to words.
- **Rotate** a rectangle, diamond, triangle, ellipse or text: drag the round handle above it (Shift: in steps of
  15°), or pick Rotate in the right-click menu (a quarter turn either way, or upright again). It is written as
  `\draw[rotate around={30:(50,40)}] ...` about its middle, its text turned with it (`rotate=30`). A turned shape's
  sides do not pin to words, and lines pin only to its center (a rectangle's also to its first and last corner).
- **Text** on its own: pick Text (T) and click where it goes, type it, and it is written as
  `\node[align=center] at (x,y) {...}`, centered there; its color comes from the color menu, and it has a size and
  a line spacing like a shape's text. Drag it to move it; empty its text to remove it.
- **Label** a line: select it and press the Text button or double-click it. The label is written halfway along
  the line as `node[midway, sloped, above, align=center] {...}`, turned to the line's slope; it sits above the line,
  below it or on the line (text dialog, or Label place in the right-click menu), with the text's color, size and
  line spacing.
- **Curve** a line: drag the round handle in its middle sideways and the line bends into an arc, written as
  `(a) to[bend left=30] (b)` (`bend right`, and past 90 degrees a `looseness`). Drag it back onto the straight
  line, or pick Straighten in the right-click menu, to straighten it.
- **Kinks:** right-click a line and pick Add a kink here (a line has up to two from the menu), and it becomes a
  polyline written as plain TikZ, `(a) -- (50,30) -- (50,60) -- (b)`; hand-written polylines (any number of points)
  are read as lines too. Drag a kink's diamond handle to move it, right-click it for Remove this kink; Straighten
  removes them all. Right-angle elbow makes a line with one or two kinks whose segments run level and upright by
  turns; Right angles at the kinks does the same for a line with any number of kinks (a hand-written one too),
  keeping its ends and moving each kink as little as it takes. Such a line stays right-angled when you drag an end or
  a kink (hold Shift to move a kink freely). When an
  end is pinned to a word or a shape, the kink next to it is tied to it by a `let` path
  (`let \p1 = (tdw1.south), \p2 = (80,60) in (\p1) -- (\x1,60) -- (\p2)`), so the right angle survives the word moving
  when the text reflows. Kink rounding sets TikZ's `rounded corners`. A label sits halfway along the longest
  segment (where the label was first put); a kinked line offers only its ends to pin other lines to, and is not bent.
- **Text in shapes:** a rectangle, an ellipse or a block arrow can hold text: select it and click the Text button,
  or double-click it. One line per line; a bare %, # or & is escaped for you, and LaTeX works (`$x^2$`,
  `\textbf{...}`). It is written as a node in the shape's middle, `($(20,30)!0.5!(60,50)$) node[align=center,
  text width=36mm] {...}`, wrapping at the shape's width less 2 mm a side (for a shape with a pinned side or end TikZ works the width out:
  `text width={max(5mm,abs(\x2-\x1)-4mm)}`, a rectangle's corners first put in `\p1` and `\p2` by a `let`). A see-through fill leaves the text opaque.
  The text dialog also sets the text's color (the outline's by default, any color of the color menu, or a custom
  one), size (LaTeX's \tiny to \Huge) and line spacing (0.8 to double), and whether it wraps at the shape's width (on by default; off, it breaks
  only at your line breaks, which suits an ellipse). Ctrl+B and Ctrl+I put the selection in \textbf{} or
  \textit{}. Written as `text=...` and `font=\small\linespread{1.5}\selectfont` in the node's options.
- **Right-click menu:** besides cut, copy, paste, delete and the drawing order, it offers everything the shape can
  carry: line color, thickness, line style, arrow tips (lines), fill and transparency and corner rounding (where they
  apply), Text…, and with text its color, size, line spacing and wrapping.
- **Line styles:** solid, or TikZ's dashed, densely dashed, loosely dashed, dotted, densely dotted or loosely dotted,
  for any shape's outline or line, from the line style button; new shapes take the last one picked.
- **Fill and corners:** a rectangle, an ellipse or a block arrow can be filled with any color the outline can have,
  with a transparency (0 to 100 %); a rectangle's or block arrow's corners can be rounded (a radius in mm). Written as
  `fill=...`, `fill opacity=...`, `rounded corners=...mm`. The buttons show only for the shapes they apply to.
- **Block arrows:** a broad arrow that can be filled, drawn as one closed TikZ path of its seven corners. Besides its
  tail and point, drag the head's corner to change the head's length and width, and the handle on the shaft's side
  to change the shaft's width.
- **Copy, cut and paste** the selected shape with Ctrl+C, Ctrl+X and Ctrl+V or the right-click menu. The clipboard gets
  the shape's TikZ line (with the color definition of a custom color), so it also pastes into the Source view, and
  TikZ lines copied from there paste as shapes. Pasted on the same slide, a copy lands 5 mm right of and below the
  original and keeps its reveal steps; on another slide it lands in the same place and shows on every step.
- **Style:** SlideMage's marker red, 1 pt and no fill for new shapes (shapes written before keep the picture's `thick`, 0.8 pt). Pick another color (red, black, any of
  the deck's theme colors, or a custom color) and another thickness (0, 0.5, 1, 1.5 or 2 pt, shown as lines of that width, or any number
  of points under Other…; 0 pt is TikZ's thinnest line) per shape; the menus tick the current choice, and new shapes take
  the last style you picked. A shape stays selected after a change, for the next one: several changes can be made in
  a row without waiting for the render each one asks for. Every menu entry has a tooltip.
  Theme colors show as the deck's theme sets them (with SlideMage 1.2.2 or later; before that, SlideMage's defaults).
- **Arrow tips:** a new line has none; the tip button (shown for lines only) gives each end its own: Stealth, TikZ's
  own `->`, Latex, Triangle, Kite, a filled circle, a bar across the line, or none, drawn large in the menu so their shapes can be told apart. New lines take
  the last tips you picked. Tips grow with the line's thickness as TikZ draws them, and the preview's outline of a
  new line shows the same tips at the same size.
- **Pinned to words:** drag a line's end onto a word of the slide: the word is outlined, and dropping the end
  there pins it. The plugin wraps the word in `\SMTikzword{tdw1}{...}` and writes the end as that node at the anchor
  nearest where you dropped it (`(tdw1.south)`, `(tdw1.north east)`, ...), so the line follows the word when the
  text reflows. A word in math (`$...$`, `\(...\)`, `\[...\]`, `equation`, `align`, ...) is wrapped as
  `\SMTikzword{tdw1}{$0.04$}`, as TikZ sets a node's content as text, so it keeps its math font.
  A line's first end pinned to a word stops 1 mm short of it (`shorten <=1mm` or `shorten >=1mm`, its
  tip too); right-click the line for Gap at pinned ends (none, 0.5 to 3 mm, or any), which applies to its pinned ends
  only. A pinned end has a dot. Drag it off the word, or move the whole line, and it is free again; a word
  nothing points at any more is unwrapped. A line with no reveal steps pinned to a word that appears on a later step
  (`\deckreveal[2]{...}`, `\visible<2->{...}`, `\item<2->`) appears from that step too. Lines you write by hand to
  any `\SMTikzword` or `\SMTikzmark` node are shown as pinned. An end dropped within 3 mm of a word (just
  below or beside it) is pinned to the nearest one. Rectangles and ellipses pin the same way: a
  corner handle dropped on a word puts both its sides there (`(tdw1.south east)`), a side handle only that side
  (`(20,0 |- tdw1.south)`); an ellipse with a pinned side is written as a `let` path between its box's corners
  (calc). Dragging a handle frees only the sides it moves; moving the whole shape frees all. Pinned corners and sides
  have a dot. A block arrow's tail and point pin like a line's ends; it is then written as a `let` path from which
  TikZ works out its corners (calc). The pin button, shown while a shape that can be pinned is selected, or the P key
  turns pinning off and on; holding Ctrl while dragging does the opposite for that drag (places the handle freely, or
  pins it while pinning is off). Shift never pins. While a fresh render's words are still being read, a note beside
  the pointer says pinning has to wait.
  Needs SlideMage 1.2.2-beta.2 or later (the page's words).
- **Pinned to images** (SlideMage 1.3.7 or later): while you drag a line's or block arrow's end, or a rectangle's or
  ellipse's handle, the corners, side middles and center of the slide's images show as small rings. Drop it within
  2.5 mm of one and it is pinned there: when the image moves or changes its size, the shape follows. Anywhere else in
  an image the end stays free, so an arrow can point at a part of a chart. Works for images placed with
  `\includegraphics` (also inside a TikZ node), which the plugin wraps as `\SMTikzword{tdw1}{\includegraphics...}`, and
  with `\cornerfigure`, `\fitfigure` and `besidefigure`, which get `node={name=tdw1}` among their options; the name goes
  once nothing is pinned to the image any more. Not for images placed by `\sectionfigure` or `sideimageframe`, logos,
  and several images of exactly the same size of which a reveal step shows only some. A first end pinned to an image
  stops 1 mm short of it, also a block arrow's; Gap at pinned ends in the right-click menu changes that. A block
  arrow's gap is written with calc, `\p1 = ($ (tdw1.east) !1mm! (tdw2.west) $)`. A word under the pointer wins over an
  image's ring, a shape's point over both.
- **Ends pinned to other shapes:** while you drag a line's or block arrow's end, the points of the other shapes show
  as small rings: a rectangle's, ellipse's or text's corners, side middles and center, a line's or block arrow's
  ends and middle. Drop the end within 2.5 mm of one and it is pinned there (the ring fills): when that shape moves or is
  resized, the end follows. The shape gets a name (`tds1`) and writes its two points as coordinates,
  `(20,30) coordinate (tds1-a) rectangle (60,50) coordinate (tds1-b)`; the end refers to them, `(tds1-a |- tds1-b)`
  for the bottom left corner, `($(tds1-a)!0.5!(tds1-b)$)` for the center. Text on its own names its node and takes
  the node's corners, so the line meets the text where TikZ sets it: `\node[align=center] (tds1) at (60,40) {...}
  (tds1.north west) coordinate (tds1-a) (tds1.south east) coordinate (tds1-b);`. TikZ knows a coordinate only once its shape
  is drawn, so a pinned shape is kept after the shapes it is pinned to in the drawing order, and on no reveal step
  they are not drawn on. The same goes for a word in another shape's text or label. Deleting a shape frees the ends pinned to it where they were; a shape cannot be pinned to one
  that is (through others) pinned to it, or to a word of its text: a note beside the pointer says so, and the end is
  placed freely. Pinning to words takes second place: a shape's point near the end wins. The
  pin button, Ctrl and Shift work as for words. A rectangle's or ellipse's own handles pin only to words and
  images.
- **Slides with pauses:** when `\pause` or `\conditionalpause[...]` comes before the drawing, its block starts with
  `\onslide<1->`, so its shapes show on every step, in place (without it, the drawing after the pauses showed only on
  the last step); each shape's own steps (Shown on steps) still apply. A line pinned to a word after pauses shows from
  that word's step on.
- **Drawing order:** later shapes lie on top of earlier ones. Move the selected shape with the order button: Bring
  forward (PgUp) or Send backward (PgDn) one step at a time, Bring to front (Shift+PgUp) or Send to back
  (Shift+PgDn).
- **Reveal steps:** the selected shape has a row of step buttons, one per reveal step of the slide: a step it shows on
  is filled, a step it is hidden on an empty dashed box with its number struck through, and the step on show has a
  bold border. Click a step to show or hide the shape there; **+** shows it only from a new step on.
  Shapes hidden on the step on show are drawn faint. A shape shown on the slide's last step is written with
  `\deckrevealfinal` (the instructor deck builds it step by step, the other versions show it at once); a shape hidden
  on the last step with `\deckonly<...>[instructor]`, so the versions that show only the final page leave it out.
- **Pictures with a description:** a diagram that carries information should have a description, for screen
  readers, the slide's transcript and the PDF's tags. Select its shapes and press the picture button (or pick *Make
  one picture with a description* in the right-click menu): they become one picture, written as SlideMage's
  `tikzillustration` with the id `<slide id>-tikz` (`-tikz2`, ... for more on a slide). The Images page lists it as
  `tikz:<id>`, where you write its description or let the AI draft one from a rendering of the picture alone. A
  click on one of its shapes selects the whole picture (a dotted frame shows its name), a second click that shape
  alone. Combining shapes with one already in a picture adds them to it; the picture button, or *Take out of the
  picture*, takes the selected shapes out again, and a picture without shapes is gone. A picture is complete in
  itself: its lines pin only to its own shapes (an end pinned to a word or to a shape outside comes free), while the
  slide's other lines may pin to it. Pictures lie under the slide's other shapes.
- **On top:** the drawing is typeset last in the frame, so it lies over the slide's text, pictures and blocks.
- **Undo** is the Source view's: every change is one undo step there. Esc or the close button (X) leaves drawing.

The preview shows a new shape at once, as an outline, until the slide has been typeset again with it; with SlideMage
1.2.2-beta.2 or later the plugin has the slide typeset again after every change, even when rendering after each save is off.
A pinned slide version, or a page that is not the slide's own, cannot be drawn on; the toolbar says why.

Needs SlideMage 1.2 or later; the deck's colors, every step button and use without a restart after install need 1.2.2,
the new render after each change and pinning to words 1.2.2-beta.2.

## Development

### What the plugin writes

One block per slide, at the end of the frame (typeset last, so it lies on top):

```latex
\begin{standardframe}{Title}
	...
	% TikZ drawing (the TikZ drawing plugin reads and writes this block; plain TikZ, edit freely)
	\relax\edef\tdrawskip{\the\lastskip}\unskip\ifhmode\nobreak\else\edef\tdrawdepth{\the\prevdepth}\nointerlineskip\fi\hbox to 0pt{%  a box without size: the drawing moves nothing on the slide
	\vbox to 0pt{\vss\begin{tikzpicture}[remember picture, overlay,
			shift={(current page.north west)}, x=1mm, y=-1mm, c_custom_red, thick]
		\draw (20,30) rectangle (60,50);
		\draw[very thick] (95,40) ellipse [x radius=15, y radius=8];
		\deckrevealfinal[2]{\draw[-{Stealth}, black] (60,40) -- (80,40);}
		\deckonly<1>[instructor]{\draw (120,60) rectangle (150,80);}
		\draw[-{Stealth}] (20,70) -- (tdw1.south);
	\end{tikzpicture}}
	\hss}\ifhmode\hskip\tdrawskip\else\vskip\tdrawskip\prevdepth\tdrawdepth\fi\ignorespaces
\end{standardframe}
```

A line pinned to a word ends at a node instead of a coordinate: the word is wrapped in the framework's
`\SMTikzword{tdw1}{costs}` in the slide's text, which typesets it as the node `tdw1` (`remember picture`, so the
block can point at it; the final position needs a second LaTeX run, which latexmk does).

The block takes no room on the slide: the lines after the comment and at the end put it in a box without size and give
back the spacing before it, so the slide's content stays where it was, after text, a picture or a list alike. A block
written by version 1.0.2 or earlier has no such lines; it is read as before and keeps its form (cut all its
shapes and paste them again to get them). Coordinates are millimeters from the top-left corner, y pointing down. A line
the plugin does not understand is kept as it is, and a line you edited is rewritten only when you change that shape.
A comment after a shape's line (`... ;  % note`) is kept with it, also when the shape changes.
A custom color gets a `\definecolor{tdraw-RRGGBB}{HTML}{RRGGBB}` line, kept while a shape uses it. If the opening
of the block is changed beyond recognition, the plugin leaves the slide alone and says so. A comment that only starts
with the same words, such as a slide's own header, is not taken for the block.

Shapes combined into a picture with a description go into a `tikzillustration` of their own, between the comment line
and the picture of the other shapes, with the same options (a custom color they use is defined in it again):

```latex
	% TikZ drawing (the TikZ drawing plugin reads and writes this block; plain TikZ, edit freely)
	\relax\edef\tdrawskip{\the\lastskip}\unskip\ifhmode\nobreak\else\edef\tdrawdepth{\the\prevdepth}\nointerlineskip\fi\hbox to 0pt{%  a box without size: the drawing moves nothing on the slide
	\vbox to 0pt{\vss\begin{tikzillustration}[remember picture, overlay,
			shift={(current page.north west)}, x=1mm, y=-1mm, c_custom_red, thick]{1pn-tikz}
		\draw (20,30) rectangle (60,50);
		\draw[-{Stealth}] (60,40) -- (100,40);
	\end{tikzillustration}}
	\vbox to 0pt{\vss\begin{tikzpicture}[remember picture, overlay,
			shift={(current page.north west)}, x=1mm, y=-1mm, c_custom_red, thick]
		\draw (95,40) ellipse [x radius=15, y radius=8];
	\end{tikzpicture}}
	\hss}\ifhmode\hskip\tdrawskip\else\vskip\tdrawskip\prevdepth\tdrawdepth\fi\ignorespaces
```

### Layout

Everything but `overlay.py` (the Qt overlay) is pure Python: `model.py` (shapes, styles, the drawing order),
`geometry.py` (mm and pixels, snapping, hits and handles), `tips.py` (the arrow tips' outlines at TikZ's sizes),
`tikz_write.py` and `tikz_read.py` (one TikZ line per shape, both ways), `source_block.py` (finding, inserting,
rewriting and removing the block in a slide's text), `pins.py` (wrapping and unwrapping words, where a node is on
the page from SlideMage's page words, the reveal step a word passes on) and `spots.py` (ends pinned to other shapes'
points: the points, names, and keeping the drawing valid TikZ), `illustrations.py` (pictures with a description:
their ids, combining shapes, keeping each one complete in itself).

### Tests

Run them against a SlideMage checkout (1.2 or later):

```
PYTHONPATH=<SlideMage>/src:. python -m pytest -q
```

`tests/conftest.py` runs Qt offscreen unless `QT_QPA_PLATFORM` is set, so the tests open no windows and leave the
system's clipboard alone.

- `test_geometry.py`, `test_write_read.py`, `test_source_block.py`: the pure parts.
- `test_overlay.py`, `test_tips_layers.py`, `test_steps_clipboard.py`: the overlay with a stand-in host and synthetic
  mouse and key events; the tips and the drawing order; the step buttons and copy, cut and paste.
- `test_fill_round_block.py`: fills, rounded corners and block arrows, written, read, hit, dragged and set from the
  menus.
- `test_pin_images.py`: images' nodes named and unnamed, shapes pinned to images by dragging, and a block arrow's gap.
- `test_pins.py`: ends on named nodes written and read, words wrapped and unwrapped, their place on the page and
  their reveal step, and an end pinned and unpinned by dragging.
- `test_text_dashes.py`: text in shapes and line styles, written, read, set from the palette and painted.
- `test_spots.py`: ends on other shapes' points written and read, the drawing kept valid (order, freed ends, names,
  steps), and pinning by dragging.
- `test_compile_in_place.py`: slides typeset without and with a new block (skipped without latexmk and lualatex):
  their images, words and lines stay where they were.
- `test_smoke.py`, `test_in_slidemage.py`: SlideMage's own loader, a real Preview pane and the real host; a drag
  lands in the slide file.
- `test_compile.py`: the block through real LuaLaTeX, by SlideMage's own preview render (skipped without latexmk
  and lualatex): every shape lands at its millimeters, a reveal step shows from that step only, the slide's text
  does not move, every arrow tip is as long as `tips.py` says, and a line pinned to a word follows it when words
  are added before it.

### Building and releasing

`python build.py --check` checks the plugin against the catalog's conventions; the **Check** workflow runs it on
every push. `python build.py` builds `dist/tikz-draw-<version>.smplugin` and its `.sha256`; install that file in
SlideMage with Settings → Extensions → *Install from file…*, or point `SLIDEMAGE_PLUGIN_PATH` at this folder to run it from source.

To release, raise `version` in `plugin.toml`, add its line at the end of `CHANGELOG.md`, commit, then tag and push
`v<version>`: the **Release** workflow builds the asset and publishes the GitHub release. A published version never
changes; a fix is a new version.
