from dataclasses import replace
from datetime import date

import pytest

from di_pricing.common.types import Side, TurboSpec, TurboState
from di_pricing.turbo.financing import (
    reset_stop_loss,
    roll_factor,
    roll_over_period,
    roll_state,
)

THU, FRI, MON = date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 5)


def _spec(side: Side, **kw) -> TurboSpec:
    return TurboSpec(name="T", side=side, financing_spread=0.02, **kw)


def _state(as_of: date, k: float = 100.0) -> TurboState:
    return TurboState(as_of=as_of, financing_level=k, barrier=k, ratio=10.0)


def test_weekday_roll_long_and_short():
    long_ = roll_state(_state(THU), _spec(Side.LONG), ref_rate=0.03, to_date=FRI)
    short = roll_state(_state(THU), _spec(Side.SHORT), ref_rate=0.03, to_date=FRI)
    assert long_.financing_level == 100.013889  # 100 * (1 + 0.05/360), 6 decimals
    assert short.financing_level == 100.002778  # 100 * (1 + 0.01/360)
    assert long_.barrier == long_.financing_level  # no stop-loss buffer: B follows K


def test_weekend_roll_is_three_days():
    spec = replace(_spec(Side.LONG), level_decimals=None)
    weekend = roll_state(_state(FRI), spec, 0.03, MON)
    assert weekend.financing_level == pytest.approx(100.0 * (1 + 0.05 * 3 / 360))
    weekday = roll_state(_state(THU), spec, 0.03, FRI)
    assert weekend.financing_level - 100.0 == pytest.approx(3 * (weekday.financing_level - 100.0))


def test_negative_rates():
    spec_short = replace(_spec(Side.SHORT), level_decimals=None)
    spec_long = replace(_spec(Side.LONG), level_decimals=None)
    # Short: r - s = -0.025 < 0, the level decreases (cost for the short holder).
    short = roll_state(_state(FRI), spec_short, -0.005, MON)
    assert short.financing_level == pytest.approx(100.0 * (1 - 0.025 * 3 / 360))
    assert short.financing_level < 100.0
    # Long with very negative rates: r + s = -0.01 < 0, the level decreases too.
    long_ = roll_state(_state(FRI), spec_long, -0.03, MON)
    assert long_.financing_level == pytest.approx(100.0 * (1 - 0.01 * 3 / 360))


def test_non_positive_factor_rejected():
    with pytest.raises(ValueError):
        roll_factor(Side.LONG, -400.0, 0.0, 1.0)
    with pytest.raises(ValueError):
        roll_factor(Side.LONG, 0.03, -0.01, 1.0)


def test_roll_backwards_rejected_and_same_day_noop():
    s = _state(MON)
    with pytest.raises(ValueError):
        roll_state(s, _spec(Side.LONG), 0.03, FRI)
    assert roll_state(s, _spec(Side.LONG), 0.03, MON) is s


def test_roll_over_period_with_holiday_and_fixing_lag():
    spec = replace(_spec(Side.LONG), level_decimals=None)
    start = _state(date(2025, 12, 31))
    fixings = {date(2025, 12, 31): 0.030, FRI: 0.040}
    out = roll_over_period(start, spec, fixings, MON, holidays={THU})
    # 31/12 -> 02/01: 2 days at the 31/12 fixing; 02/01 -> 05/01: 3 days at the 02/01 fixing.
    expected = 100.0 * (1 + 0.05 * 2 / 360) * (1 + 0.06 * 3 / 360)
    assert out.as_of == MON
    assert out.financing_level == pytest.approx(expected)


def test_missing_fixing_falls_back_then_fails():
    spec = _spec(Side.LONG)
    out = roll_over_period(_state(THU), spec, {date(2025, 12, 30): 0.03}, MON)
    assert out.as_of == MON
    with pytest.raises(ValueError):
        roll_over_period(_state(THU), spec, {MON: 0.03}, MON)


def test_daily_rounding_is_path_dependent():
    spec = _spec(Side.LONG, level_decimals=2)
    s = _state(THU)
    for d in (FRI, MON):
        s = roll_state(s, spec, 0.03, d)
    # Each daily increment (~0.0139, ~0.0417) is rounded on the published level.
    assert s.financing_level == 100.05


def test_barrier_with_buffer_fixed_until_reset():
    spec = _spec(Side.LONG, stop_loss_buffer=0.03)
    s = TurboState.at_issue(spec, THU, financing_level=100.0, ratio=10.0)
    assert s.barrier == pytest.approx(103.0)
    rolled = roll_state(s, spec, 0.03, FRI)
    assert rolled.barrier == s.barrier
    reset = reset_stop_loss(rolled, spec)
    assert reset.barrier == pytest.approx(rolled.financing_level * 1.03, abs=1e-6)


def test_knocked_out_state_does_not_roll():
    s = replace(_state(THU), knocked_out=True)
    assert roll_state(s, _spec(Side.LONG), 0.03, FRI) is s
