"""자산별 분석을 묶어 docs/data/latest.json, history.csv를 만들고 신호 변화를 추적해요."""
from __future__ import annotations

import csv
import json
import logging
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import data, model, signals
from .config import Asset, Config

log = logging.getLogger("radar.report")
SCHEMA = 1
HEADLINE_ORDER = ("pullback", "oversold", "hot", "downtrend")


def clean(o):
    """JSON에 NaN/Infinity가 섞이지 않도록 정리하고 소수 자릿수를 줄여요."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return round(f, 6) if math.isfinite(f) else None
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def chart_series(daily: pd.Series, years: int = 3) -> dict:
    """최근 N년 주간 가격·200일선(대시보드 차트용, 파일 크기 절약)."""
    frame = pd.DataFrame({"p": daily, "m": daily.rolling(200).mean()})
    frame = frame[frame.index >= daily.index[-1] - pd.Timedelta(days=int(365.25 * years))]
    wk = frame.resample("W-FRI").last().dropna(subset=["p"])
    dates = [d.strftime("%Y-%m-%d") for d in wk.index]
    if dates:
        dates[-1] = daily.index[-1].strftime("%Y-%m-%d")

    def sig(v):
        return None if v is None or not np.isfinite(v) else float(f"{v:.5g}")

    return {"d": dates, "p": [sig(v) for v in wk["p"]], "m": [sig(v) for v in wk["m"]]}


def analyze_asset(asset: Asset, daily: pd.Series, ext: pd.Series | None, cfg: Config, rng) -> dict:
    sig = signals.analyze(daily, asset.kind, cfg.signals)
    cond = {}
    for key, days in (("1y", 365), ("3y", 1095)):
        c = signals.conditional(daily, asset.kind, cfg.signals, days)
        if c:
            cond[key] = c

    projection = None
    if asset.projection:
        monthly = data.to_monthly(daily, ext)
        if len(monthly) >= 25:
            est = model.estimate_drift(monthly, cfg.model)
            if est.years >= cfg.model.min_history_years:
                sim = model.simulate(monthly, est, cfg.horizons, cfg.model, rng)
                for h in cfg.horizons:
                    sim["horizons"][str(h)]["hist"] = model.historical_windows(monthly, h)
                projection = {
                    "params": est.as_dict(),
                    "extended": bool(ext is not None and monthly.index[0] < daily.index[0]),
                    **sim,
                }

    return {
        "price": float(daily.iloc[-1]),
        "as_of": daily.index[-1].strftime("%Y-%m-%d"),
        "history_start": daily.index[0].strftime("%Y-%m-%d"),
        "change": signals.changes(daily),
        "signal": sig,
        "conditional": cond,
        "projection": projection,
        "chart": chart_series(daily),
    }


def summarize(results: list[dict]) -> dict:
    by_state: dict[str, list[str]] = {}
    for r in results:
        st = (r.get("signal") or {}).get("state")
        if st:
            by_state.setdefault(st, []).append(r["name"])
    parts = [
        f"{'·'.join(by_state[st])} {signals.STATES[st]['label']}"
        for st in HEADLINE_ORDER
        if by_state.get(st)
    ]
    if parts:
        headline = ", ".join(parts[:3])
    elif by_state.get("uptrend"):
        headline = f"{'·'.join(by_state['uptrend'][:3])} 상승 추세 유지"
    else:
        headline = "뚜렷한 신호가 없는 중립 구간"
    return {"counts": {k: len(v) for k, v in by_state.items()}, "by_state": by_state, "headline": headline}


def load_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def append_history(path: Path, doc: dict) -> None:
    hz = doc["horizons"]
    header = ["time", "id", "price", "state", "status"] + [f"p_up_{h}y" for h in hz] + [f"cagr_p50_{hz[-1]}y"]
    if path.exists():
        with path.open(encoding="utf-8") as fh:
            first = fh.readline().strip().split(",")
        if first != header:  # 보유기간 설정이 바뀌면 이전 파일은 보관
            path.rename(path.with_name(f"history-{datetime.now():%Y%m%d%H%M}.csv"))
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(header)
        for a in doc["assets"]:
            if a.get("status") != "ok":
                continue
            hzd = (a.get("projection") or {}).get("horizons") or {}
            row = [doc["generated_at"], a["id"], f"{a['price']:.6g}", a["signal"]["state"], a["status"]]
            row += [f"{hzd[str(h)]['p_up']:.4f}" if str(h) in hzd else "" for h in hz]
            last = hzd.get(str(hz[-1]))
            row.append(f"{last['cagr']['p50']:.4f}" if last else "")
            w.writerow(row)


def run(cfg: Config, fetcher, *, demo: bool = False, now: datetime | None = None, out_dir: Path | None = None) -> dict:
    tz = ZoneInfo(cfg.timezone)
    now = (now or datetime.now(tz)).astimezone(tz)
    data_dir = Path(out_dir or cfg.output_dir) / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    latest_path = data_dir / "latest.json"
    prev = load_json(latest_path) or {}
    prev_assets = {a.get("id"): a for a in prev.get("assets", []) if isinstance(a, dict)}
    rng = np.random.default_rng(cfg.model.seed)

    results: list[dict] = []
    for asset in cfg.assets:
        base = {
            "id": asset.id,
            "name": asset.name,
            "ticker": asset.ticker,
            "kind": asset.kind,
            "currency": asset.currency,
        }
        before = prev_assets.get(asset.id) or {}
        try:
            daily = fetcher.daily(asset)
            ext = fetcher.extension(asset)
            res = {**base, **analyze_asset(asset, daily, ext, cfg, rng), "status": "ok", "error": None}
            log.info("%s: %s, 신호 %s", asset.name, res["as_of"], res["signal"]["label"])
        except Exception as e:  # 한 종목이 실패해도 나머지는 계속
            log.warning("%s 분석 실패: %s", asset.name, e)
            if before.get("signal"):
                res = {**before, **base, "status": "stale", "error": str(e)[:300]}
            else:
                res = {**base, "status": "error", "error": str(e)[:300]}

        if res.get("signal"):
            prev_sig = before.get("signal") or {}
            if prev_sig.get("state") == res["signal"]["state"] and prev_sig.get("since"):
                res["signal"]["since"] = prev_sig["since"]
            else:
                res["signal"]["since"] = now.isoformat(timespec="seconds")
        results.append(res)

    changes = []
    for r in results:
        prev_state = ((prev_assets.get(r["id"]) or {}).get("signal") or {}).get("state")
        if r["status"] == "ok" and prev_state and prev_state != r["signal"]["state"]:
            changes.append(
                {
                    "id": r["id"],
                    "name": r["name"],
                    "from": prev_state,
                    "to": r["signal"]["state"],
                    "from_label": signals.STATES[prev_state]["label"],
                    "to_label": r["signal"]["label"],
                }
            )

    doc = clean(
        {
            "schema": SCHEMA,
            "generated_at": now.isoformat(timespec="seconds"),
            "timezone": cfg.timezone,
            "demo": demo,
            "horizons": cfg.horizons,
            "model": {
                "simulations": cfg.model.simulations,
                "block_months": cfg.model.block_months,
                "risk_free": cfg.model.risk_free,
                "prior_sharpe": cfg.model.prior_sharpe,
                "prior_sharpe_sd": cfg.model.prior_sharpe_sd,
            },
            "assets": results,
            "summary": summarize(results),
            "changes": changes,
        }
    )
    latest_path.write_text(
        json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8"
    )
    append_history(data_dir / "history.csv", doc)
    return doc
