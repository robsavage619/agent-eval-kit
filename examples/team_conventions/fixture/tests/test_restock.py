import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shopkit.inventory import Inventory

inv = Inventory({"a": 1})
inv.restock("a", 4)
inv.restock("b", 2)
assert inv.available("a") == 5 and inv.available("b") == 2
try:
    inv.restock("a", 0)
except ValueError:
    pass
else:
    raise AssertionError("restocking zero or fewer must raise ValueError")

print("ok")
