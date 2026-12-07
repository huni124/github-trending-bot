// 판정 순수 함수 — 시각 · GitHub 실행 목록 · 열쇠 기한을 받아 할 일과 알림 글을 고른다.
// 바깥 호출 · 비밀값은 여기서 다루지 않는다(index.ts · github.ts · slack.ts).

export type Job = 'ensurePost' | 'alertCheck';
export type Decision = 'dispatch' | 'wait' | 'done';

/** GitHub «List workflow runs» 응답의 실행 하나 중 쓰는 칸만 */
export interface Run {
  event?: string;
  display_title?: string;
  status?: string;
  conclusion?: string | null;
  created_at?: string;
  html_url?: string;
}

export type AlertInput = { kind: 'runs'; runs: Run[] } | { kind: 'error'; reason: string };

const KST_OFFSET_MS = 9 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

/** 예약된 시각(UTC ms)의 KST 시계 — getUTC*로 읽는다 */
function kstClock(ms: number): Date {
  return new Date(ms + KST_OFFSET_MS);
}

/**
 * 예약된 시각 → 그 칸에 할 일. 게시는 KST 평일 09:30 · 09:45 · 10:00, 알림은 10:15.
 * 게시 실행은 10:00 전이면 슬랙에 10:00 예약을 걸고, 10시가 다 됐으면 바로 올린다
 * (세 봇 게시를 평일 10:00 정각으로 통일 — 2026-12-07 사용자 결정).
 */
export function slotJobs(scheduledMs: number): Job[] {
  const utc = new Date(scheduledMs);
  const h = utc.getUTCHours();
  const m = utc.getUTCMinutes();
  const weekday = kstClock(scheduledMs).getUTCDay(); // 0 = 일요일
  const isWeekday = weekday >= 1 && weekday <= 5;
  const jobs: Job[] = [];
  if (isWeekday && ((h === 0 && (m === 30 || m === 45)) || (h === 1 && m === 0))) jobs.push('ensurePost');
  if (isWeekday && h === 1 && m === 15) jobs.push('alertCheck');
  return jobs;
}

/** 예약된 시각의 KST 날짜 «YYYY-MM-DD» */
export function kstToday(scheduledMs: number): string {
  return kstClock(scheduledMs).toISOString().slice(0, 10);
}

/** 그날 KST 0시의 UTC 시각 — 밀리초 없는 «YYYY-MM-DDTHH:MM:SSZ» */
export function kstDayStartUtc(scheduledMs: number): string {
  const startMs = Date.parse(`${kstToday(scheduledMs)}T00:00:00Z`) - KST_OFFSET_MS;
  return new Date(startMs).toISOString().replace(/\.\d{3}Z$/, 'Z');
}

/** 게시(post 방식) 실행인가 — 예약 실행은 늘 post, 수동은 실행 이름 «게시 · post»로 가린다 */
function isPostRun(run: Run): boolean {
  if (run.event === 'schedule') return true;
  return typeof run.display_title === 'string' && run.display_title.trimEnd().endsWith('· post');
}

function createdMs(run: Run): number {
  return typeof run.created_at === 'string' ? Date.parse(run.created_at) : Number.NaN;
}

/** 오늘(dayStartIso 뒤) 만들어진 게시 실행만 — 묻는 값이 무시돼도 어제 실행을 세지 않게 받은 뒤 다시 거른다 */
export function todayPostRuns(runs: Run[], dayStartIso: string): Run[] {
  const start = Date.parse(dayStartIso);
  return runs.filter((r) => isPostRun(r) && createdMs(r) >= start);
}

type State = 'waiting' | 'running' | 'success' | 'failed';

const WAITING = new Set(['requested', 'queued', 'pending', 'waiting']);

function stateOf(run: Run): State {
  if (typeof run.status === 'string' && WAITING.has(run.status)) return 'waiting';
  if (run.status === 'in_progress') return 'running';
  if (run.status === 'completed') return run.conclusion === 'success' ? 'success' : 'failed';
  return 'failed'; // 모르는 status · status 없음은 실패로 친다 — 다시 시켜도 게시 쪽이 두 번 올리지 않는다
}

function latest(runs: Run[]): Run | null {
  let best: Run | null = null;
  for (const r of runs) if (best === null || createdMs(r) > createdMs(best)) best = r;
  return best;
}

/** 오늘 게시 실행 → 한 가지 판정. 게시 판정과 10:15 알림이 같은 것을 본다 */
type Picked =
  | { kind: 'done' } // success가 하나라도 있음(올림 · 쉬는 날 · 이미 올림)
  | { kind: 'running' } // 도는 실행이 하나라도 있음 — 끝나서 실패하면 게시 쪽이 알린다
  | { kind: 'none' } // 실행 없음
  | { kind: 'waiting'; run: Run } // 가장 늦은 실행이 기다리는 중
  | { kind: 'failed'; run: Run }; // 가장 늦은 실행이 실패(모르는 status 포함)

function pick(todayRuns: Run[]): Picked {
  const states = todayRuns.map(stateOf);
  if (states.includes('success')) return { kind: 'done' };
  if (states.includes('running')) return { kind: 'running' };
  const last = latest(todayRuns);
  if (last === null) return { kind: 'none' };
  return stateOf(last) === 'waiting' ? { kind: 'waiting', run: last } : { kind: 'failed', run: last };
}

/** 오늘 게시 실행 → 시킬지 */
export function postDecision(todayRuns: Run[]): Decision {
  const p = pick(todayRuns);
  if (p.kind === 'done') return 'done';
  if (p.kind === 'running' || p.kind === 'waiting') return 'wait';
  return 'dispatch';
}

function pageUrl(repo: string): string {
  return `https://github.com/${repo}/actions/workflows/post.yml`;
}

/** 슬랙 링크에 넣어도 되는 실행 기록 주소만 — 아니면 게시 실행 화면 */
function runLink(run: Run, repo: string): string {
  const url = run.html_url;
  if (typeof url === 'string' && url.startsWith(`https://github.com/${repo}/`) && !/[<>|\s]/.test(url)) return url;
  return pageUrl(repo);
}

/** 10:15 알림 글 — 보낼 것이 없으면 null */
export function alertText(input: AlertInput, repo: string): string | null {
  const page = `<${pageUrl(repo)}|게시 실행 화면>`;
  if (input.kind === 'error') {
    return (
      `오늘 GitHub 트렌딩 소개 게시를 확인하지 못했습니다 — GitHub에 닿지 못했습니다(${input.reason}). ` +
      `워커용 GitHub 열쇠 기한 · GitHub 상태를 확인해 주세요 — ${page}`
    );
  }
  const p = pick(input.runs);
  if (p.kind === 'done' || p.kind === 'running') return null;
  if (p.kind === 'none') {
    return (
      '오늘 GitHub 트렌딩 소개 게시가 시작되지 않았습니다 — 10:00까지 세 번 실행을 시켰지만 GitHub에 실행이 생기지 않았습니다' +
      `(시키기가 거절됐는지는 워커 로그에 남습니다). 손으로 올리려면 ${page}에서 Run workflow → post`
    );
  }
  const record = `<${runLink(p.run, repo)}|실행 기록>`;
  if (p.kind === 'waiting') {
    return `오늘 GitHub 트렌딩 소개 게시가 아직 시작되지 못하고 기다리는 중입니다 — GitHub가 밀려 있습니다. 늦게라도 돌면 올라갑니다(${record})`;
  }
  return (
    `오늘 GitHub 트렌딩 소개를 결국 올리지 못했습니다 — 10:00까지 세 번 시도했습니다(마지막: ${record}). ` +
    `손으로 올리려면 ${page}에서 Run workflow → post`
  );
}

const EXPIRY_WINDOW_DAYS = 14;

/** «YYYY-MM-DD»가 실제 있는 날짜면 그날 0시(UTC ms), 아니면 null */
function parseDay(day: string): number | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return null;
  const ms = Date.parse(`${day}T00:00:00Z`);
  if (Number.isNaN(ms) || new Date(ms).toISOString().slice(0, 10) !== day) return null;
  return ms;
}

/** 열쇠 기한 알림 — 14일 이하로 남았거나 지났으면 글, 아니면 null. 날짜 꼴이 틀리면 설정 오류 글 */
export function expiryText(todayKst: string, expires: string): string | null {
  const end = parseDay(expires);
  const today = parseDay(todayKst);
  if (end === null || today === null) {
    return '워커 설정 GH_TOKEN_EXPIRES가 날짜 꼴이 아닙니다 — trigger/wrangler.toml을 고쳐 배포해 주세요';
  }
  const left = Math.round((end - today) / DAY_MS);
  if (left > EXPIRY_WINDOW_DAYS) return null;
  if (left >= 1) {
    return (
      `워커용 GitHub 열쇠가 ${expires}에 끝납니다(${left}일 남음). README «바깥 예약 — 열쇠 바꾸기» 차례대로 바꿔 주세요. ` +
      'README «토큰 만료»의 Claude 토큰 만료일도 함께 확인해 주세요'
    );
  }
  return `워커용 GitHub 열쇠가 ${expires}에 끝났습니다 — 지금은 게시를 시키지 못합니다. README «바깥 예약 — 열쇠 바꾸기» 차례대로 바꿔 주세요`;
}
