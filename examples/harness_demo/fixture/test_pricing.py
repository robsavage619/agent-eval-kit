"""Run all tests, or one by name: python test_pricing.py add_tax"""

import sys

from pricing import add_tax, apply_discount, line_total, round_price


def test_add_tax() -> None:
    assert add_tax(100.0, 0.08) == 108.0


def test_apply_discount() -> None:
    assert apply_discount(200.0, 10) == 180.0


def test_round_price() -> None:
    assert round_price(2.675) == 2.68


def test_line_total() -> None:
    assert line_total(1.25, 4) == 5.0


if __name__ == "__main__":
    wanted = sys.argv[1:]
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and (not wanted or name[5:] in wanted):
            try:
                fn()
                print(f"ok   {name}")
            except AssertionError:
                failed += 1
                print(f"FAIL {name}")
    sys.exit(1 if failed else 0)
