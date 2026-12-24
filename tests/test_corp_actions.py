"""Value invariance across corporate actions and long/short dividend asymmetry.

Reference set-up: cum-date close S = 100, Ratio = 10.
* LONG  K = 80  -> V = 2.0
* SHORT K = 120 -> V = 2.0
"""

from dataclasses import replace
from datetime import date

import pytest

from di_pricing.common.corp_actions import apply_corporate_action, apply_corporate_actions
from di_pricing.common.types import (
    Dividend,
    RightsIssue,
    Side,
    SpinOff,
    StockSplit,
    TurboSpec,
    TurboState,
    default_dividend_factor,
)
from di_pricing.turbo.pricer import intrinsic_value

EX = date(2026, 5, 4)
S_CUM = 100.0


def _setup(side: Side, withholding: float = 0.0):
    k = 80.0 if side is Side.LONG else 120.0
    spec = TurboSpec("T", side, 0.02, dividend_factor=default_dividend_factor(side, withholding))
    state = TurboState(EX, financing_level=k, barrier=k, ratio=10.0)
    return spec, state


def _value(spec, state, spot):
    return intrinsic_value(spec.side, spot, state.financing_level, state.ratio)


@pytest.mark.parametrize("side", [Side.LONG, Side.SHORT])
@pytest.mark.parametrize(
    ("action", "s_ex"),
    [
        (StockSplit(EX, factor=4.0), 25.0),
        (StockSplit(EX, factor=0.1), 1000.0),  # 1-for-10 reverse split
        (RightsIssue(EX, n_old=2, n_new=1, subscription_price=70.0, cum_price=S_CUM), 90.0),
        (SpinOff(EX, spinoff_value=15.0, cum_price=S_CUM), 85.0),
        (Dividend(EX, amount=3.0), 97.0),  # no withholding: lambda = 1
    ],
    ids=["split", "reverse-split", "rights", "spin-off", "dividend"],
)
def test_intrinsic_value_invariance(side, action, s_ex):
    spec, state = _setup(side)
    v_cum = _value(spec, state, S_CUM)
    new = apply_corporate_action(state, action, spec)
    assert _value(spec, new, s_ex) == pytest.approx(v_cum, abs=1e-9)
    assert new.barrier == new.financing_level  # Turbo stays a Turbo


def test_rights_issue_terp_and_factor():
    ri = RightsIssue(EX, n_old=2, n_new=1, subscription_price=70.0, cum_price=100.0)
    assert ri.terp == pytest.approx(90.0)
    assert ri.adjustment_factor == pytest.approx(0.9)
    out_of_money = RightsIssue(EX, n_old=2, n_new=1, subscription_price=105.0, cum_price=100.0)
    assert out_of_money.adjustment_factor == 1.0


def test_dividend_tax_asymmetry_long_vs_short():
    d, w = 3.0, 0.15
    spec_l, st_l = _setup(Side.LONG, withholding=w)
    spec_s, st_s = _setup(Side.SHORT, withholding=w)
    assert spec_l.dividend_factor == pytest.approx(0.85)
    assert spec_s.dividend_factor == 1.0

    new_l = apply_corporate_action(st_l, Dividend(EX, d), spec_l)
    new_s = apply_corporate_action(st_s, Dividend(EX, d), spec_s)
    assert new_l.financing_level == pytest.approx(80.0 - 0.85 * d)
    assert new_s.financing_level == pytest.approx(120.0 - d)

    s_ex = S_CUM - d
    # Short: exact invariance. Long: the holder bears the withholding tax.
    assert _value(spec_s, new_s, s_ex) == pytest.approx(2.0)
    assert _value(spec_l, new_l, s_ex) == pytest.approx(2.0 - w * d / 10.0)


def test_dividend_retention_override():
    spec, state = _setup(Side.LONG, withholding=0.15)
    new = apply_corporate_action(state, Dividend(EX, 3.0, retention=1.0), spec)
    assert new.financing_level == pytest.approx(77.0)


def test_only_actions_of_the_day_are_applied_in_order():
    spec, state = _setup(Side.LONG)
    actions = [
        Dividend(EX, 4.0),  # in pre-split units
        StockSplit(EX, 2.0),
        Dividend(date(2026, 6, 1), 10.0),  # other date: ignored
    ]
    new = apply_corporate_actions(state, actions, spec, EX)
    assert new.financing_level == pytest.approx((80.0 - 4.0) / 2.0)
    assert new.ratio == pytest.approx(5.0)


def test_knocked_out_state_is_not_adjusted():
    spec, state = _setup(Side.LONG)
    ko = replace(state, knocked_out=True)
    assert apply_corporate_action(ko, StockSplit(EX, 4.0), spec) is ko


def test_dividend_larger_than_level_rejected():
    spec, state = _setup(Side.LONG)
    with pytest.raises(ValueError):
        apply_corporate_action(state, Dividend(EX, 200.0), spec)


def test_mini_future_barrier_adjusted_like_level():
    spec = TurboSpec("M", Side.LONG, 0.02, stop_loss_buffer=0.03)
    state = TurboState(EX, financing_level=80.0, barrier=82.4, ratio=10.0)
    new = apply_corporate_action(state, StockSplit(EX, 4.0), spec)
    assert (new.financing_level, new.barrier) == (pytest.approx(20.0), pytest.approx(20.6))
    new = apply_corporate_action(state, Dividend(EX, 2.0), spec)
    assert (new.financing_level, new.barrier) == (pytest.approx(78.0), pytest.approx(80.4))


def test_ratio_rounding_breaks_exact_invariance_only_slightly():
    spec = TurboSpec("T", Side.LONG, 0.02, ratio_decimals=4)
    state = TurboState(EX, financing_level=80.0, barrier=80.0, ratio=10.0)
    new = apply_corporate_action(state, SpinOff(EX, spinoff_value=1.0, cum_price=3.0), spec)
    assert new.ratio == 6.6667  # 10 * 2/3 rounded
    assert _value(spec, new, S_CUM * 2 / 3) == pytest.approx(2.0, rel=1e-4)
