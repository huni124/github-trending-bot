import { describe, expect, it } from 'vitest';
import { runSlot } from '../src/index.ts';
import { at, env, fake, postRun, runsReply, TOKEN, WEBHOOK } from './helpers.ts';

const MON_0930 = at('2026-12-07T00:30:00Z');
const MON_1000 = at('2026-12-07T01:00:00Z');
const MON_1015 = at('2026-12-07T01:15:00Z');
const PAGE = 'https://github.com/huni124/github-trending-bot/actions/workflows/post.yml';

describe('게시 칸(09:30 · 09:45 · 10:00)', () => {
  it('오늘 게시 실행이 없으면 post 방식으로 시킨다 — GitHub 머리 · 묻는 값', async () => {
    const f = fake({});
    await runSlot(MON_0930, env(), f);
    expect(f.dispatches()).toEqual([{ file: 'post.yml', body: { ref: 'main', inputs: { mode: 'post' } } }]);
    const list = f.sent.find((s) => s.url.includes('/runs?'));
    expect(list?.url).toBe(
      'https://api.github.com/repos/huni124/github-trending-bot/actions/workflows/post.yml/runs?created=%3E%3D2026-12-06T15%3A00%3A00Z&per_page=30&exclude_pull_requests=true',
    );
    for (const s of f.sent) {
      expect(s.headers.authorization).toBe(`Bearer ${TOKEN}`);
      expect(s.headers.accept).toBe('application/vnd.github+json');
      expect(s.headers['x-github-api-version']).toBe('2022-11-28');
      expect(s.headers['user-agent']).toBe('trending-trigger');
    }
    expect(f.slackTexts()).toEqual([]);
  });

  it('도는 중이면 그냥 둔다', async () => {
    const f = fake({ runs: runsReply([postRun({ status: 'in_progress', conclusion: null })]) });
    await runSlot(MON_1000, env(), f);
    expect(f.dispatches()).toEqual([]);
  });

  it('실패한 실행만 있으면 다시 시킨다', async () => {
    const f = fake({ runs: runsReply([postRun({ conclusion: 'failure' })]) });
    await runSlot(MON_1000, env(), f);
    expect(f.dispatches()).toHaveLength(1);
  });

  it('성공 뒤 기다리는 덧실행이 있어도 끝으로 본다', async () => {
    const f = fake({
      runs: runsReply([postRun({}), postRun({ created_at: '2026-12-07T01:00:05Z', status: 'queued', conclusion: null })]),
    });
    await runSlot(at('2026-12-07T00:45:00Z'), env(), f);
    expect(f.dispatches()).toEqual([]);
  });

  it('어제 성공만 돌아오면(묻는 값이 무시돼도) 시킨다', async () => {
    const f = fake({ runs: runsReply([postRun({ created_at: '2026-12-06T00:45:10Z' })]) });
    await runSlot(MON_0930, env(), f);
    expect(f.dispatches()).toHaveLength(1);
  });

  it.each([500, 401])('목록이 HTTP %s면 그냥 시킨다', async (code) => {
    const f = fake({ runs: code });
    await runSlot(MON_0930, env(), f);
    expect(f.dispatches()).toHaveLength(1);
    expect(f.logs.join('\n')).toContain(`HTTP ${code}`);
  });

  it('목록 응답 모양이 이상하면 그냥 시킨다', async () => {
    const f = fake({ runs: { workflow_runs: '배열 아님' } });
    await runSlot(MON_0930, env(), f);
    expect(f.dispatches()).toHaveLength(1);
    expect(f.logs.join('\n')).toContain('응답 모양 이상');
  });

  it('목록 본문이 JSON이 아니면 모양 이상', async () => {
    const f = fake({ runs: () => new Response('<html>', { status: 200 }) });
    await runSlot(MON_0930, env(), f);
    expect(f.dispatches()).toHaveLength(1);
    expect(f.logs.join('\n')).toContain('응답 모양 이상');
  });

  it('게시 워크플로가 꺼져 있으면 목록도 시키기도 없다', async () => {
    const f = fake({ state: { state: 'disabled_manually' } });
    await runSlot(MON_0930, env(), f);
    expect(f.sent.filter((s) => s.url.includes('/runs?'))).toEqual([]);
    expect(f.dispatches()).toEqual([]);
  });

  it.each([[500], [{ name: 'post' }]])('상태 확인이 %j면 켜진 것으로 보고 이어 간다', async (state) => {
    const f = fake({ state });
    await runSlot(MON_0930, env(), f);
    expect(f.dispatches()).toHaveLength(1);
  });

  it('시키기가 거절되면(422) 번호를 로그에 남기고 멈추지 않는다', async () => {
    const f = fake({ dispatch: 422 });
    await expect(runSlot(MON_0930, env(), f)).resolves.toBeUndefined();
    expect(f.logs.join('\n')).toContain('HTTP 422');
  });

  it('주말엔 게시 칸이 돌지 않는다', async () => {
    const f = fake({});
    await runSlot(at('2026-12-12T00:45:00Z'), env(), f);
    expect(f.sent).toEqual([]);
  });

  it('GH_TOKEN이 없으면(빈 값 포함) GitHub를 부르지 않는다', async () => {
    for (const GH_TOKEN of [undefined, '', '  ']) {
      const f = fake({});
      await runSlot(MON_0930, env({ GH_TOKEN }), f);
      expect(f.sent).toEqual([]);
      expect(f.logs.join('\n')).toContain('열쇠 없음');
    }
  });
});

describe('10:15 알림 칸', () => {
  it('오늘 성공했으면 아무것도 보내지 않는다(시키지도 않는다)', async () => {
    const f = fake({ runs: runsReply([postRun({})]) });
    await runSlot(MON_1015, env(), f);
    expect(f.slackTexts()).toEqual([]);
    expect(f.dispatches()).toEqual([]);
  });

  it('실행이 없으면 «시작되지 않음»', async () => {
    const f = fake({});
    await runSlot(MON_1015, env(), f);
    expect(f.slackTexts()).toEqual([expect.stringContaining('오늘 GitHub 트렌딩 소개 게시가 시작되지 않았습니다')]);
    expect(f.dispatches()).toEqual([]);
  });

  it('기다리는 중이면 «기다리는 중»', async () => {
    const f = fake({ runs: runsReply([postRun({ status: 'queued', conclusion: null })]) });
    await runSlot(MON_1015, env(), f);
    expect(f.slackTexts()).toEqual([expect.stringContaining('기다리는 중입니다')]);
  });

  it('실패만 있으면 «못 올림»', async () => {
    const f = fake({ runs: runsReply([postRun({ conclusion: 'startup_failure' })]) });
    await runSlot(MON_1015, env(), f);
    expect(f.slackTexts()).toEqual([expect.stringContaining('결국 올리지 못했습니다')]);
  });

  it('도는 중이면 보내지 않는다', async () => {
    const f = fake({ runs: runsReply([postRun({ status: 'in_progress', conclusion: null })]) });
    await runSlot(MON_1015, env(), f);
    expect(f.slackTexts()).toEqual([]);
  });

  it('목록이 401이면 «닿지 못함(HTTP 401)»', async () => {
    const f = fake({ state: 401, runs: 401 });
    await runSlot(MON_1015, env(), f);
    expect(f.slackTexts()).toEqual([
      `오늘 GitHub 트렌딩 소개 게시를 확인하지 못했습니다 — GitHub에 닿지 못했습니다(HTTP 401). 워커용 GitHub 열쇠 기한 · GitHub 상태를 확인해 주세요 — <${PAGE}|게시 실행 화면>`,
    ]);
  });

  it('시간 초과면 «닿지 못함(시간 초과)»', async () => {
    const timeout = new DOMException('signal timed out', 'TimeoutError');
    const f = fake({ state: timeout, runs: timeout });
    await runSlot(MON_1015, env(), f);
    expect(f.slackTexts()).toEqual([expect.stringContaining('(시간 초과)')]);
  });

  it('게시 워크플로가 꺼져 있으면 게시 알림이 없다', async () => {
    const f = fake({ state: { state: 'disabled_manually' } });
    await runSlot(MON_1015, env(), f);
    expect(f.slackTexts()).toEqual([]);
  });

  it('GH_TOKEN이 없으면 «닿지 못함(워커에 GitHub 열쇠 없음)» — GitHub는 안 부름', async () => {
    const f = fake({});
    await runSlot(MON_1015, env({ GH_TOKEN: '' }), f);
    expect(f.sent.every((s) => s.url.startsWith('https://hooks.slack.com/'))).toBe(true);
    expect(f.slackTexts()).toEqual([expect.stringContaining('(워커에 GitHub 열쇠 없음)')]);
  });

  it('SLACK_WEBHOOK_URL이 없으면 로그로만 남긴다', async () => {
    const f = fake({});
    await runSlot(MON_1015, env({ SLACK_WEBHOOK_URL: undefined }), f);
    expect(f.slackTexts()).toEqual([]);
    expect(f.logs.join('\n')).toContain('웹훅 없음');
  });

  it('주말 10:15엔 아무것도 하지 않는다', async () => {
    const f = fake({});
    await runSlot(at('2026-12-13T01:15:00Z'), env(), f);
    expect(f.sent).toEqual([]);
  });
});

describe('기한 알림', () => {
  it('14일 안이면 게시 알림과 함께 보낸다', async () => {
    const f = fake({});
    await runSlot(MON_1015, env({ GH_TOKEN_EXPIRES: '2026-12-10' }), f);
    expect(f.slackTexts()).toEqual([
      expect.stringContaining('시작되지 않았습니다'),
      expect.stringContaining('워커용 GitHub 열쇠가 2026-12-10에 끝납니다(3일 남음)'),
    ]);
  });

  it('GitHub가 던지고 첫 슬랙 보내기가 실패해도 기한 알림은 간다', async () => {
    const f = fake({ state: new TypeError('x'), runs: new TypeError('x'), slack: [500, 200] });
    await runSlot(MON_1015, env({ GH_TOKEN_EXPIRES: '2026-12-10' }), f);
    expect(f.slackTexts()).toHaveLength(2);
    expect(f.slackTexts()[1]).toContain('3일 남음');
    expect(f.logs.join('\n')).toContain('HTTP 500');
  });

  it('게시 워크플로를 꺼도 기한 알림은 간다', async () => {
    const f = fake({ state: { state: 'disabled_manually' } });
    await runSlot(MON_1015, env({ GH_TOKEN_EXPIRES: '2026-12-07' }), f);
    expect(f.slackTexts()).toEqual([expect.stringContaining('2026-12-07에 끝났습니다')]);
  });

  it('GH_TOKEN이 없어도 기한 알림은 간다', async () => {
    const f = fake({});
    await runSlot(MON_1015, env({ GH_TOKEN: undefined, GH_TOKEN_EXPIRES: '2026-12-08' }), f);
    expect(f.slackTexts()[1]).toContain('1일 남음');
  });

  it('15일 넘게 남았으면 보내지 않는다', async () => {
    const f = fake({ runs: runsReply([postRun({})]) });
    await runSlot(MON_1015, env({ GH_TOKEN_EXPIRES: '2026-12-22' }), f);
    expect(f.slackTexts()).toEqual([]);
  });
});

describe('고침 1 — 비밀값 꼴 · 상태 확인 로그 · 시간 제한 · 넘겨주기', () => {
  it.each(['claude-token-lookalike', 'ghp_classic123', 'https://hooks.slack.com/services/T/B/X', 'github_pat'])(
    '꼴 틀린 GH_TOKEN(%s)은 GitHub로 보내지 않는다',
    async (GH_TOKEN) => {
      const f = fake({});
      await runSlot(MON_0930, env({ GH_TOKEN }), f);
      expect(f.sent).toEqual([]);
      expect(f.logs.join('\n')).toContain('꼴 틀림');
    },
  );

  it('웹훅 주소를 GH_TOKEN에 잘못 넣으면 GitHub로 보내지 않고 10:15에 «닿지 못함(워커 GitHub 열쇠 꼴 틀림)»', async () => {
    const f = fake({});
    await runSlot(MON_1015, env({ GH_TOKEN: WEBHOOK }), f);
    expect(f.sent.every((s) => s.url.startsWith('https://hooks.slack.com/'))).toBe(true);
    expect(f.slackTexts()).toEqual([expect.stringContaining('(워커 GitHub 열쇠 꼴 틀림)')]);
  });

  it.each(['https://example.com/hook', 'github_pat_x', 'http://hooks.slack.com/services/T/B/X'])(
    '꼴 틀린 SLACK_WEBHOOK_URL(%s)로는 보내지 않는다',
    async (SLACK_WEBHOOK_URL) => {
      const f = fake({});
      await runSlot(MON_1015, env({ SLACK_WEBHOOK_URL }), f);
      expect(f.sent.some((s) => !s.url.startsWith('https://api.github.com/'))).toBe(false);
      expect(f.logs.join('\n')).toContain('웹훅 꼴 틀림');
    },
  );

  it('10:15에 앞 실행이 도는 중이면 뒤에 줄 선 실행이 있어도 알리지 않는다', async () => {
    const f = fake({
      runs: runsReply([
        postRun({ status: 'in_progress', conclusion: null }),
        postRun({ created_at: '2026-12-07T01:00:05Z', status: 'pending', conclusion: null }),
      ]),
    });
    await runSlot(MON_1015, env(), f);
    expect(f.slackTexts()).toEqual([]);
  });

  it('상태 확인이 실패하면 까닭을 로그에 남기고 켜짐으로 본다', async () => {
    const f = fake({ state: 403 });
    await runSlot(MON_0930, env(), f);
    expect(f.logs.join('\n')).toContain('상태 확인 실패(HTTP 403) → 켜짐으로 봄');
    expect(f.dispatches()).toHaveLength(1);
  });

  it('모든 요청에 시간 제한 신호가 붙고 넘겨주기를 따르지 않는다', async () => {
    for (const slot of [MON_0930, MON_1015]) {
      const f = fake({ runs: runsReply([postRun({ conclusion: 'failure' })]) });
      await runSlot(slot, env({ GH_TOKEN_EXPIRES: '2026-12-10' }), f);
      expect(f.sent.length).toBeGreaterThan(0);
      for (const s of f.sent) {
        expect(s.signal).toBeInstanceOf(AbortSignal);
        expect(s.redirect).toBe('manual');
      }
    }
  });

  it('넘겨주기 응답(301)은 실패로 본다', async () => {
    const f = fake({ runs: 301 });
    await runSlot(MON_1015, env(), f);
    expect(f.slackTexts()).toEqual([expect.stringContaining('(HTTP 301)')]);
  });
});
