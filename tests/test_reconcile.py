"""One test: does an under-charged line produce the correct leaked $ amount?"""
from reconcile import leaked_amount


def test_undercharge_computes_correct_leakage():
    # expected price £10, sold at £8, qty 5 -> leaked £2 * 5 = £10
    assert leaked_amount(expected_price=10, price=8, quantity=5) == 10


def test_overcharge_is_not_negative_leakage():
    # sold above expected price -> no leakage, not "negative leakage"
    assert leaked_amount(expected_price=10, price=12, quantity=5) == 0
