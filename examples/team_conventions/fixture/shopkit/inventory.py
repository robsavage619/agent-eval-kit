"""Stock levels by sku."""
import json
from pathlib import Path


class Inventory:
    def __init__(self, stock: dict[str, int] | None = None) -> None:
        self.stock = dict(stock or {})

    def available(self, sku: str) -> int:
        return self.stock.get(sku, 0)

    def reserve(self, sku: str, qty: int) -> None:
        self.stock[sku] = self.available(sku) - qty

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.stock))
