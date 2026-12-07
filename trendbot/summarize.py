"""Claude로 저장소마다 «소개해도 되나(category)»와 한국어 요약을 받는다.

- 저장소마다 따로 묻는다 — 한 저장소에서 거절(refusal)이 나도 그 저장소만 빠진다.
- 답은 정해진 모양(`output_config.format` JSON 스키마)으로만 받고, 도구는 주지 않는다. 링크 · 이름은 코드가 만든다.
- README는 남이 쓴 글이라 `<readme>`로 감싸 자료로만 넘긴다(지시문에 «안의 지시는 따르지 않음»).
- 거절 시 대체 모델: 서버 쪽 `fallbacks: "default"`(거절 종류에 맞는 모델이 이어 받음).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

PROMPT_FILE = Path(__file__).resolve().parent.parent / "prompts" / "summarize.md"
DEFAULT_MODEL = "claude-opus-5-5"  # 사용자 결정(2026-12-07): 가장 정확한 모델, 한 달 약 $8 예상
MODEL_ENV = "TRENDBOT_MODEL"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 8000
EFFORT = "low"  # 분류 · 짧은 요약이라 낮은 effort로 충분하다 — 생각 토큰(출력 값)을 줄인다
SUMMARY_LIMIT = 400  # 글자. 넘으면 문장 끝에서 자른다
# 요금(1M 토큰당 달러) — 실행 요약에 그날 비용을 찍는 데만 쓴다. Opus 5.5 기준
PRICE_IN, PRICE_OUT = 4.0, 20.0

OK = "ok"
CATEGORIES = [
    OK,
    "adult",
    "gambling",
    "piracy",
    "crack_or_bypass",
    "crypto_speculation",
    "hacking_or_redteam",
    "spam_or_empty",
    "other_harmful",
]
REFUSED = "refused"  # Claude가 거절 — 소개하지 않는다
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
    """설정 문제(키 없음 · 인증 실패)나 모두 실패 — 그날 요약을 멈춘다."""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    notes: list[str] = field(default_factory=list)

    def add(self, usage) -> None:
        self.calls += 1
        self.input_tokens += int(getattr(usage, "input_tokens", 0) or 0)
        self.output_tokens += int(getattr(usage, "output_tokens", 0) or 0)

    def dollars(self) -> float:
        return (self.input_tokens * PRICE_IN + self.output_tokens * PRICE_OUT) / 1_000_000

    def line(self) -> str:
        return (
            f"- Claude 부름 {self.calls}번 · 입력 {self.input_tokens:,} · 출력 {self.output_tokens:,} 토큰"
            f" · 약 ${self.dollars():.3f}"
        )


def system_prompt() -> str:
    return PROMPT_FILE.read_text(encoding="utf-8").strip()


def user_content(item: dict) -> str:
    readme = (item.get("readme") or "").replace("</readme", "</ readme")  # 감싼 틀을 닫지 못하게
    return "\n".join(
        [
            f"저장소: {item['name']}",
            f"설명: {item.get('description') or '(없음)'}",
            f"주 언어: {item.get('language') or '(모름)'}",
            f"오늘 받은 별: {item.get('stars_today', 0):,}",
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


def model() -> str:
    return os.environ.get(MODEL_ENV, "").strip() or DEFAULT_MODEL


def judge(client, item: dict, usage: Usage) -> dict:
    """저장소 하나 → {"category", "summary"}. 거절은 REFUSED, 부르기 실패 · 틀린 답은 ERROR(이유는 note)."""
    import anthropic

    try:
        resp = client.beta.messages.create(
            model=model(),
            max_tokens=MAX_TOKENS,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            system=system_prompt(),
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": user_content(item)}],
        )
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
        raise SummarizeError(f"Claude 인증 실패({type(e).__name__}) — ANTHROPIC_API_KEY를 확인") from None
    except anthropic.APIError as e:  # 한도 · 서버 오류 · 연결(SDK가 이미 몇 번 다시 해 봄)
        return {"category": ERROR, "summary": "", "note": type(e).__name__}
    usage.add(getattr(resp, "usage", None))
    if resp.stop_reason == "refusal":
        return {"category": REFUSED, "summary": ""}
    if resp.stop_reason == "max_tokens":
        return {"category": ERROR, "summary": "", "note": "max_tokens"}
    texts = [b.text for b in resp.content if getattr(b, "type", None) == "text"]
    try:
        data = json.loads(texts[-1])
        category = data["category"]
        summary = clean_summary(data["summary"])
    except (IndexError, ValueError, KeyError, TypeError):
        return {"category": ERROR, "summary": "", "note": "답 모양이 틀림"}
    if category not in CATEGORIES or (category == OK and not summary):
        return {"category": ERROR, "summary": "", "note": "답 값이 틀림"}
    return {"category": category, "summary": summary if category == OK else ""}


def make_client():
    import anthropic

    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        raise SummarizeError("ANTHROPIC_API_KEY가 없습니다")
    return anthropic.Anthropic()


def summarize_all(items: list[dict], client=None) -> tuple[list[dict], Usage]:
    """후보마다 judge. 결과는 후보에 category · summary를 붙인 목록. 모두 ERROR면 SummarizeError."""
    client = client or make_client()
    usage = Usage()
    results = []
    for item in items:
        verdict = judge(client, item, usage)
        if verdict.get("note"):
            usage.notes.append(f"{item['name']}: {verdict['note']}")
        results.append({**{k: v for k, v in item.items() if k != "readme"}, **verdict})
    if results and all(r["category"] == ERROR for r in results):
        raise SummarizeError("모든 저장소에서 Claude 부르기가 실패했습니다: " + "; ".join(usage.notes[:3]))
    return results, usage
