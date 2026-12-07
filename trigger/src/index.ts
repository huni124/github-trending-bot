// GitHub 트렌딩 봇 바깥 예약 워커 — 15분마다 깨어나 칸에 맞는 일을 한다(README «바깥 예약»).
//   게시: 평일 09:30 · 09:45 · 10:00에 오늘 게시가 안 끝났으면 «게시(post)» 실행을 시킨다(게시 실행이 슬랙에 10:00 예약을 건다)
//   알림: 평일 10:15에 게시가 안 끝났으면 채널에 한 줄, 열쇠 기한이 가까우면 한 줄
// 바깥 주소(fetch 처리기)는 없다. 로그에는 칸 · 할 일 · 판정 · 응답 번호만 남긴다.
import { dispatch, listRuns, workflowEnabled, type Gh } from './github.ts';
import {
  alertText,
  expiryText,
  kstDayStartUtc,
  kstToday,
  postDecision,
  slotJobs,
  todayPostRuns,
  type AlertInput,
} from './plan.ts';
import { postSlack } from './slack.ts';

export interface Env {
  GH_REPO: string;
  GH_REF: string;
  GH_TOKEN_EXPIRES: string;
  GH_TOKEN?: string;
  SLACK_WEBHOOK_URL?: string;
}

export interface Deps {
  fetch: typeof fetch;
  log: (line: string) => void;
}

const POST_FILE = 'post.yml';
const NO_TOKEN = '워커에 GitHub 열쇠 없음';
const BAD_TOKEN = '워커 GitHub 열쇠 꼴 틀림';
const TOKEN_PREFIX = 'github_pat_'; // 세분화 열쇠
const WEBHOOK_PREFIX = 'https://hooks.slack.com/services/';

/** 빈 값 · 빈칸만 있는 값은 없음으로 */
const secret = (v: string | undefined): string => (typeof v === 'string' ? v.trim() : '');

/** 비밀값 꼴 — 잘못 넣은 값(다른 토큰 · 웹훅 주소)이 엉뚱한 곳으로 가지 않게 꼴이 틀리면 없는 것처럼 쓴다 */
const tokenShape = (v: string) => v.length > TOKEN_PREFIX.length && v.startsWith(TOKEN_PREFIX) && !/\s/.test(v);
const webhookShape = (v: string) => v.length > WEBHOOK_PREFIX.length && v.startsWith(WEBHOOK_PREFIX) && !/\s/.test(v);

export async function runSlot(scheduledMs: number, env: Env, deps: Deps): Promise<void> {
  const jobs = slotJobs(scheduledMs);
  if (jobs.length === 0) return;
  const slot = new Date(scheduledMs).toISOString().slice(0, 16) + 'Z';
  const log = (what: string) => deps.log(`[trigger] ${slot} ${what}`);
  const rawToken = secret(env.GH_TOKEN);
  const rawWebhook = secret(env.SLACK_WEBHOOK_URL);
  const token = tokenShape(rawToken) ? rawToken : '';
  const webhook = webhookShape(rawWebhook) ? rawWebhook : '';
  const noToken = rawToken && !token ? BAD_TOKEN : NO_TOKEN; // 없음과 꼴 틀림을 가른다(값은 찍지 않음)
  const gh: Gh | null = token ? { token, repo: env.GH_REPO, ref: env.GH_REF, fetch: deps.fetch } : null;
  const dayStart = kstDayStartUtc(scheduledMs);

  const notify = async (kind: string, text: string) => {
    if (!webhook) return log(`알림 못 보냄(${kind}) — ${rawWebhook ? '웹훅 꼴 틀림' : '웹훅 없음'}`);
    const sent = await postSlack(deps.fetch, webhook, text);
    log(sent.ok ? `알림 보냄(${kind})` : `알림 실패(${kind}) — ${sent.reason}`);
  };

  /** 게시 워크플로가 켜져 있나 — 확인 실패는 켜짐으로 보고 로그에 남긴다 */
  const enabled = async (client: Gh) => {
    const state = await workflowEnabled(client, POST_FILE);
    if (state.reason) log(`게시 워크플로 상태 확인 실패(${state.reason}) → 켜짐으로 봄`);
    return state.enabled;
  };

  const ensurePost = async () => {
    if (!gh) return log(`게시 건너뜀 — ${noToken}`);
    if (!(await enabled(gh))) return log('게시 워크플로 꺼짐 — 시키지 않음');
    const list = await listRuns(gh, POST_FILE, dayStart);
    let decision: string;
    if (list.ok) {
      decision = postDecision(todayPostRuns(list.runs, dayStart));
      if (decision !== 'dispatch') return log(`게시 판정 ${decision}`);
    } else {
      decision = `목록 실패(${list.reason}) → 시킴`;
    }
    const r = await dispatch(gh, POST_FILE, { mode: 'post' });
    log(`게시 판정 ${decision} — ${r.ok ? '시킴' : `시키기 실패 — ${r.reason}`}`);
  };

  const alertCheck = async () => {
    let input: AlertInput | null;
    if (!gh) {
      input = { kind: 'error', reason: noToken };
    } else if (!(await enabled(gh))) {
      input = null;
      log('게시 워크플로 꺼짐 — 게시 알림 없음');
    } else {
      const list = await listRuns(gh, POST_FILE, dayStart);
      input = list.ok ? { kind: 'runs', runs: todayPostRuns(list.runs, dayStart) } : { kind: 'error', reason: list.reason };
    }
    const text = input ? alertText(input, env.GH_REPO) : null;
    if (text) await notify('게시', text);
    else if (input) log('게시 알림 없음 — 끝났거나 도는 중');
  };

  const expiry = async () => {
    const text = expiryText(kstToday(scheduledMs), env.GH_TOKEN_EXPIRES);
    if (text) await notify('열쇠 기한', text);
  };

  const steps: [string, () => Promise<void>][] = [];
  if (jobs.includes('ensurePost')) steps.push(['게시', ensurePost]);
  if (jobs.includes('alertCheck')) steps.push(['게시 알림', alertCheck], ['열쇠 기한', expiry]);
  for (const [name, step] of steps) {
    try {
      await step();
    } catch {
      log(`${name} — 뜻밖의 오류`); // 한 일이 죽어도 다음 일은 돈다. 오류의 글은 찍지 않는다
    }
  }
}

export default {
  async scheduled(controller, env) {
    await runSlot(controller.scheduledTime, env, { fetch: (input, init) => fetch(input, init), log: console.log });
  },
} satisfies ExportedHandler<Env>;
