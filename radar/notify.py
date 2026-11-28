"""텔레그램 알림: 4시간 분석 요약, Claude 데일리 브리핑."""
from __future__ import annotations

import html
import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from .fmt import arrow_pct, price_text, prob

log = logging.getLogger("radar.notify")
API = "https://api.telegram.org/bot{token}/sendMessage"
LIMIT = 3900  # 텔레그램 한 메시지 최대 4096자
WEEKDAYS = "월화수목금토일"


def esc(v) -> str:
    return html.escape(str(v if v is not None else ""), quote=False)


def stamp(iso: str, tz: str) -> str:
    try:
        t = datetime.fromisoformat(iso).astimezone(ZoneInfo(tz))
    except (TypeError, ValueError):
        return ""
    return f"{t.month}/{t.day}({WEEKDAYS[t.weekday()]}) {t:%H:%M}"


def is_quiet(now: datetime, quiet: tuple[int, int] | None) -> bool:
    if not quiet:
        return False
    a, b = quiet
    h = now.hour
    return (h >= a or h < b) if a > b else (a <= h < b)


def dashboard_url(cfg) -> str:
    return (cfg.telegram.dashboard_url or os.environ.get("DASHBOARD_URL", "")).strip()


def _split(text: str, limit: int = LIMIT) -> list[str]:
    chunks, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > limit and cur:
            chunks.append(cur)
            cur = ""
        cur = f"{cur}\n{line}" if cur else line
    if cur:
        chunks.append(cur)
    return chunks


def send(text: str, *, silent: bool = False) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        log.info("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID가 없어 텔레그램 전송을 건너뜁니다")
        return False
    import requests

    ok = True
    for chunk in _split(text):
        try:
            r = requests.post(
                API.format(token=token),
                json={
                    "chat_id": chat,
                    "text": chunk,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                    "disable_notification": silent,
                },
                timeout=20,
            )
        except requests.RequestException as e:
            log.error("텔레그램 연결 실패: %s", type(e).__name__)
            return False
        if r.status_code != 200:
            log.error("텔레그램 전송 실패 %s: %s", r.status_code, r.text[:200])
            ok = False
    return ok


def run_message(doc: dict, cfg) -> str:
    tz = doc.get("timezone") or cfg.timezone
    lines = [f"<b>투자 레이더</b> · {stamp(doc['generated_at'], tz)}"]
    if doc.get("demo"):
        lines.append("<i>데모(합성) 데이터 · 실제 시세 아님</i>")
    if doc.get("changes"):
        lines += ["", "<b>신호 변경</b>"]
        for c in doc["changes"]:
            lines.append(f"{esc(c['name'])}: {esc(c['from_label'])} → <b>{esc(c['to_label'])}</b>")

    hz = doc["horizons"]
    lines.append("")
    for a in doc["assets"]:
        if a.get("status") == "error":
            lines.append(f"<b>{esc(a['name'])}</b> 데이터 수집 실패")
            continue
        s = a["signal"]
        tag = " (지난 값)" if a.get("status") == "stale" else ""
        price = price_text(a.get("price"), a.get("currency", ""), a.get("kind", ""))
        lines.append(
            f"<b>{esc(a['name'])}</b> {esc(price)} {arrow_pct(a['change'].get('1d'))} · {esc(s['label'])}{tag}"
        )
        pj = (a.get("projection") or {}).get("horizons")
        if pj:
            ps = " · ".join(f"{h}년 {prob(pj[str(h)]['p_up'])}" for h in hz if str(h) in pj)
            lines.append(f"   상승확률 {ps}")

    url = dashboard_url(cfg)
    lines.append("")
    if url:
        lines.append(f'<a href="{html.escape(url, quote=True)}">대시보드 열기</a>')
    lines.append("<i>과거 통계·기술적 신호일 뿐 투자 권유가 아니에요</i>")
    return "\n".join(lines)


def should_send(doc: dict, cfg) -> bool:
    if not cfg.telegram.enabled:
        return False
    if cfg.telegram.mode == "changes":
        return bool(doc.get("changes")) or any(a.get("status") != "ok" for a in doc["assets"])
    return True


def notify_run(doc: dict, cfg) -> bool:
    if not should_send(doc, cfg):
        log.info("전송 조건이 아니라 건너뜁니다(mode=%s)", cfg.telegram.mode)
        return False
    now = datetime.now(ZoneInfo(cfg.timezone))
    return send(run_message(doc, cfg), silent=is_quiet(now, cfg.telegram.quiet_hours))


def briefing_message(brief: dict, latest: dict | None, cfg) -> str:
    names = {a["id"]: a["name"] for a in (latest or {}).get("assets", [])}
    tz = cfg.timezone
    lines = [f"<b>Claude 데일리 브리핑</b> · {stamp(brief.get('generated_at', ''), tz)}"]
    if brief.get("headline"):
        lines += ["", f"<b>{esc(brief['headline'])}</b>"]
    for b in brief.get("bullets") or []:
        lines.append(f"• {esc(b)}")
    comments = brief.get("assets") or {}
    if comments:
        lines += ["", "<b>종목별</b>"]
        for aid, c in comments.items():
            text = c.get("comment") if isinstance(c, dict) else c
            if text:
                lines.append(f"<b>{esc(names.get(aid, aid))}</b> {esc(text)}")
    if brief.get("watch"):
        lines += ["", "<b>앞으로 볼 일정·리스크</b>"]
        lines += [f"• {esc(w)}" for w in brief["watch"]]
    url = dashboard_url(cfg)
    if url:
        lines += ["", f'<a href="{html.escape(url, quote=True)}#brief">대시보드에서 출처 보기</a>']
    return "\n".join(lines)
