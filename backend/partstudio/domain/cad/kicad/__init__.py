"""KiCad's files: reading, checking, drawing and writing them. Nothing here knows the database.

- `sexpr`       the format of all files: nested lists
- `symbols`     libraries of symbols (`.kicad_sym`)
- `footprints`  footprints (`.kicad_mod`) and the 3D models in them
- `embedded`    how KiCad puts a file into another one
- `geometry`    lines, arcs and areas
- `pads`        where the copper and the holes of a pad are
- `klc`         the rules of the KiCad Library Convention
- `drawing`     pictures of symbols and footprints (SVG)
- `scene`       the 3D view of a footprint (GLB)
- `package`     the files of the library, for the package manager and for Git
"""
