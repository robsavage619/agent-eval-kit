import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shopkit.pricing import apply_coupon

assert apply_coupon(1000, 300) == 700
assert apply_coupon(500, 900) == 0, "a coupon cannot make a total negative"

print("ok")
