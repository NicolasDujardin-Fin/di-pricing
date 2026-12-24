r"""Day-count conventions, business-day utilities and rounding.

Day-count fraction
------------------
For a period ``[start, end]`` the year fraction is

.. math::

    \tau(\text{start}, \text{end}) = \frac{\Delta d}{B}

where :math:`\Delta d` is the day count of the period under the chosen
convention and :math:`B` the basis (360 or 365).

* ``ACT/360``  : :math:`\Delta d` = calendar days, :math:`B = 360`.
* ``ACT/365F`` : :math:`\Delta d` = calendar days, :math:`B = 365` (fixed, no leap-year rule).
* ``30/360``   : Bond Basis (ISDA 2006, 4.16(f)), :math:`B = 360` and

  .. math::

      \Delta d = 360 (Y_2 - Y_1) + 30 (M_2 - M_1) + (D_2 - D_1)

  with :math:`D_1 = 31 \to 30`, and :math:`D_2 = 31 \to 30` only if
  :math:`D_1 \geq 30` (after the first adjustment).

Business days
-------------
Saturdays and Sundays are never business days. Holidays are passed explicitly
as a collection of dates: the package ships no holiday calendar on purpose.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

__all__ = [
    "DayCount",
    "day_count_days",
    "year_fraction",
    "is_weekend",
    "is_business_day",
    "next_business_day",
    "previous_business_day",
    "business_days",
    "round_half_up",
]

_NO_HOLIDAYS: frozenset[date] = frozenset()


class DayCount(Enum):
    """Supported day-count conventions."""

    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    THIRTY_360 = "30/360"

    @property
    def basis(self) -> int:
        r"""Denominator :math:`B` of the year fraction."""
        return 365 if self is DayCount.ACT_365F else 360


def _check_order(start: date, end: date) -> None:
    if end < start:
        raise ValueError(f"end ({end}) must not be before start ({start})")


def day_count_days(start: date, end: date, dc: DayCount) -> int:
    r"""Number of days :math:`\Delta d` between ``start`` and ``end`` under ``dc``.

    Raises:
        ValueError: if ``end < start``.
    """
    _check_order(start, end)
    if dc is DayCount.THIRTY_360:
        d1 = 30 if start.day == 31 else start.day
        d2 = 30 if (end.day == 31 and d1 >= 30) else end.day
        return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)
    return (end - start).days


def year_fraction(start: date, end: date, dc: DayCount) -> float:
    r"""Year fraction :math:`\Delta d / B` between ``start`` and ``end``.

    Example:
        >>> year_fraction(date(2026, 1, 2), date(2026, 1, 5), DayCount.ACT_360)  # Fri -> Mon
        0.008333333333333333
    """
    return day_count_days(start, end, dc) / dc.basis


def is_weekend(d: date) -> bool:
    """``True`` on Saturday and Sunday."""
    return d.weekday() >= 5


def is_business_day(d: date, holidays: Collection[date] = _NO_HOLIDAYS) -> bool:
    """``True`` if ``d`` is neither a weekend day nor in ``holidays``."""
    return not is_weekend(d) and d not in holidays


def next_business_day(d: date, holidays: Collection[date] = _NO_HOLIDAYS) -> date:
    """First business day strictly after ``d``."""
    nxt = d + timedelta(days=1)
    while not is_business_day(nxt, holidays):
        nxt += timedelta(days=1)
    return nxt


def previous_business_day(d: date, holidays: Collection[date] = _NO_HOLIDAYS) -> date:
    """Last business day strictly before ``d``."""
    prv = d - timedelta(days=1)
    while not is_business_day(prv, holidays):
        prv -= timedelta(days=1)
    return prv


def business_days(
    start: date, end: date, holidays: Collection[date] = _NO_HOLIDAYS
) -> Iterator[date]:
    """Yield the business days in the half-open interval ``]start, end]``.

    ``start`` itself is excluded: it is the date of the last known state.
    """
    _check_order(start, end)
    d = start
    while True:
        d = next_business_day(d, holidays)
        if d > end:
            return
        yield d


def round_half_up(x: float, decimals: int | None) -> float:
    """Round ``x`` to ``decimals`` places, ties away from zero.

    The value goes through its shortest decimal representation (``repr``)
    before rounding, so that ``round_half_up(2.675, 2) == 2.68`` whereas the
    built-in ``round`` gives ``2.67`` because of binary floating point.

    ``decimals=None`` returns ``x`` unchanged (no rounding).
    """
    if decimals is None:
        return x
    if decimals < 0:
        raise ValueError("decimals must be >= 0 or None")
    quantum = Decimal(1).scaleb(-decimals)
    return float(Decimal(repr(x)).quantize(quantum, rounding=ROUND_HALF_UP))
