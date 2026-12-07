"""`scripts/push_data.sh` — 임시 git 저장소(원격 하나 + 내려받은 곳 셋)로 푸시 다시 하기 · 자물쇠를 본다."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "push_data.sh"


def git_env(home: Path) -> dict:
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": os.devnull,  # 이 PC의 git 설정 · 훅이 끼지 않게
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }


class Repo:
    def __init__(self, path: Path, env: dict):
        self.path, self.env = path, env

    def git(self, *args, check=True):
        return subprocess.run(["git", *args], cwd=self.path, env=self.env, check=check, capture_output=True, text=True)

    def write(self, rel: str, value) -> Path:
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, indent=2) + "\n"
        p.write_text(text, encoding="utf-8")
        return p

    def push(self, message, *rels, lock=False):
        args = ["bash", str(self.path / "scripts" / "push_data.sh"), *(["--lock"] if lock else []), message]
        return subprocess.run([*args, *rels], cwd=self.path, env=self.env, capture_output=True, text=True)


STATE0 = {"cutoff": None, "deferred": [], "pending": None, "posted": [], "posted_dates": []}


@pytest.fixture
def world(tmp_path):
    env = git_env(tmp_path)
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], env=env, check=True)
    seed = Repo(tmp_path / "seed", env)
    seed.path.mkdir()
    seed.git("init", "-q", "-b", "main")
    seed.write("data/state.json", STATE0)
    seed.write("data/items.jsonl", "")
    (seed.path / "scripts").mkdir()
    shutil.copy(SCRIPT, seed.path / "scripts" / "push_data.sh")
    seed.git("add", "-A")
    seed.git("commit", "-q", "-m", "처음")
    seed.git("remote", "add", "origin", str(remote))
    seed.git("push", "-q", "origin", "main")

    def clone(name, shallow=False):
        # Actions의 checkout처럼 얕게(최근 커밋 하나) 받을 수도 있게 — 얕은 받기는 file:// 주소에서만 됨
        args = ["--depth", "1", f"file://{remote}"] if shallow else [str(remote)]
        subprocess.run(["git", "clone", "-q", *args, str(tmp_path / name)], env=env, check=True)
        return Repo(tmp_path / name, env)

    return clone, Repo(tmp_path / "check", env), remote


def remote_file(world_tuple, rel):
    clone, _, _ = world_tuple
    r = clone(f"look-{os.urandom(3).hex()}")
    return (r.path / rel).read_text(encoding="utf-8")


def test_overlapping_post_is_stopped_by_lock(world):
    clone, _, _ = world
    a, b = clone("a"), clone("b")  # 둘 다 같은 바탕에서 시작

    a.write("data/state.json", {**STATE0, "pending": {"date": "2026-12-08"}})
    assert a.push("A 표시", "data/state.json", lock=True).returncode == 0
    a.write("data/state.json", {**STATE0, "posted_dates": ["2026-12-08"], "cutoff": "x"})
    assert a.push("A 기록", "data/state.json").returncode == 0

    b.write("data/state.json", {**STATE0, "pending": {"date": "2026-12-08", "by": "B"}})
    result = b.push("B 표시", "data/state.json", lock=True)
    assert result.returncode == 3
    assert json.loads(remote_file(world, "data/state.json"))["posted_dates"] == ["2026-12-08"]


def test_lock_rebases_over_collect_push(world):
    clone, _, _ = world
    collector, poster = clone("collector"), clone("poster")
    collector.write("data/items.jsonl", '{"id": "x"}\n')
    assert collector.push("수집", "data/items.jsonl").returncode == 0

    poster.write("data/state.json", {**STATE0, "pending": {"date": "2026-12-08"}})
    result = poster.push("표시", "data/state.json", lock=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(remote_file(world, "data/state.json"))["pending"] == {"date": "2026-12-08"}
    assert remote_file(world, "data/items.jsonl") == '{"id": "x"}\n'


def test_shallow_clone_rebases_and_locks(world):
    clone, _, _ = world
    collector = clone("collector")
    collector.write("data/items.jsonl", '{"id": "s"}\n')
    assert collector.push("수집 1", "data/items.jsonl").returncode == 0
    poster, other = clone("poster", shallow=True), clone("other", shallow=True)
    collector.write("data/items.jsonl", '{"id": "s"}\n{"id": "t"}\n')
    assert collector.push("수집 2", "data/items.jsonl").returncode == 0

    poster.write("data/state.json", {**STATE0, "pending": {"date": "2026-12-08"}})
    result = poster.push("표시", "data/state.json", lock=True)
    assert result.returncode == 0, result.stderr  # 수집만 바뀜 → 합쳐 다시
    assert json.loads(remote_file(world, "data/state.json"))["pending"] == {"date": "2026-12-08"}
    assert remote_file(world, "data/items.jsonl") == '{"id": "s"}\n{"id": "t"}\n'  # 수집 2를 잃지 않음

    other.write("data/state.json", {**STATE0, "pending": {"date": "2026-12-08", "by": "other"}})
    assert other.push("표시", "data/state.json", lock=True).returncode == 3  # 기록이 바뀜 → 멈춤


def test_plain_push_rebases_and_retries(world):
    clone, _, _ = world
    collector, poster = clone("collector"), clone("poster")
    poster.write("data/state.json", {**STATE0, "cutoff": "y"})
    collector.write("data/items.jsonl", '{"id": "z"}\n')
    assert collector.push("수집", "data/items.jsonl").returncode == 0
    assert poster.push("기록", "data/state.json").returncode == 0
    assert json.loads(remote_file(world, "data/state.json"))["cutoff"] == "y"


def test_nothing_to_commit_is_success(world):
    clone, _, _ = world
    r = clone("r")
    result = r.push("없음", "data/state.json")
    assert result.returncode == 0 and "바뀐 것이 없어" in result.stdout
    assert r.git("rev-list", "--count", "HEAD").stdout.strip() == "1"


def test_deleted_file_is_pushed(world):
    clone, _, _ = world
    r = clone("r")
    r.write("data/last_message.txt", "메시지\n")
    assert r.push("남김", "data/last_message.txt").returncode == 0
    (r.path / "data" / "last_message.txt").unlink()
    assert r.push("지움", "data/last_message.txt").returncode == 0
    look = clone("look-del")
    assert not (look.path / "data" / "last_message.txt").exists()


def test_never_existing_file_is_skipped(world):
    clone, _, _ = world
    r = clone("r")
    r.write("data/state.json", {**STATE0, "cutoff": "w"})
    result = r.push("기록", "data/state.json", "data/last_message.txt")
    assert result.returncode == 0, result.stderr
    assert json.loads(remote_file(world, "data/state.json"))["cutoff"] == "w"


def test_usage_error(world):
    clone, _, _ = world
    assert clone("r").push("파일 없음").returncode == 2


# --- 망이 흔들릴 때(가짜 git: 진짜 git을 부르되 정해 둔 차례에 실패로 답함) ---

SHIM = """#!/bin/bash
# $1이 push/fetch이고 표시 파일이 없으면 한 번만 꾸며 낸 실패를 낸다
real={real!r}
marker={marker!r}
mode={mode!r}
if [[ "$1" == "$mode" && ! -e "$marker" ]]; then
  touch "$marker"
  if [[ "$mode" == "push" ]]; then
    "$real" "$@"  # 원격에는 들어가지만 응답이 끊긴 것처럼
  fi
  exit 1
fi
exec "$real" "$@"
"""


def shim_env(repo: Repo, tmp_path: Path, mode: str) -> dict:
    real = shutil.which("git")
    bin_dir = tmp_path / f"shim-{mode}"
    bin_dir.mkdir()
    exe = bin_dir / "git"
    exe.write_text(SHIM.format(real=real, marker=str(tmp_path / f"marker-{mode}"), mode=mode), encoding="utf-8")
    exe.chmod(0o755)
    return {**repo.env, "PATH": f"{bin_dir}{os.pathsep}{repo.env['PATH']}"}


def test_push_that_landed_but_reported_failure_is_success(world, tmp_path):
    clone, _, _ = world
    r = clone("r")
    r.env = shim_env(r, tmp_path, "push")
    r.write("data/state.json", {**STATE0, "pending": {"date": "2026-12-08"}})
    result = r.push("표시", "data/state.json", lock=True)
    assert result.returncode == 0, result.stderr  # 자기 커밋을 «남이 바꿈»으로 보지 않음
    log = clone("look-log").git("log", "--format=%s").stdout.splitlines()
    assert log.count("표시") == 1


def test_fetch_failure_is_retried(world, tmp_path):
    clone, _, _ = world
    collector, poster = clone("collector"), clone("poster")
    collector.write("data/items.jsonl", '{"id": "f"}\n')
    assert collector.push("수집", "data/items.jsonl").returncode == 0
    poster.env = shim_env(poster, tmp_path, "fetch")
    poster.write("data/state.json", {**STATE0, "cutoff": "f"})
    result = poster.push("기록", "data/state.json")
    assert result.returncode == 0, result.stderr
    assert json.loads(remote_file(world, "data/state.json"))["cutoff"] == "f"
