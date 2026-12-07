"""슬랙으로 보내기 — 봇 토큰의 `chat.scheduleMessage`(10:00 예약) · `chat.postMessage`(바로 올림), 수신 웹훅.

봇으로 올린 글은 나중에 봇 토큰(`chat.delete`)으로 지울 수 있다. 웹훅으로 올린 글은 봇도 못 지운다
(`cant_delete_message`, 2026-12-07 겪음) — 웹훅은 봇 토큰이 없을 때와 실패 알림에만 쓴다.

오류 글에 웹훅 주소 · 봇 토큰이 들어가지 않게, 요청 오류는 주소 없는 글로 바꿔 `raise … from None`으로 올린다
(원래 예외 사슬을 끊는다 — GitHub은 비밀 값과 글자가 똑같을 때만 가린다).
"""

from __future__ import annotations

import json
import os
import re

import requests
from urllib3.exceptions import MaxRetryError, NewConnectionError

WEBHOOK_ENV = "SLACK_WEBHOOK_URL"
BOT_TOKEN_ENV = "SLACK_BOT_TOKEN"  # 슬랙 앱 Bot User OAuth Token(chat:write)
CHANNEL_ENV = "SLACK_CHANNEL_ID"  # 게시 채널 ID(C… · 비공개는 C… 또는 G…)
SCHEDULE_URL = "https://slack.com/api/chat.scheduleMessage"
POST_MESSAGE_URL = "https://slack.com/api/chat.postMessage"
TIMEOUT = (10, 20)  # (연결, 응답) 초
_TOKEN_RE = re.compile(r"xoxb-\S+")
_CHANNEL_RE = re.compile(r"[CG][A-Z0-9]{6,}")


class SlackError(Exception):
    """확실히 올라가지 않음(연결 실패 · 4xx · 5xx)."""


class SlackUnknown(SlackError):
    """보냈으나 응답을 못 받음 — 올라갔는지 모름."""


def _never_connected(e: requests.ConnectionError) -> bool:
    """연결을 못 맺어 요청이 나가지 않은 것이 확실한가. 그 밖의 연결 오류(보낸 뒤 끊김 등)는 «모름»."""
    if isinstance(e, requests.exceptions.SSLError | requests.exceptions.ProxyError):
        return True  # 핸드셰이크 · 프록시에서 막힘 — 요청 본문 전
    cause = e.args[0] if e.args else None
    return isinstance(cause, MaxRetryError) and isinstance(cause.reason, NewConnectionError)  # 거부 · 이름 못 찾음


def webhook_from_env() -> str:
    url = os.environ.get(WEBHOOK_ENV, "").strip()
    if not url.startswith("https://"):
        raise SlackError(f"슬랙 게시 실패: {WEBHOOK_ENV}이 없거나 https 주소가 아닙니다")
    return url


def bot_from_env() -> tuple[str, str] | None:
    """10:00 예약용 (봇 토큰, 채널 ID). 토큰이 비었으면 None — 예약 없이 바로 올린다.

    토큰이 있는데 꼴이 틀리거나 채널 ID가 없으면 설정 오류로 멈춘다(값은 글에 넣지 않는다).
    """
    token = os.environ.get(BOT_TOKEN_ENV, "").strip()
    if not token:
        return None
    if not _TOKEN_RE.fullmatch(token):
        raise SlackError(f"슬랙 예약 실패: {BOT_TOKEN_ENV}이 봇 토큰 꼴(xoxb-…)이 아닙니다")
    channel = os.environ.get(CHANNEL_ENV, "").strip()
    if not _CHANNEL_RE.fullmatch(channel):
        raise SlackError(f"슬랙 예약 실패: {CHANNEL_ENV}이 없거나 채널 ID 꼴(C…)이 아닙니다")
    return token, channel


def _payload(text: str, blocks: list[dict] | None) -> dict:
    """`blocks`가 있으면 슬랙은 블록을 보여 주고 `text`는 알림 · 미리 보기 글로 쓴다."""
    payload: dict = {"text": text, "unfurl_links": False, "unfurl_media": False}
    if blocks:
        payload["blocks"] = blocks
    return payload


def _request(what: str, url: str, payload: dict, headers: dict | None = None) -> requests.Response:
    """보내고 응답을 돌려준다. 확실히 안 나감 → SlackError, 나갔는지 모름 → SlackUnknown, HTTP 200 아님 → SlackError."""
    try:
        if headers is None:
            resp = requests.post(url, json=payload, timeout=TIMEOUT)
        else:
            resp = requests.post(url, json=payload, timeout=TIMEOUT, headers=headers)
    except requests.ConnectTimeout:
        raise SlackError(f"슬랙 {what} 실패: 연결 시간 초과") from None
    except requests.Timeout:
        raise SlackUnknown(f"슬랙 {what} 결과 모름: 응답 시간 초과") from None
    except requests.ConnectionError as e:
        if _never_connected(e):
            raise SlackError(f"슬랙 {what} 실패: 연결 오류") from None
        raise SlackUnknown(f"슬랙 {what} 결과 모름: 보낸 뒤 연결이 끊김") from None
    except requests.RequestException as e:
        raise SlackError(f"슬랙 {what} 실패: {type(e).__name__}") from None
    if resp.status_code != 200:
        body = re.sub(r"[^a-z_]", "", (resp.text or "")[:40])
        raise SlackError(f"슬랙 {what} 실패: HTTP {resp.status_code}" + (f" {body}" if body else ""))
    return resp


def post(url: str, text: str, blocks: list[dict] | None = None) -> None:
    """웹훅으로 바로 올린다."""
    _request("게시", url, _payload(text, blocks))


def schedule(token: str, channel: str, post_at: int, text: str, blocks: list[dict] | None = None) -> None:
    """`post_at`(유닉스 초)에 올라가도록 슬랙에 맡긴다. 그 시각에 GitHub · 워커가 멈춰 있어도 슬랙이 올린다.

    웹 API는 거절도 HTTP 200 + `{"ok": false, "error": …}`로 돌려준다 — 거절은 확실히 안 걸린 것(SlackError),
    응답을 읽을 수 없으면 걸렸는지 모름(SlackUnknown).
    """
    payload = {"channel": channel, "post_at": post_at, **_payload(text, blocks)}
    _web_api("예약", SCHEDULE_URL, token, payload)


def post_bot(token: str, channel: str, text: str, blocks: list[dict] | None = None) -> None:
    """봇으로 바로 올린다(`chat.postMessage`) — 잘못 올라가면 봇 토큰으로 지울 수 있다."""
    _web_api("게시", POST_MESSAGE_URL, token, {"channel": channel, **_payload(text, blocks)})


def _web_api(what: str, url: str, token: str, payload: dict) -> None:
    """웹 API는 거절도 HTTP 200 + `{"ok": false, "error": …}` — 거절은 SlackError, 응답을 못 읽으면 SlackUnknown."""
    resp = _request(what, url, payload, {"Authorization": f"Bearer {token}"})
    try:
        body = json.loads(resp.text or "")
    except ValueError:
        raise SlackUnknown(f"슬랙 {what} 결과 모름: 응답을 읽지 못함") from None
    if not isinstance(body, dict) or body.get("ok") is not True:
        error = re.sub(r"[^a-z_]", "", str(body.get("error", "") if isinstance(body, dict) else "")[:40])
        raise SlackError(f"슬랙 {what} 실패" + (f": {error}" if error else ""))
