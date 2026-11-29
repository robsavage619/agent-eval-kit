import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shopkit.text import slugify

assert slugify("Red  Shoes") == "red-shoes", slugify("Red  Shoes")
assert slugify("A & B") == "a-b", slugify("A & B")

print("ok")
