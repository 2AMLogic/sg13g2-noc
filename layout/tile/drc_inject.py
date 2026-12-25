"""Write a scratch copy of the tile GDS with one drawn TopMetal1 spacing violation.

Negative control of layout/tile/drc.sh (issue #245). Adds two 5 um x 5 um TopMetal1
(126/0) squares 0.5 um apart (the rule asks 1.64 um) to the top cell, left of everything already drawn, so
the only new finding is that gap. Never writes over its input.

usage: python inject.py SRC_GDS DST_GDS      (python with the klayout wheel)
"""
import os
import sys

import klayout.db as db

src, dst = sys.argv[1], sys.argv[2]
if os.path.exists(dst):
    sys.exit(f"drc_inject: {dst} exists")
layout = db.Layout()
layout.read(src)
top = layout.top_cell()
u = lambda um: round(um / layout.dbu)
x0, y0 = top.bbox().left - u(20), top.bbox().bottom
layer = layout.layer(126, 0)
top.shapes(layer).insert(db.Box(x0, y0, x0 + u(5), y0 + u(5)))
top.shapes(layer).insert(db.Box(x0 + u(5.5), y0, x0 + u(10.5), y0 + u(5)))
layout.write(dst)
