import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shopkit.cart import Cart
from shopkit.inventory import Inventory
from shopkit.pricing import add_tax, round_money
from shopkit.text import truncate

c = Cart()
c.add("a", 250, 2)
assert c.count() == 2
assert add_tax(1000, 0.08) == 1080
assert round_money(12.6) == 13
assert Inventory({"a": 3}).available("a") == 3
assert truncate("hello world", 6) == "hello…"

print("ok")
