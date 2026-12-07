# SPDX-License-Identifier: MIT
"""flux-gap-65 (research/flux-gap-65.md section 3): check a copy of #65's base MS
against #65's manifest (SHA-256 of every file).

    python verify_base.py MANIFEST.json COPY_MS
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "selfcal-caracal-65"))
from prep import sha_files

man = json.loads(Path(sys.argv[1]).read_text())["sha256"]
got = sha_files(sys.argv[2])
diff = sorted(k for k in set(man) | set(got) if man.get(k) != got.get(k))
print(json.dumps({"files": len(got), "manifest_files": len(man), "differ": diff}))
sys.exit(1 if diff else 0)
