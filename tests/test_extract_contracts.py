"""Tests the LLM-output unit-normalization fix (real bug hit during development: the model
returned whole-number percentages like 15 instead of the fraction 0.15)."""
from extract_contracts import normalize_discount_pct


def test_corrects_whole_number_percentage_to_fraction():
    assert normalize_discount_pct(15) == 0.15


def test_leaves_a_correct_fraction_unchanged():
    assert normalize_discount_pct(0.15) == 0.15


def test_passes_through_none():
    assert normalize_discount_pct(None) is None
