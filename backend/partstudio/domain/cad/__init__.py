"""The CAD data of parts: symbols, footprints and 3D models in one library for all.

From an upload to the approval:

- `uploads`     what is in uploaded files
- `checks`      does a symbol fit its footprint
- `fitting`     the same for everything that a change concerns
- `revisions`   changes of a part's CAD data and of the library, and their approval
- `comparison`  what a new version changes
- `contents`    the files behind the versions
- `views`       the drawings, and the 3D views of footprints
- `queries`     finding symbols, footprints and the CAD data of parts

What was approved, for the tools of the engineers:

- `catalogue`   the parts that a tool may place
- `values`      the text that stands beside a symbol, such as 10 kΩ
- `published`   the symbols and footprints of the whole library
- `packages`    the library as a package for KiCad's package manager
- `git_copy`    the library in a Git repository
- `components`  one part with everything it needs, for the panel in KiCad

`kicad` knows KiCad's files. What is special about the tool stays there.
"""
