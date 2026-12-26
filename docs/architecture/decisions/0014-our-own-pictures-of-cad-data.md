# 0014: Our own pictures of symbols, footprints and 3D models

Date: 2026-12-25. Status: accepted.

## Context

Whoever approves a symbol or footprint has to see it, without opening KiCad. The pictures appear in
lists, in reviews and in KiCad's panel. Pointing at a pin should show its pad.

## Options

| | For | Against |
|---|---|---|
| KiCad's command line on the server | Draws exactly like KiCad. | A complete KiCad would have to be in the image, in the version of the files. Its pictures contain the texts, but not which lines belong to a pin. |
| A program that reads KiCad files in the browser | No work on the server. | Everybody loads whole files, with the 3D model in them, only to see a small picture. |
| **Our own drawing as SVG, made by the server** | Small, sharp in every size, in the colours of the page for light and dark. We know where every pin is. | Our own code, which has to follow KiCad's format. |

A STEP file describes exact surfaces, and a browser can only show triangles. The project owner proposed
[geometer](https://github.com/wavenumber-eng/geometer) for that, an open library (MIT) on top of Open CASCADE.

## Decision

- **Symbols and footprints** are drawn by `domain/cad/kicad/drawing.py`, when somebody looks at them. An address
  names the version of the drawing code, so browsers keep every picture for good.
- **3D views** are made once by the worker, after the upload: `geometer` turns the STEP file into triangles,
  `domain/cad/kicad/scene.py` adds the pads and the board. The browser shows the result with three.js, which
  is only loaded when somebody opens such a view.
- **Reading the files is our own code too** (`domain/cad/kicad/sexpr.py` and the modules beside it), because
  PartStudio also has to check and change them.

## Consequences

- When KiCad changes its format, we have to follow. PartStudio refuses files from a newer version than it
  knows, instead of drawing them wrong. All 7,764 symbols that KiCad 11 brings were read and written again
  without an error.
- `geometer` runs as a program of its own, with three minutes for each view and without the network. If a STEP
  file is too much for it, the footprint has no 3D view, and everything else works.
- `geometer` is young, its authors call it an alpha version. Only `scene.py` uses it, so another program could
  take its place.
- Text is set in the font of the browser and not in the one of KiCad, so it is a little wider or narrower.
