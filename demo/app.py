"""Glue between the interactive payoff page and the di_pricing package.

Every public function takes a JSON string of parameters and returns a JSON
string, so that the page (running this file in the browser through Pyodide)
only ever exchanges plain text with Python. All numbers come from di_pricing:
no pricing logic lives here, only grids and formatting.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from di_pricing import (
    DayCount,
    Dividend,
    MarketState,
    RightsIssue,
    Side,
    SpinOff,
    StockSplit,
    TurboSpec,
    TurboState,
    apply_corporate_action,
    barrier_distance,
    check_knock_out,
    default_dividend_factor,
    gap_premium_bps,
    gap_stress_table,
    intrinsic_value,
    is_knocked_out,
    overnight_gap_premium,
    price,
    price_with_gap_premium,
    residual_value,
    roll_state,
)
from di_pricing.common.conventions import business_days

RATIO = 10.0
TODAY = date(2027, 1, 7)  # a Thursday, so the first weekend shows up quickly


def _endpoint(fn: Callable[[dict[str, Any]], dict[str, Any]]) -> Callable[[str], str]:
    """Decode JSON params, run ``fn``, encode the result; errors become ``{"error": ...}``."""

    def wrapper(params_json: str) -> str:
        try:
            result = fn(json.loads(params_json))
        except (ValueError, KeyError, ZeroDivisionError) as exc:
            result = {"error": str(exc)}
        return json.dumps(result, allow_nan=False)

    wrapper.__name__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    return wrapper


def _finite(x: float) -> float | None:
    return x if math.isfinite(x) else None


def _side(p: dict[str, Any]) -> Side:
    return Side.LONG if p["side"] == "long" else Side.SHORT


def _spec(p: dict[str, Any], **kw: Any) -> TurboSpec:
    buffer = float(p.get("buffer", 0.0)) if p.get("barrier") == "buffer" else 0.0
    return TurboSpec("demo", _side(p), financing_spread=0.0, stop_loss_buffer=buffer, **kw)


def _grid(lo: float, hi: float, n: int = 301) -> list[float]:
    step = (hi - lo) / (n - 1)
    return [lo + i * step for i in range(n)]


@_endpoint
def payoff(p: dict[str, Any]) -> dict[str, Any]:
    """Value against spot, with B = K or B != K, plus the current quote."""
    spec = _spec(p)
    spot, k = float(p["spot"]), float(p["strike"])
    state = TurboState.at_issue(spec, TODAY, financing_level=k, ratio=RATIO)
    b = state.barrier

    lo = 0.7 * min(spot, k, b)
    hi = 1.3 * max(spot, k, b)
    xs = _grid(lo, hi)
    alive: list[float | None] = []
    residual: list[float | None] = []
    for s in xs:
        if is_knocked_out(spec.side, b, MarketState(TODAY, s)):
            alive.append(None)
            residual.append(residual_value(spec.side, s, k, RATIO) if spec.has_stop_loss_buffer else 0.0)
        else:
            alive.append(intrinsic_value(spec.side, s, k, RATIO))
            residual.append(None)

    q = price(spec, state, MarketState(TODAY, spot), liquidation_price=spot)
    return {
        "x": xs,
        "alive": alive,
        "residual": residual,
        "strike": k,
        "barrier": b,
        "spot": spot,
        "lo": lo,
        "hi": hi,
        "value": q.value,
        "leverage": _finite(q.leverage),
        "distance": q.barrier_distance,
        "knocked_out": q.knocked_out,
    }


@_endpoint
def financing(p: dict[str, Any]) -> dict[str, Any]:
    """Daily path of the financing level, long and short, from 100."""
    rate, spread = float(p["rate"]), float(p["spread"])
    dc = DayCount.ACT_365F if p.get("day_count") == "ACT/365F" else DayCount.ACT_360
    end = TODAY + timedelta(days=int(p["days"]))

    paths: dict[str, list[float]] = {}
    for side in (Side.LONG, Side.SHORT):
        spec = TurboSpec("demo", side, financing_spread=spread, day_count=dc)
        state = TurboState(TODAY, financing_level=100.0, barrier=100.0, ratio=RATIO)
        levels = [state.financing_level]
        for d in business_days(TODAY, end):
            state = roll_state(state, spec, rate, d)
            levels.append(state.financing_level)
        paths[side.value] = levels

    dates = [TODAY, *business_days(TODAY, end)]
    gaps = [0] + [(b - a).days for a, b in zip(dates, dates[1:])]
    years = (dates[-1] - dates[0]).days / dc.basis
    return {
        "dates": [d.isoformat() for d in dates],
        "delta_days": gaps,
        "long": paths["long"],
        "short": paths["short"],
        "long_annual": rate + spread,
        "short_annual": rate - spread,
        "long_total": paths["long"][-1] / 100.0 - 1.0,
        "short_total": paths["short"][-1] / 100.0 - 1.0,
        "years": years,
    }


def _event(p: dict[str, Any], ex: date, s_cum: float):
    kind = p["event"]
    if kind == "dividend":
        d = float(p["dividend"])
        return Dividend(ex, d), s_cum - d
    if kind == "split":
        k = float(p["split"])
        return StockSplit(ex, k), s_cum / k
    if kind == "rights":
        ri = RightsIssue(ex, n_old=2, n_new=1, subscription_price=float(p["sub_price"]), cum_price=s_cum)
        return ri, ri.terp
    if kind == "spinoff":
        v = float(p["spinoff"])
        return SpinOff(ex, spinoff_value=v, cum_price=s_cum), s_cum - v
    raise ValueError(f"unknown event {kind!r}")


@_endpoint
def corporate_action(p: dict[str, Any]) -> dict[str, Any]:
    """State and value before / after one corporate action."""
    side = _side(p)
    spec = TurboSpec(
        "demo",
        side,
        financing_spread=0.0,
        dividend_factor=default_dividend_factor(side, float(p["withholding"])),
    )
    s_cum, k = float(p["spot"]), float(p["strike"])
    before = TurboState(TODAY, financing_level=k, barrier=k, ratio=RATIO)
    action, s_ex = _event(p, TODAY, s_cum)
    after = apply_corporate_action(before, action, spec)
    ko_after = check_knock_out(spec, after, MarketState(TODAY, s_ex)).knocked_out
    ko_unadjusted = is_knocked_out(side, before.barrier, MarketState(TODAY, s_ex))

    def row(state: TurboState, s: float) -> dict[str, float]:
        return {
            "spot": s,
            "strike": state.financing_level,
            "barrier": state.barrier,
            "ratio": state.ratio,
            "value": intrinsic_value(side, s, state.financing_level, state.ratio),
            "distance": barrier_distance(side, s, state.barrier),
        }

    adj = action.adjustment(spec)
    return {
        "before": row(before, s_cum),
        "after": row(after, s_ex),
        "knocked_out": ko_after,
        "ko_if_unadjusted": ko_unadjusted,
        "dividend_factor": spec.dividend_factor,
        "m": adj.level_multiplier,
        "a": adj.level_shift,
        "r": adj.ratio_multiplier,
    }


@_endpoint
def gap(p: dict[str, Any]) -> dict[str, Any]:
    """Issuer loss against the opening gap, and the expected overnight loss."""
    spec = _spec(p)
    spot, k = float(p["spot"]), float(p["strike"])
    state = TurboState.at_issue(spec, TODAY, financing_level=k, ratio=RATIO)
    vol, nights = float(p["vol"]), int(p["nights"])

    sign = spec.side.sign
    edge = abs(k / spot - 1.0)
    span = max(0.15, 1.6 * edge + 0.05)
    gaps = _grid(-span, 0.03) if sign > 0 else _grid(-0.03, span)
    table = gap_stress_table(spec, state, spot, gaps)

    value = intrinsic_value(spec.side, spot, k, RATIO)
    premium = overnight_gap_premium(spec, state, spot, vol, nights)
    return {
        "gaps": [g for g, _ in table],
        "loss": [loss for _, loss in table],
        "gap_to_barrier": state.barrier / spot - 1.0,
        "gap_to_strike": k / spot - 1.0,
        "value": value,
        "premium": premium,
        "price": price_with_gap_premium(spec, state, spot, vol, nights),
        "premium_bps": gap_premium_bps(spec, state, spot, vol, nights) if value > 0 else None,
        "knocked_out": is_knocked_out(spec.side, state.barrier, MarketState(TODAY, spot)),
    }
