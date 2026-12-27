r"""Intrinsic value, leverage, barrier distance, knock-out and residual value.

With :math:`S_t` the spot, :math:`K_t` the financing level, :math:`B_t` the
barrier, :math:`\text{Ratio}` the number of Turbos per underlying and
:math:`\text{FX}_t` the underlying-currency units per Turbo-currency unit:

.. math::

    V_t^{\text{LONG}} = \frac{\max(0, S_t - K_t)}{\text{Ratio}\cdot\text{FX}_t}, \qquad
    V_t^{\text{SHORT}} = \frac{\max(0, K_t - S_t)}{\text{Ratio}\cdot\text{FX}_t}

.. math::

    \text{Leverage}_t = \frac{S_t}{V_t\cdot\text{Ratio}\cdot\text{FX}_t}

.. math::

    d_t^{\text{LONG}} = \frac{S_t - B_t}{S_t}, \qquad
    d_t^{\text{SHORT}} = \frac{B_t - S_t}{S_t}

Knock-out: LONG when the low touches or crosses the barrier
(:math:`S^{\text{low}} \le B_t`), SHORT when the high does
(:math:`S^{\text{high}} \ge B_t`). Equality triggers the knock-out.

Residual value after a knock-out when :math:`B \neq K` (Turbo with a stop-loss,
Mini-Future), the hedge being unwound at
:math:`S_{\text{liq}}`:

.. math::

    V_{\text{res}}^{\text{LONG}} = \frac{\max(0, S_{\text{liq}} - K_t)}{\text{Ratio}\cdot\text{FX}_t},
    \qquad
    V_{\text{res}}^{\text{SHORT}} = \frac{\max(0, K_t - S_{\text{liq}})}{\text{Ratio}\cdot\text{FX}_t}

Prices are returned unrounded; use
:func:`di_pricing.common.conventions.round_half_up` for display.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from di_pricing.common.types import MarketState, Side, TurboSpec, TurboState

__all__ = [
    "intrinsic_value",
    "leverage",
    "barrier_distance",
    "is_knocked_out",
    "residual_value",
    "check_knock_out",
    "TurboQuote",
    "price",
]


def _check_positive(**values: float) -> None:
    for name, v in values.items():
        if not v > 0.0:
            raise ValueError(f"{name} must be > 0 (got {v})")


def intrinsic_value(
    side: Side, spot: float, financing_level: float, ratio: float, fx: float = 1.0
) -> float:
    """Intrinsic value of one Turbo, in Turbo currency.

    Example:
        >>> intrinsic_value(Side.LONG, spot=100.0, financing_level=90.0, ratio=10.0)
        1.0
    """
    _check_positive(spot=spot, financing_level=financing_level, ratio=ratio, fx=fx)
    return max(0.0, side.sign * (spot - financing_level)) / (ratio * fx)


def leverage(
    side: Side, spot: float, financing_level: float, ratio: float, fx: float = 1.0
) -> float:
    """Leverage (gearing). ``math.inf`` when the intrinsic value is zero.

    Example:
        >>> leverage(Side.LONG, spot=100.0, financing_level=90.0, ratio=10.0)
        10.0
    """
    value = intrinsic_value(side, spot, financing_level, ratio, fx)
    if value == 0.0:
        return math.inf
    return spot / (value * ratio * fx)


def barrier_distance(side: Side, spot: float, barrier: float) -> float:
    """Relative distance to the barrier; negative once the barrier is crossed."""
    _check_positive(spot=spot, barrier=barrier)
    return side.sign * (spot - barrier) / spot


def is_knocked_out(side: Side, barrier: float, market: MarketState) -> bool:
    """``True`` if the market observation touches or crosses the barrier.

    Uses ``market.low`` (LONG) or ``market.high`` (SHORT) when available,
    otherwise ``market.spot``.
    """
    if side is Side.LONG:
        observed = market.low if market.low is not None else market.spot
        return observed <= barrier
    observed = market.high if market.high is not None else market.spot
    return observed >= barrier


def residual_value(
    side: Side, liquidation_price: float, financing_level: float, ratio: float, fx: float = 1.0
) -> float:
    """Residual value paid after a knock-out, hedge unwound at ``liquidation_price``."""
    return intrinsic_value(side, liquidation_price, financing_level, ratio, fx)


def check_knock_out(spec: TurboSpec, state: TurboState, market: MarketState) -> TurboState:
    """Return ``state`` flagged as knocked out if ``market`` hits the barrier.

    Call it **after** the corporate actions of the day have been applied.
    """
    if state.knocked_out or not is_knocked_out(spec.side, state.barrier, market):
        return state
    return replace(state, knocked_out=True)


@dataclass(frozen=True)
class TurboQuote:
    """Pricing result.

    Attributes:
        value: Intrinsic value, or residual value if knocked out (Turbo currency).
        leverage: Leverage; ``math.nan`` if knocked out, ``math.inf`` if value is 0.
        barrier_distance: Relative distance to the barrier.
        knocked_out: Knock-out status (state flag or barrier hit by ``market``).
    """

    value: float
    leverage: float
    barrier_distance: float
    knocked_out: bool


def price(
    spec: TurboSpec,
    state: TurboState,
    market: MarketState,
    liquidation_price: float | None = None,
) -> TurboQuote:
    r"""Price one Turbo / Mini-Future (intrinsic value, no gap premium).

    If knocked out (by ``state`` or by ``market``), the value is floored at
    ``spec.knock_out_amount``:

    * :math:`B = K` (no stop-loss buffer): ``knock_out_amount``;
    * :math:`B \neq K` (stop-loss buffer, Turbo or Mini-Future):
      :math:`\max(V_{\text{res}}, \text{knock\_out\_amount})` with the residual
      value at ``liquidation_price``, which is then required.

    For a price including the issuer's gap premium, see
    :func:`di_pricing.turbo.gap_risk.price_with_gap_premium`.

    Raises:
        ValueError: knocked out with :math:`B \neq K` and no ``liquidation_price``.
    """
    side = spec.side
    distance = barrier_distance(side, market.spot, state.barrier)
    knocked = state.knocked_out or is_knocked_out(side, state.barrier, market)

    if not knocked:
        return TurboQuote(
            value=intrinsic_value(side, market.spot, state.financing_level, state.ratio, market.fx),
            leverage=leverage(side, market.spot, state.financing_level, state.ratio, market.fx),
            barrier_distance=distance,
            knocked_out=False,
        )

    if spec.has_stop_loss_buffer:
        if liquidation_price is None:
            raise ValueError("knocked out with B != K: liquidation_price is required")
        value = residual_value(
            side, liquidation_price, state.financing_level, state.ratio, market.fx
        )
    else:
        value = 0.0
    value = max(value, spec.knock_out_amount)
    return TurboQuote(value=value, leverage=math.nan, barrier_distance=distance, knocked_out=True)
