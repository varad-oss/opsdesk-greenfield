#!/usr/bin/env python3
"""Each migrations/versions/<dir>/ must have exactly one head (one linear chain per owner directory)."""
import collections
import os
import sys

from alembic.config import Config
from alembic.script import ScriptDirectory

script = ScriptDirectory.from_config(Config("alembic.ini"))
heads: dict[str, list[str]] = collections.defaultdict(list)
for rev in script.get_revisions("heads"):
    heads[os.path.basename(os.path.dirname(rev.path))].append(rev.revision)
bad = {d: revs for d, revs in heads.items() if len(revs) != 1}
for d, revs in sorted(heads.items()):
    print(f"{d}: {', '.join(revs)}")
if bad:
    print(f"migrations: directories with more than one head: {bad}. Merge them inside your own directory.")
    sys.exit(1)
print("migrations: one head per directory — OK")
