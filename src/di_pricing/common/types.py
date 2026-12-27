r"""Core data types: product terms, product state, market state, corporate actions.

Design
------
* :class:`TurboSpec` holds the **contractual terms**, which never change.
* :class:`TurboState` holds what **evolves** through time: financing level
  :math:`K_t`, barrier :math:`B_t`, ratio and knock-out status.
* :class:`MarketState` is an observation of the underlying (and FX) on a date.
* :class:`CorporateAction` subclasses describe events; each one only knows how
  to express itself as an :class:`Adjustment`. The generic engine applying it
  lives in :mod:`di_pricing.common.corp_actions`.

All classes are immutable (``frozen=True``): functions return new instances.

Units
-----
* Rates and spreads are decimals: ``0.03`` means 3 %.
* ``ratio`` is the number of Turbos per one underlying share/unit.
* ``fx`` is the number of units of the **underlying currency** for one unit of
  the **Turbo currency** (e.g. ``1.10`` for EURUSD, Turbo in EUR on a USD
  underlying). It is ``1.0`` when both currencies are identical.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from enum import Enum

from di_pricing.common.conventions import DayCount

__all__ = [
    "Side",
    "TurboSpec",
    "TurboState",
    "MarketState",
    "Adjustment",
    "CorporateAction",
    "Dividend",
    "StockSplit",
    "RightsIssue",
    "SpinOff",
    "default_dividend_factor",
]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


class Side(Enum):
    """Direction of the Turbo."""

    LONG = "long"
    SHORT = "short"

    @property
    def sign(self) -> int:
        """``+1`` for LONG, ``-1`` for SHORT."""
        return 1 if self is Side.LONG else -1


@dataclass(frozen=True)
class TurboSpec:
    r"""Contractual terms of a Turbo Certificate / Mini-Future.

    Attributes:
        name: Free label (ISIN, ticker...).
        side: LONG or SHORT.
        financing_spread: Issuer spread :math:`s_{\text{fin}} \geq 0`.
        day_count: Convention used for the daily financing roll.
        dividend_factor: Tax retention factor :math:`\lambda \in [0, 1]` applied
            to dividends (see :func:`default_dividend_factor`).
        stop_loss_buffer: Relative gap between barrier and financing level,
            set by the prospectus and independent of the product's name.
            ``0`` means :math:`B_t = K_t` (e.g. BEST Turbos): a knock-out pays
            nothing. ``> 0`` means :math:`B \neq K` (Turbos with a stop-loss,
            Mini-Futures): :math:`B = K (1 + \text{buffer})` (LONG) or
            :math:`B = K (1 - \text{buffer})` (SHORT) at each reset, and a
            knock-out pays a residual value.
        knock_out_amount: Minimum amount paid per Turbo on a knock-out, in
            Turbo currency (e.g. ``0.001`` EUR at some issuers). Default 0.
        level_decimals: Rounding of published :math:`K_t` and :math:`B_t`
            (``None`` = no rounding).
        ratio_decimals: Rounding of the ratio after a corporate action
            (``None`` = no rounding, the default: rounding the ratio breaks
            exact value invariance).
        currency: Currency of the Turbo.
        underlying_currency: Currency of the underlying.
    """

    name: str
    side: Side
    financing_spread: float
    day_count: DayCount = DayCount.ACT_360
    dividend_factor: float = 1.0
    stop_loss_buffer: float = 0.0
    knock_out_amount: float = 0.0
    level_decimals: int | None = 6
    ratio_decimals: int | None = None
    currency: str = "EUR"
    underlying_currency: str = "EUR"

    def __post_init__(self) -> None:
        _require(self.financing_spread >= 0.0, "financing_spread must be >= 0")
        _require(0.0 <= self.dividend_factor <= 1.0, "dividend_factor must be in [0, 1]")
        _require(0.0 <= self.stop_loss_buffer < 1.0, "stop_loss_buffer must be in [0, 1)")
        _require(self.knock_out_amount >= 0.0, "knock_out_amount must be >= 0")

    @property
    def has_stop_loss_buffer(self) -> bool:
        r"""``True`` when the barrier differs from the financing level (:math:`B \neq K`)."""
        return self.stop_loss_buffer > 0.0


def default_dividend_factor(side: Side, withholding_rate: float) -> float:
    r"""Typical retention factor :math:`\lambda` by side.

    * LONG : :math:`\lambda = 1 - w` where :math:`w` is the withholding tax
      rate suffered by the issuer's hedge (long the share, receives the net
      dividend).
    * SHORT: :math:`\lambda = 1` (the hedge is short the share and pays the
      gross dividend).

    Example:
        >>> default_dividend_factor(Side.LONG, 0.15)
        0.85
    """
    _require(0.0 <= withholding_rate <= 1.0, "withholding_rate must be in [0, 1]")
    return 1.0 - withholding_rate if side is Side.LONG else 1.0


@dataclass(frozen=True)
class TurboState:
    r"""State of one Turbo at the close of ``as_of``.

    Attributes:
        as_of: Date of the state.
        financing_level: :math:`K_t` (strike), in underlying currency.
        barrier: :math:`B_t` (knock-out / stop-loss level), in underlying currency.
        ratio: Number of Turbos per one underlying.
        knocked_out: Once ``True``, the state is frozen.
    """

    as_of: date
    financing_level: float
    barrier: float
    ratio: float
    knocked_out: bool = False

    def __post_init__(self) -> None:
        _require(self.financing_level > 0.0, "financing_level must be > 0")
        _require(self.barrier > 0.0, "barrier must be > 0")
        _require(self.ratio > 0.0, "ratio must be > 0")

    @classmethod
    def at_issue(cls, spec: TurboSpec, as_of: date, financing_level: float, ratio: float) -> TurboState:
        r"""Initial state with the barrier derived from the spec's buffer.

        :math:`B = K (1 + \text{sign} \cdot \text{buffer})`.
        """
        barrier = financing_level * (1.0 + spec.side.sign * spec.stop_loss_buffer)
        return cls(as_of=as_of, financing_level=financing_level, barrier=barrier, ratio=ratio)


@dataclass(frozen=True)
class MarketState:
    """Observation of the market on ``as_of``.

    Attributes:
        as_of: Observation date.
        spot: Underlying price :math:`S_t` (close or current), underlying currency.
        fx: Underlying-currency units per one Turbo-currency unit.
        low: Intraday low, used for knock-out detection on LONG (optional).
        high: Intraday high, used for knock-out detection on SHORT (optional).
    """

    as_of: date
    spot: float
    fx: float = 1.0
    low: float | None = None
    high: float | None = None

    def __post_init__(self) -> None:
        _require(self.spot > 0.0, "spot must be > 0")
        _require(self.fx > 0.0, "fx must be > 0")
        if self.low is not None:
            _require(0.0 < self.low <= self.spot, "low must be in (0, spot]")
        if self.high is not None:
            _require(self.high >= self.spot, "high must be >= spot")


@dataclass(frozen=True)
class Adjustment:
    r"""Generic corporate-action adjustment.

    .. math::

        K_{\text{new}} = K_{\text{old}} \cdot m - a, \qquad
        B_{\text{new}} = B_{\text{old}} \cdot m - a, \qquad
        \text{Ratio}_{\text{new}} = \text{Ratio}_{\text{old}} \cdot r

    Attributes:
        level_multiplier: :math:`m`.
        level_shift: :math:`a` (subtracted, in underlying currency).
        ratio_multiplier: :math:`r`.
    """

    level_multiplier: float = 1.0
    level_shift: float = 0.0
    ratio_multiplier: float = 1.0


@dataclass(frozen=True)
class CorporateAction(ABC):
    """Base class: an event effective at the open of ``ex_date``.

    Amounts are expressed in **cum** (pre-event) units of the underlying.
    """

    ex_date: date

    @abstractmethod
    def adjustment(self, spec: TurboSpec) -> Adjustment:
        """Express the event as an :class:`Adjustment` for ``spec``."""


@dataclass(frozen=True)
class Dividend(CorporateAction):
    r"""Ordinary or special cash dividend :math:`D` per share.

    .. math::

        K_{\text{new}} = K_{\text{old}} - \lambda D, \qquad
        B_{\text{new}} = B_{\text{old}} - \lambda D

    :math:`\lambda` is ``spec.dividend_factor`` unless ``retention`` overrides
    it (e.g. a return of capital that bears no withholding tax).
    """

    amount: float
    retention: float | None = None

    def __post_init__(self) -> None:
        _require(self.amount >= 0.0, "dividend amount must be >= 0")
        if self.retention is not None:
            _require(0.0 <= self.retention <= 1.0, "retention must be in [0, 1]")

    def adjustment(self, spec: TurboSpec) -> Adjustment:
        lam = spec.dividend_factor if self.retention is None else self.retention
        return Adjustment(level_shift=lam * self.amount)


@dataclass(frozen=True)
class StockSplit(CorporateAction):
    r"""Split of :math:`k` new shares per old share (reverse split: :math:`k < 1`).

    .. math::

        K_{\text{new}} = K_{\text{old}} / k, \quad
        B_{\text{new}} = B_{\text{old}} / k, \quad
        \text{Ratio}_{\text{new}} = \text{Ratio}_{\text{old}} / k

    Example: 4-for-1 split :math:`\Rightarrow k = 4`; 1-for-10 reverse split
    :math:`\Rightarrow k = 0.1`.
    """

    factor: float

    def __post_init__(self) -> None:
        _require(self.factor > 0.0, "split factor must be > 0")

    def adjustment(self, spec: TurboSpec) -> Adjustment:
        m = 1.0 / self.factor
        return Adjustment(level_multiplier=m, ratio_multiplier=m)


@dataclass(frozen=True)
class RightsIssue(CorporateAction):
    r"""Rights issue: :math:`N_{\text{new}}` new shares at :math:`P_{\text{sub}}`
    for :math:`N_{\text{old}}` old shares.

    .. math::

        \text{TERP} = \frac{N_{\text{old}} S_{\text{cum}} + N_{\text{new}} P_{\text{sub}}}
                           {N_{\text{old}} + N_{\text{new}}}, \qquad
        R = \frac{\text{TERP}}{S_{\text{cum}}}

    and :math:`K, B, \text{Ratio}` are all multiplied by :math:`R`.

    If :math:`P_{\text{sub}} \geq S_{\text{cum}}` the rights are worthless and
    no adjustment is made (:math:`R = 1`).
    """

    n_old: float
    n_new: float
    subscription_price: float
    cum_price: float

    def __post_init__(self) -> None:
        _require(self.n_old > 0.0 and self.n_new > 0.0, "n_old and n_new must be > 0")
        _require(self.subscription_price >= 0.0, "subscription_price must be >= 0")
        _require(self.cum_price > 0.0, "cum_price must be > 0")

    @property
    def terp(self) -> float:
        """Theoretical ex-rights price."""
        return (self.n_old * self.cum_price + self.n_new * self.subscription_price) / (
            self.n_old + self.n_new
        )

    @property
    def adjustment_factor(self) -> float:
        r""":math:`R = \text{TERP} / S_{\text{cum}}`, floored at no adjustment."""
        if self.subscription_price >= self.cum_price:
            return 1.0
        return self.terp / self.cum_price

    def adjustment(self, spec: TurboSpec) -> Adjustment:
        r = self.adjustment_factor
        return Adjustment(level_multiplier=r, ratio_multiplier=r)


@dataclass(frozen=True)
class SpinOff(CorporateAction):
    r"""Spin-off of an entity worth :math:`V_{\text{spinoff}}` per parent share
    at the cum-date close.

    .. math::

        R = 1 - \frac{V_{\text{spinoff}}}{S_{\text{cum}}}

    and :math:`K, B, \text{Ratio}` are all multiplied by :math:`R`.
    """

    spinoff_value: float
    cum_price: float

    def __post_init__(self) -> None:
        _require(self.cum_price > 0.0, "cum_price must be > 0")
        _require(
            0.0 < self.spinoff_value < self.cum_price,
            "spinoff_value must be in (0, cum_price)",
        )

    @property
    def adjustment_factor(self) -> float:
        r""":math:`R = 1 - V_{\text{spinoff}} / S_{\text{cum}}`."""
        return 1.0 - self.spinoff_value / self.cum_price

    def adjustment(self, spec: TurboSpec) -> Adjustment:
        r = self.adjustment_factor
        return Adjustment(level_multiplier=r, ratio_multiplier=r)
