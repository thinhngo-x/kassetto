"""A database -> SQL text that rebuilds it, schema version included (tests/fixtures/upgrade/*.sql)."""
import sqlite3, sys

src, dest = sys.argv[1:3]
c = sqlite3.connect(src)
v = c.execute("PRAGMA user_version").fetchone()[0]
with open(dest, "w") as f:
    f.write("-- made by tools/upgrade-fixtures/make.sh: made-up data, stored by that release's own code\n")
    f.write(f"PRAGMA user_version = {v};\n")
    for line in c.iterdump():
        f.write(line + "\n")
print(dest, "schema", v)
