# 투자 레이더

금·비트코인·주가지수·개별 주식의 **1·5·10년 상승확률**과 **스윙 타이밍 신호**를 4시간마다 계산해서
텔레그램과 웹 대시보드로 보내 주는 도구예요. 매일 아침에는 Claude가 뉴스와 거시경제 흐름 브리핑을 더해요.

> 과거 데이터로 계산한 통계와 기술적 신호일 뿐, 투자 권유나 수익 보장이 아니에요.

## 어떻게 돌아가나요

```
GitHub Actions (4시간마다, 한국 시간 00·04·08·12·16·20시 17분)
  python -m radar run
   ├─ Yahoo Finance에서 종목별 전체 일봉 시세 수집
   ├─ 1·5·10년 몬테카를로 시뮬레이션 + 스윙 신호 + '비슷했던 과거' 통계
   ├─ docs/data/latest.json, history.csv 커밋
   ├─ 텔레그램 요약 전송 (밤 11시~아침 7시는 무음)
   └─ GitHub Pages 대시보드 배포

Claude 예약 작업 (매일 아침 8시 40분, 월~토)
   ├─ CLAUDE_BRIEFING.md 지침대로 latest.json 읽기 + 뉴스·거시 검색
   └─ docs/data/briefing.json 커밋 ──▶ GitHub Actions가 텔레그램 전송 + 대시보드 반영
```

## 처음 설정 (10분)

### 1. 저장소 만들고 올리기
GitHub에서 새 저장소(예: `invest-radar`)를 만들고 이 폴더를 그대로 올려요.

```bash
cd invest-radar
git init -b main && git add . && git commit -m "투자 레이더"
git remote add origin https://github.com/<내 아이디>/invest-radar.git
git push -u origin main
```

**Public 저장소를 권장해요.** 무료 계정은 Public 저장소에서만 GitHub Pages(대시보드)를 쓸 수 있어요.
저장소에는 관심 종목과 통계만 들어가고 보유 수량 같은 개인정보는 들어가지 않아요.
Private로 하면 텔레그램 알림은 그대로 오고, 대시보드는 GitHub 유료 플랜에서만 쓸 수 있어요.

### 2. 텔레그램 봇 만들기
1. 텔레그램에서 `@BotFather` → `/newbot` → 이름 정하기 → **토큰**을 받아요.
2. 만든 봇에게 아무 메시지나 보내요(그룹에서 받으려면 봇을 그룹에 초대하고 그룹에 메시지를 보내요).
3. 브라우저에서 `https://api.telegram.org/bot<토큰>/getUpdates`를 열고 `"chat":{"id": ...}` 숫자를 찾아요.
   이게 **chat ID**예요. 그룹은 `-100…`처럼 음수예요.

### 3. GitHub에 비밀값 넣기
저장소 **Settings → Secrets and variables → Actions**에서
- **Secrets** 탭 → New repository secret
  - `TELEGRAM_BOT_TOKEN`: 봇 토큰
  - `TELEGRAM_CHAT_ID`: chat ID
- **Variables** 탭 → New repository variable
  - `DASHBOARD_URL`: `https://<내 아이디>.github.io/invest-radar/` (텔레그램 메시지의 대시보드 링크)

### 4. 대시보드 켜기
**Settings → Pages → Build and deployment → Source**를 **GitHub Actions**로 바꿔요.

### 5. 첫 실행
**Actions** 탭 → 왼쪽 **투자 레이더 분석** → **Run workflow**를 눌러요. 2~3분 뒤 텔레그램 메시지가 오고 대시보드가 열려요.
이후에는 4시간마다 자동으로 돌아요. GitHub 사정에 따라 몇 분에서 수십 분 늦게 시작될 수 있어요.

### 6. Claude 데일리 브리핑 연결
claude.ai 설정에서 GitHub를 연결하고 이 저장소에 접근을 허용한 뒤, Claude에게 저장소 이름을 알려 주세요.
Claude가 매일 아침 브리핑을 커밋하는 예약 작업을 만들어요. 브리핑 형식과 원칙은 `CLAUDE_BRIEFING.md`에서 바꿀 수 있어요.

## 대시보드·알림 읽는 법

| 항목 | 뜻 |
|---|---|
| 상승확률 1·5·10년 | 그 기간 보유했을 때 지금보다 가격이 높을 확률 |
| 연평균 수익률 범위 | 하위 10% ~ 중앙 ~ 상위 10% 시나리오의 연 복리 수익률 |
| 20% 이상 손실 | 기간 끝에 −20% 이하일 확률 |
| 기간 중 최대낙폭 | 보유 중 고점 대비 가장 크게 빠진 폭(중앙, 나쁜 10%) |
| 과거 실제 상승 비율 | 같은 기간을 실제로 보유했던 모든 구간 중 이익이었던 비율. 모델과 차이가 크면 과거가 유독 좋았거나 나빴다는 뜻 |
| 지금과 비슷했던 과거 | 200일선 대비 이격이 지금과 비슷했던 날들의 1년·3년 뒤 성과 vs 전체 기간 |

### 스윙 신호 6가지

| 신호 | 조건 |
|---|---|
| 과열 | 200일선 이격이 그 자산 역사상 상위 10% + RSI 70 이상, 또는 상위 3% |
| 과매도 | 200일선 이격이 역사상 하위 5% |
| 하락 추세 | 200일선 아래 + 200일선 하락 + 12개월 모멘텀 음수 |
| 눌림목 | 200일선은 상승 중인데 RSI 40 이하이거나 50일선 아래 |
| 상승 추세 | 200일선 위 + 200일선 상승 + 모멘텀 양수 |
| 중립 | 위에 해당하지 않음 |

'이격도 상위 10%'는 고정된 숫자가 아니라 **그 자산 자신의 역사**와 비교해요. 비트코인의 +30%와 S&P 500의 +30%는 무게가 다르기 때문이에요.

## 계산 방법

1. **수익률의 모양은 과거에서** 가져와요. 월간 수익률을 평균 12개월 길이의 덩어리째 무작위로 이어 붙여(정상 블록 부트스트랩) 1만 개 경로를 만들어요. 급락이나 몇 달씩 이어지는 하락장 같은 패턴이 그대로 살아 있어요.
2. **기대수익은 보수적으로** 잡아요. 과거 평균을 그대로 믿지 않고, 샤프비율 기준으로 모든 자산 공통의 기준값 0.25 쪽으로 베이지안 수축해요. 데이터가 짧은 자산(비트코인 약 12년)이나 유독 좋았던 자산(살아남은 개별 종목)일수록 많이 당겨져요.
3. **기대수익의 불확실성**도 경로마다 다르게 뽑아서, 10년처럼 긴 기간일수록 범위가 넓어져요.
4. 금은 Yahoo 데이터가 2000년부터라 강세장만 담겨 있어서, 1971년 이후 월간 금 시세로 장기 통계를 보강해요.

검증: S&P 500 월간 데이터(1927~2026)에 적용했을 때 모델의 1·5·10년 상승확률은 69%·80%·86%, 실제 역사는 70%·80%·89%였어요.

## 자주 바꾸는 설정 (`config.yaml`)

- **종목 추가**: `assets`에 Yahoo Finance 티커로 한 블록 추가 (예: SK하이닉스 `000660.KS`, 이더리움 `ETH-USD`, QQQ)
- **알림 줄이기**: `telegram.mode: changes` → 신호가 바뀔 때만 전송
- **무음 시간**: `telegram.quiet_hours: [23, 7]`
- **과거 성과를 더 믿기**: `model.prior_sharpe_sd`를 0.15 → 0.25로 올리면 과거 수익률이 덜 수축돼요
- **보유기간**: `horizons: [1, 3, 5, 10]`처럼 바꿀 수 있어요

## 내 컴퓨터에서 미리 보기

```bash
pip install -r requirements.txt
python -m radar demo                    # 합성 데이터로 preview/ 폴더에 생성 (인터넷 불필요)
python -m http.server -d preview 8000   # http://localhost:8000
python -m radar run --no-notify         # 실제 시세로 계산 (docs/data에 저장)
pip install pytest && python -m pytest -q
```

## 한계

- 과거의 변동 패턴이 반복된다는 가정이에요. 제도·기술·통화정책의 구조 변화는 반영하지 못해요.
- 지수(S&P 500, 나스닥 100, KOSPI)는 배당을 뺀 가격 기준이라 실제 총수익보다 연 1~2%p 낮게 나와요.
- 환율 효과는 넣지 않았어요(달러 자산은 달러 기준).
- 개별 종목은 생존편향이 있고, 세금·수수료는 반영하지 않았어요.
- 블록 부트스트랩은 20년짜리 장기 침체(예: 1980~2001년 금)를 완전히 재현하지 못해서, 금의 10년 상승확률은 실제 역사보다 높게 나와요(검증 때 모델 85%, 실제 76%). 대시보드의 '과거 실제' 칸과 함께 보세요.

## 파일 구조

```
config.yaml                 종목·모델·알림 설정
radar/data.py               시세 수집, 월간 변환, 장기 데이터 보강
radar/model.py              1·5·10년 몬테카를로 (블록 부트스트랩 + 샤프비율 수축)
radar/signals.py            스윙 신호, 조건부 통계
radar/report.py             결과 묶기, latest.json·history.csv 기록, 신호 변화 추적
radar/notify.py             텔레그램 메시지
radar/briefing.py           Claude 브리핑 형식 검사
docs/index.html             대시보드 (GitHub Pages)
CLAUDE_BRIEFING.md          Claude 데일리 브리핑 지침
.github/workflows/          4시간 분석, 브리핑 알림
```
