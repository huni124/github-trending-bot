import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import requests
from urllib3.exceptions import MaxRetryError, NewConnectionError

from trendbot import cli, github, render, slack, store, summarize, timeutil, trending
from trendbot.state import empty_state, state_after

ROOT = Path(__file__).resolve().parent.parent
WEBHOOK = "https://hooks.slack.com/services/T000/B000/SECRETPATH"
TODAY = "2026-12-08"  # 화요일
NOW = dt.datetime(2026, 12, 8, 0, 30, tzinfo=dt.UTC)  # 09:30 KST


def refused(url="/services/x"):
    return requests.ConnectionError(MaxRetryError(None, url, NewConnectionError(None, "refused")))


def repo(name, stars, language="Python"):
    return {
        "name": name,
        "url": f"https://github.com/{name}",
        "description": f"{name} 설명",
        "language": language,
        "stars_today": stars,
        "stars_total": stars * 10,
    }


def pick(name, stars):
    return {**repo(name, stars), "category": "ok", "summary": f"{name}는 쓸 만한 도구다. 이럴 때 쓴다."}


PICKS = [pick("a/one", 900), pick("b/two", 300)]
DIGEST = {
    "today": TODAY,
    "picks": PICKS,
    "rejected": [{**repo("c/bad", 50), "category": "hacking_or_redteam", "summary": ""}],
    "held": [{**repo("d/new", 40), "category": "new_account"}],
}
BEFORE = {**empty_state(), "seen": {"z/old": "2026-12-07"}, "posted_dates": ["2026-12-07"]}


class Resp:
    def __init__(self, status=200, text="ok"):
        self.status_code = status
        self.text = text


class World:
    """가짜 웹훅 · 가짜 푸시 · 가짜 Trending/GitHub/Claude와 data/ · work/ · config/ 폴더."""

    def __init__(self, tmp_path, monkeypatch):
        self.data, self.work, self.config = tmp_path / "data", tmp_path / "work", tmp_path / "config"
        for d in (self.data, self.work, self.config):
            d.mkdir(parents=True)
        store.save_json(self.data / store.STATE_FILE, BEFORE)
        self.pushes, self.locks, self.posts, self.headers = [], [], [], []
        self.push_fail_at, self.push_locked_at = set(), set()
        self.post_result = Resp()
        self.trending = [repo("a/one", 900), repo("z/old", 5000), repo("b/two", 300)]
        self.created = {}  # 주인 → 계정 만든 때(없으면 오래된 계정)
        self.readmes = []
        self.new = []  # 새로 생긴 에이전트 도구 검색 결과
        self.verdicts = {}  # 이름 → category(없으면 ok)
        self.summarize_calls = []
        monkeypatch.setattr(cli, "run_push", self._push)
        monkeypatch.setattr(slack.requests, "post", self._post)
        monkeypatch.setattr(trending, "fetch", self._fetch)
        monkeypatch.setattr(
            github, "owner_created", lambda owner: self.created.get(owner, dt.datetime(2015, 1, 1, tzinfo=dt.UTC))
        )
        monkeypatch.setattr(github, "readme", self._readme)
        monkeypatch.setattr(github, "search_new", lambda now: (list(self.new), 0))
        monkeypatch.setattr(summarize, "summarize_all", self._summarize_all)
        monkeypatch.setattr(timeutil, "now_utc", lambda: NOW)
        monkeypatch.setenv("SLACK_WEBHOOK_URL", WEBHOOK)
        for name in ("SLACK_BOT_TOKEN", "SLACK_CHANNEL_ID", "GITHUB_STEP_SUMMARY"):
            monkeypatch.delenv(name, raising=False)

    def _push(self, message, files, lock=False):
        snap = {f.name: (f.read_text(encoding="utf-8") if f.exists() else None) for f in files}
        self.pushes.append((message, snap))
        self.locks.append(lock)
        n = len(self.pushes)
        if n in self.push_locked_at:
            return cli.PUSH_LOCKED
        return 1 if n in self.push_fail_at else 0

    def _post(self, url, json=None, timeout=None, headers=None):
        self.posts.append((url, json, timeout))
        self.headers.append(headers)
        if isinstance(self.post_result, Exception):
            raise self.post_result
        return self.post_result

    def _fetch(self):
        if isinstance(self.trending, Exception):
            raise self.trending
        return list(self.trending)

    def _readme(self, name):
        self.readmes.append(name)
        return f"# {name}"

    def _summarize_all(self, items, **_kw):
        self.summarize_calls.append(items)
        usage = summarize.Usage(calls=len(items), seconds=30.0, cost=0.3)
        results = []
        for it in items:
            cat = self.verdicts.get(it["name"], "ok")
            summary = f"{it['name']}는 쓸 만한 도구다." if cat == "ok" else ""
            results.append({**{k: v for k, v in it.items() if k != "readme"}, "category": cat, "summary": summary})
        return results, usage

    def run(self, *args):
        return cli.main(
            ["--data-dir", str(self.data), "--work-dir", str(self.work), "--config-dir", str(self.config), *args]
        )

    def state(self):
        return store.load_json(self.data / store.STATE_FILE, None)

    def last(self):
        return store.load_json(self.data / store.LAST_MESSAGE_FILE, None)

    def stage(self):
        p = self.work / cli.STAGE_FILE
        return p.read_text(encoding="utf-8").strip() if p.exists() else None

    def candidates(self):
        return store.load_json(self.work / cli.CANDIDATES_FILE, None)

    def digest(self):
        return store.load_json(self.work / cli.DIGEST_FILE, None)

    def put_digest(self, digest=DIGEST):
        store.save_json(self.work / cli.DIGEST_FILE, digest)


@pytest.fixture
def w(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


# --- prepare ---


def test_prepare_drops_seen_and_sorts_by_stars(w):
    w.trending.append(repo("e/top", 2000))
    assert w.run("prepare") == 0
    cand = w.candidates()
    assert cand["today"] == TODAY
    assert [i["name"] for i in cand["items"]] == ["e/top", "a/one", "b/two"]  # z/old는 이미 봄
    assert cand["items"][0]["readme"] == "# e/top" and cand["rejected"] == []


def test_prepare_caps_candidates(w):
    w.trending = [repo(f"o/r{n}", n) for n in range(1, 31)]
    assert w.run("prepare") == 0
    items = w.candidates()["items"]
    assert len(items) == cli.MAX_CANDIDATES and items[0]["name"] == "o/r30"


def test_prepare_holds_new_accounts(w):
    w.created = {"a": NOW - dt.timedelta(days=3), "b": NOW - dt.timedelta(days=cli.NEW_ACCOUNT_DAYS + 1)}
    assert w.run("prepare") == 0
    cand = w.candidates()
    assert [i["name"] for i in cand["items"]] == ["b/two"]
    assert cand["rejected"] == [{**repo("a/one", 900), "source": "trending", "heat": 900, "category": "new_account"}]
    assert "a/one" not in w.readmes  # 거른 것은 README도 받지 않음


def new_tool(name, stars, age_days):
    return {
        **repo(name, 0),
        "stars_today": None,
        "stars_total": stars,
        "age_days": age_days,
        "source": "new",
        "heat": stars // age_days,
    }


def test_prepare_merges_new_tools_by_daily_stars(w):
    # 새 도구는 하루 평균 별(heat)로 Trending의 오늘 별과 함께 줄 선다. 둘 다 있으면 Trending 것
    w.new = [new_tool("m/mcp", 2800, 4), new_tool("b/two", 9000, 1), new_tool("z/old", 500, 2)]
    assert w.run("prepare") == 0
    items = w.candidates()["items"]
    assert [(i["name"], i["source"], i["heat"]) for i in items] == [
        ("a/one", "trending", 900),
        ("m/mcp", "new", 700),
        ("b/two", "trending", 300),
    ]


def test_summarize_orders_picks_by_heat(w):
    w.new = [new_tool("m/mcp", 2800, 4)]
    assert w.run("prepare") == 0 and w.run("summarize") == 0
    assert [p["name"] for p in w.digest()["picks"]] == ["a/one", "m/mcp", "b/two"]


def test_prepare_skips_day_off(w, monkeypatch):
    monkeypatch.setattr(timeutil, "now_utc", lambda: dt.datetime(2026, 12, 12, 0, 30, tzinfo=dt.UTC))  # 토요일
    assert w.run("prepare") == 0
    assert (w.work / cli.SKIP_FILE).exists() and w.candidates() is None


def test_prepare_skips_when_posted_today(w):
    store.save_json(w.data / store.STATE_FILE, {**BEFORE, "posted_dates": ["2026-12-07", TODAY]})
    assert w.run("prepare") == 0
    assert (w.work / cli.SKIP_FILE).exists()


def test_prepare_preview_ignores_day_checks(w):
    store.save_json(w.data / store.STATE_FILE, {**BEFORE, "posted_dates": [TODAY]})
    assert w.run("prepare", "--preview") == 0
    assert not (w.work / cli.SKIP_FILE).exists() and len(w.candidates()["items"]) == 2


def test_prepare_trending_failure_exits_1(w, capsys):
    w.trending = trending.TrendingError("Trending 페이지에서 저장소를 하나도 읽지 못함")
    assert w.run("prepare") == 1
    assert "하나도 읽지 못함" in capsys.readouterr().out


def test_prepare_clears_old_work(w):
    w.put_digest()
    (w.work / cli.STAGE_FILE).write_text("done\n", encoding="utf-8")
    assert w.run("prepare") == 0
    assert w.digest() is None and w.stage() is None


# --- summarize ---


def test_summarize_picks_ok_and_records_rejects(w, capsys):
    w.trending = [repo("a/one", 900), repo("c/bad", 800), repo("d/new", 700), repo("f/err", 600), repo("b/two", 300)]
    w.created = {"d": NOW - dt.timedelta(days=1)}
    w.verdicts = {"c/bad": "hacking_or_redteam", "f/err": "error"}
    assert w.run("prepare") == 0 and w.run("summarize") == 0
    d = w.digest()
    assert [p["name"] for p in d["picks"]] == ["a/one", "b/two"]
    assert [r["name"] for r in d["rejected"]] == ["c/bad"]  # error는 기록하지 않음
    assert [r["name"] for r in d["held"]] == ["d/new"]
    assert "readme" not in d["picks"][0]
    out = capsys.readouterr().out
    assert "소개할 것 2개 · 거른 것 1개 · 보류 1개" in out and "Claude 부름 4번" in out


def test_summarize_caps_picks(w):
    w.trending = [repo(f"o/r{n}", n) for n in range(1, 13)]
    assert w.run("prepare") == 0 and w.run("summarize") == 0
    picks = w.digest()["picks"]
    assert len(picks) == cli.MAX_PICKS and picks[0]["name"] == "o/r12"


def test_summarize_no_candidates_does_not_call_claude(w):
    w.trending = [repo("z/old", 5000)]
    assert w.run("prepare") == 0 and w.run("summarize") == 0
    assert w.summarize_calls == [] and w.digest()["picks"] == []


def test_summarize_skip_day(w):
    (w.work / cli.SKIP_FILE).write_text("쉬는 날\n", encoding="utf-8")
    assert w.run("summarize") == 0 and w.summarize_calls == []


def test_summarize_error_exits_1(w, monkeypatch, capsys):
    def boom(items, **_kw):
        raise summarize.SummarizeError("claude 명령을 찾을 수 없습니다")

    monkeypatch.setattr(summarize, "summarize_all", boom)
    assert w.run("prepare") == 0 and w.run("summarize") == 1
    assert "claude 명령" in capsys.readouterr().out and w.digest() is None


def test_summarize_without_prepare_fails(w):
    assert w.run("summarize") == 1


# --- send(웹훅 바로) ---


def expected_after():
    return state_after(BEFORE, DIGEST)


def test_state_after_records_picks_and_rejects_not_held():
    after = expected_after()
    assert after["seen"] == {"a/one": TODAY, "b/two": TODAY, "c/bad": TODAY, "z/old": "2026-12-07"}
    assert after["posted_dates"] == ["2026-12-07", TODAY] and after["pending"] is None


def test_send_success_two_pushes(w):
    w.put_digest()
    assert w.run("send") == 0
    (_, lock), (rec_msg, rec) = w.pushes
    locked = json.loads(lock["state.json"])
    assert locked["pending"] == {"date": TODAY, "state_after": expected_after()}
    assert locked["seen"] == BEFORE["seen"]
    assert json.loads(lock["last_message.json"])["text"] == render.render(DIGEST)
    assert json.loads(rec["state.json"]) == expected_after()
    assert "저장소 2개" in rec_msg
    assert w.state() == expected_after() and w.stage() == cli.STAGE_DONE
    assert w.locks == [True, False]
    url, payload, _ = w.posts[0]
    assert url == WEBHOOK
    assert payload["text"] == render.render(DIGEST) and payload["blocks"] == render.to_blocks(DIGEST)
    assert payload["unfurl_links"] is False
    assert w.last() == {"text": render.render(DIGEST), "blocks": render.to_blocks(DIGEST)}


def test_send_no_picks_records_without_posting(w, capsys):
    w.put_digest({**DIGEST, "picks": []})
    assert w.run("send") == 0
    assert w.posts == [] and len(w.pushes) == 1 and w.locks == [True]
    assert "올릴 저장소 없음" in w.pushes[0][0]
    assert TODAY in w.state()["posted_dates"] and "c/bad" in w.state()["seen"]
    assert "새로 뜬 저장소가 없어" in capsys.readouterr().out


def test_send_no_picks_push_failure_exits_1(w):
    w.put_digest({**DIGEST, "picks": []})
    w.push_fail_at = {1}
    assert w.run("send") == 1


@pytest.mark.parametrize("result", [Resp(500, "server_error"), Resp(404, "no_service"), refused()])
def test_send_certain_failure_clears_pending(w, result):
    w.put_digest()
    store.save_json(w.data / store.LAST_MESSAGE_FILE, {"text": "지난 메시지", "blocks": []})
    w.post_result = result
    assert w.run("send") == 1
    assert len(w.pushes) == 2
    assert w.state() == BEFORE and w.last() == {"text": "지난 메시지", "blocks": []}
    assert w.stage() == cli.STAGE_CLEARED


def test_send_certain_failure_without_previous_message_removes_file(w):
    w.put_digest()
    w.post_result = Resp(403, "invalid_token")
    assert w.run("send") == 1
    assert w.last() is None and w.pushes[1][1]["last_message.json"] is None


def test_send_unknown_keeps_pending_and_message(w):
    w.put_digest()
    w.post_result = requests.ReadTimeout()
    assert w.run("send") == 1
    assert len(w.pushes) == 1 and w.state()["pending"]["date"] == TODAY
    assert w.last()["text"] == render.render(DIGEST) and w.stage() == cli.STAGE_UNKNOWN


def test_send_lock_failure_does_not_send(w):
    w.put_digest()
    w.push_fail_at = {1}
    assert w.run("send") == 1
    assert w.posts == [] and w.stage() is None


def test_send_lock_blocked_ends_quietly(w, capsys):
    w.put_digest()
    w.push_locked_at = {1}
    assert w.run("send") == 0
    assert w.posts == [] and "다른 실행이 이미 올렸거나 올리는 중" in capsys.readouterr().out


def test_send_record_push_failure(w):
    w.put_digest()
    w.push_fail_at = {2}
    assert w.run("send") == 1
    assert len(w.posts) == 1 and w.stage() == cli.STAGE_SENT


def test_send_preview_prints_only(w, capsys):
    w.put_digest()
    assert w.run("send", "--preview") == 0
    assert w.pushes == [] and w.posts == [] and w.state() == BEFORE and w.last() is None
    out = capsys.readouterr().out
    assert "## 미리보기(보내지 않음)" in out and "1. *<https://github.com/a/one|a/one>* ⭐ 오늘 +900" in out


def test_send_skip_day(w):
    (w.work / cli.SKIP_FILE).write_text("쉬는 날\n", encoding="utf-8")
    assert w.run("send") == 0 and w.pushes == [] and w.posts == []


def test_send_missing_webhook_fails_before_lock(w, monkeypatch):
    w.put_digest()
    monkeypatch.delenv("SLACK_WEBHOOK_URL")
    assert w.run("send") == 1 and w.pushes == []


def test_unknown_then_next_day_prepare_settles_and_skips_seen(w, monkeypatch):
    w.put_digest()
    w.post_result = requests.ReadTimeout()
    w.run("send")
    monkeypatch.setattr(timeutil, "now_utc", lambda: dt.datetime(2026, 12, 9, 0, 30, tzinfo=dt.UTC))
    w.trending = [repo("a/one", 900), repo("g/fresh", 100)]
    assert w.run("prepare") == 0
    assert w.state()["pending"] is None and TODAY in w.state()["posted_dates"]
    assert [i["name"] for i in w.candidates()["items"]] == ["g/fresh"]


def test_same_day_rerun_after_unknown_is_skipped(w):
    w.put_digest()
    w.post_result = requests.ReadTimeout()
    w.run("send")
    assert w.run("prepare") == 0 and (w.work / cli.SKIP_FILE).exists()


def test_held_repo_comes_back_later(w, monkeypatch):
    w.trending = [repo("d/new", 700)]
    w.created = {"d": NOW - dt.timedelta(days=1)}
    assert w.run("prepare") == 0 and w.run("summarize") == 0 and w.run("send") == 0
    assert "d/new" not in w.state()["seen"]
    monkeypatch.setattr(timeutil, "now_utc", lambda: NOW + dt.timedelta(days=15))
    assert w.run("prepare") == 0
    assert [i["name"] for i in w.candidates()["items"]] == ["d/new"]


# --- resend · 실패 알림 ---


def test_resend_posts_last_message_without_state_change(w):
    store.save_json(w.data / store.LAST_MESSAGE_FILE, {"text": "글", "blocks": [{"type": "divider"}]})
    assert w.run("resend") == 0
    assert w.posts[0][1]["text"] == "글" and w.posts[0][1]["blocks"] == [{"type": "divider"}]
    assert w.pushes == [] and w.state() == BEFORE


def test_resend_without_message_fails(w):
    assert w.run("resend") == 1 and w.posts == []


RUN_URL = "https://github.com/huni124/github-trending-bot/actions/runs/1"


@pytest.mark.parametrize(
    "stage,head",
    [
        (None, cli.FAIL_BEFORE),
        (cli.STAGE_CLEARED, cli.FAIL_BEFORE),
        (cli.STAGE_SENT, cli.FAIL_RECORD),
        (cli.STAGE_SCHEDULED, cli.FAIL_RECORD_SCHEDULED),
        (cli.STAGE_LOCKED, cli.FAIL_UNKNOWN),
        (cli.STAGE_UNKNOWN, cli.FAIL_UNKNOWN),
    ],
)
def test_notify_failure_texts(w, stage, head):
    if stage:
        (w.work / cli.STAGE_FILE).write_text(stage + "\n", encoding="utf-8")
    assert w.run("notify-failure", RUN_URL) == 0
    assert w.posts[0][1]["text"] == f"{head} — <{RUN_URL}|실행 기록>" and "blocks" not in w.posts[0][1]


def test_failure_heads():
    assert cli.FAIL_BEFORE == "오늘 GitHub 트렌딩 소개를 만들지 못했습니다"
    assert "10시가 지나 채널을 확인해 주세요(없으면 수동 실행 resend)" in cli.FAIL_UNKNOWN


def test_notify_failure_done_stays_quiet(w):
    (w.work / cli.STAGE_FILE).write_text(cli.STAGE_DONE + "\n", encoding="utf-8")
    assert w.run("notify-failure", RUN_URL) == 0 and w.posts == []


def test_notify_failure_odd_url_has_no_link(w):
    assert w.run("notify-failure", "https://evil.example/x") == 0
    assert w.posts[0][1]["text"] == cli.FAIL_BEFORE


def test_error_with_url_not_printed(w, capsys):
    w.put_digest()
    w.post_result = refused(WEBHOOK)
    assert w.run("send") == 1
    out = capsys.readouterr()
    assert "SECRETPATH" not in out.out + out.err


@pytest.mark.parametrize("command", [["resend"], ["notify-failure", RUN_URL]])
def test_real_command_output_has_no_webhook_path(tmp_path, command):
    data, work = tmp_path / "data", tmp_path / "work"
    data.mkdir()
    work.mkdir()
    store.save_json(data / store.LAST_MESSAGE_FILE, {"text": "지난 메시지", "blocks": []})
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "SLACK_WEBHOOK_URL": "https://127.0.0.1:9/services/T000/B000/SECRETPATH",
    }
    proc = subprocess.run(
        [sys.executable, "-m", "trendbot", "--data-dir", str(data), "--work-dir", str(work), *command],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 1
    assert "SECRETPATH" not in proc.stdout + proc.stderr and "슬랙 게시 실패" in proc.stdout + proc.stderr


def test_run_push_returns_script_exit_code(tmp_path, monkeypatch):
    for code in (0, 1, 3):
        script = tmp_path / f"push{code}.sh"
        script.write_text(f"exit {code}\n", encoding="utf-8")
        monkeypatch.setattr(cli, "PUSH_SCRIPT", script)
        assert cli.run_push("메시지", [tmp_path / "x"], lock=True) == code


# --- 10:00 예약(슬랙 봇 토큰) ---

BOT = "xoxb-1111-2222-SECRETBOT"
CHANNEL = "C0123456789"
TEN_KST = dt.datetime(2026, 12, 8, 1, 0, tzinfo=dt.UTC)


def kst(hms):
    h, m, s = (int(x) for x in hms.split(":"))
    return dt.datetime(2026, 12, 8, h, m, s, tzinfo=timeutil.KST).astimezone(dt.UTC)


def scheduled_ok():
    body = {"ok": True, "channel": CHANNEL, "scheduled_message_id": "Q1", "post_at": str(int(TEN_KST.timestamp()))}
    return Resp(200, json.dumps(body))


@pytest.fixture
def bot(w, monkeypatch):
    monkeypatch.setenv("SLACK_BOT_TOKEN", BOT)
    monkeypatch.setenv("SLACK_CHANNEL_ID", CHANNEL)
    w.post_result = scheduled_ok()
    w.now = lambda hms: monkeypatch.setattr(timeutil, "now_utc", lambda: kst(hms))
    w.now("09:31:20")
    w.put_digest()
    return w


def test_post_at_is_ten_kst():
    assert cli.post_at_for(TODAY) == TEN_KST


def test_before_ten_schedules_at_ten(bot, capsys):
    assert bot.run("send") == 0
    url, payload, _ = bot.posts[0]
    assert url == slack.SCHEDULE_URL and bot.headers[0] == {"Authorization": f"Bearer {BOT}"}
    assert payload["channel"] == CHANNEL and payload["post_at"] == int(TEN_KST.timestamp())
    assert payload["blocks"] == render.to_blocks(DIGEST)
    assert bot.stage() == cli.STAGE_DONE and "10:00 예약" in bot.pushes[1][0]
    out = capsys.readouterr().out
    assert "성공: 10:00 예약" in out and BOT not in out


def posted_ok():
    return Resp(200, json.dumps({"ok": True, "channel": CHANNEL, "ts": "1796632081.454979"}))


@pytest.mark.parametrize("hms", ["09:59:00", "09:59:30", "10:00:00", "10:16:00"])
def test_too_close_or_past_ten_posts_now_as_bot(bot, hms, capsys):
    # 바로 올릴 때도 봇으로 — 웹훅 글은 봇 토큰으로도 못 지워서(cant_delete_message, 2026-12-07)
    bot.post_result = posted_ok()
    bot.now(hms)
    assert bot.run("send") == 0
    url, payload, _ = bot.posts[0]
    assert url == slack.POST_MESSAGE_URL and bot.headers[0] == {"Authorization": f"Bearer {BOT}"}
    assert payload["channel"] == CHANNEL and "post_at" not in payload
    assert payload["blocks"] == render.to_blocks(DIGEST) and payload["unfurl_links"] is False
    assert bot.stage() == cli.STAGE_DONE
    assert "바로 올림(10시가 다 됐거나 지남)" in capsys.readouterr().out


@pytest.mark.parametrize("result", [Resp(200, json.dumps({"ok": False, "error": "not_in_channel"})), Resp(500)])
def test_bot_post_certain_failure_clears_pending(bot, result, capsys):
    bot.now("10:16:00")
    bot.post_result = result
    assert bot.run("send") == 1
    assert bot.state() == BEFORE and bot.stage() == cli.STAGE_CLEARED
    out = capsys.readouterr().out
    assert "슬랙 게시 실패" in out and BOT not in out


@pytest.mark.parametrize("result", [Resp(200, "not json"), requests.ReadTimeout()])
def test_bot_post_unknown_keeps_pending(bot, result):
    bot.now("10:16:00")
    bot.post_result = result
    assert bot.run("send") == 1
    assert bot.state()["pending"]["date"] == TODAY and bot.stage() == cli.STAGE_UNKNOWN


def test_without_bot_token_posts_now(w, monkeypatch, capsys):
    monkeypatch.setattr(timeutil, "now_utc", lambda: kst("09:31:20"))
    w.put_digest()
    assert w.run("send") == 0
    assert w.posts[0][0] == WEBHOOK and "봇 토큰이 없어 웹훅으로" in capsys.readouterr().out


@pytest.mark.parametrize("result", [Resp(200, json.dumps({"ok": False, "error": "not_in_channel"})), Resp(500)])
def test_schedule_certain_failure_clears_pending(bot, result, capsys):
    bot.post_result = result
    assert bot.run("send") == 1
    assert bot.state() == BEFORE and bot.stage() == cli.STAGE_CLEARED
    out = capsys.readouterr().out
    assert "슬랙 예약 실패" in out and BOT not in out


@pytest.mark.parametrize("result", [Resp(200, "not json"), requests.ReadTimeout()])
def test_schedule_unknown_keeps_pending(bot, result):
    bot.post_result = result
    assert bot.run("send") == 1
    assert bot.state()["pending"]["date"] == TODAY and bot.stage() == cli.STAGE_UNKNOWN


def test_scheduled_but_record_push_fails(bot, capsys):
    bot.push_fail_at = {2}
    assert bot.run("send") == 1
    assert bot.stage() == cli.STAGE_SCHEDULED and "10:00 예약은 걸렸지만" in capsys.readouterr().out


@pytest.mark.parametrize("token,channel", [("xoxp-user-token", CHANNEL), (BOT, ""), (BOT, "#general")])
def test_bad_bot_settings_fail_before_lock(bot, monkeypatch, token, channel, capsys):
    monkeypatch.setenv("SLACK_BOT_TOKEN", token)
    monkeypatch.setenv("SLACK_CHANNEL_ID", channel)
    assert bot.run("send") == 1
    assert bot.pushes == [] and bot.posts == []
    out = capsys.readouterr().out
    assert BOT not in out and "xoxp-user-token" not in out
