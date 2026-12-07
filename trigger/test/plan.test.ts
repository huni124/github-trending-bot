import { describe, expect, it } from 'vitest';
import {
  alertText,
  expiryText,
  kstDayStartUtc,
  kstToday,
  postDecision,
  slotJobs,
  todayPostRuns,
  type Run,
} from '../src/plan.ts';

const REPO = 'huni124/github-trending-bot';
const PAGE = 'https://github.com/huni124/github-trending-bot/actions/workflows/post.yml';
const at = (iso: string) => Date.parse(iso);

// 2026-12-07은 월요일, 2026-12-12는 토요일, 2026-12-13은 일요일
describe('slotJobs — 예약된 시각(UTC) → 할 일', () => {
  it.each([
    ['2026-12-07T00:15:00Z', []], // 09:15 — 할 일 없음
    ['2026-12-07T00:30:00Z', ['ensurePost']], // 09:30
    ['2026-12-07T00:45:00Z', ['ensurePost']], // 09:45
    ['2026-12-07T01:00:00Z', ['ensurePost']], // 10:00 — 여기서야 돌면 예약 대신 바로 올린다
    ['2026-12-07T01:15:00Z', ['alertCheck']], // 10:15
    ['2026-12-07T01:30:00Z', []],
    ['2026-12-07T00:00:00Z', []],
    ['2026-12-11T00:30:00Z', ['ensurePost']], // 금
  ])('평일 %s → %j', (iso, jobs) => {
    expect(slotJobs(at(iso))).toEqual(jobs);
  });

  it.each(['2026-12-12T00:30:00Z', '2026-12-12T01:15:00Z', '2026-12-13T01:00:00Z'])('주말(KST) %s엔 게시 칸이 없다', (iso) => {
    expect(slotJobs(at(iso))).toEqual([]);
  });

  it('UTC 일요일 15시 뒤는 KST 월요일 — 그날 00:45Z는 월요일 칸', () => {
    // 2026-12-06(일) 15:00Z = 2026-12-07(월) 00:00 KST
    expect(kstToday(at('2026-12-06T15:00:00Z'))).toBe('2026-12-07');
    expect(kstToday(at('2026-12-06T14:59:00Z'))).toBe('2026-12-06');
  });

  it.each(['03:15', '06:15', '09:00', '12:30', '15:45', '23:45'])('그 밖의 칸 %s엔 할 일이 없다', (hm) => {
    expect(slotJobs(at(`2026-12-07T${hm}:00Z`))).toEqual([]);
  });

  it('초 · 밀리초가 붙어도 같은 칸', () => {
    expect(slotJobs(at('2026-12-07T00:45:00.123Z'))).toEqual(['ensurePost']);
  });

  it('10:15 칸은 하루에 한 번뿐', () => {
    const day = at('2026-12-07T00:00:00Z');
    const alerts = Array.from({ length: 96 }, (_, i) => slotJobs(day + i * 15 * 60_000)).filter((j) =>
      j.includes('alertCheck'),
    );
    expect(alerts).toHaveLength(1);
  });
});

describe('KST 날짜와 0시', () => {
  it('kstDayStartUtc — 밀리초 없는 Z 꼴', () => {
    expect(kstDayStartUtc(at('2026-12-07T00:45:00Z'))).toBe('2026-12-06T15:00:00Z');
    expect(kstDayStartUtc(at('2026-12-06T15:00:00Z'))).toBe('2026-12-06T15:00:00Z');
    expect(kstDayStartUtc(at('2026-12-06T14:59:59Z'))).toBe('2026-12-05T15:00:00Z');
  });
});

const START = '2026-12-06T15:00:00Z';
const run = (over: Partial<Run>): Run => ({
  event: 'workflow_dispatch',
  display_title: '게시 · post',
  status: 'completed',
  conclusion: 'success',
  created_at: '2026-12-07T00:45:10Z',
  html_url: 'https://github.com/huni124/github-trending-bot/actions/runs/1',
  ...over,
});

describe('todayPostRuns — 오늘 게시(post) 실행만', () => {
  it('미리보기 · 다시 보내기 · 이름 없는 수동 실행은 뺀다', () => {
    const runs = [
      run({ display_title: '게시 · preview' }),
      run({ display_title: '게시 · resend' }),
      run({ display_title: '게시' }),
      run({ display_title: undefined }),
    ];
    expect(todayPostRuns(runs, START)).toEqual([]);
  });

  it('예약 실행은 이름과 상관없이 게시로 센다', () => {
    const r = run({ event: 'schedule', display_title: '게시' });
    expect(todayPostRuns([r], START)).toEqual([r]);
  });

  it('어제 실행 · 만든 시각 없는 실행은 뺀다', () => {
    const runs = [
      run({ created_at: '2026-12-06T14:59:59Z' }),
      run({ created_at: undefined }),
      run({ created_at: '엉뚱한 값' }),
    ];
    expect(todayPostRuns(runs, START)).toEqual([]);
  });

  it('0시 정각에 만든 실행은 오늘 것', () => {
    const r = run({ created_at: START });
    expect(todayPostRuns([r], START)).toEqual([r]);
  });
});

describe('postDecision — 상태 표', () => {
  it('실행 없음 → 시킨다', () => {
    expect(postDecision([])).toBe('dispatch');
  });

  it.each(['requested', 'queued', 'pending', 'waiting', 'in_progress'])('%s → 그냥 둔다', (status) => {
    expect(postDecision([run({ status, conclusion: null })])).toBe('wait');
  });

  it('completed + success → 끝', () => {
    expect(postDecision([run({})])).toBe('done');
  });

  it.each(['failure', 'cancelled', 'timed_out', 'startup_failure', 'action_required', 'stale', 'neutral', 'skipped', null])(
    'completed + %s → 다시 시킨다',
    (conclusion) => {
      expect(postDecision([run({ conclusion })])).toBe('dispatch');
    },
  );

  it.each([['뜻밖의_값'], [undefined]])('모르는 status %s → 실패로 쳐서 다시 시킨다', (status) => {
    expect(postDecision([run({ status, conclusion: null })])).toBe('dispatch');
  });

  it('success가 하나라도 있으면 끝 — 뒤에 기다리는 덧실행이 있어도', () => {
    const runs = [
      run({ created_at: '2026-12-07T00:45:10Z' }),
      run({ created_at: '2026-12-07T01:00:10Z', status: 'queued', conclusion: null }),
    ];
    expect(postDecision(runs)).toBe('done');
  });

  it('success가 없으면 가장 늦게 만든 실행으로 판정(차례가 섞여 와도)', () => {
    const runs = [
      run({ created_at: '2026-12-07T01:00:10Z', status: 'in_progress', conclusion: null }),
      run({ created_at: '2026-12-07T00:45:10Z', conclusion: 'failure' }),
    ];
    expect(postDecision(runs)).toBe('wait');
    expect(postDecision([...runs].reverse())).toBe('wait');
  });
});

describe('alertText — 10:15 알림 글', () => {
  it('success가 있으면 알리지 않는다', () => {
    expect(alertText({ kind: 'runs', runs: [run({})] }, REPO)).toBeNull();
  });

  it('도는 실행이 하나라도 있으면 알리지 않는다 — 뒤에 줄 선 실행이 있어도', () => {
    const runs = [
      run({ status: 'in_progress', conclusion: null }),
      run({ created_at: '2026-12-07T01:00:05Z', status: 'pending', conclusion: null }),
    ];
    expect(alertText({ kind: 'runs', runs }, REPO)).toBeNull();
  });

  it('도는 중이면 알리지 않는다', () => {
    expect(alertText({ kind: 'runs', runs: [run({ status: 'in_progress', conclusion: null })] }, REPO)).toBeNull();
  });

  it('실행 없음 → 시작되지 않음', () => {
    expect(alertText({ kind: 'runs', runs: [] }, REPO)).toBe(
      '오늘 GitHub 트렌딩 소개 게시가 시작되지 않았습니다 — 10:00까지 세 번 실행을 시켰지만 GitHub에 실행이 생기지 않았습니다(시키기가 거절됐는지는 워커 로그에 남습니다). ' +
        `손으로 올리려면 <${PAGE}|게시 실행 화면>에서 Run workflow → post`,
    );
  });

  it.each(['queued', 'waiting', 'pending', 'requested'])('%s → 기다리는 중(실행 기록 링크)', (status) => {
    const r = run({ status, conclusion: null, html_url: 'https://github.com/huni124/github-trending-bot/actions/runs/7' });
    expect(alertText({ kind: 'runs', runs: [r] }, REPO)).toBe(
      '오늘 GitHub 트렌딩 소개 게시가 아직 시작되지 못하고 기다리는 중입니다 — GitHub가 밀려 있습니다. ' +
        '늦게라도 돌면 올라갑니다(<https://github.com/huni124/github-trending-bot/actions/runs/7|실행 기록>)',
    );
  });

  it.each(['failure', 'cancelled', 'startup_failure', null])('실패(%s) → 못 올림', (conclusion) => {
    const r = run({ conclusion, html_url: 'https://github.com/huni124/github-trending-bot/actions/runs/9' });
    expect(alertText({ kind: 'runs', runs: [r] }, REPO)).toBe(
      '오늘 GitHub 트렌딩 소개를 결국 올리지 못했습니다 — 10:00까지 세 번 시도했습니다(마지막: <https://github.com/huni124/github-trending-bot/actions/runs/9|실행 기록>). ' +
        `손으로 올리려면 <${PAGE}|게시 실행 화면>에서 Run workflow → post`,
    );
  });

  it('실행 기록 주소가 이상하면 게시 실행 화면으로 대신한다', () => {
    for (const html_url of [undefined, 'javascript:x', 'https://github.com/x|y', 'https://evil.example/runs/1', 'https://github.com/a b']) {
      const text = alertText({ kind: 'runs', runs: [run({ conclusion: 'failure', html_url })] }, REPO) ?? '';
      expect(text).toContain(`(마지막: <${PAGE}|실행 기록>)`);
    }
  });

  it.each(['HTTP 401', '시간 초과', '연결 실패', '응답 모양 이상', '워커에 GitHub 열쇠 없음'])('닿지 못함(%s)', (reason) => {
    expect(alertText({ kind: 'error', reason }, REPO)).toBe(
      `오늘 GitHub 트렌딩 소개 게시를 확인하지 못했습니다 — GitHub에 닿지 못했습니다(${reason}). ` +
        `워커용 GitHub 열쇠 기한 · GitHub 상태를 확인해 주세요 — <${PAGE}|게시 실행 화면>`,
    );
  });
});

describe('expiryText — 열쇠 기한 알림', () => {
  const soon = (n: number, d = '2027-12-03') =>
    `워커용 GitHub 열쇠가 ${d}에 끝납니다(${n}일 남음). README «바깥 예약 — 열쇠 바꾸기» 차례대로 바꿔 주세요. ` +
    'README «토큰 만료»의 Claude 토큰 만료일도 함께 확인해 주세요';
  const over = (d = '2027-12-03') =>
    `워커용 GitHub 열쇠가 ${d}에 끝났습니다 — 지금은 게시를 시키지 못합니다. README «바깥 예약 — 열쇠 바꾸기» 차례대로 바꿔 주세요`;

  it.each([
    ['2027-11-18', null], // 15일 남음
    ['2027-11-19', soon(14)],
    ['2027-12-02', soon(1)],
    ['2027-12-03', over()],
    ['2027-12-10', over()],
    ['2026-12-07', null],
  ])('오늘 %s', (today, want) => {
    expect(expiryText(today, '2027-12-03')).toBe(want);
  });

  it('날짜 자리는 변수 값을 그대로', () => {
    expect(expiryText('2028-11-30', '2028-12-01')).toBe(soon(1, '2028-12-01'));
  });

  it('달을 넘어도 날 수가 맞다', () => {
    expect(expiryText('2028-02-20', '2028-03-01')).toBe(soon(10, '2028-03-01')); // 2028은 윤년
  });

  it.each(['', '2027/12/03', '2027-12-3', '2027-02-30', '2027-13-01', '내일'])('꼴이 틀린 값 %j', (bad) => {
    expect(expiryText('2026-12-07', bad)).toBe(
      '워커 설정 GH_TOKEN_EXPIRES가 날짜 꼴이 아닙니다 — trigger/wrangler.toml을 고쳐 배포해 주세요',
    );
  });
});
