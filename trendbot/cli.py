"""명령 입구: `python -m trendbot <명령>`.

prepare(Trending 읽기 · 거르기 · README) → summarize(Claude) → send(10:00 예약 또는 바로 올림 → 기록).
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
WORK_DIR = ROOT / "work"
CONFIG_DIR = ROOT / "config"

CANDIDATES_FILE = "candidates.json"
DIGEST_FILE = "digest.json"
SKIP_FILE = "skip"
STAGE_FILE = "stage"  # send가 어디까지 갔나 — notify-failure가 보고 문구를 고른다
WORK_FILES = [SKIP_FILE, CANDIDATES_FILE, DIGEST_FILE, STAGE_FILE]
PUSH_SCRIPT = ROOT / "scripts" / "push_data.sh"
PUSH_OK = 0
PUSH_LOCKED = 3  # 자물쇠에 막힘 — 그사이 다른 실행이 올렸거나 올리는 중

MAX_CANDIDATES = 25  # Claude에 묻는 저장소 수 상한(heat 차례) — 시간 · 사용량 상한
MAX_PICKS = 10  # 하루에 소개하는 수 상한(사용자 결정: 채우려고 다른 목록을 끌어오지 않는다)
NEW_ACCOUNT_DAYS = 14  # 주인 계정이 이보다 젊으면 별 조작 의심으로 거른다

# send 단계(stage 파일 값)
STAGE_LOCKED = "locked"  # 올리는 중 표시를 푸시함, 보내기 결과는 아직
STAGE_SENT = "sent"  # 웹훅 200, 기록 푸시 전(또는 실패)
STAGE_SCHEDULED = "scheduled"  # 슬랙이 10:00 예약을 받음, 기록 푸시 전(또는 실패)
STAGE_DONE = "done"  # 기록 푸시까지 끝
STAGE_CLEARED = "cleared"  # 확실한 실패, 올리는 중 표시를 지워 푸시함
STAGE_UNKNOWN = "unknown"  # 응답 시간 초과 — 올라갔는지 모름

FAIL_BEFORE = "오늘 GitHub 트렌딩 소개를 만들지 못했습니다"
FAIL_RECORD = "오늘 GitHub 트렌딩 소개는 올라갔지만 기록 저장에 실패했습니다"
FAIL_RECORD_SCHEDULED = "오늘 GitHub 트렌딩 소개는 10시에 올라가도록 예약됐지만 기록 저장에 실패했습니다"
# 예약된 글은 10:00에야 채널에 보인다 — 그 전에 보고 resend하면 10시에 한 번 더 올라간다
FAIL_UNKNOWN = (
    "오늘 GitHub 트렌딩 소개가 올라갔는지 확인하지 못했습니다. "
    "10시가 지나 채널을 확인해 주세요(없으면 수동 실행 resend)"
)
TEXT_ONLY = " (글로만 보냄: 슬랙 블록을 받지 않아서)"

# 게시 시각: 평일 10:00 KST 정각(개발 용어 · AI 뉴스 봇과 통일 — 2026-12-07 사용자 결정).
POST_HOUR_KST = 10
LATE_MARGIN = dt.timedelta(seconds=60)


def write_summary(text: str) -> None:
    """실행 요약: GitHub Actions면 `$GITHUB_STEP_SUMMARY`, 아니면 표준 출력."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)


def reset_work(work_dir: Path) -> None:
    work_dir.mkdir(parents=True, exist_ok=True)
    for name in WORK_FILES:
        (work_dir / name).unlink(missing_ok=True)


def _skip(work_dir: Path, reason: str) -> int:
    (work_dir / SKIP_FILE).write_text(reason + "\n", encoding="utf-8")
    write_summary(f"## 고르기\n\n건너뜀: {reason}")
    return 0


def cmd_prepare(args: argparse.Namespace) -> int:
    from . import github, store, timeutil, trending
    from .calendar_kr import is_workday, load_overrides
    from .state import load_state, posted_today, save_state, seen_names, settle_pending

    reset_work(args.work_dir)
    now = timeutil.now_utc()
    today = timeutil.kst_date(now)
    # 지난 날 «올리는 중» 표시를 기록으로 옮겨 디스크에 둔다 — send가 이 기록 위에 오늘 것을 더하고 함께 푸시한다
    state = settle_pending(load_state(args.data_dir), today)
    if not args.preview:
        save_state(args.data_dir, state)
    if not args.preview:
        if not is_workday(today, load_overrides(args.config_dir)):
            return _skip(args.work_dir, f"{today} 쉬는 날")
        if posted_today(state, today):
            return _skip(args.work_dir, f"{today} 이미 올렸거나 올리는 중")
    try:
        repos = trending.fetch()
    except trending.TrendingError as e:
        write_summary(f"## 고르기\n\n실패: {e}")
        return 1
    new, failed_searches = github.search_new(now)
    # 같은 저장소가 둘 다에 있으면 Trending 것(오늘 별)을 쓴다
    pool = {r["name"]: {**r, "source": "trending", "heat": r["stars_today"]} for r in repos}
    for r in new:
        pool.setdefault(r["name"], r)
    seen = seen_names(state)
    fresh = sorted((r for r in pool.values() if r["name"] not in seen), key=lambda r: -r["heat"])
    items, rejected = [], []
    for repo in fresh[:MAX_CANDIDATES]:
        created = github.owner_created(repo["name"].split("/")[0])
        if created is not None and now - created < dt.timedelta(days=NEW_ACCOUNT_DAYS):
            rejected.append({**repo, "category": "new_account"})
            continue
        items.append({**repo, "readme": github.readme(repo["name"])})
    store.save_json(args.work_dir / CANDIDATES_FILE, {"today": today.isoformat(), "items": items, "rejected": rejected})
    write_summary(
        "\n".join(
            [
                "## 고르기",
                "",
                f"- 오늘: {today}",
                f"- Trending {len(repos)}개 + 새로 생긴 에이전트 도구 {len(new)}개"
                + (f"(검색 {failed_searches}번 실패)" if failed_searches else ""),
                f"- 그중 처음 보는 것 {len(fresh)}개(하루 별 많은 차례로 {MAX_CANDIDATES}개까지 봄)",
                f"- Claude에 물을 것 {len(items)}개 · 새 계정이라 거름 {len(rejected)}개",
            ]
        )
    )
    return 0


def heat(r: dict) -> int:
    """차례 값 — Trending은 오늘 별, 새 도구는 하루 평균 별."""
    return int(r.get("heat") if r.get("heat") is not None else (r.get("stars_today") or 0))


def cmd_summarize(args: argparse.Namespace) -> int:
    from . import store
    from .summarize import ERROR, OK, SummarizeError, summarize_all

    if (args.work_dir / SKIP_FILE).exists():
        print("오늘은 건너뛰는 날이라 요약하지 않습니다.")
        return 0
    cand = store.load_json(args.work_dir / CANDIDATES_FILE, None)
    if cand is None:
        print(f"요약 실패: work/{CANDIDATES_FILE}이 없습니다(prepare 먼저)", file=sys.stderr)
        return 1
    try:
        results, usage = summarize_all(cand["items"]) if cand["items"] else ([], None)
    except SummarizeError as e:
        write_summary(f"## 요약\n\n요약 실패: {e}")
        return 1
    ok = sorted((r for r in results if r["category"] == OK), key=heat, reverse=True)
    picks = ok[:MAX_PICKS]
    # Claude가 거른 것은 기록한다(다시 묻지 않게). 부르기 실패 · 상한 밖 ok는 기록하지 않아 다음에 다시 후보
    rejected = [r for r in results if r["category"] not in (OK, ERROR)]
    # 새 계정은 보류만 한다(기록 안 함) — 계정이 자란 뒤에도 Trending에 있으면 그때 다시 본다
    held = cand["rejected"]
    digest = {"today": cand["today"], "picks": picks, "rejected": rejected, "held": held}
    store.save_json(args.work_dir / DIGEST_FILE, digest)
    lines = ["## 요약", "", f"- 소개할 것 {len(picks)}개 · 거른 것 {len(rejected)}개 · 보류 {len(held)}개"]
    lines += [f"  - 거름: {r['name']} ({r['category']})" for r in rejected]
    lines += [f"  - 보류: {r['name']} ({r['category']})" for r in held]
    if usage:
        lines.append(usage.line())
        lines += [f"  - 실패: {n}" for n in usage.notes]
    write_summary("\n".join(lines))
    return 0


def run_push(message: str, files: list[Path], lock: bool = False) -> int:
    """`scripts/push_data.sh`로 커밋 · 푸시(부딪치면 받아 합쳐 3번까지). 스크립트 끝 코드를 돌려준다."""
    cmd = ["bash", str(PUSH_SCRIPT), *(["--lock"] if lock else []), message, *[str(f) for f in files]]
    return subprocess.run(cmd, check=False).returncode


def _set_stage(work_dir: Path, stage: str) -> None:
    (work_dir / STAGE_FILE).write_text(stage + "\n", encoding="utf-8")


def post_at_for(today: str) -> dt.datetime:
    """그날(KST 날짜) 게시 시각 — UTC로."""
    from . import timeutil

    d = dt.date.fromisoformat(today)
    return dt.datetime(d.year, d.month, d.day, POST_HOUR_KST, tzinfo=timeutil.KST).astimezone(timeutil.UTC)


def cmd_send(args: argparse.Namespace) -> int:
    from . import slack, store, timeutil
    from .render import render, to_blocks
    from .state import load_state, save_state, state_after

    if (args.work_dir / SKIP_FILE).exists():
        print("오늘은 건너뛰는 날이라 보내지 않습니다.")
        return 0
    digest = store.load_json(args.work_dir / DIGEST_FILE, None)
    if digest is None:
        print(f"보내기 실패: work/{DIGEST_FILE}이 없습니다(summarize 먼저)", file=sys.stderr)
        return 1
    state_file = args.data_dir / store.STATE_FILE
    if not digest["picks"]:
        if args.preview:
            write_summary("## 미리보기(보내지 않음)\n\n오늘은 새로 뜬 저장소가 없어 올리지 않습니다.")
            return 0
        # 올릴 것은 없지만 거른 것 · 오늘 끝남은 기록한다(다시 시켜도 Claude를 또 부르지 않게)
        save_state(args.data_dir, state_after(load_state(args.data_dir), digest))
        if run_push(f"게시 {digest['today']}: 올릴 저장소 없음", [state_file], lock=True) not in (PUSH_OK, PUSH_LOCKED):
            write_summary("## 보내기\n\n올릴 저장소가 없었지만 기록을 푸시하지 못했습니다")
            return 1
        write_summary("## 보내기\n\n오늘은 새로 뜬 저장소가 없어 올리지 않았습니다")
        return 0
    message, blocks = render(digest), to_blocks(digest)
    if args.preview:
        write_summary("## 미리보기(보내지 않음)\n\n```\n" + message + "\n```")
        return 0

    try:
        url = slack.webhook_from_env()
        bot = slack.bot_from_env()
    except slack.SlackError as e:
        write_summary(f"## 보내기\n\n{e}")
        return 1
    post_at = post_at_for(digest["today"])
    scheduled = bot is not None and post_at - timeutil.now_utc() > LATE_MARGIN
    if scheduled:
        how = "10:00 예약"
    elif bot is None:
        how = f"바로 올림({slack.BOT_TOKEN_ENV} 봇 토큰이 없어 웹훅으로)"
    else:
        how = "바로 올림(10시가 다 됐거나 지남)"

    last_file = args.data_dir / store.LAST_MESSAGE_FILE
    before = load_state(args.data_dir)
    last_before = last_file.read_text(encoding="utf-8") if last_file.exists() else None
    files = [state_file, last_file]

    # 1. 올리는 중 표시(자물쇠) — 마지막 메시지도 함께 실어 «모름»일 때 resend로 되살릴 수 있게
    pending = {"date": digest["today"], "state_after": state_after(before, digest)}
    save_state(args.data_dir, {**before, "pending": pending})
    store.save_json(last_file, {"text": message, "blocks": blocks})
    code = run_push(f"게시 준비 {digest['today']}: 올리는 중 표시", files, lock=True)
    if code == PUSH_LOCKED:
        write_summary("## 보내기\n\n건너뜀: 다른 실행이 이미 올렸거나 올리는 중이라 보내지 않았습니다")
        return 0
    if code != PUSH_OK:
        write_summary("## 보내기\n\n실패: 올리는 중 표시를 푸시하지 못해 보내지 않았습니다")
        return 1
    _set_stage(args.work_dir, STAGE_LOCKED)

    # 2. 보내기 — 10:00 전이면 슬랙에 예약, 아니면 웹훅으로 바로
    try:
        if scheduled:
            token, channel = bot
            slack.schedule(token, channel, int(post_at.timestamp()), message, blocks)
        elif bot is not None:
            slack.post_bot(*bot, message, blocks)  # 봇 글이라 잘못 올라가도 지울 수 있다
        else:
            slack.post(url, message, blocks)
    except slack.SlackUnknown as e:
        _set_stage(args.work_dir, STAGE_UNKNOWN)
        write_summary(f"## 보내기\n\n{e} — 10시가 지나 채널을 확인하고, 없으면 수동 실행 resend")
        return 1
    except slack.SlackError as e:
        save_state(args.data_dir, before)
        if last_before is None:
            last_file.unlink(missing_ok=True)
        else:
            last_file.write_text(last_before, encoding="utf-8")
        if run_push(f"게시 실패 {digest['today']}: 올리는 중 표시 지움", files) == PUSH_OK:
            _set_stage(args.work_dir, STAGE_CLEARED)
        write_summary(f"## 보내기\n\n{e}")
        return 1

    # 3. 기록
    _set_stage(args.work_dir, STAGE_SCHEDULED if scheduled else STAGE_SENT)
    save_state(args.data_dir, state_after(before, digest))
    if run_push(f"게시 {digest['today']}: 저장소 {len(digest['picks'])}개 · {how}", files) != PUSH_OK:
        done = "10:00 예약은 걸렸지만" if scheduled else "올라갔지만"
        write_summary(f"## 보내기\n\n{done} 기록을 푸시하지 못했습니다")
        return 1
    _set_stage(args.work_dir, STAGE_DONE)
    write_summary(f"## 보내기\n\n성공: {how} · 저장소 {len(digest['picks'])}개")
    return 0


def cmd_resend(args: argparse.Namespace) -> int:
    from . import slack, store

    last = store.load_json(args.data_dir / store.LAST_MESSAGE_FILE, None)
    if not last or not last.get("text"):
        print(f"다시 보내기 실패: data/{store.LAST_MESSAGE_FILE}이 비어 있습니다", file=sys.stderr)
        return 1
    try:
        slack.post(slack.webhook_from_env(), last["text"], last.get("blocks"))
    except slack.SlackError as e:
        write_summary(f"## 다시 보내기\n\n{e}")
        return 1
    write_summary("## 다시 보내기\n\n성공: 마지막 메시지를 다시 보냈습니다" + ("" if last.get("blocks") else TEXT_ONLY))
    return 0


def failure_text(stage: str | None, run_url: str) -> str | None:
    """실패 알림 한 줄. 알릴 것이 없으면 None."""
    if stage == STAGE_DONE:
        return None
    if stage in (STAGE_LOCKED, STAGE_UNKNOWN):
        head = FAIL_UNKNOWN
    elif stage == STAGE_SENT:
        head = FAIL_RECORD
    elif stage == STAGE_SCHEDULED:
        head = FAIL_RECORD_SCHEDULED
    else:
        head = FAIL_BEFORE
    if run_url.startswith("https://github.com/") and not any(c in run_url for c in "<>| \n"):
        return f"{head} — <{run_url}|실행 기록>"
    return head


def cmd_notify_failure(args: argparse.Namespace) -> int:
    from . import slack

    stage_file = args.work_dir / STAGE_FILE
    stage = stage_file.read_text(encoding="utf-8").strip() if stage_file.exists() else None
    text = failure_text(stage, args.run_url)
    if text is None:
        print("기록까지 끝난 실행이라 알리지 않습니다.")
        return 0
    try:
        slack.post(slack.webhook_from_env(), text)
    except slack.SlackError as e:
        print(f"실패 알림을 보내지 못했습니다: {e}", file=sys.stderr)
        return 1
    print(f"실패 알림을 보냈습니다: {text.split(' — ')[0]}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="trendbot")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--work-dir", type=Path, default=WORK_DIR)
    parser.add_argument("--config-dir", type=Path, default=CONFIG_DIR)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare", help="Trending을 읽어 처음 보는 저장소를 거르고 README를 붙여 work/에 둔다")
    prep.add_argument("--preview", action="store_true", help="쉬는 날 · 오늘 올림 검사를 건너뜀(기록은 안 바꿈)")
    prep.set_defaults(func=cmd_prepare)
    sub.add_parser("summarize", help="후보마다 Claude에 묻어 work/digest.json을 만든다").set_defaults(
        func=cmd_summarize
    )
    send = sub.add_parser("send", help="work/digest.json을 10:00 예약하거나 바로 올리고 기록한다")
    send.add_argument("--preview", action="store_true", help="보내지 않고 메시지만 찍음(기록 안 바꿈)")
    send.set_defaults(func=cmd_send)
    sub.add_parser("resend", help="data/last_message.json을 그대로 다시 보낸다").set_defaults(func=cmd_resend)
    notify = sub.add_parser("notify-failure", help="게시 실패를 채널에 한 줄로 알린다")
    notify.add_argument("run_url", help="실행 기록 주소")
    notify.set_defaults(func=cmd_notify_failure)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
