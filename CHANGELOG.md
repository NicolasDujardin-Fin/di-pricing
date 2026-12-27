# Changelog

## Unreleased

- Interactive payoff page (Pyodide + Plotly), published with GitHub Pages.
- The barrier/level gap is a prospectus term, not a product type: `TurboSpec.is_mini_future`
  is renamed `has_stop_loss_buffer`. A Turbo can have B != K (stop-loss) or B = K (e.g. BEST).
- `TurboSpec.knock_out_amount`: contractual minimum paid on a knock-out (e.g. 0.001 EUR).
- `price_with_gap_premium`: intrinsic value plus the issuer's expected overnight gap loss.

## 0.1.0 (2026-12-24)

First release: Turbo Certificates / Mini-Futures.

- Day-count conventions (ACT/360, ACT/365F, 30/360), business days, half-up rounding.
- Daily financing-level roll (weekends, holidays, negative rates, fixing lag).
- Intrinsic value, leverage, barrier distance, knock-out, Mini-Future residual value.
- Corporate actions: dividends (long/short tax asymmetry), splits, reverse splits, rights issues, spin-offs.
- Overnight gap-risk stress and premium.
