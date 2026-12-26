"""Make the icon font of the reader from the package `lucide-static`.

pip install fonttools
python3 packaging/icons.py <package>/font crates/reader-desktop/fonts/Lucide-Reader.ttf

The icons get new code points in the order below, from U+F0000. Inter and the
fonts of egui already use the ones that Lucide has. `look.rs` has the same order.
"""

import json
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

FIRST = 0xF0000
NAMES = [
    "list-tree", "layout-grid", "notebook-pen", "search", "messages-square",
    "folder-open", "menu", "eye", "arrow-left", "arrow-right", "chevron-up",
    "chevron-down", "minus", "plus", "x", "hand", "text-cursor", "bookmark",
]


def main():
    folder, output = Path(sys.argv[1]), sys.argv[2]
    codes = json.loads((folder / "codepoints.json").read_text())
    font = TTFont(folder / "lucide.ttf")
    # The table of ligatures is damaged, and the reader does not use it.
    del font["GSUB"]
    glyphs = font.getBestCmap()
    chosen = {FIRST + place: glyphs[codes[name]] for place, name in enumerate(NAMES)}
    options = subset.Options()
    options.layout_features = []
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=[codes[name] for name in NAMES])
    subsetter.subset(font)
    table = newTable("cmap")
    table.tableVersion = 0
    part = CmapSubtable.newSubtable(12)
    part.platformID, part.platEncID, part.language = 3, 10, 0
    part.cmap = chosen
    table.tables = [part]
    font["cmap"] = table
    font.save(output)


if __name__ == "__main__":
    main()
