"""명령줄 진입점.

  python -m radar run                 # 실제 데이터로 분석 + 텔레그램 (GitHub Actions가 4시간마다 실행)
  python -m radar run --no-notify     # 알림 없이 분석만
  python -m radar demo                # 합성 데이터로 preview/ 폴더에 미리보기 생성
  python -m radar notify-briefing     # Claude 브리핑을 텔레그램으로 전송
  python -m radar check-briefing      # 브리핑 JSON 형식 검사 (Claude가 커밋 전에 실행)
"""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
from pathlib import Path


def _setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")


def cmd_run(args) -> int:
    from . import notify, report
    from .config import load_config

    cfg = load_config(args.config)
    if args.demo:
        from .demo import DemoFetcher

        fetcher, out_dir = DemoFetcher(), Path("preview")
        out_dir.mkdir(exist_ok=True)
        shutil.copyfile(Path(cfg.output_dir) / "index.html", out_dir / "index.html")
    else:
        from .data import YahooFetcher

        fetcher, out_dir = YahooFetcher(), None
    doc = report.run(cfg, fetcher, demo=args.demo, out_dir=out_dir)
    ok = sum(a["status"] == "ok" for a in doc["assets"])
    logging.info("완료: %d/%d 종목 · %s", ok, len(doc["assets"]), doc["summary"]["headline"])
    if args.print_message:
        print(notify.run_message(doc, cfg))
    if not args.no_notify:
        notify.notify_run(doc, cfg)
    return 0 if ok else 1


def cmd_notify_briefing(args) -> int:
    from . import notify
    from .briefing import check_file
    from .config import load_config

    cfg = load_config(args.config)
    data = Path(cfg.output_dir) / "data"
    errs = check_file(data / "briefing.json", data / "latest.json")
    if errs:
        logging.error("브리핑 형식 오류로 전송하지 않아요:\n- %s", "\n- ".join(errs))
        return 1
    brief = json.loads((data / "briefing.json").read_text(encoding="utf-8"))
    latest_path = data / "latest.json"
    latest = json.loads(latest_path.read_text(encoding="utf-8")) if latest_path.exists() else None
    text = notify.briefing_message(brief, latest, cfg)
    if args.print_message:
        print(text)
    if cfg.telegram.enabled and not args.no_notify:
        notify.send(text)
    return 0


def cmd_check_briefing(args) -> int:
    from .briefing import check_file

    errs = check_file(Path(args.path), Path(args.latest))
    if errs:
        print("브리핑 형식 오류:\n- " + "\n- ".join(errs))
        return 1
    print("OK: 브리핑 형식이 올바릅니다")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="radar", description="투자 레이더")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="분석 실행")
    r.add_argument("--config", default="config.yaml")
    r.add_argument("--no-notify", action="store_true", help="텔레그램 전송 안 함")
    r.add_argument("--demo", action="store_true", help="합성 데이터로 preview/에 생성")
    r.add_argument("--print-message", action="store_true", help="텔레그램 메시지를 화면에 출력")
    r.set_defaults(func=cmd_run)

    d = sub.add_parser("demo", help="합성 데이터 미리보기 (= run --demo --no-notify --print-message)")
    d.add_argument("--config", default="config.yaml")
    d.set_defaults(func=cmd_run, demo=True, no_notify=True, print_message=True)

    b = sub.add_parser("notify-briefing", help="Claude 브리핑을 텔레그램으로 전송")
    b.add_argument("--config", default="config.yaml")
    b.add_argument("--no-notify", action="store_true")
    b.add_argument("--print-message", action="store_true")
    b.set_defaults(func=cmd_notify_briefing)

    c = sub.add_parser("check-briefing", help="브리핑 JSON 형식 검사")
    c.add_argument("--path", default="docs/data/briefing.json")
    c.add_argument("--latest", default="docs/data/latest.json")
    c.set_defaults(func=cmd_check_briefing)

    args = p.parse_args(argv)
    _setup_logging()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
