"""핵심 계산 검증: python -m pytest -q"""
import json
import math
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from radar import model, notify, report, signals
from radar.briefing import validate
from radar.config import Asset, Config, ModelCfg, SignalCfg, TelegramCfg
from radar.demo import DemoFetcher


def monthly(mu=0.07, sigma=0.15, years=60, seed=0):
    rng = np.random.default_rng(seed)
    r = rng.normal(mu / 12, sigma / math.sqrt(12), years * 12)
    idx = pd.date_range("1960-01-31", periods=len(r) + 1, freq="ME")
    return pd.Series(100 * np.exp(np.concatenate([[0.0], np.cumsum(r)])), index=idx)


def norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


# ── 장기 확률 엔진 ──────────────────────────────────────────


def test_long_ordinary_history_is_mostly_kept():
    est = model.estimate_drift(monthly(mu=0.06, sigma=0.15, years=90), ModelCfg())
    assert est.weight > 0.6
    assert abs(est.sr_post - est.sr_hist) < 0.15


def test_short_spectacular_history_is_shrunk():
    est = model.estimate_drift(monthly(mu=0.45, sigma=0.7, years=12, seed=3), ModelCfg())
    assert est.weight < 0.25
    assert est.sr_post < est.sr_hist
    assert est.mu_log < est.mu_log_hist / 2


def test_simulation_matches_normal_theory():
    cfg = ModelCfg(simulations=20000, block_months=1, prior_sharpe_sd=1e-4, seed=1)
    m = monthly(mu=0.07, sigma=0.16, years=80, seed=5)
    est = model.estimate_drift(m, cfg)
    sim = model.simulate(m, est, [1, 5, 10], cfg, np.random.default_rng(1))
    for h in (1, 5, 10):
        expected = norm_cdf(est.mu_log * h / (est.sigma * math.sqrt(h)))
        assert abs(sim["horizons"][str(h)]["p_up"] - expected) < 0.02, h


def test_simulation_output_shape():
    cfg = ModelCfg(simulations=2000)
    m = monthly()
    sim = model.simulate(m, model.estimate_drift(m, cfg), [1, 5, 10], cfg, np.random.default_rng(0))
    fan = sim["fan"]
    assert len(fan["t"]) == 41 and fan["t"][-1] == 10
    assert all(len(fan[f"p{q}"]) == 41 for q in model.FAN_PCTS)
    for h in ("1", "5", "10"):
        r = sim["horizons"][h]
        assert r["cagr"]["p10"] <= r["cagr"]["p50"] <= r["cagr"]["p90"]
        assert r["mdd"]["p10"] <= r["mdd"]["p50"] <= 0


def test_historical_windows():
    m = pd.Series(np.linspace(100, 200, 241), index=pd.date_range("2000-01-31", periods=241, freq="ME"))
    w = model.historical_windows(m, 5)
    assert w["p_up"] == 1.0 and w["windows"] == 181
    assert model.historical_windows(m, 30) is None


# ── 스윙 신호 ──────────────────────────────────────────────


def daily(path):
    return pd.Series(path, index=pd.bdate_range("2020-01-01", periods=len(path)))


def trend(n, slope, seed=0, noise=0.004):
    rng = np.random.default_rng(seed)
    return 100 * np.exp(slope * np.arange(n) + rng.normal(0, noise, n))


def test_uptrend_and_downtrend():
    assert signals.analyze(daily(trend(900, 0.0008)), "index", SignalCfg())["state"] in ("uptrend", "hot")
    assert signals.analyze(daily(trend(900, -0.0008)), "index", SignalCfg())["state"] in ("downtrend", "oversold")


def test_pullback_inside_uptrend():
    # 출렁이며 오르는 장기 상승(200일선 상승) 끝에 3주간 6% 조정 → 눌림목
    t = np.arange(900)
    lp = 0.0008 * t + 0.05 * np.sin(2 * np.pi * t / 120)
    lp[-15:] = lp[-16] + np.cumsum(np.full(15, -0.004))
    s = signals.analyze(daily(100 * np.exp(lp)), "index", SignalCfg())
    assert s["state"] == "pullback", s


def test_dip_below_a_tight_trend_is_oversold():
    # 거의 흔들림 없던 자산이 200일선 아래로 빠지면 그 자산 역사상 극단 → 과매도
    p = trend(900, 0.0008)
    p[-12:] = p[-13] * np.linspace(0.99, 0.92, 12)
    assert signals.analyze(daily(p), "index", SignalCfg())["state"] == "oversold"


def test_forward_return_alignment():
    s = pd.Series([100.0, 110.0, 121.0, 150.0], index=pd.to_datetime(["2020-01-01", "2020-01-11", "2020-01-21", "2020-01-25"]))
    f = signals.forward_return(s, 10)
    assert f.iloc[0] == pytest.approx(0.10)
    assert f.iloc[1] == pytest.approx(0.10)
    assert math.isnan(f.iloc[2]) and math.isnan(f.iloc[3])  # 10일 뒤가 아직 안 옴


def test_changes_ytd():
    s = pd.Series([100.0, 120.0], index=pd.to_datetime(["2025-12-31", "2026-03-02"]))
    assert signals.changes(s)["ytd"] == pytest.approx(0.2)


# ── 전체 실행(합성 데이터) ──────────────────────────────────


def small_cfg(tmp_path):
    assets = [
        Asset(id="idx", name="지수 & 테스트", ticker="^T", kind="index"),
        Asset(id="coin", name="코인", ticker="C-USD", kind="crypto"),
        Asset(id="fx", name="환율", ticker="KRW=X", kind="fx", projection=False, currency="KRW"),
    ]
    return Config(assets=assets, model=ModelCfg(simulations=1500, seed=1), output_dir=tmp_path)


def test_run_writes_valid_json_and_tracks_changes(tmp_path):
    cfg = small_cfg(tmp_path)
    t1 = datetime(2026, 11, 27, 8, 17, tzinfo=ZoneInfo("Asia/Seoul"))
    doc = report.run(cfg, DemoFetcher(end="2026-11-27"), demo=True, now=t1)
    raw = (tmp_path / "data" / "latest.json").read_text(encoding="utf-8")
    assert "NaN" not in raw and "Infinity" not in raw
    parsed = json.loads(raw)
    assert [a["status"] for a in parsed["assets"]] == ["ok", "ok", "ok"]
    assert parsed["assets"][2]["projection"] is None
    assert doc["summary"]["headline"]

    # 이전 신호를 바꿔 두면 다음 실행에서 '신호 변경'으로 잡혀야 해요
    parsed["assets"][0]["signal"]["state"] = "downtrend" if doc["assets"][0]["signal"]["state"] != "downtrend" else "hot"
    (tmp_path / "data" / "latest.json").write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
    doc2 = report.run(cfg, DemoFetcher(end="2026-11-27"), demo=True, now=t1.replace(hour=12))
    assert [c["id"] for c in doc2["changes"]] == ["idx"]
    assert doc2["assets"][1]["signal"]["since"] == doc["assets"][1]["signal"]["since"]
    lines = (tmp_path / "data" / "history.csv").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1 + 3 + 3


def test_failed_fetch_keeps_previous_values(tmp_path):
    cfg = small_cfg(tmp_path)
    report.run(cfg, DemoFetcher(end="2026-11-27"), demo=True)

    class Broken(DemoFetcher):
        def daily(self, asset):
            if asset.id == "coin":
                raise RuntimeError("차단됨")
            return super().daily(asset)

    doc = report.run(cfg, Broken(end="2026-11-27"), demo=True)
    coin = next(a for a in doc["assets"] if a["id"] == "coin")
    assert coin["status"] == "stale" and coin["signal"]["state"]
    msg = notify.run_message(doc, cfg)
    assert "(지난 값)" in msg


def test_message_escapes_html(tmp_path):
    cfg = small_cfg(tmp_path)
    doc = report.run(cfg, DemoFetcher(end="2026-11-27"), demo=True)
    msg = notify.run_message(doc, cfg)
    assert "지수 &amp; 테스트" in msg and "지수 & 테스트" not in msg
    assert len(msg) < 3900


def test_quiet_hours():
    tz = ZoneInfo("Asia/Seoul")
    assert notify.is_quiet(datetime(2026, 1, 1, 0, 17, tzinfo=tz), (23, 7))
    assert notify.is_quiet(datetime(2026, 1, 1, 4, 17, tzinfo=tz), (23, 7))
    assert not notify.is_quiet(datetime(2026, 1, 1, 8, 17, tzinfo=tz), (23, 7))
    assert not notify.is_quiet(datetime(2026, 1, 1, 4, 17, tzinfo=tz), None)


def test_split_long_message():
    text = "\n".join(f"줄 {i} " + "가" * 50 for i in range(200))
    chunks = notify._split(text, 1000)
    assert all(len(c) <= 1000 for c in chunks)
    assert "\n".join(chunks) == text


# ── 브리핑 형식 ────────────────────────────────────────────

GOOD = {
    "generated_at": "2026-11-28T08:40:00+09:00",
    "headline": "요약",
    "bullets": ["하나", "둘", "셋"],
    "assets": {"btc": {"comment": "설명", "tone": "neutral"}},
    "watch": ["일정"],
    "sources": [{"title": "출처", "url": "https://example.com"}],
}


def test_briefing_valid():
    assert validate(GOOD, {"btc", "gold"}) == []


@pytest.mark.parametrize(
    "patch",
    [
        {"generated_at": "2026-11-28 08:40"},
        {"headline": ""},
        {"bullets": ["하나"]},
        {"assets": {"zzz": {"comment": "x"}}},
        {"assets": {"btc": {"comment": "x", "tone": "bullish"}}},
        {"sources": []},
        {"sources": [{"title": "x", "url": "javascript:alert(1)"}]},
    ],
)
def test_briefing_invalid(patch):
    assert validate({**GOOD, **patch}, {"btc", "gold"})
