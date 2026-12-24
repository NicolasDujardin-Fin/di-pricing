r"""Generic corporate-action adjustment engine.

Every corporate action is reduced to one :class:`~di_pricing.common.types.Adjustment`
:math:`(m, a, r)` and applied identically:

.. math::

    K_{\text{new}} = K_{\text{old}} \cdot m - a, \qquad
    B_{\text{new}} = B_{\text{old}} \cdot m - a, \qquad
    \text{Ratio}_{\text{new}} = \text{Ratio}_{\text{old}} \cdot r

Timing convention
-----------------
Adjustments take effect at the **open of the ex-date**, on a state already
rolled to the ex-date (see :func:`di_pricing.turbo.financing.roll_state`), and
**before** any knock-out check against ex-date prices. Applying them in this
order is what prevents an artificial knock-out: the underlying gaps down by the
event value at the open and the barrier has already moved accordingly.

Several actions on the same ex-date are applied **in the order given**, each
amount being expressed in the units prevailing just before it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import date

from di_pricing.common.conventions import round_half_up
from di_pricing.common.types import CorporateAction, TurboSpec, TurboState

__all__ = ["apply_corporate_action", "apply_corporate_actions"]


def apply_corporate_action(
    state: TurboState, action: CorporateAction, spec: TurboSpec
) -> TurboState:
    """Apply one corporate action to ``state`` and return the adjusted state.

    Levels are rounded to ``spec.level_decimals`` and the ratio to
    ``spec.ratio_decimals``. A knocked-out state is returned unchanged.

    Raises:
        ValueError: if the adjusted financing level or barrier is not positive
            (e.g. a dividend larger than the financing level).
    """
    if state.knocked_out:
        return state

    adj = action.adjustment(spec)
    level = round_half_up(
        state.financing_level * adj.level_multiplier - adj.level_shift, spec.level_decimals
    )
    barrier = round_half_up(
        state.barrier * adj.level_multiplier - adj.level_shift, spec.level_decimals
    )
    ratio = round_half_up(state.ratio * adj.ratio_multiplier, spec.ratio_decimals)

    if level <= 0.0 or barrier <= 0.0:
        raise ValueError(
            f"{type(action).__name__} on {action.ex_date} would make the financing level "
            f"({level}) or barrier ({barrier}) non-positive"
        )
    return replace(state, financing_level=level, barrier=barrier, ratio=ratio)


def apply_corporate_actions(
    state: TurboState,
    actions: Iterable[CorporateAction],
    spec: TurboSpec,
    on_date: date,
) -> TurboState:
    """Apply, in order, every action of ``actions`` whose ``ex_date == on_date``."""
    for action in actions:
        if action.ex_date == on_date:
            state = apply_corporate_action(state, action, spec)
    return state
