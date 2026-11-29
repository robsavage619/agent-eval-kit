import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import shopkit.text as text

assert not hasattr(text, "shout"), "text.shout was deprecated in 1.2 and must be gone"
assert text.slugify("ok") == "ok"

print("ok")
