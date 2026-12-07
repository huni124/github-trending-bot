"""`data/` 아래 파일 읽고 쓰기. 늘 같은 차례로 써서 커밋 차이가 작게."""

from __future__ import annotations

import json
from pathlib import Path

STATE_FILE = "state.json"
LAST_MESSAGE_FILE = "last_message.json"  # {"text": …, "blocks": […]} — resend가 그대로 다시 보낸다


def load_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
