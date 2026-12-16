from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "sample.db"

# Tests need the demo database; create it on a fresh checkout (it is gitignored).
if not DB.exists():
    subprocess.run([sys.executable, str(ROOT / "scripts" / "seed_db.py")], check=True)