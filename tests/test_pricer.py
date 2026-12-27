import math
from datetime import date

import pytest

from di_pricing.common.types import MarketState, Side, TurboSpec, TurboState
from di_pricing.turbo.pricer import (
    barrier_distance,
    check_knock_out,
    intrinsic_value,
    is_knocked_out,
    leverage,
    price,
    residual_value,
)

D = date(2026, 3, 2)


def test_intrinsic_value_and_leverage():
    assert intrinsic_value(Side.LONG, 100.0, 90.0, 10.0) == pytest.approx(1.0)
    assert intrinsic_value(Side.SHORT, 100.0, 110.0, 10.0) == pytest.approx(1.0)
    assert intrinsic_value(Side.LONG, 85.0, 90.0, 10.0) == 0.0
    assert leverage(Side.LONG, 100.0, 90.0, 10.0) == pytest.approx(10.0)
    assert leverage(Side.LONG, 85.0, 90.0, 10.0) == math.inf


def test_fx_quanto_conversion():
    # Turbo in EUR on a USD index, EURUSD = 1.10.
    v = intrinsic_value(Side.LONG, 5000.0, 4500.0, 100.0, fx=1.10)
    assert v == pytest.approx(500.0 / 110.0)
    assert leverage(Side.LONG, 5000.0, 4500.0, 100.0, fx=1.10) == pytest.approx(10.0)


def test_barrier_distance():
    assert barrier_distance(Side.LONG, 100.0, 92.0) == pytest.approx(0.08)
    assert barrier_distance(Side.SHORT, 100.0, 108.0) == pytest.approx(0.08)
    assert barrier_distance(Side.LONG, 100.0, 101.0) < 0.0


def test_knock_out_equality_and_intraday_extremes():
    assert is_knocked_out(Side.LONG, 95.0, MarketState(D, spot=100.0, low=95.0))
    assert not is_knocked_out(Side.LONG, 95.0, MarketState(D, spot=100.0, low=95.01))
    assert is_knocked_out(Side.SHORT, 105.0, MarketState(D, spot=100.0, high=105.0))
    assert not is_knocked_out(Side.SHORT, 105.0, MarketState(D, spot=104.0))


def test_residual_value_with_stop_loss_buffer():
    assert residual_value(Side.LONG, 92.0, 90.0, 10.0) == pytest.approx(0.2)
    assert residual_value(Side.LONG, 88.0, 90.0, 10.0) == 0.0  # gap below K
    assert residual_value(Side.SHORT, 108.0, 110.0, 10.0) == pytest.approx(0.2)


def test_price_quote_and_knock_out_paths():
    no_buffer = TurboSpec("T-BEST", Side.LONG, 0.02)
    buffered = TurboSpec("T-SL", Side.LONG, 0.02, stop_loss_buffer=0.03)
    s_equal = TurboState(D, financing_level=90.0, barrier=90.0, ratio=10.0)
    s_gap = TurboState(D, financing_level=90.0, barrier=92.7, ratio=10.0)

    q = price(no_buffer, s_equal, MarketState(D, spot=100.0))
    assert (q.value, q.leverage, q.knocked_out) == (pytest.approx(1.0), pytest.approx(10.0), False)

    crash = MarketState(D, spot=91.0, low=89.0)
    assert price(no_buffer, s_equal, crash).value == 0.0
    assert price(buffered, s_gap, crash, liquidation_price=92.0).value == pytest.approx(0.2)
    with pytest.raises(ValueError):
        price(buffered, s_gap, crash)

    flagged = check_knock_out(buffered, s_gap, crash)
    assert flagged.knocked_out
    assert math.isnan(price(buffered, flagged, MarketState(D, 100.0), liquidation_price=92.0).leverage)


def test_invalid_inputs():
    with pytest.raises(ValueError):
        intrinsic_value(Side.LONG, 100.0, 90.0, 0.0)
    with pytest.raises(ValueError):
        MarketState(D, spot=-1.0)


def test_knock_out_amount_floor():
    crash = MarketState(D, spot=91.0, low=89.0)
    equal = TurboSpec("T-BEST", Side.LONG, 0.02, knock_out_amount=0.001)
    s_equal = TurboState(D, financing_level=90.0, barrier=90.0, ratio=10.0)
    assert price(equal, s_equal, crash).value == 0.001

    buffered = TurboSpec("T-SL", Side.LONG, 0.02, stop_loss_buffer=0.03, knock_out_amount=0.001)
    s_gap = TurboState(D, financing_level=90.0, barrier=92.7, ratio=10.0)
    assert price(buffered, s_gap, crash, liquidation_price=88.0).value == 0.001  # gap below K
    assert price(buffered, s_gap, crash, liquidation_price=92.0).value == pytest.approx(0.2)

    with pytest.raises(ValueError):
        TurboSpec("X", Side.LONG, 0.02, knock_out_amount=-0.01)
