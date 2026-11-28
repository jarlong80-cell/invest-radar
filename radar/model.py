"""장기 확률 엔진: 1·5·10년 보유 시 수익률 분포.

1) 수익률의 '모양'은 과거에서 가져와요.
   월간 로그수익률을 정상 블록 부트스트랩(stationary bootstrap, Politis & Romano 1994)으로
   이어 붙여 변동성, 두꺼운 꼬리, 하락장이 몇 달씩 이어지는 연속성을 보존해요.
2) '방향(기대수익)'은 보수적으로 잡아요.
   과거 평균을 그대로 쓰지 않고 샤프비율 공간에서 모든 자산 공통의 기준값(기본 0.25)으로
   베이지안 수축해요. 데이터가 짧거나(비트코인) 유독 좋았던 자산(생존편향)일수록
   기준값 쪽으로 강하게 당겨져요.
3) 기대수익 자체가 불확실하다는 점도 반영해요.
   경로마다 샤프비율을 사후분포에서 따로 뽑아서, 기간이 길수록 분포가 넓어져요.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

FAN_PCTS = (5, 10, 25, 50, 75, 90, 95)


@dataclass
class DriftEstimate:
    months: int
    years: float
    start: str
    sigma_full: float  # 전체 기간 연 변동성
    sigma_recent: float  # 최근 N년 연 변동성
    sigma: float  # 시뮬레이션에 쓰는 변동성
    mu_log_hist: float  # 과거 연 로그수익률(중앙 성장률)
    sr_hist: float  # 과거 샤프비율
    weight: float  # 과거 데이터에 준 가중치(0~1)
    sr_post: float  # 수축 후 샤프비율
    sr_post_sd: float  # 수축 후 샤프비율의 불확실성
    mu_log: float  # 적용 연 로그 성장률(중앙)

    def as_dict(self) -> dict:
        return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in asdict(self).items()}


def log_returns(monthly: pd.Series) -> np.ndarray:
    return np.diff(np.log(monthly.to_numpy(dtype=float)))


def estimate_drift(monthly: pd.Series, cfg) -> DriftEstimate:
    r = log_returns(monthly)
    n = len(r)
    if n < 24:
        raise ValueError("월간 데이터가 2년 미만이에요")
    years = n / 12.0
    sig_full = float(np.std(r, ddof=1) * np.sqrt(12))
    k = int(round(cfg.recent_vol_years * 12))
    sig_recent = float(np.std(r[-k:], ddof=1) * np.sqrt(12)) if n >= k + 12 else sig_full
    wv = float(np.clip(cfg.recent_vol_weight, 0.0, 1.0))
    sigma = float(np.sqrt((1 - wv) * sig_full**2 + wv * sig_recent**2))

    rf = float(cfg.risk_free)
    mu_log_hist = float(np.mean(r) * 12)
    sr_hist = (mu_log_hist + sig_full**2 / 2 - rf) / sig_full
    # 샤프비율 추정치의 정밀도: 1 / SE², SE ≈ sqrt((1 + SR²/2) / 연수)  (Lo, 2002)
    prec_data = years / (1 + sr_hist**2 / 2)
    prec_prior = 1.0 / cfg.prior_sharpe_sd**2
    weight = prec_data / (prec_data + prec_prior)
    sr_post = weight * sr_hist + (1 - weight) * cfg.prior_sharpe
    sr_post_sd = float(np.sqrt(1.0 / (prec_data + prec_prior)))
    mu_log = rf + sr_post * sigma - sigma**2 / 2  # 변동성 손실(σ²/2) 반영한 중앙 성장률

    return DriftEstimate(
        months=n,
        years=years,
        start=monthly.index[0].strftime("%Y-%m"),
        sigma_full=sig_full,
        sigma_recent=sig_recent,
        sigma=sigma,
        mu_log_hist=mu_log_hist,
        sr_hist=float(sr_hist),
        weight=float(weight),
        sr_post=float(sr_post),
        sr_post_sd=sr_post_sd,
        mu_log=float(mu_log),
    )


def stationary_bootstrap(
    x: np.ndarray, n_paths: int, n_steps: int, mean_block: float, rng: np.random.Generator
) -> np.ndarray:
    """평균 길이 mean_block의 기하분포 블록을 원형으로 이어 붙인 표본 (n_paths × n_steps)."""
    n = len(x)
    p_new = 1.0 / max(mean_block, 1.0)
    idx = np.empty((n_paths, n_steps), dtype=np.int64)
    idx[:, 0] = rng.integers(0, n, n_paths)
    jump = rng.random((n_paths, n_steps)) < p_new
    fresh = rng.integers(0, n, (n_paths, n_steps))
    for t in range(1, n_steps):
        idx[:, t] = np.where(jump[:, t], fresh[:, t], (idx[:, t - 1] + 1) % n)
    return x[idx]


def simulate(monthly: pd.Series, est: DriftEstimate, horizons: list[int], cfg, rng) -> dict:
    """보유기간별 확률·분위수·최대낙폭과 팬차트(분기 간격) 데이터."""
    r = log_returns(monthly)
    resid = r - r.mean()
    resid = resid * ((est.sigma / np.sqrt(12)) / np.std(resid, ddof=1))

    n_paths = int(cfg.simulations)
    steps = int(max(horizons) * 12)
    shocks = stationary_bootstrap(resid, n_paths, steps, cfg.block_months, rng)
    sr_i = rng.normal(est.sr_post, est.sr_post_sd, n_paths)
    mu_i = cfg.risk_free + sr_i * est.sigma - est.sigma**2 / 2
    t = np.arange(1, steps + 1) / 12.0
    logp = np.cumsum(shocks, axis=1) + mu_i[:, None] * t[None, :]
    logp0 = np.concatenate([np.zeros((n_paths, 1)), logp], axis=1)
    drawdown = np.expm1(logp0 - np.maximum.accumulate(logp0, axis=1))

    out: dict[str, dict] = {}
    for h in horizons:
        m = int(h * 12)
        final = logp[:, m - 1]
        total = np.expm1(final)
        cagr = np.expm1(final / h)
        mdd = drawdown[:, : m + 1].min(axis=1)
        out[str(h)] = {
            "p_up": float((total > 0).mean()),
            "p_loss20": float((total <= -0.2).mean()),
            "p_double": float((total >= 1.0).mean()),
            "cagr": {f"p{q}": float(np.percentile(cagr, q)) for q in (10, 50, 90)},
            "multiple": {f"p{q}": float(np.exp(np.percentile(final, q))) for q in (10, 50, 90)},
            "mdd": {"p50": float(np.percentile(mdd, 50)), "p10": float(np.percentile(mdd, 10))},
        }

    q_idx = np.arange(0, steps + 1, 3)
    vals = np.exp(logp0[:, q_idx])
    fan = {"t": [round(float(v), 3) for v in q_idx / 12.0]}
    for q in FAN_PCTS:
        fan[f"p{q}"] = [float(f"{v:.4g}") for v in np.percentile(vals, q, axis=0)]
    return {"horizons": out, "fan": fan}


def historical_windows(monthly: pd.Series, years: int) -> dict | None:
    """과거 실제 h년 보유 구간(매월 시작, 겹침 포함)의 상승 비율. 모델과 비교용."""
    v = np.log(monthly.to_numpy(dtype=float))
    m = years * 12
    if len(v) <= m + 11:
        return None
    total = v[m:] - v[:-m]
    return {
        "p_up": float((total > 0).mean()),
        "cagr_p50": float(np.expm1(np.median(total) / years)),
        "windows": int(len(total)),
        "independent": round(len(v) / m, 1),
    }
