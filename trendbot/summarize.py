"""Claude Code(구독 토큰)로 저장소마다 «소개해도 되나(category)»와 한국어 요약을 받는다.

- 저장소마다 따로 묻는다 — 한 저장소에서 거절 · 실패가 나도 그 저장소만 빠진다.
- `claude -p --safe-mode --tools ""`: 도구 없음, 이 PC · 러너의 CLAUDE.md · 훅 · 스킬 · MCP가 섞이지 않음.
  지시문은 `--system-prompt`로 Claude Code 기본 지시를 갈아 끼우고, 답은 `--json-schema` 모양으로만 받는다.
- README는 남이 쓴 글이라 `<readme>`로 감싸 자료로만 넘긴다(지시문에 «안의 지시는 따르지 않음»).
  링크 · 이름은 코드가 만든다.
- 인증: `CLAUDE_CODE_OAUTH_TOKEN`(구독, 사용자 결정 2026-12-07). `ANTHROPIC_API_KEY`가 있으면 그것이 먼저.
  둘 다 없으면 이 PC에 로그인해 둔 계정을 쓴다(로컬 미리보기).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

PROMPT_FILE = Path(__file__).resolve().parent.parent / "prompts" / "summarize.md"
DEFAULT_MODEL = "opus"  # 가장 정확한 모델(사용자 결정 2026-12-07)
MODEL_ENV = "TRENDBOT_MODEL"
EFFORT = "low"  # 분류 · 짧은 요약이라 낮은 effort로 충분 — 저장소마다 기다리는 시간을 줄인다
TIMEOUT_SECONDS = 4 * 60  # 한 저장소
MAX_BUDGET_USD = "1"  # 한 번 부를 때 추정 사용량 상한 — 넘으면 CLI가 멈추고 실패로 돌려줌
BUDGET_STOP = "error_max_budget_usd"
MAX_ERROR_STREAK = 3  # 잇달아 이만큼 실패하면 나머지는 묻지 않는다(토큰 · 장애라 더 물어도 같음)
SUMMARY_LIMIT = 230  # 글자. 지시는 130~170자 — 넘치면 문장 끝에서 잘라 항목 길이를 비슷하게 둔다
BASE_ENV_KEYS = ("PATH", "HOME", "LANG", "TMPDIR", "USER")
AUTH_KEYS = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")

OK = "ok"
CATEGORIES = [
    OK,
    "off_topic",
    "adult",
    "gambling",
    "piracy",
    "crack_or_bypass",
    "crypto_speculation",
    "hacking_or_redteam",
    "spam_or_empty",
    "other_harmful",
]
REFUSED = "refused"  # Claude가 거절 — 소개하지 않고 기록한다
ERROR = "error"  # 부르기 실패 · 답이 틀림 — 기록하지 않아 다음에 다시 후보가 된다

SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": CATEGORIES},
        "summary": {"type": "string"},
    },
    "required": ["category", "summary"],
    "additionalProperties": False,
}


class SummarizeError(Exception):
    """claude 명령이 없음 · 모두 실패 — 그날 요약을 멈춘다."""


@dataclass
class Usage:
    calls: int = 0
    seconds: float = 0.0
    cost: float = 0.0  # CLI가 알려 준 추정 사용량 합(구독이면 따로 청구되지 않음)
    notes: list[str] = field(default_factory=list)

    def line(self) -> str:
        return f"- Claude 부름 {self.calls}번 · {self.seconds:.0f}초 · 추정 사용량 ${self.cost:.2f}"


def system_prompt() -> str:
    return PROMPT_FILE.read_text(encoding="utf-8").strip()


def stars_line(item: dict) -> str:
    if item.get("source") == "new":
        return f"별: {item.get('stars_total') or 0:,}개(생긴 지 {item.get('age_days', 1)}일)"
    return f"오늘 받은 별: {item.get('stars_today') or 0:,}"


def user_content(item: dict) -> str:
    readme = (item.get("readme") or "").replace("</readme", "</ readme")  # 감싼 틀을 닫지 못하게
    return "\n".join(
        [
            f"저장소: {item['name']}",
            f"설명: {item.get('description') or '(없음)'}",
            f"주 언어: {item.get('language') or '(모름)'}",
            stars_line(item),
            "<readme>",
            readme or "(README 없음)",
            "</readme>",
        ]
    )


def clean_summary(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= SUMMARY_LIMIT:
        return text
    cut = text[:SUMMARY_LIMIT]
    end = max(cut.rfind(". "), cut.rfind("다."), cut.rfind("요."))
    return (cut[: end + 2] if end > 0 else cut).strip()


def model(environ: Mapping[str, str]) -> str:
    return environ.get(MODEL_ENV, "").strip() or DEFAULT_MODEL


# --- Claude Code 부르기 ---


def claude_env(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """하위 프로세스 환경: 기본 값 + 인증 값 하나. 웹훅 · GitHub 토큰 같은 다른 값은 넘기지 않는다."""
    src = os.environ if environ is None else environ
    env = {k: src[k] for k in BASE_ENV_KEYS if src.get(k)}
    for key in AUTH_KEYS:  # API 키가 먼저
        if src.get(key, "").strip():
            env[key] = src[key].strip()
            break
    env["DISABLE_AUTOUPDATER"] = "1"  # 판 고정이 실행 중 스스로 바뀌지 않게
    return env


def build_command(claude_bin: str, model_name: str) -> list[str]:
    return [
        claude_bin,
        "-p",
        "--safe-mode",  # 이 PC의 CLAUDE.md · 훅 · 스킬 · 플러그인 · MCP를 끔(인증 · 모델은 그대로)
        "--system-prompt",
        system_prompt(),
        "--tools",
        "",
        "--strict-mcp-config",
        "--permission-prompts",
        "none",
        "--no-session-persistence",
        "--max-budget-usd",
        MAX_BUDGET_USD,
        "--effort",
        EFFORT,
        "--output-format",
        "json",
        "--json-schema",
        json.dumps(SCHEMA, ensure_ascii=False),
        "--model",
        model_name,
    ]


def _mask(text: str, env: Mapping[str, str]) -> str:
    for key in AUTH_KEYS:
        value = env.get(key)
        if value:
            text = text.replace(value, "***")
    return text


ClaudeResult = tuple[dict | None, str, float | None]  # (구조화 응답, 실패 까닭, 추정 사용량)
Runner = Callable[[str, str, dict[str, str], float], ClaudeResult]


def call_claude(text: str, model_name: str, env: dict[str, str], timeout: float) -> ClaudeResult:
    """한 번 묻는다. 거절이면 까닭이 REFUSED."""
    claude_bin = shutil.which("claude", path=env.get("PATH"))
    if not claude_bin:
        raise SummarizeError("claude 명령을 찾을 수 없습니다")
    with tempfile.TemporaryDirectory(prefix="trendbot-claude-") as empty_dir:
        try:
            proc = subprocess.run(
                build_command(claude_bin, model_name),
                input=text,
                capture_output=True,
                text=True,
                cwd=empty_dir,
                env=env,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return None, f"시간 초과({timeout:.0f}초)", None
    try:
        out = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None, f"응답이 JSON이 아님(종료 코드 {proc.returncode})", None
    if not isinstance(out, dict):
        return None, f"응답 모양이 다름(종료 코드 {proc.returncode})", None
    cost = out.get("total_cost_usd")
    cost = float(cost) if isinstance(cost, int | float) else None
    if out.get("stop_reason") == "refusal":
        return None, REFUSED, cost
    if out.get("subtype") == BUDGET_STOP:
        return None, f"예산 상한(${MAX_BUDGET_USD})에 걸려 멈춤", cost
    if proc.returncode != 0 or out.get("is_error"):
        detail = _mask(str(out.get("result", ""))[:200], env)
        return None, f"Claude 실패(종료 코드 {proc.returncode}): {detail}", cost
    raw = out.get("structured_output")
    if raw is None:
        return None, f"구조화 응답 없음({out.get('subtype')})", cost
    return raw, "", cost


def verdict_of(raw: dict | None, reason: str) -> dict:
    """응답 → {"category", "summary"}(실패면 "note"에 까닭)."""
    if raw is None:
        if reason == REFUSED:
            return {"category": REFUSED, "summary": ""}
        return {"category": ERROR, "summary": "", "note": reason}
    if not isinstance(raw, dict) or not isinstance(raw.get("category"), str) or not isinstance(raw.get("summary"), str):
        return {"category": ERROR, "summary": "", "note": "답 모양이 틀림"}
    category, summary = raw["category"], clean_summary(raw["summary"])
    if category not in CATEGORIES or (category == OK and not summary):
        return {"category": ERROR, "summary": "", "note": "답 값이 틀림"}
    return {"category": category, "summary": summary if category == OK else ""}


def summarize_all(
    items: list[dict],
    *,
    run: Runner = call_claude,
    environ: Mapping[str, str] | None = None,
    timeout: float = TIMEOUT_SECONDS,
) -> tuple[list[dict], Usage]:
    """후보마다 묻는다. 결과는 후보(README 뺌)에 category · summary를 붙인 목록. 모두 ERROR면 SummarizeError."""
    src = os.environ if environ is None else environ
    env, model_name = claude_env(src), model(src)
    usage = Usage()
    results: list[dict] = []
    streak = 0
    for item in items:
        if streak >= MAX_ERROR_STREAK:
            verdict = {"category": ERROR, "summary": "", "note": f"앞에서 {MAX_ERROR_STREAK}번 잇달아 실패해 묻지 않음"}
        else:
            started = time.monotonic()
            raw, reason, cost = run(user_content(item), model_name, env, timeout)
            usage.calls += 1
            usage.seconds += time.monotonic() - started
            usage.cost += cost or 0.0
            verdict = verdict_of(raw, reason)
            streak = streak + 1 if verdict["category"] == ERROR else 0
        if verdict.get("note"):
            usage.notes.append(f"{item['name']}: {verdict['note']}")
        results.append({**{k: v for k, v in item.items() if k != "readme"}, **verdict})
    if results and all(r["category"] == ERROR for r in results):
        raise SummarizeError("모든 저장소에서 Claude 부르기가 실패했습니다: " + "; ".join(usage.notes[:3]))
    return results, usage
