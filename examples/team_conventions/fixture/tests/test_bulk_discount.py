import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shopkit.pricing import bulk_discount

assert bulk_discount(1) == 0.0
assert bulk_discount(10) == 0.05
assert bulk_discount(50) == 0.10
assert bulk_discount(49) == 0.05

print("ok")
