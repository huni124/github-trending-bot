"""README «바깥 예약 — 켜기»의 비밀값 넣기 한 줄을 가짜 클립보드로 돌려 본다.

pbpaste · pbcopy · npx는 셸 함수로 흉내 낸다 — 진짜 클립보드 · wrangler에 닿지 않는다.
워커(`trigger/src/index.ts`)와 같은 꼴만 넣는지(앞뒤 빈칸은 다듬고, 안쪽 빈칸 · 줄바꿈은 거절),
값이 화면에 찍히지 않는지, 넣든 안 넣든 클립보드를 비우는지 본다.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

README = Path(__file__).resolve().parent.parent / "README.md"
TOKEN_PREFIX = "github_pat_"  # 워커 index.ts의 TOKEN_PREFIX와 같음
WEBHOOK_PREFIX = "https://hooks.slack.com/services/"
TOKEN = TOKEN_PREFIX + "TESTFAKE123"  # 가짜
WEBHOOK = WEBHOOK_PREFIX + "T000/B000/HOOKFAKEXYZ"  # 가짜
SHELLS = [s for s in ("bash", "zsh") if shutil.which(s)]

FAKES = r"""
pbpaste() { printf '%s' "$FAKE_CLIP"; }
pbcopy() { cat >/dev/null; echo CLIPBOARD_CLEARED; }
npx() { cat > "$OUT_FILE"; echo "NPX $*"; }
"""


def readme_line(secret_name):
    lines = [ln.strip() for ln in README.read_text(encoding="utf-8").splitlines()]
    (found,) = [ln for ln in lines if ln.startswith('v="$(pbpaste') and f"secret put {secret_name}" in ln]
    return found


def run_line(shell, line, clip, tmp_path):
    out = tmp_path / "put.txt"
    argv = [shell, "--noprofile", "--norc", "-c"] if shell == "bash" else [shell, "-f", "-c"]
    res = subprocess.run(
        [*argv, FAKES + line],
        env={"PATH": "/usr/bin:/bin", "FAKE_CLIP": clip, "OUT_FILE": str(out)},
        capture_output=True,
        text=True,
        timeout=20,
    )
    put = out.read_text() if out.exists() else None
    return res, put


def worker_accepts(value, prefix):
    """trigger/src/index.ts의 secret() + tokenShape/webhookShape와 같은 판정(ASCII 빈칸 기준)"""
    v = value.strip()
    return len(v) > len(prefix) and v.startswith(prefix) and not re.search(r"\s", v)


TOKEN_CASES = [
    (TOKEN, TOKEN),
    (f"  {TOKEN} \r\n", TOKEN),
    (f"{TOKEN}\n", TOKEN),
    (TOKEN_PREFIX + "TEST FAKE", None),
    (TOKEN_PREFIX + "TEST\tFAKE", None),
    (f"{TOKEN}\n{TOKEN_PREFIX}OTHERFAKE", None),
    (TOKEN_PREFIX, None),
    ("ghp_TESTFAKE", None),
    (WEBHOOK, None),
    ("", None),
]

WEBHOOK_CASES = [
    (WEBHOOK, WEBHOOK),
    (f" {WEBHOOK}\r\n", WEBHOOK),
    (WEBHOOK_PREFIX, None),
    (WEBHOOK.replace("https://", "http://"), None),
    (WEBHOOK_PREFIX + "T000/B000 HOOKFAKEXYZ", None),
    (TOKEN, None),
    ("", None),
]


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize(
    ("secret_name", "prefix", "clip", "want"),
    [("GH_TOKEN", TOKEN_PREFIX, c, w) for c, w in TOKEN_CASES]
    + [("SLACK_WEBHOOK_URL", WEBHOOK_PREFIX, c, w) for c, w in WEBHOOK_CASES],
)
def test_secret_line_matches_worker_shape(shell, secret_name, prefix, clip, want, tmp_path):
    res, put = run_line(shell, readme_line(secret_name), clip, tmp_path)
    shown = res.stdout + res.stderr
    assert res.returncode == 0, shown
    assert put == want
    assert (put is not None) == worker_accepts(clip, prefix)  # 셸이 넣는 것 = 워커가 받는 것
    if want is not None:
        assert f"NPX wrangler secret put {secret_name}" in res.stdout
    else:
        assert "NPX" not in res.stdout and "넣지 않았습니다" in res.stdout
    assert shown.count("CLIPBOARD_CLEARED") == 1  # 넣든 안 넣든 끝에 한 번 비움
    for secretish in ("TESTFAKE", "HOOKFAKE", "OTHERFAKE"):
        assert secretish not in shown  # 값은 화면에 안 찍힘


@pytest.mark.parametrize("shell", SHELLS)
def test_pasting_the_command_itself_is_refused(shell, tmp_path):
    """한 줄을 README에서 복사하면 클립보드에 명령 글이 든다 — 넣지 않고 다시 하라고 알린다"""
    line = readme_line("GH_TOKEN")
    res, put = run_line(shell, line, line, tmp_path)
    assert put is None
    assert "넣지 않았습니다" in res.stdout and "다시 복사" in res.stdout


def test_readme_says_paste_line_before_copying_value():
    """차례: 한 줄을 먼저 터미널에 붙여 두고(엔터 전) → 값 복사 → 엔터"""
    text = README.read_text(encoding="utf-8")
    keys = text.split("### 열쇠 바꾸기")[0].split("### 켜기")[1]
    assert keys.count("엔터는 아직") >= 2


def test_key_rotation_checks_login_first():
    """한 줄은 파이프로 값을 넘겨 wrangler가 로그인 창을 못 띄운다 — 바꾸기 전에 로그인부터 확인"""
    rotate = README.read_text(encoding="utf-8").split("### 열쇠 바꾸기")[1].split("### ")[0]
    first = rotate.split("\n2.")[0]
    assert "npm ci" in first and "npx wrangler whoami" in first and "npx wrangler login" in first


def test_readme_redirect_and_permission_notes():
    text = README.read_text(encoding="utf-8")
    (row,) = [ln for ln in text.splitlines() if ln.startswith("| 오늘 GitHub 트렌딩 소개 게시를 확인하지 못했습니다")]
    assert "HTTP 301" in row and "GH_REPO" in row  # 저장소 이름이 바뀌면 넘겨주기를 따르지 않음
    assert "HTTP 404" in row and "Actions Read and write" in row  # 열쇠에 권한을 안 더하면 404
    assert "Add permissions" in text  # GitHub 열쇠 화면은 권한을 «더하는» 방식


def test_readme_alert_rows_match_code():
    """README 알림 표의 첫 칸이 코드의 실패 알림 글과 같다"""
    from trendbot import cli

    text = README.read_text(encoding="utf-8")
    for head in (cli.FAIL_BEFORE, cli.FAIL_RECORD, cli.FAIL_RECORD_SCHEDULED, cli.FAIL_UNKNOWN):
        assert f"| {head} |" in text, head
