// 새는 길 막기 — 로그 · 알림 글에 비밀값이 없고, 바깥 주소가 없고, 열쇠는 GitHub로만 간다.
import { describe, expect, it } from 'vitest';
import worker, { runSlot } from '../src/index.ts';
import githubSrc from '../src/github.ts?raw';
import indexSrc from '../src/index.ts?raw';
import planSrc from '../src/plan.ts?raw';
import slackSrc from '../src/slack.ts?raw';
import toml from '../wrangler.toml?raw';
import { at, env, fake, postRun, runsReply, TOKEN, WEBHOOK, type Reply } from './helpers.ts';

const SECRET_BITS = ['TESTSECRET123', 'HOOKSECRETXYZ', 'hooks.slack.com', TOKEN, WEBHOOK];

// 주소 · 열쇠를 담은 오류를 던지는 fetch(잘못 넣은 웹훅 · 망 오류 흉내)
const leaky = (): Error => new TypeError(`fetch failed: ${WEBHOOK} Authorization: Bearer ${TOKEN}`);

const SLOTS = ['2026-12-07T00:15:00Z', '2026-12-07T00:30:00Z', '2026-12-07T00:45:00Z', '2026-12-07T01:00:00Z', '2026-12-07T01:15:00Z'];
const CASES: Record<string, Partial<Record<'state' | 'runs' | 'dispatch' | 'slack', Reply | Reply[]>>> = {
  모두성공: {},
  주소담은오류: { state: leaky(), runs: leaky(), dispatch: leaky(), slack: leaky() },
  응답번호: { state: 500, runs: 403, dispatch: 422, slack: 404 },
  모양이상: { runs: { workflow_runs: null } },
  실패실행: { runs: runsReply([postRun({ conclusion: 'failure' })]) },
};

describe('비밀값이 로그 · 알림 글에 없다', () => {
  for (const [name, routes] of Object.entries(CASES)) {
    for (const slot of SLOTS) {
      it(`${name} · ${slot}`, async () => {
        const f = fake(routes);
        await runSlot(at(slot), env({ GH_TOKEN_EXPIRES: '2026-12-10' }), f);
        const seen = [...f.logs, ...f.slackTexts()].join('\n');
        for (const bit of SECRET_BITS) expect(seen).not.toContain(bit);
      });
    }
  }
});

describe('열쇠는 GitHub API로만, 알림은 웹훅으로만 간다', () => {
  it('Authorization 머리는 api.github.com에만', async () => {
    for (const slot of SLOTS) {
      const f = fake({ runs: runsReply([postRun({ conclusion: 'failure' })]) });
      await runSlot(at(slot), env({ GH_TOKEN_EXPIRES: '2026-12-10' }), f);
      for (const s of f.sent) {
        if (s.headers.authorization) expect(s.url.startsWith('https://api.github.com/')).toBe(true);
        if (s.url.startsWith('https://hooks.slack.com/')) expect(s.headers.authorization).toBeUndefined();
      }
    }
  });
});

describe('바깥 주소가 없다', () => {
  it('기본 내보내기에 fetch 처리기가 없고 scheduled만 있다', () => {
    expect(Object.keys(worker)).toEqual(['scheduled']);
  });

  it('wrangler.toml — workers.dev 끔 · 경로 없음 · 추적 안 켬 · 예약 한 칸', () => {
    expect(toml).toMatch(/^workers_dev = false$/m);
    expect(toml).toMatch(/^preview_urls = false$/m);
    expect(toml).not.toMatch(/^\s*routes?\s*=/m);
    expect(toml).toMatch(/^\[observability\.traces\]\nenabled = false$/m); // 추적은 명시해서 끔(바깥 요청 주소가 남지 않게)
    expect(toml).toMatch(/^crons = \["0,15,30,45 0-1 \* \* MON-FRI"\]$/m);
    expect(toml).toMatch(/^name = "trending-trigger"$/m);
  });

  it('wrangler.toml 변수 — 저장소 · 갈래 · 열쇠 기한', () => {
    expect(toml).toMatch(/^GH_REPO = "huni124\/github-trending-bot"$/m);
    expect(toml).toMatch(/^GH_REF = "main"$/m);
    expect(toml).toMatch(/^GH_TOKEN_EXPIRES = "2027-12-07"$/m);
    expect(toml).not.toMatch(/GH_TOKEN\s*=|SLACK_WEBHOOK_URL\s*=/); // 비밀값은 파일에 없다
  });
});

describe('워커 코드', () => {
  it.each([
    ['plan.ts', planSrc],
    ['github.ts', githubSrc],
    ['slack.ts', slackSrc],
    ['index.ts', indexSrc],
  ])('%s — node: 가져오기 · 잡은 오류 글 찍기가 없다', (_name, src) => {
    expect(src).not.toMatch(/from ['"]node:/);
    expect(src).not.toMatch(/\.message\b/);
    expect(src).not.toMatch(/\.stack\b/);
  });
});
