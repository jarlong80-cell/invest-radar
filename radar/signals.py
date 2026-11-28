"""스윙 타이밍 신호와 '지금과 비슷했던 과거' 조건부 통계 (일봉 기준)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .fmt import signed_pct

STATES: dict[str, dict[str, str]] = {
    "hot": {
        "label": "과열",
        "note": "추격 매수보다 분할 접근이 흔히 쓰이는 구간",
    },
    "uptrend": {
        "label": "상승 추세",
        "note": "추세가 유지되는 동안 보유·적립식이 일반적인 구간",
    },
    "neutral": {
        "label": "중립",
        "note": "특이 신호 없음. 기존 계획대로",
    },
    "pullback": {
        "label": "눌림목",
        "note": "추세 추종 관점에서 분할매수 후보로 보는 구간",
    },
    "oversold": {
        "label": "과매도",
        "note": "반등 여지와 추가 하락 위험이 모두 큰 구간. 소액·분할이 일반적",
    },
    "downtrend": {
        "label": "하락 추세",
        "note": "추세 전환 확인 전 물타기는 위험이 큰 구간",
    },
}


def price_at(s: pd.Series, days_ago: int) -> float | None:
    """days_ago일 전(달력 기준) 또는 그 직전 거래일 가격."""
    t = s.index[-1] - pd.Timedelta(days=days_ago)
    pos = int(s.index.searchsorted(t, side="right")) - 1
    return float(s.iloc[pos]) if pos >= 0 else None


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def forward_return(s: pd.Series, days: int) -> pd.Series:
    """각 날짜에서 days일(달력) 뒤까지의 수익률. 아직 오지 않은 미래는 NaN."""
    idx = s.index
    vals = s.to_numpy(dtype=float)
    target = idx + pd.Timedelta(days=days)
    pos = idx.searchsorted(target, side="right") - 1
    ok = np.asarray(target <= idx[-1])
    out = np.full(len(s), np.nan)
    out[ok] = vals[pos[ok]] / vals[ok] - 1
    return pd.Series(out, index=idx)


def changes(s: pd.Series) -> dict:
    price = float(s.iloc[-1])
    out = {"1d": price / float(s.iloc[-2]) - 1 if len(s) > 1 else None}
    for key, days in (("1w", 7), ("1m", 30), ("3m", 91), ("1y", 365)):
        p = price_at(s, days)
        out[key] = price / p - 1 if p and s.index[0] <= s.index[-1] - pd.Timedelta(days=days) else None
    prev_year = s[s.index.year < s.index[-1].year]
    out["ytd"] = price / float(prev_year.iloc[-1]) - 1 if len(prev_year) else None
    return out


def classify(price, sma50, sma200, slope200, mom, rsi14, dist_pct, cfg) -> str:
    if (dist_pct >= cfg.overheat_pct and rsi14 >= cfg.rsi_hot) or dist_pct >= cfg.extreme_pct:
        return "hot"
    if dist_pct <= cfg.oversold_pct:
        return "oversold"
    m = mom if mom is not None else 0.0
    if price < sma200 and slope200 < 0 and m < 0:
        return "downtrend"
    if slope200 > 0 and (rsi14 <= cfg.rsi_cold or price < sma50):
        return "pullback"
    if price > sma200 and slope200 > 0 and m > 0:
        return "uptrend"
    return "neutral"


def describe(state: str, x: dict) -> str:
    d, pct, r = x["dist200"], x["dist200_pct"], x["rsi"]
    if state == "hot":
        return f"200일선보다 {signed_pct(d, 0)} 위. 이 자산 역사상 상위 {max(100 - pct, 0.5):.0f}% 이격, RSI {r:.0f}"
    if state == "oversold":
        return f"200일선보다 {signed_pct(d, 0)} 아래. 이 자산 역사상 하위 {max(pct, 0.5):.0f}% 이격"
    if state == "downtrend":
        return f"200일선 아래({signed_pct(d, 0)})이고 200일선도 하락 중, 12개월 모멘텀 {signed_pct(x['mom12_1'], 0)}"
    if state == "pullback":
        where = "아래" if x["price"] < x["sma50"] else "위"
        return f"200일선이 오르는 장기 상승 흐름 속 조정. 50일선 {where}, RSI {r:.0f}"
    if state == "uptrend":
        return f"200일선보다 {signed_pct(d, 0)} 위, 12개월 모멘텀 {signed_pct(x['mom12_1'], 0)}로 추세 진행 중"
    return "200일선 근처에서 뚜렷한 추세·과열 신호 없음"


def analyze(s: pd.Series, kind: str, cfg) -> dict:
    """현재 신호와 지표."""
    if len(s) < 260:
        raise ValueError("일봉 데이터가 1년 미만이라 신호를 계산할 수 없어요")
    ann = 365 if kind == "crypto" else 252
    price = float(s.iloc[-1])
    sma50 = s.rolling(50).mean()
    sma200 = s.rolling(200).mean()
    dist = (s / sma200 - 1).dropna()
    d_now = float(dist.iloc[-1])
    dist_pct = float((dist.to_numpy() < d_now).mean() * 100)
    s200 = sma200.dropna()
    slope200 = float(s200.iloc[-1] / s200.iloc[-21] - 1) if len(s200) > 21 else 0.0
    r14 = float(rsi(s).iloc[-1])
    p30, p365 = price_at(s, 30), price_at(s, 365)
    mom = (p30 / p365 - 1) if (p30 and p365 and s.index[0] <= s.index[-1] - pd.Timedelta(days=365)) else None
    last_year = s[s.index > s.index[-1] - pd.Timedelta(days=365)]
    vol20 = np.log(s).diff().rolling(20).std() * np.sqrt(ann)
    v_now = float(vol20.iloc[-1])
    v_hist = vol20[vol20.index > s.index[-1] - pd.Timedelta(days=5 * 365)].dropna()

    x = {
        "price": price,
        "sma50": float(sma50.iloc[-1]),
        "sma200": float(sma200.iloc[-1]),
        "dist200": d_now,
        "dist200_pct": dist_pct,
        "slope200": slope200,
        "rsi": r14,
        "mom12_1": mom,
        "dd_52w": price / float(last_year.max()) - 1,
        "dd_ath": price / float(s.max()) - 1,
        "vol20": v_now,
        "vol_pct": float((v_hist.to_numpy() < v_now).mean() * 100) if len(v_hist) else None,
    }
    state = classify(price, x["sma50"], x["sma200"], slope200, mom, r14, dist_pct, cfg)
    x.update(
        state=state,
        label=STATES[state]["label"],
        desc=describe(state, x),
        note=STATES[state]["note"],
    )
    return x


def conditional(s: pd.Series, kind: str, cfg, days: int) -> dict | None:
    """200일선 이격도가 지금과 비슷했던 과거 날들의 days일 뒤 수익률 vs 전체 기간."""
    sma200 = s.rolling(200).mean()
    dist = s / sma200 - 1
    all_d = dist.dropna().to_numpy()
    if len(all_d) < 250:
        return None
    d_now = float(dist.iloc[-1])
    pct_now = float((all_d < d_now).mean() * 100)
    lo = float(np.percentile(all_d, max(0.0, pct_now - cfg.similar_band)))
    hi = float(np.percentile(all_d, min(100.0, pct_now + cfg.similar_band)))

    df = pd.DataFrame({"d": dist, "f": forward_return(s, days)}).dropna()
    if len(df) < 250:
        return None
    sel = df[(df["d"] >= lo) & (df["d"] <= hi)]
    if len(sel) < 20:
        return None
    gaps = np.diff(sel.index.to_numpy()) > np.timedelta64(30, "D")
    f, base = sel["f"].to_numpy(), df["f"].to_numpy()
    return {
        "days": days,
        "n": int(len(sel)),
        "episodes": int(1 + gaps.sum()),
        "band": [lo, hi],
        "p_up": float((f > 0).mean()),
        "median": float(np.median(f)),
        "p10": float(np.percentile(f, 10)),
        "p90": float(np.percentile(f, 90)),
        "base_n": int(len(df)),
        "base_p_up": float((base > 0).mean()),
        "base_median": float(np.median(base)),
    }
