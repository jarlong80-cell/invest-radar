"""시세 데이터 수집(Yahoo Finance, yfinance)과 월간 장기 데이터 보강."""
from __future__ import annotations

import io
import logging
import time

import numpy as np
import pandas as pd

log = logging.getLogger("radar.data")


def clean_daily(s: pd.Series) -> pd.Series:
    """결측·0 이하·중복 제거, 하루 튀었다가 바로 되돌아오는 이상치 제거."""
    s = s.astype(float).dropna()
    s = s[s > 0]
    s = s[~s.index.duplicated(keep="last")].sort_index()
    if len(s) > 3:
        r = np.log(s).diff()
        # 하루 ±40% 넘게 움직였다가 다음 날 거의 그대로 되돌리면 데이터 오류로 봐요
        spike = (r.abs() > 0.4) & ((r + r.shift(-1)).abs() < 0.1)
        s = s[~spike.fillna(False).to_numpy()]
    return s


def fetch_daily(ticker: str, retries: int = 3, pause: float = 5.0) -> pd.Series:
    """상장 이후 전체 일봉 종가(배당·분할 반영). 장중에는 마지막 값이 현재가예요."""
    import yfinance as yf

    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            df = yf.Ticker(ticker).history(
                period="max", interval="1d", auto_adjust=True, timeout=30, raise_errors=True
            )
            if df is not None and not df.empty and "Close" in df:
                s = df["Close"].astype(float)
                idx = pd.DatetimeIndex(s.index)
                if idx.tz is not None:
                    idx = idx.tz_localize(None)
                s = pd.Series(s.to_numpy(), index=idx.normalize(), name=ticker)
                s = clean_daily(s)
                if len(s) >= 30:
                    return s
            last_err = RuntimeError("데이터가 비어 있음")
        except Exception as e:  # 네트워크 오류·레이트리밋·티커 오류
            last_err = e
        if attempt < retries - 1:
            time.sleep(pause * (2**attempt))
    raise RuntimeError(f"{ticker} 시세 수집 실패: {last_err}")


def fetch_monthly_csv(url: str, date_col: str = "Date", price_col: str = "Price") -> pd.Series:
    """월간 가격 CSV(예: GitHub datasets/gold-prices)."""
    import requests

    r = requests.get(url, timeout=30)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    s = pd.Series(
        pd.to_numeric(df[price_col], errors="coerce").to_numpy(dtype=float),
        index=pd.to_datetime(df[date_col].astype(str)),
    )
    s = s.dropna()
    return s[s > 0].sort_index()


def _month_end(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return (pd.DatetimeIndex(idx) + pd.offsets.MonthEnd(0)).normalize()


def to_monthly(daily: pd.Series, ext: pd.Series | None = None) -> pd.Series:
    """일봉 → 월말 종가. 끝나지 않은 이번 달은 빼고, 보강 데이터가 있으면 앞쪽에 이어 붙여요."""
    m = daily.resample("ME").last().dropna()
    if len(m) and daily.index[-1] < m.index[-1] - pd.Timedelta(days=2):
        m = m.iloc[:-1]
    if ext is not None and len(ext) and len(m):
        e = pd.Series(ext.to_numpy(dtype=float), index=_month_end(ext.index))
        e = e[~e.index.duplicated(keep="last")].sort_index()
        overlap = e.index.intersection(m.index)
        if len(overlap):
            anchor = overlap[0]
            scale = float(m.loc[anchor]) / float(e.loc[anchor])
            pre = e[e.index < m.index[0]] * scale
            if len(pre):
                m = pd.concat([pre, m])
        else:
            log.warning("보강 데이터와 겹치는 달이 없어 보강을 건너뜁니다")
    return m


class YahooFetcher:
    """GitHub Actions 등 인터넷이 되는 곳에서 쓰는 실제 데이터 수집기."""

    def daily(self, asset) -> pd.Series:
        return fetch_daily(asset.ticker)

    def extension(self, asset) -> pd.Series | None:
        e = asset.extend_monthly
        if not e:
            return None
        try:
            s = fetch_monthly_csv(e["url"], e.get("date_col", "Date"), e.get("price_col", "Price"))
            if e.get("start"):
                s = s[s.index >= pd.Timestamp(str(e["start"]))]
            return s if len(s) else None
        except Exception as ex:
            log.warning("%s 장기 데이터 보강 실패(보강 없이 계속): %s", asset.name, ex)
            return None
