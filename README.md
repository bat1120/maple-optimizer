# maple-optimizer

메이플스토리(KMS) 캐릭터 닉네임으로 현재 스펙을 불러와 **보스 실딜 기준**으로 장비 교체·경매장 매물·강화 비용·예산 최적화를 계산하는 웹 서비스.

- 설계·계획 문서와 목표 기록(GOALS·goal-log)은 개발자 PC에만 둔다(GitHub에는 올리지 않는다).

## 무엇을 계산하나

| 기능 | API | 비고 |
|---|---|---|
| 캐릭터 요약 | `GET /api/character/{닉네임}` | 엔진 스탯공격력이 API 값과 맞는지 함께 표시. 전투력은 참고값(계산하지 않음) |
| 보스 세팅 순위 | `GET /api/character/{닉네임}/settings?boss_defense=300` | 장비·하이퍼·어빌리티 프리셋 조합(최대 27개)을 보스 실딜 지수로 정렬 |
| 매물 억당 효율 | `POST /api/character/{닉네임}/listings` | 경매장 툴팁의 총 옵션 + 잠재 문자열 입력 |
| 다른 템으로 갈아타기 | `GET /api/character/{닉네임}/swaps` | 부위마다 다른 템(세트)을 끼면 세트 효과 변화까지 넣은 실딜, 착용자 실측 추옵 분포, 잠재 손익분기(지금 추옵·에디 그대로 / 보통 매물 = 착용자 가운데 추옵·에디 없음). 템 수치는 픽스처 실측표(`engine/data/item_bases.json`, `tools/derive_item_bases.py`) |
| 스타포스 비용 | `POST /api/enhance/starforce` | 정확 기대값 + 분포(중앙값·p75·p90) |
| 큐브 목표 확률 | `POST /api/enhance/cube` | 공식 확률표(레전드리·무기·200) 정확 열거 |
| 직작 vs 매물 | `POST /api/craft/compare` | 직작 비용 분포에서 매물 가격의 위치(추옵 미포함) |
| 예산 최적화 | `POST /api/character/{닉네임}/optimize` | 부위당 1개, 예산 이내 |
| 경매장 화면 분석 | `POST /api/vision/listings` | 공유한 게임·웹 경매장 화면을 GPT 비전으로 읽어 평가(일반 사용자 IP당 하루 AI 판독 20회). 넥슨 서버에는 요청하지 않는다(화면 픽셀만) |
| AI 상담 | `POST /api/agent/chat` (SSE), `GET /api/agent/quota` | 2026-10-17부터 모두에게(일반 사용자 IP당 하루 5번, 요청당 6만 토큰, 웹 경매장 검색 없음 — 관리자는 제한 없음). OpenAI Responses API 함수 호출(기본 `gpt-6-luna`). 숫자는 도구 결과에서만 인용 |

## 로컬 실행

필요: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 20+.

```powershell
uv sync                      # Python 의존성
npm --prefix web install     # 웹 의존성
powershell -ExecutionPolicy Bypass -File scripts/run-local.ps1   # 웹 빌드 후 http://127.0.0.1:8000
```

웹 개발 모드: 서버를 띄운 상태에서 `npm --prefix web run dev` (Vite가 `/api`를 8000번으로 프록시).

## 시크릿 — 어디에 두나

| 값 | 위치 | 비고 |
|---|---|---|
| `NEXON_API_KEY` | 저장소 루트 `.env` (git 제외) 또는 환경변수 | 넥슨 Open API 키. 운영은 서비스 단계 키(2026-12-02 사용자 확인). 개발 단계 키는 5건/초, 1,000건/일 |
| (배포 후) 같은 키 | VM의 `~/maple-optimizer/.env` | `docker compose`가 `env_file`로 읽는다 (H1) |
| `OPENAI_API_KEY` | `.env` (로컬·서버) | AI 상담·화면 분석용 OpenAI API 키. 없으면 그 기능만 꺼진다. **OpenAI 대시보드에서 월 사용 한도(hard limit)를 꼭 걸어 둔다** |
| `OPENAI_MODEL` | `.env` | 기본 `gpt-6-luna`(저가). `gpt-6.1-sol`(중간)·`gpt-6-astra`(상위)로 바꿀 수 있다 |
| `ADMIN_PASSWORD_HASH` | `.env` | `uv run python -c "from server.admin import make_password_hash as h; print(h('비밀번호'))"` 결과. 비밀번호 원문은 저장하지 않는다 |
| `SESSION_SECRET` | `.env` | 32자 이상 임의 문자열 (관리자 쿠키 서명) |
| `AGENT_DAILY_TOKEN_BUDGET` | `.env` | 하루 토큰 상한(기본 200,000). 넘으면 OpenAI를 호출하지 않는다(에이전트·화면 분석 공통). 운영 값은 `docker-compose.yml`의 `environment`(1,000,000)가 `.env`보다 우선한다 |
| `VISION_DATASET_DIR` | `.env` | 화면 분석 학습·진단 데이터 폴더(선택). 로컬 `.data/vision`, VM은 캐시 볼륨 안 `/app/.cache/vision` 권장. 비우면 저장 안 함 |
| `VM_HOST`, `VM_USER`, `VM_SSH_KEY` | GitHub Actions Secrets | 배포용 SSH. 쓰기 전용 — 한 번 넣으면 다시 읽을 수 없다 (H3) |
| `DEPLOY_ENABLED` | GitHub Actions Variables (`true`) | 서버 준비 전에는 배포 단계를 건너뛴다 |
| `DEPLOY_DOMAIN` | GitHub Actions Variables | 서버 대표 주소(지금 `www.maple-optimizer.com`, 2026-12-02). Caddy 자동 HTTPS·배포 뒤 확인·바깥 감시(uptime)에 쓴다 |
| `DATABASE_URL` | 서버 `.env` | 경매장 관측 기록 영구 저장 — Neon 무료 Postgres 연결 문자열(`postgresql://...?sslmode=require`). 비우면 SQLite. 서버 cron이 매일 백업(`deploy/backup.sh`) |
| `VISION_PUBLIC_DAILY`, `VISION_FRAMES_PER_MIN` | `.env` | 일반 사용자 화면 분석: IP당 하루 AI 판독 횟수(기본 20, 운영은 `docker-compose.yml`에서 60), 분당 화면 수(기본 240) |
| `VISION_OCR` | `.env` | 경매장 매물 툴팁을 로컬 OCR로 먼저 읽는다(기본 켬, `0`이면 AI 판독만). OCR로 읽은 툴팁은 AI 한도를 쓰지 않는다 |
| `AGENT_PUBLIC_DAILY` | `.env` | 일반 사용자 AI 상담 IP당 하루 질문 수(기본 5) |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | `.env` | AI 상담 추적(Langfuse). 비우면 추적 안 함. 기본 지역 EU |
| `CLAUDE_CODE_OAUTH_TOKEN` | GitHub Actions Secrets | 클라우드 Claude 작업용(`claude setup-token` 결과). 함께 https://github.com/apps/claude 설치 |

비공개 ghcr 이미지는 배포 잡의 일회용 `GITHUB_TOKEN`(packages: read)으로 받는다 — 따로 만든 읽기 토큰이 필요 없다(2026-10-17).

저장소에는 `.env.example`만 있다. 키 값을 채팅·이슈·로그에 붙이지 않는다.

## 경매장 화면 평가 — 사용 방법 (일반 유저)

캐릭터를 검색한 뒤 **업그레이드 탭 → 경매장 화면 평가**(PC 전용, 화면 안 '사용 방법'에도 같은 내용).

1. **PC 크롬·엣지**로 연다(휴대폰 브라우저는 화면 공유를 지원하지 않는다)
2. 메이플을 **창 모드**로 둔다(전체화면은 검게 잡힐 수 있다)
3. [경매장 화면 연결] → **'창' 탭 → MapleStory** → 공유. 다른 창·전체 화면은 고르지 않는다
4. 경매장(또는 장비창)에서 매물에 **마우스를 0.5초쯤** 댄다 — 툴팁이 뜬 화면만 읽고 같은 툴팁은 다시 읽지 않는다
5. 목록에 내 캐릭터 기준 실딜 상승·억당 효율·들어갈 자리가 쌓인다. 다 보면 [연결 끊기]

- 한도: AI 판독 IP당 하루 `VISION_PUBLIC_DAILY`(기본 20)회. 툴팁 없는 화면·같은 툴팁은 세지 않는다
- 개인정보: 공유 화면은 판독을 위해 OpenAI로 전송되고 저장하지 않는다. 읽은 매물의 가격·옵션만 익명 관측 기록으로 쌓인다(IP·이미지 없음)
- 잘 안 될 때: 검은 화면 → 창 모드 · 툴팁이 화면 밖으로 잘림 → 매물 위치를 바꿔서 · 숫자 오독 → 해상도 1366×768 이상

## 경매장 관측 기록 (`server/observations.py`)

- 화면에서 읽은 매물(가격·잠재·에디·스타포스·총 옵션)을 **지우지 않고** 쌓는다. 같은 매물·같은 가격은 하루 한 번
- 저장 위치: `DATABASE_URL`(Neon 무료 Postgres) — 없으면 SQLite. 공개 통계 `GET /api/market/stats`, 관리자 CSV `GET /api/market/export.csv`
- Postgres 시험: `docker run -d --name pgtest -e POSTGRES_PASSWORD=test -p 55432:5432 postgres:16-alpine` 후
  `TEST_DATABASE_URL=postgresql://postgres:test@127.0.0.1:55432/postgres uv run pytest tests/test_observation_pg.py`

## 운영 배포 (AWS Lightsail 서울, 2026-10-17~)

- 주소: https://www.maple-optimizer.com (가비아 DNS A 레코드 @·www → 52.79.34.11. 예전 sslip 주소는 www로 넘김 · 고정 IP 52.79.34.11, Ubuntu 24.04, 월 12달러·메모리 2GB)
- 처음 설치: 서버에 SSH로 들어가 `deploy/setup-vm.sh`를 받아 실행한다(Docker·compose, 80·443, 저장소, `.env` 틀).
  Lightsail Networking 탭의 방화벽에서 HTTPS(443)를 연다. 도메인이 없으면 `<IP를 -로 이은 것>.sslip.io`를 DOMAIN으로 쓴다.
- 배포: `.github/workflows/deploy.yml` — 테스트 → 이미지(`:latest`·`:<커밋>`) → `DEPLOY_ENABLED=true`일 때 SSH로 갱신.
  새 이미지가 healthy가 되지 않으면 이전 이미지(`.deployed-image`)로 되돌린다. 지금은 `DEPLOY_ENABLED=false`(수동 결정 대기)
- 감시: `.github/workflows/uptime.yml`이 30분마다 `/api/health` 확인 — 실패하면 GitHub가 메일을 보낸다
- 백업: 서버 cron이 매일 04:30 `deploy/backup.sh`로 Neon을 `~/backups`에 덤프(14일 보관, 배포 잡이 cron을 등록)
- 옛 데모 Render(`render.yaml`, https://maple-optimizer.onrender.com)는 2026-12-08 사용자가 일시 정지했다(Suspend, 다시 켤 수 있음) — 운영은 AWS Lightsail 하나

```bash
# VM에서 (Docker·compose 설치 후)
git clone <저장소> ~/maple-optimizer && cd ~/maple-optimizer
printf 'NEXON_API_KEY=...
' > .env
DOMAIN=<도메인> docker compose up -d --build     # 또는 CI 이미지: IMAGE=ghcr.io/<owner>/maple-optimizer:<커밋>
```

- `Dockerfile`: 웹 빌드 → Python 런타임(uv). amd64·arm64 둘 다. 키는 이미지에 넣지 않고 실행 시 `.env`로 넣는다.
- `docker-compose.yml`: `api`(FastAPI, 헬스체크) + `caddy`(자동 HTTPS·본문 8MB·보안 헤더, `deploy/Caddyfile`). 로그는 10MB×5개.
- `.github/workflows/deploy.yml`: 테스트 → arm64/amd64 이미지를 ghcr.io에 푸시 → (`DEPLOY_ENABLED=true`일 때) SSH로 VM 갱신.

## PC가 꺼져도 Claude가 작업하기 (`.github/workflows/claude.yml`)

- 이슈나 PR 댓글에 `@claude <할 일>` → 클라우드에서 작업하고 테스트 통과 시 main에 커밋·푸시(배포 워크플로가 이어서 돈다)
- Actions 탭 → `claude` → Run workflow → 지시문 입력(비우면 GOALS.md의 남은 자동 목표)
- 매일 09:00(KST) 남은 자동 목표가 있을 때만 이어서 진행한다. 없으면 Claude를 부르지 않는다
- 작업 규칙: `.github/claude-rules.md` (한국어, 테스트 통과 후 커밋, 비밀값·사람 몫 목표·자동 수집 금지)

## 테스트와 게이트

```powershell
powershell -ExecutionPolicy Bypass -File scripts/validate.ps1          # 회귀 스위트 (pytest + vitest)
```

- `tests/fixtures/`는 익명화한 실제 넥슨 응답이다(2026-10-02~03). 넥슨 약관상 수집 데이터는 30일 안에 갱신해야 하므로 서비스 데이터로 쓰지 않는다. 다시 받으려면 `.raw/`에 넣고 `uv run python tools/build_fixtures.py`.
- 세트 매핑 데이터 재생성: `uv run --group analysis python tools/derive_set_data.py`

## 데이터 출처와 한계

- 스타포스 확률: 공식 패치노트(2025-03-20, 2026-03-19) 기준. 비용 공식은 비공식(나무위키). 잠재 재설정 가격은 레전드리 200제 4,500만만 인게임 확인, 나머지는 나무위키 — `engine/data/*.json`의 `_verified` 참고.
- 넥슨 API에 경매장이 없다. 매물은 직접 입력하거나, 경매장 화면을 공유해 화면 분석으로 읽는다.
- 선택: [maple-auction-mcp](https://github.com/oyc0401/maple-auction-mcp)를 로컬에서 연결하면(`AUCTION_MCP_CMD`, 크롬 확장 + 웹 경매장 로그인)
  로드맵 다음 단계 조건으로 웹 경매장을 검색해(판매 중 호가·판매 완료 체결가) 관측 시세에 넣는다. 공식 API가 아니라 로그인한 브라우저로
  검색을 대신 하는 방식이라 계정 위험은 사용자 몫 — 읽기 도구만 쓰고, 갱신 한 번에 검색 15회 이하, 주기·대량 수집은 하지 않는다.
- 업그레이드 경로 비교(`/paths`): 구매(관측 매물 그대로, 세트 효과 변화 반영)·직작(매물가 + 메소 재설정 평균)·지금 템 큐브를 억당 실딜로 정렬.
- 데몬어벤져는 아직 "계산 제외"(API가 HP를 표시 상한으로만 준다).
- 추옵(환불) 확률표가 없어 직작 비용에 추옵은 포함하지 않는다.
