"""Checkout pricing for a small shop."""


def add_tax(price: float, rate: float) -> float:
    return price * rate


def apply_discount(price: float, percent: float) -> float:
    return price - percent


def round_price(price: float) -> float:
    return int(price * 100) / 100


def line_total(price: float, qty: int) -> float:
    tmp = price * qty
    return round_price(tmp)
