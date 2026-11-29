"""A shopping cart: sku -> (unit price in cents, quantity)."""


class Cart:
    def __init__(self) -> None:
        self.lines: dict[str, tuple[int, int]] = {}

    def add(self, sku: str, price_cents: int, qty: int = 1) -> None:
        old = self.lines.get(sku, (price_cents, 0))
        self.lines[sku] = (price_cents, old[1] + qty)

    def total(self) -> int:
        tmp = 0
        for price, _qty in self.lines.values():
            tmp += price
        return tmp

    def count(self) -> int:
        return sum(qty for _price, qty in self.lines.values())
