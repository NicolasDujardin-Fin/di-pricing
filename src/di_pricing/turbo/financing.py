r"""Daily roll of the financing level :math:`K_t`.

Over a period of :math:`\Delta d` days with basis :math:`B` (see
:mod:`di_pricing.common.conventions`):

.. math::

    \text{LONG:}\quad  K_t = K_{t-1}\left(1 + (r_{\text{ref}} + s_{\text{fin}})\frac{\Delta d}{B}\right)

    \text{SHORT:}\quad K_t = K_{t-1}\left(1 + (r_{\text{ref}} - s_{\text{fin}})\frac{\Delta d}{B}\right)

Conventions
-----------
* The roll happens on business days. :math:`\Delta d` counts the calendar days
  since the previous roll: 1 on a normal weekday, 3 from Friday to Monday, and
  holidays are absorbed automatically.
* The reference rate applied over :math:`]t-1, t]` is the fixing published on
  :math:`t-1` (the previous roll date). A missing fixing falls back to the last
  known one.
* Negative rates need no special treatment: if :math:`r_{\text{ref}} \pm s_{\text{fin}} < 0`
  the level simply decreases. For a SHORT this is a cost to the holder (the
  level moves towards the spot). The only guard is a strictly positive factor.
* The published level is rounded each day (``spec.level_decimals``) and the
  next roll starts from the rounded value, like an issuer's daily publication.
* Barrier: with no stop-loss buffer the barrier follows the level,
  :math:`B_t = K_t`. With a buffer (:math:`B \neq K`, whether the product is
  called a Turbo or a Mini-Future) the barrier stays fixed between resets;
  call :func:`reset_stop_loss` on the reset dates defined by the prospectus.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Collection, Mapping
from dataclasses import replace
from datetime import date

from di_pricing.common.conventions import (
    DayCount,
    business_days,
    round_half_up,
    year_fraction,
)
from di_pricing.common.types import Side, TurboSpec, TurboState

__all__ = [
    "roll_factor",
    "roll_financing_level",
    "roll_state",
    "roll_over_period",
    "reset_stop_loss",
]


def roll_factor(side: Side, ref_rate: float, spread: float, year_frac: float) -> float:
    r"""Growth factor :math:`1 + (r_{\text{ref}} \pm s_{\text{fin}})\,\tau`.

    The spread is added for LONG and subtracted for SHORT.

    Raises:
        ValueError: if ``spread < 0``, ``year_frac < 0`` or the factor is not
            strictly positive.
    """
    if spread < 0.0:
        raise ValueError("spread must be >= 0")
    if year_frac < 0.0:
        raise ValueError("year_frac must be >= 0")
    factor = 1.0 + (ref_rate + side.sign * spread) * year_frac
    if factor <= 0.0:
        raise ValueError(f"non-positive roll factor ({factor}): check rate and period")
    return factor


def roll_financing_level(
    level: float,
    side: Side,
    ref_rate: float,
    spread: float,
    start: date,
    end: date,
    day_count: DayCount,
) -> float:
    """Roll ``level`` from ``start`` to ``end`` in one step (unrounded).

    Example:
        >>> roll_financing_level(100.0, Side.LONG, 0.03, 0.02,
        ...                      date(2026, 1, 2), date(2026, 1, 5), DayCount.ACT_360)
        100.04166666666667
    """
    return level * roll_factor(side, ref_rate, spread, year_fraction(start, end, day_count))


def roll_state(
    state: TurboState, spec: TurboSpec, ref_rate: float, to_date: date
) -> TurboState:
    """Roll ``state`` to ``to_date`` with a single rate, then round.

    A knocked-out state, or ``to_date == state.as_of``, returns ``state`` unchanged.

    Raises:
        ValueError: if ``to_date < state.as_of``.
    """
    if to_date < state.as_of:
        raise ValueError(f"cannot roll backwards from {state.as_of} to {to_date}")
    if state.knocked_out or to_date == state.as_of:
        return state

    raw = roll_financing_level(
        state.financing_level,
        spec.side,
        ref_rate,
        spec.financing_spread,
        state.as_of,
        to_date,
        spec.day_count,
    )
    level = round_half_up(raw, spec.level_decimals)
    barrier = state.barrier if spec.has_stop_loss_buffer else level
    return replace(state, as_of=to_date, financing_level=level, barrier=barrier)


def _fixing_on_or_before(dates: list[date], fixings: Mapping[date, float], d: date) -> float:
    i = bisect_right(dates, d)
    if i == 0:
        raise ValueError(f"no reference-rate fixing on or before {d}")
    return fixings[dates[i - 1]]


def roll_over_period(
    state: TurboState,
    spec: TurboSpec,
    fixings: Mapping[date, float],
    to_date: date,
    holidays: Collection[date] = frozenset(),
) -> TurboState:
    """Roll ``state`` day by day over every business day in ``]state.as_of, to_date]``.

    Each step uses the fixing of the previous roll date (or the last fixing
    before it). If ``to_date`` is not a business day, the returned state is
    dated on the last business day before it.

    Args:
        state: Starting state (close of ``state.as_of``).
        spec: Product terms.
        fixings: Reference-rate fixings by publication date.
        to_date: Last date to roll to.
        holidays: Non-business days besides weekends.
    """
    dates = sorted(fixings)
    for d in business_days(state.as_of, to_date, holidays):
        if state.knocked_out:
            break
        rate = _fixing_on_or_before(dates, fixings, state.as_of)
        state = roll_state(state, spec, rate, d)
    return state


def reset_stop_loss(state: TurboState, spec: TurboSpec) -> TurboState:
    r"""Reset the barrier from the current financing level.

    .. math::

        B = K\,(1 + \text{buffer}) \ \text{(LONG)}, \qquad
        B = K\,(1 - \text{buffer}) \ \text{(SHORT)}

    With no buffer this gives :math:`B = K`.
    """
    if state.knocked_out:
        return state
    barrier = round_half_up(
        state.financing_level * (1.0 + spec.side.sign * spec.stop_loss_buffer),
        spec.level_decimals,
    )
    return replace(state, barrier=barrier)
