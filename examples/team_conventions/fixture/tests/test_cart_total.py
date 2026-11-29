import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shopkit.cart import Cart

c = Cart()
c.add("a", 250, 2)
c.add("b", 100, 3)
assert c.total() == 800, c.total()

print("ok")
