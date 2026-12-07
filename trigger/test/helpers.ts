// 시험용 가짜 fetch — GitHub · 슬랙 응답을 경우마다 정해 주고, 보낸 요청을 모은다.
import type { Env } from '../src/index.ts';
import type { Run } from '../src/plan.ts';

export const TOKEN = 'github_pat_TESTSECRET123';
export const WEBHOOK = 'https://hooks.slack.com/services/T000/B000/HOOKSECRETXYZ';

export const env = (over: Partial<Env> = {}): Env => ({
  GH_REPO: 'huni124/github-trending-bot',
  GH_REF: 'main',
  GH_TOKEN_EXPIRES: '2027-12-03',
  GH_TOKEN: TOKEN,
  SLACK_WEBHOOK_URL: WEBHOOK,
  ...over,
});

export interface Sent {
  method: string;
  url: string;
  headers: Record<string, string>;
  body: unknown;
  signal: unknown;
  redirect: string | undefined;
}

/** 응답 하나: 숫자면 그 번호의 응답, 객체면 200 JSON, Error면 던짐 */
export type Reply = number | object | Error | (() => Response);

export interface Fake {
  fetch: typeof fetch;
  sent: Sent[];
  logs: string[];
  log: (line: string) => void;
  /** 슬랙에 보낸 글 */
  slackTexts: () => string[];
  /** GitHub 시키기 요청(워크플로 파일 이름 · 본문) */
  dispatches: () => { file: string; body: unknown }[];
}

/**
 * routes: 'state' (워크플로 상태) · 'runs' (목록) · 'dispatch' (시키기) · 'slack' (웹훅).
 * 값이 배열이면 부를 때마다 앞에서 하나씩 쓰고, 마지막 것은 계속 쓴다.
 */
export function fake(routes: Partial<Record<'state' | 'runs' | 'dispatch' | 'slack', Reply | Reply[]>>): Fake {
  const sent: Sent[] = [];
  const logs: string[] = [];
  const queues = new Map<string, Reply[]>();
  for (const [k, v] of Object.entries(routes)) queues.set(k, Array.isArray(v) ? [...v] : [v]);
  const take = (k: string): Reply => {
    const q = queues.get(k);
    if (!q || q.length === 0) {
      // 정해 주지 않은 경로: 상태는 켜짐, 목록은 빈 것, 시키기 · 슬랙은 성공
      return k === 'state' ? { state: 'active' } : k === 'runs' ? { total_count: 0, workflow_runs: [] } : 204;
    }
    return q.length > 1 ? (q.shift() as Reply) : (q[0] as Reply);
  };
  const route = (method: string, url: string): string => {
    if (url.startsWith('https://hooks.slack.com/')) return 'slack';
    if (method === 'POST' && url.endsWith('/dispatches')) return 'dispatch';
    if (url.includes('/runs?')) return 'runs';
    return 'state';
  };
  const fetchFn = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    const headers: Record<string, string> = {};
    new Headers(init?.headers).forEach((v, k) => {
      headers[k] = v;
    });
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body;
    sent.push({ method, url, headers, body, signal: init?.signal, redirect: init?.redirect });
    const reply = take(route(method, url));
    if (reply instanceof Error) throw reply;
    if (typeof reply === 'function') return reply();
    if (typeof reply === 'number') return new Response(reply === 204 ? null : 'x', { status: reply });
    return Response.json(reply);
  }) as typeof fetch;
  return {
    fetch: fetchFn,
    sent,
    logs,
    log: (line: string) => logs.push(line),
    slackTexts: () =>
      sent.filter((s) => s.url.startsWith('https://hooks.slack.com/')).map((s) => (s.body as { text: string }).text),
    dispatches: () =>
      sent
        .filter((s) => s.method === 'POST' && s.url.endsWith('/dispatches'))
        .map((s) => ({ file: s.url.split('/workflows/')[1]?.split('/')[0] ?? '', body: s.body })),
  };
}

export const runsReply = (runs: Run[]) => ({ total_count: runs.length, workflow_runs: runs });

export const postRun = (over: Partial<Run> = {}): Run => ({
  event: 'workflow_dispatch',
  display_title: '게시 · post',
  status: 'completed',
  conclusion: 'success',
  created_at: '2026-12-07T00:45:10Z',
  html_url: 'https://github.com/huni124/github-trending-bot/actions/runs/1',
  ...over,
});

export const at = (iso: string) => Date.parse(iso);
