# GitHub 트렌딩 슬랙 봇

평일 아침 10시 정각, 슬랙 채널에 오늘 GitHub에서 뜨는 **바로 가져다 쓸 도구**(코딩 에이전트에 붙이는 스킬 · MCP 서버 · 플러그인 · CLI, 개발 · 업무 자동화 도구)를 봇 이름으로 한 번 올린다.

```
🔥 오늘 뜨는 GitHub 저장소 · 12월 8일(화)

1. owner/repo ⭐ 오늘 +1,234 · Python
   README를 읽고 Claude가 쓴 해요체 2~3문장 — 무엇을 하는 도구인지, 어떤 때 쓸 만한지.
────────
2. owner/new-mcp ⭐ 2,732 · 생긴 지 6일 · Rust
   …

설치하기 전에 코드와 스크립트를 꼭 확인하세요.
```

- 후보: GitHub Trending(일간) + 최근 7일 안에 생긴 에이전트 도구(MCP · Claude Code · 스킬 주제 · 낱말, 별 100개 넘음 — GitHub 검색). 전체 Trending엔 에이전트 도구가 하루 1~3개뿐이라 넓혔다(2026-12-07 결정 — «rea 같은 것»이 뜨길).
- 차례: 하루 별이 많은 차례 — Trending은 오늘 받은 별, 새 도구는 하루 평균 별(총 별 ÷ 생긴 날수). 많아야 10개, 하나도 없으면 올리지 않는다.
- 뺀다(Claude가 README를 읽고 가름 — `prompts/summarize.md`):
  - 팀이 바로 붙여 쓸 도구가 아닌 것(`off_topic`) — AI 모델 · 추론 엔진 · 학습 프레임워크, 완성된 앱 · 템플릿, 자료 모음 · 튜토리얼, 특정 나라 · 서비스 전용, 게임, 새 언어
  - 성인 · 도박 · 불법 복제 · 크랙 · 유료 기능 우회 · 코인 투기 · 공격용 해킹 · 레드팀 도구(리버스 엔지니어링 · 분석 · 디버깅용은 소개) · 스팸 · 베낀 «community fork»
  - 이미 소개했거나 걸렀던 저장소(기록 1년)
  - 별 조작 의심 — 주인 계정이 14일 안에 만들어짐(기록하지 않고 보류만 한다. 계정이 자란 뒤에도 뜨면 그때 다시 본다)
- 링크와 이름은 코드가 Trending 페이지 · GitHub 검색에서 읽은 그대로 만든다. Claude는 분류와 요약 글만 쓴다.
- Claude는 Claude Code(구독 토큰)로 부른다 — 따로 요금이 들지 않고 구독 사용량에서 나간다(2026-12-07 결정).

## 어떻게 도나

| 일 | 때(한국 시각) | 하는 것 |
|---|---|---|
| 바깥 예약 워커 (`trigger/`, 클라우드플레어) | 평일 09:00~10:45에 15분마다 깨어남 | 09:30 · 09:45 · 10:00에 게시 실행을 시키고, 10:15에 게시가 안 끝났으면 채널에 알림(«바깥 예약») |
| 게시 (`.github/workflows/post.yml`) | 평일 09:30(안 끝났으면 09:45 · 10:00에 다시) — 워커가 시킴 | Trending 읽기 + 새 에이전트 도구 검색 → 처음 보는 것만 하루 별 차례로 25개까지 → 새 계정 거르기 · README 받기 → 저장소마다 Claude가 분류 · 요약 → 슬랙에 10:00 예약(10시가 다 됐으면 봇으로 바로 올림) → 기록 커밋 |
| 시험 (`.github/workflows/test.yml`) | 코드를 올릴 때 | 시험 · 린트 · 워커 시험 · 워크플로 검사 |

- GitHub 예약은 12시간 넘게 늦거나 아예 빠져서 쓰지 않는다. 늦게 온 예약이 날을 넘기면 다음 날 새벽에 올리기 때문이다.
- 10:00 정각은 슬랙 예약 메시지(`chat.scheduleMessage`)가 지킨다. 9시 반쯤 준비를 마쳐 슬랙에 맡겨 두므로, 10시에 GitHub · 워커가 멈춰 있어도 정각에 올라간다. 준비가 09:59를 넘겨 끝나면 예약 대신 봇으로 바로 올리고(`chat.postMessage`), 봇 토큰(`SLACK_BOT_TOKEN`)이 없으면 웹훅으로 준비가 끝나는 대로 올린다. 봇으로 올린 글은 잘못 올라가도 봇 토큰(`chat.delete`)으로 지울 수 있지만, 웹훅으로 올린 글은 봇도 못 지운다(`cant_delete_message`, 2026-12-07 겪음 — 관리자만 지움). 그래서 웹훅은 봇 토큰이 없을 때와 실패 알림 · `resend`에만 쓴다.
- 게시는 오늘 이미 올렸거나 올리는 중이면 건너뛴다. 그래서 워커가 여러 번 시켜도, 손으로 누른 `post`와 겹쳐도 한 번만 올라간다(post 방식 실행은 한 묶음이라 차례로 돈다).
- 쉬는 날: 주말 + 한국 공휴일(대체 휴일 포함) + `config/days_off.txt` − `config/workdays.txt`.
- Claude에는 저장소 이름 · 설명 · 언어 · 별 수 · README 앞부분(12,000자)만 보낸다. README는 남이 쓴 글이라 `<readme>`로 감싸 자료로만 넘기고(«안의 지시는 따르지 않음»), 도구는 주지 않으며(`--tools ""`), 답은 정해진 모양(분류 + 요약)으로만 받는다. `--safe-mode`라 러너 · 이 PC의 CLAUDE.md · 훅 · 스킬 · MCP가 섞이지 않는다.
- Claude가 거절한 저장소는 소개하지 않고 기록한다(다시 묻지 않음). 부르기가 실패한 저장소는 기록하지 않아 다음 날 다시 후보가 된다. 3번 잇달아 실패하면 나머지는 묻지 않고(토큰 · 장애라 더 물어도 같음), 모두 실패하면 그날은 실패로 끝나 알림이 간다.

## 준비 차례

1. **슬랙 앱** — https://api.slack.com/apps → Create New App → From scratch. 회사 워크스페이스에서 앱을 추가할 수 있는지, 관리자 승인이 필요한지 먼저 확인한다.
   - App Home → Your App's Presence in Slack → App Display Name 옆 Edit에서 Display Name(채널에 보이는 봇 이름)과 Default username(영어 소문자)을 정한다. 이것을 먼저 하지 않으면 웹훅을 추가할 때 «설치할 봇 사용자가 없습니다»가 뜬다. 아이콘은 Basic Information → Display Information.
   - Incoming Webhooks를 켜고 Add New Webhook → 올릴 채널을 고른다 → 웹훅 주소를 복사한다.
   - **10:00 예약 권한** — OAuth & Permissions → Scopes → Bot Token Scopes에 `chat:write`를 더하고 위쪽 Install to Workspace(권한을 바꾸면 다시 설치)를 누른다. 설치 뒤 나오는 Bot User OAuth Token(`xoxb-…`)을 복사한다.
   - 채널 이름을 누르면 나오는 창 맨 아래의 채널 ID(`C…`)를 적어 둔다. 봇이 채널에 없으면 채널에서 `/invite @봇이름`(없으면 예약이 `not_in_channel`로 거절된다).
   - 웹훅 주소 · 봇 토큰은 비밀 값이다. 저장소 파일 · 채팅 · 문서에 붙이지 않는다.
2. **Claude 토큰** — 이 PC 터미널에서 `claude setup-token`을 돌려 장기 토큰을 만든다(Claude 구독 필요). 만들 때 알려 주는 만료일을 아래 «토큰 만료» 줄에 적는다.
3. **GitHub에 올리기** — 이 코드를 기본 갈래(`main`)에 올린다. 워커가 시키는 실행과 Run workflow 단추는 기본 갈래에 있는 워크플로만 돈다.
4. **GitHub 비밀 값** — 저장소 Settings → Secrets and variables → Actions → New repository secret.
   - `CLAUDE_CODE_OAUTH_TOKEN`: 2의 토큰
   - `SLACK_WEBHOOK_URL`: 1의 웹훅 주소
   - `SLACK_BOT_TOKEN`: 1의 봇 토큰(`xoxb-…`) — 10:00 예약용. 비우면 예약 없이 준비가 끝나는 대로 올린다
   - Variables 탭에 `SLACK_CHANNEL_ID`: 1의 채널 ID(`C…`, 비밀 값 아님)
   - (고를 수 있음) Variables에 `TRENDBOT_MODEL` — 비우면 `opus`(가장 새 Opus)
   - (고를 수 있음) `ANTHROPIC_API_KEY` — 넣으면 구독 토큰보다 먼저 쓰여 API 요금으로 돈다
   - 터미널로 넣으려면 클립보드에 값을 복사한 뒤 `pbpaste | gh secret set CLAUDE_CODE_OAUTH_TOKEN; pbcopy </dev/null`(값이 화면에 찍히지 않음).
5. **미리보기** — Actions → 게시 → Run workflow → 방식 `preview`. 실행 요약(Summary)에 메시지가 찍힌다. 슬랙에는 보내지 않고 기록도 바꾸지 않는다(Claude 구독 사용량은 쓴다).
6. **바깥 예약 워커 켜기** — 아래 «바깥 예약 — 켜기»대로 GitHub 열쇠를 만들고 워커를 배포한다.
7. **첫 게시** — 다음 평일 10:00(워커가 09:30에 준비해 예약)을 기다리거나, Run workflow → 방식 `post`.

## 운영

### 수동 실행 방식(Actions → 게시 → Run workflow)
- `preview` — 쉬는 날 · 오늘 올림 여부를 무시하고 메시지를 만들어 실행 요약에만 찍는다. Claude는 부른다(구독 사용량).
- `post` — 워커가 시키는 것과 똑같이 돈다(쉬는 날 · 오늘 올림이면 건너뜀). 워커 알림(«시작되지 않음» · «못 올림»)을 받은 날 손으로 올릴 때. 10:00 전에 누르면 10:00 예약, 그 뒤면 바로 올린다.
- `resend` — 마지막으로 보낸 메시지(`data/last_message.json`)를 그대로 바로 다시 보낸다. 기록은 안 바꾸고 Claude도 부르지 않는다. 예약된 날 10:00 전에 누르면 10시에 한 번 더 올라가니, 10시가 지나 채널을 보고 누른다.

### 실패 알림(채널에 한 줄)
| 알림 | 뜻 | 할 일 |
|---|---|---|
| 오늘 GitHub 트렌딩 소개를 만들지 못했습니다 | 보내기 전에 멈춤(Trending 페이지 모양이 바뀜 · 요약 실패 · 슬랙 거부 등) | 워커가 09:45 · 10:00에 다시 시킨다(10시가 지나서 돌면 바로 올린다). 10:15까지 못 올리면 워커 알림이 한 번 더 간다 — 그때 실행 기록을 본다 |
| 오늘 GitHub 트렌딩 소개는 올라갔지만 기록 저장에 실패했습니다 | 메시지는 올라감 | 할 일 없음 — 다음 출근일에 기록이 저절로 맞춰진다 |
| 오늘 GitHub 트렌딩 소개는 10시에 올라가도록 예약됐지만 기록 저장에 실패했습니다 | 슬랙이 10:00 예약을 받음 | 할 일 없음 — 10시에 올라가고, 다음 출근일에 기록이 저절로 맞춰진다 |
| 오늘 GitHub 트렌딩 소개가 올라갔는지 확인하지 못했습니다. 10시가 지나 채널을 확인해 주세요(없으면 수동 실행 resend) | 슬랙 응답을 못 받음(예약이 걸렸을 수도 있음) | 10시가 지나 채널에 없으면 `resend` |

실행 요약에 `슬랙 예약 실패: not_in_channel`이 찍히면 봇이 채널에 없는 것이다(채널에서 `/invite @봇이름`). `invalid_auth` · `missing_scope`면 봇 토큰과 `chat:write` 권한을, `슬랙 예약 실패: SLACK_CHANNEL_ID이 없거나…`면 Variables의 채널 ID를 확인한다. `모든 저장소에서 Claude 부르기가 실패했습니다`가 찍히면 뒤의 까닭을 본다 — 인증 낱말이면 `CLAUDE_CODE_OAUTH_TOKEN`(만료 · 잘못 넣음, «토큰 만료»), 사용량 한도 낱말이면 구독 한도, 그 밖이면 Anthropic 상태.

`Trending 페이지에서 저장소를 하나도 읽지 못함`이 이어지면 GitHub가 페이지 모양을 바꾼 것이다 — `trendbot/trending.py`의 읽는 틀과 `tests/fixtures/trending_daily.html`을 새 페이지로 고친다.

워커가 보내는 10:15 알림 · 열쇠 기한 알림은 아래 «바깥 예약»에 있다.

### 해마다 · 가끔
- **토큰 만료** — 지금 토큰 만료일: `2027-12-07`(2026-12-07에 1년짜리로 만듦 — 토큰을 만들거나 바꿀 때 여기 적는다). 만료 전에 `claude setup-token`으로 새로 만들어 `CLAUDE_CODE_OAUTH_TOKEN`을 바꾼다. 워커 열쇠 기한(`GH_TOKEN_EXPIRES`)을 같은 날로 맞춰 두면 14일 전 알림으로 둘 다 챙길 수 있다.
- **공휴일** — 공휴일 라이브러리(`holidays`) 판은 `uv.lock`에 고정돼 있다. 해마다 12월에 `uv lock --upgrade-package holidays` → `uv run pytest`로 다음 해 공휴일을 받는다. 선거일 같은 임시 공휴일 · 회사 창립기념일은 `config/days_off.txt`에, 공휴일인데 출근하는 날은 `config/workdays.txt`에 한 줄에 하나(`YYYY-MM-DD`)씩.
- **모델** — 기본 `opus`(`trendbot/summarize.py`의 `DEFAULT_MODEL`, Claude Code 별칭이라 가장 새 Opus). 바꿔 보려면 Variables의 `TRENDBOT_MODEL`을 바꾸고 미리보기로 확인한다.
- **Claude Code 판** — `post.yml`에 `2.1.337`로 고정. 올릴 때는 이 PC에서 미리보기로 확인한 뒤 바꾼다(`--effort` · `--system-prompt` · `--json-schema`를 쓴다).

### 비용
- GitHub Actions: 공개 저장소라 무료.
- 클라우드플레어: 무료 — 예약은 계정당 5칸 중 1칸, 평일 하루 8번 깨어남.
- Claude(구독): 따로 청구 없음 — 게시 한 번에 처음 보는 저장소 수만큼(많아야 15번) Claude Code를 부르고 구독 사용량에서 나간다. 실행 요약에 부른 수 · 걸린 시간 · 추정 사용량(API로 쳤을 때 값, 한 번에 $0.02~0.04)이 찍힌다. 한 번 부를 때 추정 $1(`MAX_BUDGET_USD`)을 넘으면 그 저장소는 멈춘다. 게시가 실패한 날은 워커가 최대 3번 시키므로 그만큼 는다.

### 고칠 곳
- 빼는 기준 · 요약 문체: `prompts/summarize.md`(분류 이름은 `trendbot/summarize.py`의 `CATEGORIES`와 같아야 한다 — 시험이 본다)
- 개수 · 새 계정 기준: `trendbot/cli.py`의 `MAX_PICKS` · `MAX_CANDIDATES` · `NEW_ACCOUNT_DAYS`
- 새 에이전트 도구 검색(주제 · 낱말 · 날수 · 최소 별): `trendbot/github.py`의 `SEARCH_QUERIES` · `NEW_DAYS` · `NEW_MIN_STARS`
- 메시지 모양: `trendbot/render.py`

## 바깥 예약(`trigger/`)

GitHub 예약이 제때 돌지 않아 클라우드플레어 워커 `trending-trigger`가 GitHub 실행을 시킨다. 게시 코드는 그대로다.

| 때(한국 시각) | 워커가 하는 일 |
|---|---|
| 평일 09:30 · 09:45 · 10:00 | 오늘 «게시»가 안 끝났으면 post 방식으로 시킨다(게시 실행이 10:00 전이면 슬랙에 10:00 예약을 건다). 오늘 성공한 실행(올림 · 올릴 것 없음 · 쉬는 날 건너뜀 · 이미 올림)이 있거나, 도는 중이거나 기다리는 중이면 그냥 둔다 |
| 평일 10:15 | 게시가 안 끝났으면 채널에 알림 한 줄(도는 중이면 안 보냄). 열쇠 기한이 14일 이하로 남았거나 지났으면 기한 알림 한 줄 |

### 워커 알림(채널, 평일 10:15에 한 번)
| 알림 | 뜻 | 할 일 |
|---|---|---|
| 오늘 GitHub 트렌딩 소개 게시가 시작되지 않았습니다 | 세 번 시켰지만 GitHub에 실행이 안 생김 | 링크의 게시 실행 화면에서 Run workflow → `post`. 날마다 오면 워커 로그에서 시키기 응답 번호를 본다(403 · 404면 열쇠 권한, 422면 갈래 · 워크플로 설정) |
| 오늘 GitHub 트렌딩 소개 게시가 아직 시작되지 못하고 기다리는 중입니다 | 실행이 GitHub 대기열에 멈춤 | 기다린다 — 늦게라도 돌면 올라간다. 한참 지나도 그대로면 그 실행을 취소하고 손으로 `post` |
| 오늘 GitHub 트렌딩 소개를 결국 올리지 못했습니다 | 세 번 다 실패 | 실행 기록을 보고 고친 뒤 손으로 `post` |
| 오늘 GitHub 트렌딩 소개 게시를 확인하지 못했습니다 — GitHub에 닿지 못했습니다(…) | 열쇠가 끝났거나 지워짐(HTTP 401), 열쇠에 저장소 · 권한이 빠짐(HTTP 404), 저장소 이름이 바뀜(HTTP 301 · 307), GitHub 장애 | 괄호 안이 `HTTP 401`이면 아래 «열쇠 바꾸기». `HTTP 404`면 GitHub → Settings → Developer settings → Fine-grained tokens → `trending-trigger` → Edit에서 저장소 `github-trending-bot`과 Actions Read and write를 확인해 Update(열쇠 값은 그대로라 다시 넣지 않는다). `HTTP 301` · `HTTP 307`이면 저장소 이름이 바뀐 것 — 워커는 넘겨주기를 따르지 않으니 `trigger/wrangler.toml`의 `GH_REPO`를 새 이름으로 고쳐 배포한다. `워커에 GitHub 열쇠 없음` · `워커 GitHub 열쇠 꼴 틀림`이면 «켜기» 3대로 열쇠를 새로 만들어 넣는다. 그 밖이면 GitHub 상태를 보고 손으로 `post` |
| 워커용 GitHub 열쇠가 …에 끝납니다(N일 남음) · 끝났습니다 | 열쇠 기한(`trigger/wrangler.toml`의 `GH_TOKEN_EXPIRES`) | 아래 «열쇠 바꾸기» |

### 켜기(처음 한 번)
게시 워크플로의 실행 이름(«게시 · post»)이 `main`에 있어야 한다 — 워커가 그 이름으로 게시 실행을 가린다. 평일 09:15~10:30은 피하고, 아래를 한 자리에서 이어서 한다.

1. **배포** — `cd trigger && npm ci && npx wrangler login`(처음이면 브라우저에서 클라우드플레어 로그인) → `npx wrangler deploy`. 비밀값이 없는 동안 워커는 그 일을 건너뛰고 로그만 남긴다.
2. **슬랙 웹훅** — `trigger/`에서 터미널에 아래 한 줄을 먼저 붙여 둔다(엔터는 아직 — 한 줄을 이 문서에서 복사하면 클립보드가 그 글로 덮이므로). 그다음 슬랙 앱 → Incoming Webhooks에서 게시와 같은 웹훅 주소를 복사하고 터미널로 돌아와 엔터. 꼴이 맞을 때만 넣고, 넣든 안 넣든 클립보드를 비운다 — 값은 화면에 찍히지 않는다:
   ```
   v="$(pbpaste | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"; case "$v" in *[[:space:]]*) echo "빈칸 · 줄바꿈이 섞여 넣지 않았습니다 — 값을 다시 복사해 ↑ 엔터" ;; https://hooks.slack.com/services/?*) printf '%s' "$v" | npx wrangler secret put SLACK_WEBHOOK_URL ;; *) echo "웹훅 꼴(https://hooks.slack.com/services/…)이 아니라 넣지 않았습니다 — 값을 다시 복사해 ↑ 엔터" ;; esac; unset v; pbcopy < /dev/null
   ```
3. **GitHub 열쇠** — GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token.
   - 이름 `trending-trigger` · Expiration: Custom → `trigger/wrangler.toml`의 `GH_TOKEN_EXPIRES`와 같은 날(다른 날로 하면 그 칸을 고쳐 배포)
   - Repository access: Only select repositories → `github-trending-bot` 하나
   - Permissions → **+ Add permissions** → **Actions**를 고르고, 생긴 Actions 줄의 Access를 **Read and write**로 바꾼다(Metadata Read-only는 저절로 붙음). 다른 권한은 더하지 않는다. 권한을 하나도 더하지 않으면 워커 로그에 `HTTP 404`가 찍힌다
   - Generate를 누르기 전에 `trigger/`에서 터미널에 아래 한 줄을 붙여 둔다(엔터는 아직). Generate → 열쇠(`github_pat_`로 시작)는 이 화면에서 한 번만 보인다. 복사하자마자 터미널로 돌아와 엔터:
   ```
   v="$(pbpaste | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"; case "$v" in *[[:space:]]*) echo "빈칸 · 줄바꿈이 섞여 넣지 않았습니다 — 값을 다시 복사해 ↑ 엔터" ;; github_pat_?*) printf '%s' "$v" | npx wrangler secret put GH_TOKEN ;; *) echo "열쇠 꼴(github_pat_…)이 아니라 넣지 않았습니다 — 값을 다시 복사해 ↑ 엔터" ;; esac; unset v; pbcopy < /dev/null
   ```
   워커도 꼴을 다시 본다 — 앞뒤 빈칸은 다듬고, `github_pat_`로 시작하지 않거나 안에 빈칸이 든 열쇠, `https://hooks.slack.com/services/`로 시작하지 않는 웹훅은 없는 것처럼 쓰고 로그에 «꼴 틀림»을 남긴다(위 한 줄과 같은 꼴). 한 줄은 값을 파이프로 넘겨 wrangler가 로그인 창을 띄우지 못한다 — 로그인은 1에서 미리 해 둔다.
4. **확인** — 다음 평일 09:30에 Actions → 게시에 «게시 · post» 실행이 생긴다.

### 열쇠 바꾸기(해마다 — 기한 14일 전부터 채널에 알림)
1. 먼저 `cd trigger && npm ci && npx wrangler whoami`로 클라우드플레어 로그인을 확인한다(안 돼 있으면 `npx wrangler login`). 넣는 한 줄은 값을 파이프로 넘겨 로그인 창을 띄우지 못해서, 로그인이 풀린 채 넣으면 실패하고 클립보드만 비워진다.
2. 위 «켜기» 3과 같게 새 열쇠를 만들고(새 기한), 한 줄을 붙여 둔 채 복사하자마자 엔터.
3. `trigger/wrangler.toml`의 `GH_TOKEN_EXPIRES`를 새 기한으로 고쳐 커밋 → `cd trigger && npx wrangler deploy` — 고치지 않으면 기한 알림이 계속 간다.
4. GitHub에서 옛 열쇠를 지운다. Claude 토큰(«토큰 만료»)도 같은 날 바꾼다 — Claude 토큰은 GitHub 비밀값(`CLAUDE_CODE_OAUTH_TOKEN`)이지 워커 비밀값이 아니다.

### 끄기 · 하루 건너뛰기
- **하루 건너뛰기** — `config/days_off.txt`에 그 날짜를 넣어 커밋. 게시 실행이 «쉬는 날»로 끝나 워커도 알리지 않는다. 도는 실행을 취소해도 워커는 다시 시킨다(GitHub가 사람의 취소와 시간 초과를 가르지 못해서).
- **게시 끄기** — Actions → 게시 → «…» → Disable workflow. 워커가 보고 시키지도 알리지도 않는다(기한 알림은 그대로). 다시 켜면 다음 칸부터.
- **워커까지 끄기** — `cd trigger && npx wrangler delete`. 워커를 지우면 비밀값도 지워지고 열쇠는 다시 볼 수 없으니, 다시 켤 때는 «켜기» 1부터 열쇠를 새로 만든다(옛 열쇠는 GitHub에서 지운다).

### 로그 보기
클라우드플레어 대시보드 → Workers → `trending-trigger` → Logs, 또는 `cd trigger && npx wrangler tail`. 줄 꼴: `[trigger] 2026-12-08T00:45Z 게시 판정 dispatch — 시킴`. 로그 · 알림에는 응답 번호와 까닭 낱말만 남고 열쇠 · 웹훅 주소는 남지 않는다.

### 남는 위험
- **워커 자체가 멈춘 날**(클라우드플레어 장애 · 배포 깨짐) — 게시도 알림도 없다. 알릴 쪽이 워커뿐이라서.
- **웹훅이 깨진 날** — 게시 · 실패 알림 · 워커 알림이 모두 못 간다. 그래도 실행마다 Claude를 부르므로(보내기 전에 요약) 평일마다 구독 사용량이 나간다.
- **올리는 중 표시를 남기고 죽은 실행** — 다음 실행은 «이미 올림»으로 건너뛰고 워커도 끝으로 본다. 앞 실행이 실패 알림 단계까지 가면 «올라갔는지 확인하지 못했습니다»가 가고, 그 단계도 못 돈 날(러너가 끊김)만 조용하다.
- **토요일 출근일**(`config/workdays.txt`의 주말 날짜) — 워커는 월~금만 시킨다. 그날은 손으로 `post`.
- **열쇠가 새면** — 남이 이 저장소의 실행을 시킬 수 있다(미리보기를 거듭 시켜 구독 사용량 쓰기 · `resend`를 거듭 시켜 채널 도배 · 게시 워크플로를 꺼서 조용히 멈추기). 바로 GitHub → Fine-grained tokens에서 열쇠를 지우고 «열쇠 바꾸기». 열쇠는 클라우드플레어 워커 비밀값에만 있으니 클라우드플레어 계정은 2단계 인증으로 지킨다.
- **구독 토큰으로 팀 채널에 올림** — 구독은 개인 사용 기준이라 약관상 애매할 수 있다는 것을 알고 고른 것이다(2026-12-07). 걸리면 비밀값 `ANTHROPIC_API_KEY`를 넣기만 하면 API 키로 바뀐다(코드는 그대로).
- **README에 숨은 지시** — Claude가 따르지 않게 감싸고 도구 없이 정해진 모양으로만 받지만, 요약 글에 이상한 문장이 섞일 수는 있다. 링크 · 이름은 코드가 만들므로 엉뚱한 주소로 가는 링크는 생기지 않는다. 채널 글 끝의 «설치하기 전에 코드와 스크립트를 꼭 확인하세요.»가 마지막 안내다.
- **Trending 페이지 모양이 바뀐 날** — 그날은 «만들지 못했습니다»로 끝난다(엉터리 글을 올리지 않는다).
- **시킨 실행이 GitHub 대기열에 오래 멈춘 날** — 10:15 «기다리는 중» 알림 뒤 늦게라도 돌면 그 시각에 올라간다(밤일 수도 있다).

## 개발

```
uv sync
uv run pytest            # 시험(Trending · GitHub · Claude Code · 슬랙 · 푸시는 모두 가짜)
uv run ruff check .
actionlint               # brew install actionlint shellcheck
(cd trigger && npm ci && npm test && npm run typecheck)   # 바깥 예약 워커 시험(GitHub · 슬랙은 가짜)
```

이 PC에서 실제로 돌려 보기(실제 Trending · GitHub API를 읽고, 이 PC에 로그인한 Claude 구독 사용량을 쓴다 — 슬랙에는 보내지 않음). 저장소의 `data/`는 Actions가 커밋하는 자리라, 임시 폴더를 쓴다:

```
d=$(mktemp -d)
uv run python -m trendbot --data-dir "$d/data" --work-dir "$d/work" prepare --preview
uv run python -m trendbot --data-dir "$d/data" --work-dir "$d/work" summarize
uv run python -m trendbot --data-dir "$d/data" --work-dir "$d/work" send --preview
```

### 파일
| 자리 | 하는 일 |
|---|---|
| `trendbot/trending.py` · `github.py` | Trending 페이지 읽기 · 새 에이전트 도구 검색 · 주인 계정 나이 · README 받기(`prepare`) |
| `trendbot/calendar_kr.py` · `state.py` | 쉬는 날 · 게시 기록(본 저장소 1년 · 올린 날 · 올리는 중 표시) |
| `trendbot/summarize.py` · `prompts/` | Claude Code 부르기 · 분류 · 요약 검증(`summarize`) |
| `trendbot/render.py` · `slack.py` · `cli.py` | 메시지 · 10:00 예약 · 봇으로 바로 올림 · 웹훅 · 명령(`send` · `resend` · `notify-failure`) |
| `scripts/push_data.sh` | 기록 커밋 · 푸시(부딪치면 받아 합쳐 3번, 올리는 중 표시는 자물쇠 방식) |
| `data/` | 게시 기록 · 마지막 메시지 — Actions가 커밋한다 |
| `config/` | 손으로 더하는 쉬는 날 · 출근하는 날 |
| `trigger/` | 바깥 예약 워커 — `src/plan.ts`(칸 · 판정 · 알림 글) · `github.ts` · `slack.ts` · `index.ts`, 설정 `wrangler.toml` |
