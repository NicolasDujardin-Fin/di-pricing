from datetime import date

import pytest

from di_pricing.common.types import Side, TurboSpec, TurboState
from di_pricing.turbo.gap_risk import (
    gap_loss,
    gap_premium_bps,
    gap_stress_table,
    overnight_gap_premium,
)

D = date(2026, 3, 2)
LONG = TurboSpec("L", Side.LONG, 0.02)
SHORT = TurboSpec("S", Side.SHORT, 0.02)
STATE = TurboState(D, financing_level=95.0, barrier=95.0, ratio=10.0)


def test_gap_loss_is_zero_above_level_and_linear_below():
    assert gap_loss(Side.LONG, 95.0, 10.0, open_price=97.0) == 0.0
    assert gap_loss(Side.LONG, 95.0, 10.0, open_price=90.0) == pytest.approx(0.5)
    assert gap_loss(Side.SHORT, 105.0, 10.0, open_price=110.0) == pytest.approx(0.5)


def test_stress_table():
    table = gap_stress_table(LONG, STATE, spot=100.0, gaps=[-0.03, -0.10, -0.20])
    assert table == [(-0.03, 0.0), (-0.10, pytest.approx(0.5)), (-0.20, pytest.approx(1.5))]
    with pytest.raises(ValueError):
        gap_stress_table(LONG, STATE, 100.0, [-1.0])


def test_premium_positive_and_increasing_in_vol():
    p_low = overnight_gap_premium(LONG, STATE, 100.0, overnight_vol=0.15)
    p_high = overnight_gap_premium(LONG, STATE, 100.0, overnight_vol=0.40)
    assert 0.0 < p_low < p_high
    assert overnight_gap_premium(LONG, STATE, 100.0, 0.15, nights=3) > p_low


def test_put_call_parity_between_long_and_short():
    # With zero drift: E[(S_open - K)+] - E[(K - S_open)+] = S - K.
    call = overnight_gap_premium(SHORT, STATE, 100.0, 0.30)
    put = overnight_gap_premium(LONG, STATE, 100.0, 0.30)
    assert call - put == pytest.approx((100.0 - 95.0) / 10.0)


def test_premium_in_bps():
    bps = gap_premium_bps(LONG, STATE, 100.0, overnight_vol=0.30)
    loss = overnight_gap_premium(LONG, STATE, 100.0, 0.30)
    assert bps == pytest.approx(loss / 0.5 * 365 * 1e4)
    with pytest.raises(ValueError):
        gap_premium_bps(LONG, STATE, 90.0, 0.30)  # zero intrinsic value


def test_price_with_gap_premium():
    from di_pricing.turbo.gap_risk import price_with_gap_premium

    p = price_with_gap_premium(LONG, STATE, 100.0, overnight_vol=0.30)
    assert p == pytest.approx(0.5 + overnight_gap_premium(LONG, STATE, 100.0, 0.30))
    assert p > 0.5
