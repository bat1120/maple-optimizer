# 인수인계 (2026-11-11 갱신, 2026-12-03 보안·한도 보충) — 클라우드 세션에서 이어서 작업할 때 먼저 읽기

## 지금 상태
- 운영: https://www.maple-optimizer.com (2026-12-02 가비아 도메인, 예전 https://52-79-34-11.sslip.io 는 www로 넘김 · AWS Lightsail 서울, docker compose api+caddy). 자동 배포는 `DEPLOY_ENABLED=true`(2026-11-11 사용자 결정) — main에 push하면 테스트·스모크·이미지 뒤 바로 운영 갱신
- 2026-11-11 배포(77b951c): 관측 기록 리뷰 반영(시작 시 칸·색인이 있으면 ALTER 안 함, 잠금 대기 초과면 SQLite로 갈라지지 않고 시작 실패,
  seen_at 색인, 시세 10초 캐시, 다른 월드 매물 분리), 서버가 끊은 연결이면 오류 종류와 상관없이 재연결(운영 '놀다 첫 요청 500' 해결 —
  배포 뒤 재현 200 확인), 이미지 빌드 멈춤 수정(웹 단계는 $BUILDPLATFORM, 이미지 잡 30분 제한)
- 옛 데모 https://maple-optimizer.onrender.com 은 2026-12-08 일시 정지(사용자, Render 대시보드 Suspend) — 운영은 AWS Lightsail 하나
- AI 상담은 모두에게 공개(일반 IP당 하루 5번), 화면 분석도 공개(하루 20회). 추적은 Langfuse
- 2026-10-17 점검 후속: 1차(보안·비용 상한)·2차(목표 로드맵 재측정·크확 기준·기준 고지)·3차(롤백·감시·백업)·4차(사용성·문서)
- 마지막 전체 검증(2026-11-05, 브랜치 병합 후): pytest 617 통과 · 3 skipped(Postgres 시험은 TEST_DATABASE_URL 없을 때 건너뜀), 웹 163 통과·빌드 성공
- 지금 시세(경로 비교·로드맵·AI 상담)는 관측 기록 DB의 최근 30일(`rows`)에서 읽는다. 출처 '공개화면'은 기록만 하고 시세에서 뺀다 — 2026-10-17 이전 공개 판독은 출처가 '화면'이라 30일이 지나야 빠진다

## 최근에 만든 것 (2026-10-07)
| 영역 | 내용 | 주요 파일 |
|---|---|---|
| UI | 디자인 토큰·아이콘·패널 사용 방법·첫 방문 안내·뼈대/빈/오류 상태 | `web/src/styles.css`, `web/src/ui/` |
| 환산 연동 정리 | 2026-10-13 MapleScouter 운영자가 연동은 어렵다고 답함 → 북마크(`#/scouter`)·크롬 확장(`extension/`)·'진짜 배율 보기' 삭제. 남은 건 사람이 읽는 [변화량 복사](매물 줄·목표 배율 로드맵) | `web/src/scouter.js` |
| 구매 불가 템 | 제네시스·데스티니, 아스트라 보조, 미트라 엠블렘, 엔버·카이저·제논 보조무기 | `engine/market/recommend.py` |
| 보조무기 종류 | 툴팁 장비분류 ↔ 지금 보조무기 종류(API) 맞춰 보기 | `engine/market/secondary.py` |
| 스타포스 경로 | 성별 스탯 표(실측 검산), 기대 비용·흔적 복구·평균 파괴·스페어 | `engine/enhance/starforce_stats.py`, `engine/enhance/starforce.py` |
| 강화 이벤트 | 썬데이 스타포스(개별)·파괴 방지·미라클 타임·부위별 스페어·불꽃 값 | `engine/market/events.py` |
| HEXA | HEXA 스탯(초기화 기대값)·HEXA 코어(다음 1레벨, 연무장 딜 지분) | `engine/stats/hexa.py`, `engine/market/hexa_paths.py`, `engine/market/hexa_core_paths.py` |
| 지금 시세 = DB 30일 | 경로 비교·로드맵·AI 상담·관리자 목록·경매장 검색 갱신이 관측 기록(Neon)의 최근 30일을 읽는다(같은 매물·가격은 한 번) — Render 재시작해도 남음. 보조무기 판정 칸 equip_type·job_groups 추가(기존 표에 자동으로 칸 더함). 읽기도 트랜잭션을 닫는다(Postgres 잠금 대기 방지) | `server/observations.py`, `server/app.py` |
| 경로 비교 | 구매·직작·큐브·스타포스·추옵·HEXA·심볼을 억당으로, 종류별 상위 묶음 | `engine/market/paths.py`, `web/src/PathsPanel.jsx` |

## 2026-12-03 보안 점검 반영(운영 중)
- 관리자 로그인: 실패만 센다. IP별 한도 + 전체 한도, 단 한 번이라도 성공한 IP(30일)는 전체 한도에 막히지 않는다 — 남이 실패를 쌓아 관리자를 잠그지 못하게
- 넥슨 키 하루 호출 상한 `NEXON_DAILY_LIMIT`(기본 1000, KST 자정 초기화): 기준값·전투력 찾기 같은 백그라운드 호출은 그 60%까지만 —
  나머지는 사람이 하는 조회 몫(`nexon/client.py` `DailyBudget`). 캐시에 없는 새 캐릭터 조회는 IP당 하루 30명
- 웹: 캐릭터·계산기·관리자 화면은 들어갈 때 코드를 받는다(홈 첫 JS 355KB → 170KB)

## 다음 할 일 후보 (사용자와 정해서 진행)
- (2026-10-11 끝남: 썬데이 이벤트 개별 선택, 부위별 스페어, 화면 분석 한도 DB, 테스트 템 제거, HEXA 3rd·강화 코어, 추옵 경로)
- HEXA 강화 코어: 최종 데미지가 아닌 줄(예: 맹약 실체화 중 데미지)은 `unvalued`로만 남음 — 화면 표시 없음, 버프 유지율 출처 필요(2026-12-04 웹 조사: 공식·검증 출처 못 찾음).
  6차 오버로드가 체인 커맨드 강화를 받는지 미확인(2026-12-04 웹 조사: 공식 출처 없음). 3rd 스킬 목록 `engine/data/hexa_core_kind.json`은 공지 바뀌면 손으로 갱신
- 0성 템 스타포스(2026-12-04): 0성 방어구·장신구도 경로·계획에 들어간다. 스탯 칸은 실측 규칙(`nexon/convert.py` `_sf_stat_keys`:
  직업 장비 1~15성 = 직업군 두 스탯, 16성부터 = 기본·주문서 스탯 / 공용 장비 = 네 스탯) — 픽스처 432개 되돌림 검산(`tests/test_starforce_zero.py`).
  0성 무기·반지·업그레이드 칸 없는 템은 제외. 계획(예산 로드맵)의 스타포스 후보는 17성 아래면 17성까지 여러 성을 한 번에 가는 목표도 견준다.
  남은 것: 잠재가 없는 템(잠재 부여 → 큐브)은 아직 경로가 없다
- 추옵: 보스 장비로 출처 확인된 템만(에테르넬·도전자·일반·데스티니 무기 빠짐), 제네시스 2차 해방 전 재설정 불가 미반영,
  불꽃 가격은 사용자 입력
- 보스 목록·포스 보정(2026-10-11, `engine/data/bosses.json`·`engine/stats/force.py`): 보스 id(`boss=`)로 방어율·요구 포스, 포스는 넥슨 stat '아케인포스'·'어센틱포스'.
  11레벨 지역 보스 데미지 +20%: 2026-12-04 반영 — 데미지% 합에 더한다(나무위키 '메이플스토리/스탯' 2.4절), `force.region_damage`.
  칭호 포스의 장비 프리셋별 차이: 2026-12-04 반영(`snap.title_force`, 만료 칭호 0, 2·3번 비면 1번).
  남은 것: 발드릭스(요구 AUT 700/700/830, 나무 방어율 칸 비어 있음 — 목록에 없음), 어센틱 격차표 행 사이 값(바로 아래 행으로 봄)
- AI 상담: 캐릭터 화면 맨 위에 모두에게(2026-10-17 공개). 일반 사용자는 IP당 하루 AGENT_PUBLIC_DAILY(기본 5)번,
  refresh_market 없음. 하루 토큰 한도(AGENT_DAILY_TOKEN_BUDGET, 기본 20만): 일반 사용자는 그 80%(PUBLIC_TOKEN_SHARE)에서 멈추고
  나머지 20%는 관리자 몫이다(2026-12-03, `server/app.py` `_ai_budget_left` — 화면 분석 allow_ai도 같은 판정).
  AI가 request_auction_screen을 부르면 채팅 안 [화면 연결] → [매물 N개 AI에게 보내기]
- AI 추적(2026-10-17, `agent/tracing.py`): LANGFUSE_PUBLIC_KEY·LANGFUSE_SECRET_KEY(·LANGFUSE_BASE_URL)가 있으면 Langfuse로
  대화(agent)·모델 호출(generation)·도구(tool)를 보낸다. user_id는 'admin' 또는 날짜별 해시. 키가 없으면 아무것도 안 한다
- (2026-10-13 끝남: MapleScouter 자동 채우기 삭제 — 운영자 연동 불가 답변)
- 목표 실딜 로드맵(2026-12-04 사용자 결정: 우리 계산값으로): 지금 보스 실딜 = 100, 목표는 `target_gain`(+%). MapleScouter 배율 입력칸·패널 보스 칸 삭제 — 보스는 페이지 위쪽 보스. API는 `current_ratio`를 무시한다

## 클라우드에서 못 하는 것 (이 PC에서 해야 함)
- 넥슨 API가 필요한 일: 실제 캐릭터 조회, `tools/collect_skill_shares.py`(직업별 딜 지분 수집 — 지금은 레테만 있음),
  픽스처 갱신. `.env`가 없고 키를 클라우드에 넣지 않는다
- 브라우저 확인(경매장 화면 공유)
- 코드 수정과 테스트(`uv run pytest -q --ignore=tests/goals`, `npm --prefix web test`)는 클라우드에서 된다

## 주의
- 숫자는 측정·출처값만. 표를 옮기면 실측(픽스처의 넥슨 API 값)으로 검산하는 테스트를 같이 쓴다
