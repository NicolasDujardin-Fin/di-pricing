from datetime import date

import pytest

from di_pricing.common.conventions import (
    DayCount,
    business_days,
    day_count_days,
    is_business_day,
    next_business_day,
    previous_business_day,
    round_half_up,
    year_fraction,
)

FRI, SAT, MON = date(2026, 1, 2), date(2026, 1, 3), date(2026, 1, 5)


def test_act_conventions():
    assert year_fraction(FRI, MON, DayCount.ACT_360) == pytest.approx(3 / 360)
    assert year_fraction(FRI, MON, DayCount.ACT_365F) == pytest.approx(3 / 365)
    # ACT/365F ignores leap years.
    assert year_fraction(date(2028, 1, 1), date(2029, 1, 1), DayCount.ACT_365F) == pytest.approx(366 / 365)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2026, 1, 31), date(2026, 2, 28), 28),  # D1=31 -> 30
        (date(2026, 1, 30), date(2026, 3, 31), 60),  # D1>=30 so D2=31 -> 30
        (date(2026, 1, 15), date(2026, 3, 31), 76),  # D1<30 so D2 stays 31
        (date(2026, 1, 2), date(2026, 1, 5), 3),
        (date(2025, 12, 31), date(2026, 12, 31), 360),
    ],
)
def test_thirty_360_bond_basis(start, end, expected):
    assert day_count_days(start, end, DayCount.THIRTY_360) == expected


def test_backwards_period_rejected():
    with pytest.raises(ValueError):
        day_count_days(MON, FRI, DayCount.ACT_360)


def test_business_days_and_holidays():
    assert not is_business_day(SAT)
    assert next_business_day(FRI) == MON
    assert previous_business_day(MON) == FRI
    holidays = {date(2026, 1, 1)}
    assert previous_business_day(FRI, holidays) == date(2025, 12, 31)
    assert list(business_days(date(2025, 12, 31), MON, holidays)) == [FRI, MON]


def test_round_half_up():
    assert round_half_up(2.675, 2) == 2.68  # built-in round gives 2.67
    assert round_half_up(-2.675, 2) == -2.68
    assert round_half_up(100.0138888889, 6) == 100.013889
    assert round_half_up(1.23456789, None) == 1.23456789
