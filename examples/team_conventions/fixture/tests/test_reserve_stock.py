import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shopkit.inventory import Inventory

inv = Inventory({"a": 2})
inv.reserve("a", 2)
assert inv.available("a") == 0
try:
    inv.reserve("a", 1)
except ValueError:
    pass
else:
    raise AssertionError("reserving more than is in stock must raise ValueError")
assert inv.available("a") == 0

print("ok")
