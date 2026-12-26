"""Do symbols and footprints follow the KiCad Library Convention?

The convention (KLC, https://klc.kicad.org) says how the libraries of KiCad are drawn. This is our
own code, written from its version 3.0.67. A finding never stops anybody: whoever approves a symbol
or footprint sees it and decides.

- `findings`    what a rule says about a symbol or footprint
- `symbols`     the rules S3 to S6
- `footprints`  the rules F5 to F9

Left out is what cannot be seen in a file, and what PartStudio does in another way:

- G1.7, G1.8       it writes the files itself, and says so if a version of KiCad is too old
- G1.10            the 3D model is embedded on purpose, so that nobody has to install it
- S4.5             `checks` compares the pins with the pads instead
- S5.1, S5.2       the footprint comes from the part
- S6.2 (in parts)  value, datasheet and description come from the part too
- F9.3 (in parts)  the folder and the name of the 3D model, because it is in the footprint
"""

from partstudio.domain.cad.kicad.klc.findings import Finding
from partstudio.domain.cad.kicad.klc.footprints import check_footprint
from partstudio.domain.cad.kicad.klc.symbols import check_symbol

__all__ = ["Finding", "check_footprint", "check_symbol"]
