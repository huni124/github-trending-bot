"""워크플로 YAML을 읽어 묶음 · 권한 · 시간 한도 · 단계별 환경을 확인한다."""

import re
from pathlib import Path

import pytest
import yaml

WF = Path(__file__).resolve().parent.parent / ".github" / "workflows"
CLAUDE_KEYS = {"CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"}


def load(name):
    data = yaml.safe_load((WF / name).read_text(encoding="utf-8"))
    data["on"] = data.pop(True, data.get("on"))  # YAML 1.1은 on을 참으로 읽음
    return data


def steps(data):
    (job,) = data["jobs"].values()
    return job["steps"]


def step(data, name):
    (found,) = [s for s in steps(data) if s.get("name") == name]
    return found


def secret_keys(s):
    return {k for k, v in (s.get("env") or {}).items() if "secrets." in str(v)}


POST, TEST = load("post.yml"), load("test.yml")


def test_only_two_workflows():
    assert sorted(p.name for p in WF.glob("*.yml")) == ["post.yml", "test.yml"]


def test_post_modes_and_limits():
    # GitHub 예약은 없다 — 바깥 예약 워커(trigger/)가 post 방식으로 시킨다
    assert list(POST["on"]) == ["workflow_dispatch"]
    mode = POST["on"]["workflow_dispatch"]["inputs"]["mode"]
    assert mode["options"] == ["preview", "post", "resend"] and mode["default"] == "preview"
    # 워커가 실행 이름으로 post 실행만 가린다(미리보기를 «오늘 끝»으로 보지 않게)
    assert POST["run-name"] == "게시 · ${{ inputs.mode }}"
    assert POST["concurrency"] == {
        "group": "${{ inputs.mode == 'post' && 'trendbot-post' || 'trendbot-post-manual' }}",
        "cancel-in-progress": False,
    }
    assert POST["permissions"] == {"contents": "write"}
    assert POST["jobs"]["post"]["timeout-minutes"] == 30
    assert POST["env"]["MODE"] == "${{ inputs.mode }}"


def test_post_step_order():
    names = [s.get("name") for s in steps(POST) if s.get("name")]
    assert names == [
        "다시 보내기",
        "고르기 준비",
        "Node 준비",
        "Claude Code 설치(판 고정)",
        "요약",
        "보내기",
        "실패 알림",
    ]


def test_claude_keys_only_in_summarize_step():
    for s in steps(POST):
        keys = secret_keys(s) & CLAUDE_KEYS
        assert keys == (CLAUDE_KEYS if s.get("name") == "요약" else set()), s.get("name")
    assert set(step(POST, "요약")["env"]) == CLAUDE_KEYS | {"TRENDBOT_MODEL"}


def test_claude_code_pinned_and_no_bare():
    assert step(POST, "Claude Code 설치(판 고정)")["run"] == "npm install -g @anthropic-ai/claude-code@2.1.337"
    for f in WF.glob("*.yml"):
        assert "--bare" not in f.read_text(encoding="utf-8")


def test_github_token_only_in_prepare():
    for s in steps(POST):
        has = "github.token" in str(s.get("env", ""))
        assert has == (s.get("name") == "고르기 준비"), s.get("name")


def test_webhook_only_in_send_resend_notify():
    with_webhook = {s.get("name") for s in steps(POST) if "SLACK_WEBHOOK_URL" in secret_keys(s)}
    assert with_webhook == {"다시 보내기", "보내기", "실패 알림"}
    for s in steps(POST):
        if "SLACK_WEBHOOK_URL" in secret_keys(s):
            assert re.search(r"trendbot (send|resend|notify-failure)", s["run"]), s.get("name")
    assert "env.MODE == 'post'" in step(POST, "보내기")["env"]["SLACK_WEBHOOK_URL"]  # 미리보기엔 안 줌


def test_bot_token_only_in_send_step_for_post_mode():
    with_bot = {s.get("name") for s in steps(POST) if "SLACK_BOT_TOKEN" in secret_keys(s)}
    assert with_bot == {"보내기"}
    env = step(POST, "보내기")["env"]
    assert "env.MODE == 'post'" in env["SLACK_BOT_TOKEN"]
    assert env["SLACK_CHANNEL_ID"] == "${{ vars.SLACK_CHANNEL_ID }}"


def test_no_workflow_or_job_level_secrets():
    for data in (POST, TEST):
        assert "secrets." not in str(data.get("env", ""))
        for job in data["jobs"].values():
            assert "secrets." not in str(job.get("env", ""))
        for s in steps(data):
            assert "secrets." not in s.get("run", ""), s.get("name")


@pytest.mark.parametrize("name", ["Node 준비", "Claude Code 설치(판 고정)", "요약", "보내기"])
def test_skip_day_skips_claude_and_send(name):
    cond = step(POST, name)["if"]
    assert "hashFiles('work/skip') == ''" in cond and "env.MODE != 'resend'" in cond


def test_resend_only_in_resend_mode():
    assert step(POST, "다시 보내기")["if"] == "env.MODE == 'resend'"
    assert step(POST, "고르기 준비")["if"] == "env.MODE != 'resend'"


def test_notify_only_for_post_failures():
    s = step(POST, "실패 알림")
    assert s["if"] == "(failure() || cancelled()) && env.MODE == 'post'"
    assert 'notify-failure "$RUN_URL"' in s["run"]
    assert s["env"]["RUN_URL"].startswith("${{ github.server_url }}/${{ github.repository }}/actions/runs/")


def test_preview_flags_passed():
    assert "prepare --preview" in step(POST, "고르기 준비")["run"]
    assert "send --preview" in step(POST, "보내기")["run"]


def test_test_workflow():
    assert TEST["on"]["push"]["paths-ignore"] == ["data/**"]
    assert TEST["permissions"] == {"contents": "read"}
    runs = " ".join(s.get("run", "") for s in steps(TEST))
    assert "pytest" in runs and "ruff check" in runs and "actionlint" in runs
    trigger = [s for s in steps(TEST) if s.get("working-directory") == "trigger"]
    assert [s["run"] for s in trigger] == ["npm ci", "npm test", "npm run typecheck"]
    assert all(not secret_keys(s) for s in steps(TEST))


def test_actions_pinned():
    for data in (POST, TEST):
        for s in steps(data):
            if "uses" not in s:
                continue
            if s["uses"].startswith("actions/"):
                assert re.fullmatch(r"actions/[\w.-]+@v\d+", s["uses"]), s["uses"]
            else:
                assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", s["uses"]), s["uses"]


def test_checkout_takes_branch_tip():
    (checkout,) = [s for s in steps(POST) if s.get("uses", "").startswith("actions/checkout@")]
    assert checkout.get("with", {}).get("ref") == "${{ github.ref }}"
