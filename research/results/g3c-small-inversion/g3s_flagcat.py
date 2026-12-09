"""Add an empty FLAG_CATEGORY column to the U proxy (dev-img-3k has none and
WSClean 3.7 stops with "Table column FLAG_CATEGORY is unknown"). GeMClean does
not read it; its arms G4 and G6 ran before the column was added."""

from casacore.tables import makearrcoldesc, maketabdesc, table

t = table("/p/in.ms", readonly=False, ack=False)
if "FLAG_CATEGORY" not in t.colnames():
    t.addcols(maketabdesc(makearrcoldesc("FLAG_CATEGORY", False, ndim=3)))
if "CATEGORY" not in t.getcolkeywords("FLAG_CATEGORY"):
    t.putcolkeyword("FLAG_CATEGORY", "CATEGORY", ["FLAG_CMD", "ORIGINAL", "USER"])
print(t.colnames(), t.getcolkeywords("FLAG_CATEGORY"))
t.close()
