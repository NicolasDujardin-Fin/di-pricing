# di-pricing

Transparent, dependency-free Python pricing of **Turbo Certificates / Mini-Futures**
(Delta One financing products), with a complete and realistic treatment of
**corporate actions**.

**▶ [Interactive payoff demo](https://nicolasdujardin-fin.github.io/di-pricing/)**: move the sliders, every number is computed in your browser by this package.

- Pure standard library (`math`, `datetime`, `decimal`), Python 3.11+, fully typed.
- No black box: every function documents the formula it implements.
- Small, modular core designed to be extended to other forward-type products.

```bash
pip install git+https://github.com/NicolasDujardin-Fin/di-pricing   # or: uv add git+https://...
```

## Package layout

| Module | Content |
|---|---|
| `di_pricing.common.conventions` | Day counts (`ACT/360`, `ACT/365F`, `30/360`), business days, `round_half_up` |
| `di_pricing.common.types` | `Side`, `TurboSpec` (terms), `TurboState` (evolving state), `MarketState`, corporate actions |
| `di_pricing.common.corp_actions` | Generic adjustment engine |
| `di_pricing.turbo.financing` | Daily roll of the financing level, stop-loss reset |
| `di_pricing.turbo.pricer` | Intrinsic value, leverage, barrier distance, knock-out, residual value |
| `di_pricing.turbo.gap_risk` | Overnight gap stress and gap premium |

`TurboSpec` holds the contractual terms (immutable); `TurboState` holds
$`K_t`$, $`B_t`$, the ratio and the knock-out flag. Every function returns a **new** state.

## Formulas

**Notation.** $`S_t`$ spot, $`K_t`$ financing level, $`B_t`$ barrier, $`\text{Ratio}`$
number of Turbos per underlying, $`\text{FX}_t`$ units of underlying currency per
unit of Turbo currency ($`1`$ if identical).

### 1. Daily roll of the financing level

Over $`\Delta d`$ calendar days ($`1`$ on a weekday, $`3`$ from Friday to Monday) and
basis $`B \in \{360, 365\}`$:

```math
K_t^{\text{long}} = K_{t-1}\left(1 + (r_{\text{ref}} + s_{\text{fin}})\frac{\Delta d}{B}\right),
\qquad
K_t^{\text{short}} = K_{t-1}\left(1 + (r_{\text{ref}} - s_{\text{fin}})\frac{\Delta d}{B}\right)
```

The rate applied over $`]t-1, t]`$ is the fixing of $`t-1`$. With negative rates the
level simply decreases. The published level is rounded each day (6 decimals by
default) and the next roll starts from the rounded value.

### 2. Value and risk metrics

```math
V_t^{\text{long}} = \frac{\max(0,\, S_t - K_t)}{\text{Ratio}\cdot\text{FX}_t},
\qquad
V_t^{\text{short}} = \frac{\max(0,\, K_t - S_t)}{\text{Ratio}\cdot\text{FX}_t}
```

```math
\text{Leverage}_t = \frac{S_t}{V_t\cdot\text{Ratio}\cdot\text{FX}_t},
\qquad
d_t^{\text{long}} = \frac{S_t - B_t}{S_t},
\qquad
d_t^{\text{short}} = \frac{B_t - S_t}{S_t}
```

Knock-out: $`S^{\text{low}}_t \le B_t`$ (long) or $`S^{\text{high}}_t \ge B_t`$ (short).
The barrier is set by the prospectus, whatever the product is called. With
$`B_t = K_t`$ (e.g. BEST Turbos) a knock-out pays nothing. With $`B_t \neq K_t`$
(Turbos with a stop-loss, Mini-Futures), the residual value after unwinding the hedge
at $`S_{\text{liq}}`$ is

```math
V_{\text{res}}^{\text{long}} = \frac{\max(0,\, S_{\text{liq}} - K_t)}{\text{Ratio}\cdot\text{FX}_t},
\qquad
V_{\text{res}}^{\text{short}} = \frac{\max(0,\, K_t - S_{\text{liq}})}{\text{Ratio}\cdot\text{FX}_t}
```

### 3. Corporate actions (at the open of the ex-date)

Every event is reduced to a triplet $`(m, a, r)`$:

```math
K_{\text{new}} = K_{\text{old}}\, m - a, \qquad B_{\text{new}} = B_{\text{old}}\, m - a,
\qquad \text{Ratio}_{\text{new}} = \text{Ratio}_{\text{old}}\, r
```

| Event | $`m`$ | $`a`$ | $`r`$ |
|---|---|---|---|
| Dividend $`D`$ | $`1`$ | $`\lambda D`$ | $`1`$ |
| Split $`k`$-for-1 (reverse: $`k<1`$) | $`1/k`$ | $`0`$ | $`1/k`$ |
| Rights issue | $`R = \text{TERP}/S_{\text{cum}}`$ | $`0`$ | $`R`$ |
| Spin-off | $`R = 1 - V_{\text{spinoff}}/S_{\text{cum}}`$ | $`0`$ | $`R`$ |

```math
\text{TERP} = \frac{N_{\text{old}} S_{\text{cum}} + N_{\text{new}} P_{\text{sub}}}{N_{\text{old}} + N_{\text{new}}}
```

**Tax asymmetry.** $`\lambda \in [0,1]`$ is the retention factor: $`1 - w`$ on a
long ($`w`$ = withholding tax on the hedge), $`1`$ on a short. A short's value is
exactly invariant through a dividend. A long holder loses
$`(1-\lambda)D/(\text{Ratio}\cdot\text{FX})`$, which is the withholding tax, and
the distance to the barrier shrinks by $`(1-\lambda)D`$.

**No artificial knock-out.** Adjustments are applied at the open, before the
barrier is checked against ex-date prices.

### 4. Overnight gap risk

The issuer can't unwind its hedge overnight. If the underlying opens beyond
$`K`$, the issuer loses $`\max(0, K - S_{\text{open}})/(\text{Ratio}\cdot\text{FX})`$
(long). Under a driftless lognormal overnight move with volatility $`\sigma`$
over $`\tau = n/365`$, the expected loss is a short-dated option struck at $`K`$:

```math
\mathbb{E}[L^{\text{long}}] = \frac{K N(-d_2) - S N(-d_1)}{\text{Ratio}\cdot\text{FX}},
\qquad d_{1,2} = \frac{\ln(S/K) \pm \tfrac12 \sigma^2\tau}{\sigma\sqrt{\tau}}
```

The issuer charges this expected loss as a premium over the intrinsic value,
mostly visible when $`B = K`$: `price_with_gap_premium` returns $`P = V + \mathbb{E}[L]`$.
A knock-out can also pay a contractual minimum (`TurboSpec.knock_out_amount`,
e.g. 0.001 EUR).

## Worked example: a long Turbo with a stop-loss ($`B \neq K`$)

```python
from datetime import date
from di_pricing import (
    Dividend, MarketState, Side, StockSplit, TurboSpec, TurboState,
    apply_corporate_actions, default_dividend_factor, price, roll_state,
)

spec = TurboSpec(
    name="TURBO LONG SL",
    side=Side.LONG,
    financing_spread=0.025,                                   # 2.5 %
    dividend_factor=default_dividend_factor(Side.LONG, 0.15), # lambda = 0.85
    stop_loss_buffer=0.03,                                    # B = K * 1.03
)
state = TurboState.at_issue(spec, date(2026, 3, 5), financing_level=80.0, ratio=10.0)
# K = 80, B = 82.4

# Thursday -> Friday (1 day) then Friday -> Monday (3 days), ESTR = 2 %
state = roll_state(state, spec, ref_rate=0.02, to_date=date(2026, 3, 6))   # K = 80.01
state = roll_state(state, spec, ref_rate=0.02, to_date=date(2026, 3, 9))   # K = 80.040004

q = price(spec, state, MarketState(date(2026, 3, 9), spot=100.0))
print(f"{q.value:.4f} {q.leverage:.2f} {q.barrier_distance:.2%}")          # 1.9960 5.01 17.60%

# Dividend of 2.00 going ex on Tuesday: K and B drop by 0.85 * 2 = 1.70
tue = date(2026, 3, 10)
state = roll_state(state, spec, ref_rate=0.02, to_date=tue)
state = apply_corporate_actions(state, [Dividend(tue, 2.0)], spec, tue)
print(state.financing_level, state.barrier)                               # 78.350009 80.7

# 2-for-1 split going ex on Wednesday: K, B and Ratio are halved, value is unchanged
wed = date(2026, 3, 11)
state = roll_state(state, spec, ref_rate=0.02, to_date=wed)
before = price(spec, state, MarketState(wed, spot=98.0)).value
state = apply_corporate_actions(state, [StockSplit(wed, 2.0)], spec, wed)
after = price(spec, state, MarketState(wed, spot=49.0)).value
print(f"{before:.6f} {after:.6f}")                                        # 1.964020 1.964020

# Intraday crash through the stop-loss, hedge unwound at 40.10
q = price(spec, state, MarketState(wed, spot=41.0, low=40.2), liquidation_price=40.10)
print(q.knocked_out, f"{q.value:.4f}")                                    # True 0.1840
```

## Worked example: gap risk on a Turbo with $`B = K`$

```python
from datetime import date
from di_pricing import (
    Side, TurboSpec, TurboState, gap_premium_bps, gap_stress_table, overnight_gap_premium,
)

spec = TurboSpec("TURBO LONG BEST", Side.LONG, financing_spread=0.02)
state = TurboState(date(2026, 3, 9), financing_level=95.0, barrier=95.0, ratio=10.0)
# Spot 100: value 0.50, leverage 20

print(gap_stress_table(spec, state, spot=100.0, gaps=[-0.03, -0.05, -0.10]))
# [(-0.03, 0.0), (-0.05, 0.0), (-0.1, 0.5)]   -> a -10 % gap costs 0.50 per Turbo

print(f"{overnight_gap_premium(spec, state, 100.0, overnight_vol=0.30):.8f}")  # 0.00002211
print(f"{gap_premium_bps(spec, state, 100.0, overnight_vol=0.30):.0f} bp")     # 161 bp
```

## Interactive payoff page

A single-page demo plots Turbo and Mini-Future payoffs, with $`B = K`$ or $`B \neq K`$, the financing drift,
corporate-action adjustments and overnight gap risk. It runs the package's real
Python source in the browser through [Pyodide](https://pyodide.org), with no server-side code.

- Online: https://nicolasdujardin-fin.github.io/di-pricing/
- Locally: `uv run python demo/serve.py`, then open http://localhost:8000

## Development

```bash
uv sync                    # creates .venv from uv.lock (Python 3.12)
uv run python -m pytest    # full test suite
```

The tests cover value invariance through splits, reverse splits, rights issues,
spin-offs and dividends, the long/short tax asymmetry, the absence of artificial
knock-outs after an adjustment, and weekday/weekend/negative-rate financing rolls.

## Licence

MIT. See [LICENSE](LICENSE).
