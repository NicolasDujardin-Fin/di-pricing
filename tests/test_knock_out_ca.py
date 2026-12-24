"""A corporate action must never trigger an artificial knock-out.

Each scenario places the barrier just below (LONG) the cum close. At the ex-date
open the underlying drops by the value of the event. Without adjustment the
barrier would be hit; with the adjustment applied at the open, it is not.
"""

from datetime import date

import pytest

from di_pricing.common.corp_actions import apply_corporate_actions
from di_pricing.common.types import (
    Dividend,
    MarketState,
    RightsIssue,
    Side,
    SpinOff,
    StockSplit,
    TurboSpec,
    TurboState,
    default_dividend_factor,
)
from di_pricing.turbo.pricer import check_knock_out, is_knocked_out

EX = date(2026, 5, 4)


@pytest.mark.parametrize(
    ("action", "barrier", "ex_open", "ex_low"),
    [
        (StockSplit(EX, factor=4.0), 96.0, 25.0, 24.5),
        (RightsIssue(EX, n_old=2, n_new=1, subscription_price=70.0, cum_price=100.0), 92.0, 90.0, 89.5),
        (SpinOff(EX, spinoff_value=15.0, cum_price=100.0), 90.0, 85.0, 84.5),
        (Dividend(EX, amount=3.0), 97.5, 97.0, 96.8),
    ],
    ids=["split", "rights", "spin-off", "dividend"],
)
def test_no_artificial_knock_out_long(action, barrier, ex_open, ex_low):
    spec = TurboSpec("T", Side.LONG, 0.02, dividend_factor=1.0)
    state = TurboState(EX, financing_level=barrier, barrier=barrier, ratio=10.0)
    market = MarketState(EX, spot=ex_open, low=ex_low)

    assert is_knocked_out(Side.LONG, barrier, market)  # unadjusted barrier would be hit

    adjusted = apply_corporate_actions(state, [action], spec, EX)
    assert not check_knock_out(spec, adjusted, market).knocked_out


def test_no_artificial_knock_out_short_reverse_split():
    # 1-for-10 reverse split: the share jumps from 100 to 1000, through a 104 barrier.
    spec = TurboSpec("T", Side.SHORT, 0.02)
    state = TurboState(EX, financing_level=104.0, barrier=104.0, ratio=10.0)
    market = MarketState(EX, spot=1000.0, high=1010.0)
    assert is_knocked_out(Side.SHORT, 104.0, market)
    adjusted = apply_corporate_actions(state, [StockSplit(EX, factor=0.1)], spec, EX)
    assert adjusted.barrier == pytest.approx(1040.0)
    assert not check_knock_out(spec, adjusted, market).knocked_out


def test_withholding_can_cause_a_genuine_knock_out_on_a_long():
    """With lambda < 1 the barrier moves by less than the share price drop.

    The distance to the barrier shrinks by (1 - lambda) * D: a knock-out here is
    economically genuine, not an artefact of the adjustment.
    """
    spec = TurboSpec("T", Side.LONG, 0.02, dividend_factor=default_dividend_factor(Side.LONG, 0.15))
    state = TurboState(EX, financing_level=99.8, barrier=99.8, ratio=10.0)
    adjusted = apply_corporate_actions(state, [Dividend(EX, 3.0)], spec, EX)
    assert adjusted.barrier == pytest.approx(97.25)
    assert check_knock_out(spec, adjusted, MarketState(EX, spot=97.0)).knocked_out
