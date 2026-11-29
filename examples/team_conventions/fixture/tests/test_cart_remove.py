import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shopkit.cart import Cart

c = Cart()
c.add("a", 250, 2)
c.add("b", 100, 1)
c.remove("a")
assert "a" not in c.lines and c.count() == 1
try:
    c.remove("zzz")
except KeyError:
    pass
else:
    raise AssertionError("removing an unknown sku must raise KeyError")

print("ok")
