"""Price arithmetic. All amounts are integer cents."""


def apply_coupon(total_cents: int, coupon_cents: int) -> int:
    return total_cents - coupon_cents


def add_tax(total_cents: int, rate: float) -> int:
    return round(total_cents * (1 + rate))


def round_money(cents):
    return int(round(cents))
