# Claude 데일리 브리핑 작업 지침

매일 아침 Claude 예약 작업이 이 파일을 읽고 따라요. 내용을 고치면 다음 브리핑부터 반영돼요.

## 목표

4시간마다 갱신되는 `docs/data/latest.json`의 수치를 바탕으로 최근 24~48시간의 뉴스와 거시 흐름을 조사해
`docs/data/briefing.json`을 쓰고 main 브랜치에 푸시해요. 푸시되면 GitHub Actions가 형식을 검사한 뒤
텔레그램으로 보내고 대시보드에 올려요.

## 순서

1. 저장소를 최신으로 맞춰요: `git pull --rebase`
2. `docs/data/latest.json`을 읽어요.
   - 종목별 `name`, `price`, `change`(1d·1w·1m), `signal.label`·`signal.desc`, `projection.horizons`(1·5·10년 상승확률)
   - 최상위 `changes`(이번에 바뀐 신호), `generated_at`(기준 시각)
3. 웹에서 검색해요. 항목마다 따로 검색하고, 24~48시간 안의 기사를 우선해요.
   - 거시: 미국 연준과 금리, 미국 국채 금리, 달러/원 환율, 유가, 이번 주 주요 지표·이벤트 일정
   - 종목별: `latest.json`의 `assets` 하나하나에 대해 최소 1번
4. 아래 형식대로 `docs/data/briefing.json`을 써요.
5. 형식을 검사해요: `pip install -q pyyaml && python -m radar check-briefing`
   `OK`가 나올 때까지 고쳐요.
6. 커밋하고 푸시해요.
   ```
   git add docs/data/briefing.json
   git commit -m "briefing: YYYY-MM-DD"
   git pull --rebase && git push
   ```

## 형식 (`docs/data/briefing.json`)

```json
{
  "generated_at": "2026-11-28T08:40:00+09:00",
  "headline": "한 줄 요약(40자 안팎)",
  "bullets": [
    "시장 핵심 3~5개. 각 1~2문장"
  ],
  "assets": {
    "btc": {"comment": "오늘 움직임의 배경과 신호 해석 1~2문장", "tone": "neutral"}
  },
  "watch": [
    "앞으로 1주일 안의 일정·리스크 2~4개"
  ],
  "sources": [
    {"title": "기사 제목 - 매체", "url": "https://..."}
  ]
}
```

- `assets`의 키는 `latest.json`의 `id` 그대로 써요(gold, btc, spx …). 모든 종목을 채워요.
- `tone`은 그날 뉴스 흐름이 그 자산에 우호적이면 `positive`, 비우호적이면 `negative`, 섞였거나 뚜렷하지 않으면 `neutral`이에요.
- `generated_at`은 한국 시간(+09:00)으로 써요.

## 작성 원칙

- 한국어로, 사실 위주로, 짧게 써요.
- 매수·매도를 권하지 않아요. "사세요", "지금이 기회" 같은 표현 대신 "눌림목 구간으로 분류됨"처럼 서술해요.
- 가격·확률·신호는 `latest.json`과 일치시켜요. 숫자를 새로 만들어 넣지 않아요.
- 모든 사실은 `sources`의 출처로 확인할 수 있어야 해요. 확인되지 않은 소문이나 전망은 쓰지 않아요.
- 신호가 바뀐 종목(`changes`)이 있으면 bullets에서 먼저 다뤄요.
