"""F8: would nash's heavy lock start SLOTS / GB now, and how ("head", "borrow" or no)? Asks the lock's
own `decide` with a ticket that is never written: nothing is queued, no hold is touched, `lend` is not
used. Usage: python3 borrow.py SLOTS GB (the RANG_HEAVY_* environment of the lock); exit 0: it would.
"""

import importlib.util
import sys
from pathlib import Path

tool = Path.home() / "Github/rang/tools/heavy_lock.py"
spec = importlib.util.spec_from_file_location("heavy_lock", tool)
hl = importlib.util.module_from_spec(spec)
sys.modules["heavy_lock"] = hl
spec.loader.exec_module(hl)

d = hl.lock_dir()
if hl.live_tickets(d):  # a waiting ticket goes first, whatever it is
    sys.exit("a ticket waits")
me = hl.queue_dir(d) / hl.ticket_name()
info = {"slots": int(sys.argv[1]), "mem": float(sys.argv[2]), "lend": True}
how, why = hl.decide([(me, info)], me, hl.live_shared(d), d.exists())
print(how, why)
sys.exit(how is None)
