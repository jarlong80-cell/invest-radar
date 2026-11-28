"""Claude 데일리 브리핑(docs/data/briefing.json) 형식 검사. 표준 라이브러리만 사용해요."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

TONES = {"positive", "neutral", "negative"}


def validate(brief: dict, asset_ids: set[str] | None = None) -> list[str]:
    errs: list[str] = []
    if not isinstance(brief, dict):
        return ["최상위가 객체(JSON object)가 아니에요"]
    try:
        t = datetime.fromisoformat(str(brief.get("generated_at", "")))
        if t.tzinfo is None:
            errs.append("generated_at에 시간대(+09:00)가 없어요")
    except ValueError:
        errs.append("generated_at이 ISO 8601 형식이 아니에요")
    if not isinstance(brief.get("headline"), str) or not brief["headline"].strip():
        errs.append("headline(한 줄 요약)이 필요해요")
    elif len(brief["headline"]) > 80:
        errs.append("headline이 80자를 넘어요")
    for key, lo, hi in (("bullets", 2, 6), ("watch", 0, 6)):
        v = brief.get(key, [])
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v) or not lo <= len(v) <= hi:
            errs.append(f"{key}는 문자열 {lo}~{hi}개 목록이어야 해요")
    assets = brief.get("assets", {})
    if not isinstance(assets, dict):
        errs.append("assets는 {종목id: {comment, tone}} 객체여야 해요")
    else:
        for aid, c in assets.items():
            if asset_ids is not None and aid not in asset_ids:
                errs.append(f"assets에 latest.json에 없는 id '{aid}'가 있어요")
            if not isinstance(c, dict) or not isinstance(c.get("comment"), str):
                errs.append(f"assets.{aid}.comment(문자열)가 필요해요")
            elif c.get("tone", "neutral") not in TONES:
                errs.append(f"assets.{aid}.tone은 {sorted(TONES)} 중 하나예요")
    src = brief.get("sources", [])
    if not isinstance(src, list) or not src:
        errs.append("sources(출처 목록)가 1개 이상 필요해요")
    else:
        for i, s in enumerate(src):
            if not isinstance(s, dict) or not str(s.get("url", "")).startswith(("https://", "http://")):
                errs.append(f"sources[{i}]에 http(s) url이 필요해요")
    return errs


def check_file(path: Path, latest_path: Path | None = None) -> list[str]:
    try:
        brief = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"JSON을 읽을 수 없어요: {e}"]
    ids = None
    if latest_path and latest_path.exists():
        try:
            ids = {a["id"] for a in json.loads(latest_path.read_text(encoding="utf-8"))["assets"]}
        except (ValueError, KeyError):
            ids = None
    return validate(brief, ids)
