"""설정 파일(config.yaml) 로딩과 검증."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

KINDS = {"index", "stock", "etf", "crypto", "commodity", "fx"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")


@dataclass
class ModelCfg:
    simulations: int = 10000
    block_months: float = 12.0
    risk_free: float = 0.03
    prior_sharpe: float = 0.25
    prior_sharpe_sd: float = 0.15
    recent_vol_years: float = 5.0
    recent_vol_weight: float = 0.5
    min_history_years: float = 5.0
    seed: int | None = None


@dataclass
class SignalCfg:
    overheat_pct: float = 90.0
    extreme_pct: float = 97.0
    oversold_pct: float = 5.0
    rsi_hot: float = 70.0
    rsi_cold: float = 40.0
    similar_band: float = 10.0


@dataclass
class TelegramCfg:
    enabled: bool = True
    mode: str = "always"
    quiet_hours: tuple[int, int] | None = (23, 7)
    dashboard_url: str = ""


@dataclass
class Asset:
    id: str
    name: str
    ticker: str
    kind: str = "stock"
    currency: str = "USD"
    projection: bool = True
    extend_monthly: dict | None = None


@dataclass
class Config:
    assets: list[Asset]
    horizons: list[int] = field(default_factory=lambda: [1, 5, 10])
    model: ModelCfg = field(default_factory=ModelCfg)
    signals: SignalCfg = field(default_factory=SignalCfg)
    telegram: TelegramCfg = field(default_factory=TelegramCfg)
    timezone: str = "Asia/Seoul"
    output_dir: Path = Path("docs")


def _pick(cls, raw: dict | None):
    raw = dict(raw or {})
    names = {f.name for f in fields(cls)}
    unknown = sorted(set(raw) - names)
    if unknown:
        raise ValueError(f"{cls.__name__}: 알 수 없는 설정 항목 {unknown}")
    return cls(**raw)


def load_config(path: str | Path = "config.yaml") -> Config:
    raw: dict[str, Any] = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}

    assets: list[Asset] = []
    seen: set[str] = set()
    for item in raw.get("assets") or []:
        item = dict(item)
        item.setdefault("projection", item.get("kind") != "fx")
        asset = _pick(Asset, item)
        if not ID_RE.match(asset.id):
            raise ValueError(f"id '{asset.id}': 영문 소문자·숫자·하이픈만 쓸 수 있어요")
        if asset.id in seen:
            raise ValueError(f"id '{asset.id}'가 중복됐어요")
        if asset.kind not in KINDS:
            raise ValueError(f"{asset.name}: kind는 {sorted(KINDS)} 중 하나여야 해요")
        seen.add(asset.id)
        assets.append(asset)
    if not assets:
        raise ValueError("config.yaml의 assets가 비어 있어요")

    horizons = sorted({int(h) for h in (raw.get("horizons") or [1, 5, 10])})
    if horizons[0] < 1 or horizons[-1] > 30:
        raise ValueError("horizons는 1~30년 사이로 정해 주세요")

    tg = dict(raw.get("telegram") or {})
    if tg.get("quiet_hours") is not None:
        qh = tuple(int(h) for h in tg["quiet_hours"])
        if len(qh) != 2:
            raise ValueError("telegram.quiet_hours는 [시작시, 끝시] 형식이에요")
        tg["quiet_hours"] = qh
    telegram = _pick(TelegramCfg, tg)
    if telegram.mode not in ("always", "changes"):
        raise ValueError("telegram.mode는 always 또는 changes예요")

    return Config(
        assets=assets,
        horizons=horizons,
        model=_pick(ModelCfg, raw.get("model")),
        signals=_pick(SignalCfg, raw.get("signals")),
        telegram=telegram,
        timezone=str(raw.get("timezone") or "Asia/Seoul"),
        output_dir=Path(raw.get("output_dir") or "docs"),
    )
