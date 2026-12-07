// 슬랙 수신 웹훅으로 한 줄 보내기. 웹훅 주소는 그 자체가 비밀값이라 결과에는 까닭 낱말만 싣는다.
import { failReason, type Fail } from './github.ts';

const TIMEOUT_MS = 10_000;

export async function postSlack(fetchFn: typeof fetch, webhookUrl: string, text: string): Promise<{ ok: true } | Fail> {
  try {
    const res = await fetchFn(webhookUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
      signal: AbortSignal.timeout(TIMEOUT_MS),
      redirect: 'manual', // 넘겨주기를 따르지 않는다(3xx는 실패로)
    });
    if (res.status < 200 || res.status > 299) return { ok: false, reason: `HTTP ${res.status}` };
    return { ok: true };
  } catch (err) {
    return { ok: false, reason: failReason(err) };
  }
}
