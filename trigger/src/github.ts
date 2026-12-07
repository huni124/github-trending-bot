// GitHub REST 호출 — 워크플로 상태 · 실행 시키기 · 실행 목록.
// 실패는 던지지 않고 까닭 낱말(«HTTP 401» · «시간 초과» · «연결 실패» · «응답 모양 이상»)로 돌려준다.
// 요청 주소 · 머리 · 응답 본문 · 잡은 오류의 글은 어디에도 싣지 않는다(열쇠가 섞일 수 있음).
import type { Run } from './plan.ts';

export interface Gh {
  token: string;
  repo: string;
  ref: string;
  fetch: typeof fetch;
}

export type Fail = { ok: false; reason: string };

const API = 'https://api.github.com';
const TIMEOUT_MS = 10_000;

/** 던진 오류 → 까닭 낱말(오류의 글은 보지 않는다) */
export function failReason(err: unknown): string {
  const name = typeof err === 'object' && err !== null && 'name' in err ? (err as { name: unknown }).name : '';
  return name === 'TimeoutError' || name === 'AbortError' ? '시간 초과' : '연결 실패';
}

async function call(gh: Gh, method: 'GET' | 'POST', path: string, body?: object): Promise<Response | Fail> {
  const headers: Record<string, string> = {
    Authorization: `Bearer ${gh.token}`,
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'trending-trigger',
  };
  if (body) headers['Content-Type'] = 'application/json';
  try {
    const res = await gh.fetch(`${API}${path}`, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(TIMEOUT_MS),
      redirect: 'manual', // 넘겨주기를 따르지 않는다 — 열쇠 머리가 다른 곳으로 가지 않게(3xx는 실패로)
    });
    if (res.status < 200 || res.status > 299) return { ok: false, reason: `HTTP ${res.status}` };
    return res;
  } catch (err) {
    return { ok: false, reason: failReason(err) };
  }
}

async function readJson(res: Response): Promise<unknown> {
  try {
    return await res.json();
  } catch {
    return undefined;
  }
}

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v);
}

const workflowPath = (gh: Gh, file: string) => `/repos/${gh.repo}/actions/workflows/${file}`;

/**
 * 워크플로가 켜져 있나 — `state`가 있고 `active`가 아닐 때만 꺼짐.
 * 확인 실패 · `state` 없음은 켜짐으로 보고 까닭을 함께 돌려준다(로그용).
 */
export async function workflowEnabled(gh: Gh, file: string): Promise<{ enabled: boolean; reason?: string }> {
  const res = await call(gh, 'GET', workflowPath(gh, file));
  if (!(res instanceof Response)) return { enabled: true, reason: res.reason };
  const data = await readJson(res);
  if (!isObject(data) || typeof data.state !== 'string') return { enabled: true, reason: '응답 모양 이상' };
  return { enabled: data.state === 'active' };
}

/** 실행 시키기 — 2xx면 성공(본문은 보지 않음) */
export async function dispatch(gh: Gh, file: string, inputs?: Record<string, string>): Promise<{ ok: true } | Fail> {
  const res = await call(gh, 'POST', `${workflowPath(gh, file)}/dispatches`, inputs ? { ref: gh.ref, inputs } : { ref: gh.ref });
  return res instanceof Response ? { ok: true } : res;
}

/** createdSince 뒤에 만들어진 실행 목록(최대 30개) */
export async function listRuns(gh: Gh, file: string, createdSince: string): Promise<{ ok: true; runs: Run[] } | Fail> {
  const query = new URLSearchParams({ created: `>=${createdSince}`, per_page: '30', exclude_pull_requests: 'true' });
  const res = await call(gh, 'GET', `${workflowPath(gh, file)}/runs?${query}`);
  if (!(res instanceof Response)) return res;
  const data = await readJson(res);
  if (!isObject(data) || !Array.isArray(data.workflow_runs)) return { ok: false, reason: '응답 모양 이상' };
  return { ok: true, runs: data.workflow_runs.filter(isObject) as Run[] };
}
