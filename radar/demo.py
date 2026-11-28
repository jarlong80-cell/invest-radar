"""네트워크 없이 화면·알림을 확인하기 위한 합성(가짜) 데이터. 실제 시세가 아니에요."""
from __future__ import annotations

import zlib

import numpy as np
import pandas as pd

# kind별 (연 로그 드리프트, 연 변동성, 데이터 시작일)
SPECS = {
    "index": (0.07, 0.17, "1990-01-02"),
    "stock": (0.11, 0.36, "2000-01-03"),
    "etf": (0.07, 0.16, "2005-01-03"),
    "crypto": (0.30, 0.70, "2014-09-17"),
    "commodity": (0.06, 0.16, "2000-08-30"),
    "fx": (0.0, 0.08, "2003-12-01"),
}
# 화면이 자연스럽게 보이도록 맞춘 대략적 가격 수준(실제 시세 아님)
LEVELS = {"gold": 4000, "btc": 90000, "spx": 6800, "ndx": 24000, "kospi": 3900, "nvda": 180, "samsung": 98000}


class DemoFetcher:
    def __init__(self, end: str | None = None):
        self.end = pd.Timestamp(end or pd.Timestamp.now().normalize())

    def daily(self, asset) -> pd.Series:
        mu, vol, start = SPECS[asset.kind]
        rng = np.random.default_rng(zlib.crc32(asset.id.encode()))
        if asset.kind == "crypto":
            dates = pd.date_range(start, self.end, freq="D")
            dt = 1 / 365
        else:
            dates = pd.bdate_range(start, self.end)
            dt = 1 / 252
        n = len(dates)
        # 강세·약세 국면이 번갈아 오는 2상태 마르코프 + t분포 충격
        bear = np.zeros(n, dtype=bool)
        state = False
        flips = rng.random(n)
        for i in range(n):
            if flips[i] < (0.004 if not state else 0.008):
                state = not state
            bear[i] = state
        drift = np.where(bear, mu - 0.45, mu + 0.12)
        sig = np.where(bear, vol * 1.5, vol * 0.85)
        shocks = rng.standard_t(4, n) / np.sqrt(2.0)
        logp = np.cumsum(drift * dt + sig * np.sqrt(dt) * shocks)
        level = LEVELS.get(asset.id, 100.0)
        prices = level * np.exp(logp - logp[-1])
        return pd.Series(prices, index=dates, name=asset.ticker)

    def extension(self, asset):
        return None
