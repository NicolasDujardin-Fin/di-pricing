r"""Overnight gap risk of a Turbo / Mini-Future, seen from the issuer.

The issuer is hedged intraday: when the barrier is hit it unwinds the hedge and
pays the residual value. The risk it cannot hedge is an **overnight gap**: the
underlying opens directly beyond the financing level :math:`K`, so the hedge is
unwound at a price worse than :math:`K` and the issuer bears the difference.

Deterministic stress
--------------------
For an opening price :math:`S_{\text{open}} = S\,(1 + g)`:

.. math::

    L^{\text{LONG}} = \frac{\max(0, K - S_{\text{open}})}{\text{Ratio}\cdot\text{FX}}, \qquad
    L^{\text{SHORT}} = \frac{\max(0, S_{\text{open}} - K)}{\text{Ratio}\cdot\text{FX}}

Expected loss (gap premium)
---------------------------
Assume :math:`\ln(S_{\text{open}}/S) \sim \mathcal{N}(-\tfrac12\sigma^2\tau, \sigma^2\tau)`
(no drift over one night), with :math:`\sigma` the annualised volatility of
overnight returns and :math:`\tau = n/365` for :math:`n` nights. The expected
loss is a short-dated option struck at :math:`K` (a put for LONG, a call for
SHORT):

.. math::

    d_{1,2} = \frac{\ln(S/K) \pm \tfrac12\sigma^2\tau}{\sigma\sqrt{\tau}}

.. math::

    \mathbb{E}[L^{\text{LONG}}] = \frac{K\,N(-d_2) - S\,N(-d_1)}{\text{Ratio}\cdot\text{FX}}, \qquad
    \mathbb{E}[L^{\text{SHORT}}] = \frac{S\,N(d_1) - K\,N(d_2)}{\text{Ratio}\cdot\text{FX}}

Expressed as an annualised spread on the Turbo value :math:`V`:

.. math::

    \text{premium}_{\text{bp}} = \frac{\mathbb{E}[L]}{V}\cdot\frac{365}{n}\cdot 10^4

Price including the gap premium
-------------------------------
Issuers charge the gap risk to the holder as a premium over the intrinsic
value (*Aufgeld*), mostly visible when :math:`B = K`; with a large enough
stop-loss buffer the product trades close to intrinsic value. The fair price
over :math:`n` nights is simply

.. math::

    P = V + \mathbb{E}[L]

This is a deliberately simple model (no jumps, no fat tails): use
:func:`gap_stress_table` for explicit jump scenarios.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from di_pricing.common.types import Side, TurboSpec, TurboState
from di_pricing.turbo.pricer import intrinsic_value

__all__ = [
    "gap_loss",
    "gap_stress_table",
    "overnight_gap_premium",
    "gap_premium_bps",
    "price_with_gap_premium",
]


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def gap_loss(
    side: Side, financing_level: float, ratio: float, open_price: float, fx: float = 1.0
) -> float:
    """Issuer loss per Turbo if the hedge is unwound at ``open_price``."""
    if open_price <= 0.0 or financing_level <= 0.0 or ratio <= 0.0 or fx <= 0.0:
        raise ValueError("open_price, financing_level, ratio and fx must be > 0")
    return max(0.0, side.sign * (financing_level - open_price)) / (ratio * fx)


def gap_stress_table(
    spec: TurboSpec,
    state: TurboState,
    spot: float,
    gaps: Sequence[float],
    fx: float = 1.0,
) -> list[tuple[float, float]]:
    """Issuer loss per Turbo for each relative gap ``g`` (``-0.10`` = -10 %).

    Returns:
        ``[(g, loss), ...]`` in the order of ``gaps``.
    """
    table: list[tuple[float, float]] = []
    for g in gaps:
        if g <= -1.0:
            raise ValueError(f"gap must be > -1 (got {g})")
        loss = gap_loss(spec.side, state.financing_level, state.ratio, spot * (1.0 + g), fx)
        table.append((g, loss))
    return table


def overnight_gap_premium(
    spec: TurboSpec,
    state: TurboState,
    spot: float,
    overnight_vol: float,
    nights: int = 1,
    fx: float = 1.0,
) -> float:
    """Expected issuer loss per Turbo over ``nights`` nights (Turbo currency)."""
    if spot <= 0.0 or overnight_vol <= 0.0 or nights < 1 or fx <= 0.0:
        raise ValueError("spot, overnight_vol and fx must be > 0 and nights >= 1")
    k = state.financing_level
    sd = overnight_vol * math.sqrt(nights / 365.0)
    d1 = (math.log(spot / k) + 0.5 * sd * sd) / sd
    d2 = d1 - sd
    if spec.side is Side.LONG:
        undiscounted = k * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
    else:
        undiscounted = spot * _norm_cdf(d1) - k * _norm_cdf(d2)
    return max(0.0, undiscounted) / (state.ratio * fx)


def gap_premium_bps(
    spec: TurboSpec,
    state: TurboState,
    spot: float,
    overnight_vol: float,
    nights: int = 1,
    fx: float = 1.0,
) -> float:
    """Gap premium as an annualised spread on the Turbo value, in basis points.

    Raises:
        ValueError: if the Turbo has zero intrinsic value.
    """
    value = intrinsic_value(spec.side, spot, state.financing_level, state.ratio, fx)
    if value == 0.0:
        raise ValueError("intrinsic value is zero: premium in bp is undefined")
    loss = overnight_gap_premium(spec, state, spot, overnight_vol, nights, fx)
    return loss / value * (365.0 / nights) * 1e4


def price_with_gap_premium(
    spec: TurboSpec,
    state: TurboState,
    spot: float,
    overnight_vol: float,
    nights: int = 1,
    fx: float = 1.0,
) -> float:
    """Intrinsic value plus the expected overnight gap loss: :math:`P = V + E[L]`."""
    value = intrinsic_value(spec.side, spot, state.financing_level, state.ratio, fx)
    return value + overnight_gap_premium(spec, state, spot, overnight_vol, nights, fx)
