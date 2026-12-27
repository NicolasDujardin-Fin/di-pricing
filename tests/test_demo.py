"""Smoke tests of the payoff page's Python glue (demo/app.py)."""

import json
import re
import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1] / "demo"
PKG = Path(__file__).resolve().parents[1] / "src" / "di_pricing"
sys.path.insert(0, str(DEMO))

import app  # noqa: E402


def _call(fn, **params):
    out = json.loads(fn(json.dumps(params)))
    assert "error" not in out, out
    return out


def test_page_loads_every_package_module():
    html = (DEMO / "index.html").read_text(encoding="utf-8")
    listed = set(re.findall(r'"([\w/]+\.py)"', html.split("const PKG_FILES", 1)[1].split("];", 1)[0]))
    on_disk = {p.relative_to(PKG).as_posix() for p in PKG.rglob("*.py")}
    assert listed == on_disk


@pytest.mark.parametrize("side,strike", [("long", 85.0), ("short", 115.0)])
@pytest.mark.parametrize("barrier", ["equal", "buffer"])
def test_payoff(side, strike, barrier):
    r = _call(app.payoff, side=side, barrier=barrier, spot=100.0, strike=strike, buffer=0.03)
    assert r["value"] == pytest.approx(1.5)
    assert r["leverage"] == pytest.approx(100.0 / 15.0)
    assert len(r["x"]) == len(r["alive"]) == len(r["residual"])


def test_payoff_knocked_out_with_buffer_gives_residual():
    r = _call(app.payoff, side="long", barrier="buffer", spot=86.0, strike=85.0, buffer=0.03)
    assert r["knocked_out"] and r["value"] == pytest.approx(0.1)
    assert r["leverage"] is None


def test_financing_weekend_step():
    r = _call(app.financing, rate=0.02, spread=0.025, days=30, day_count="ACT/360")
    assert r["delta_days"][1:3] == [1, 3]
    step1 = r["long"][1] - r["long"][0]
    step3 = r["long"][2] - r["long"][1]
    assert step3 == pytest.approx(3 * step1, rel=1e-3)
    assert r["short"][-1] < 100.0  # r - s < 0


@pytest.mark.parametrize("event", ["dividend", "split", "rights", "spinoff"])
def test_corporate_action_invariance(event):
    r = _call(app.corporate_action, side="short", event=event, spot=100.0, strike=120.0,
              withholding=0.15, dividend=3.0, split=4, sub_price=70.0, spinoff=15.0)
    assert r["after"]["value"] == pytest.approx(r["before"]["value"], abs=1e-6)


def test_corporate_action_long_dividend_tax():
    r = _call(app.corporate_action, side="long", event="dividend", spot=100.0, strike=80.0,
              withholding=0.15, dividend=3.0, split=4, sub_price=70.0, spinoff=15.0)
    assert r["after"]["value"] - r["before"]["value"] == pytest.approx(-0.045)


def test_gap():
    r = _call(app.gap, side="long", barrier="equal", spot=100.0, strike=95.0, buffer=0.02, vol=0.30, nights=1)
    assert r["premium_bps"] == pytest.approx(161.39, abs=0.01)
    assert r["gap_to_strike"] == pytest.approx(-0.05)


def test_errors_are_returned_not_raised():
    out = json.loads(app.corporate_action(json.dumps({"side": "long", "event": "nope", "spot": 100,
                                                     "strike": 80, "withholding": 0})))
    assert "error" in out
