"""구간 계산을 알려진 값·손계산과 대조합니다 (LOL-15)."""

import pytest

from src.intervals import difference, is_clear, wilson


def test_wilson_matches_hand_calculation():
    # 8/20: 중심 (0.4 + 3.8415/40) / (1 + 3.8415/20) = 0.4161, 반폭 0.1973
    assert wilson(8, 20) == pytest.approx((0.2188, 0.6134), abs=1e-4)


def test_wilson_at_the_edges():
    # 0/n의 위쪽 끝은 z² / (n + z²)
    assert wilson(0, 13) == pytest.approx((0, 3.8415 / 16.8415), abs=1e-4)
    assert wilson(13, 13) == pytest.approx((13 / 16.8415, 1), abs=1e-4)
    assert wilson(0, 0) is None


def test_difference_matches_newcombe_1998_example():
    # Newcombe(1998) 예제 (a): 56/70 - 48/80, 방법 10의 구간 0.0524 ~ 0.3339
    assert difference(56, 70, 48, 80) == pytest.approx((0.2, 0.0524, 0.3339), abs=1e-4)
    assert difference(1, 5, 0, 0) is None


def test_design_effect_equals_fewer_sets():
    assert wilson(12, 30, 1.5) == pytest.approx(wilson(8, 20))


def test_is_clear_only_when_zero_is_outside():
    assert is_clear(56, 70, 48, 80)
    assert is_clear(48, 80, 56, 70)
    assert not is_clear(4, 13, 12, 85)
    assert not is_clear(1, 5, 0, 0)


def test_is_clear_gets_stricter_with_more_champions():
    assert is_clear(1, 7, 0, 84)                    # 하나만 비교하면 한 번 고른 것도 벗어난다
    assert not is_clear(1, 7, 0, 84, compared=90)
    assert is_clear(5, 15, 0, 78, compared=90)
