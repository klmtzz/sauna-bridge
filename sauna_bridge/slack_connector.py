from __future__ import annotations

import re
from typing import Any

import httpx

BASE = "https://slack.com/api"

_AUTH_ERRORS = {"invalid_auth", "not_authed", "token_expired", "token_revoked"}

_RE_LINK = re.compile(r"<(https?://[^|>]+)(?:\|([^>]+))?>")
_RE_USERMENTION = re.compile(r"<@([A-Z0-9]+)>")
_RE_SPECIAL = re.compile(r"<([#!][^|>]+)(?:\|([^>]+))?>")
_RE_EMOJI = re.compile(r":([a-z0-9_+\-]+):")

_EMOJI = {
    "smile": "😊", "smiley": "😀", "wave": "👋", "+1": "👍", "-1": "👎",
    "white_check_mark": "✅", "x": "❌", "warning": "⚠️", "rocket": "🚀",
    "tada": "🎉", "fire": "🔥", "sparkles": "✨", "eyes": "👀",
}


def slack_to_text(text: str) -> str:
    if not text:
        return ""
    text = _RE_LINK.sub(lambda m: m.group(2) or m.group(1), text)
    text = _RE_USERMENTION.sub(lambda m: f"@{m.group(1)}", text)
    text = _RE_SPECIAL.sub(lambda m: m.group(2) or m.group(1), text)
    text = _RE_EMOJI.sub(lambda m: _EMOJI.get(m.group(1), m.group(0)), text)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return text


class SlackConnector:
    _UA = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )

    def __init__(self, token: str, cookie: str, sauna_dm: str):
        self.token = token
        self.cookie = cookie
        self.dm = sauna_dm
        self._sauna_user_id = ""
        self.http = httpx.AsyncClient(timeout=30, headers=self._headers())

    def _headers(self) -> dict[str, str]:
        return {"Cookie": f"d={self.cookie}", "User-Agent": self._UA}

    async def aclose(self) -> None:
        await self.http.aclose()

    async def _call(self, method: str, data: dict[str, Any], _retried: bool = False) -> dict[str, Any]:
        payload = dict(data, token=self.token)
        r = await self.http.post(f"{BASE}/{method}", data=payload)
        r.raise_for_status()
        js = r.json()
        if not js.get("ok"):
            err = js.get("error", "unknown")
            if err in _AUTH_ERRORS and not _retried:
                raise RuntimeError(f"Slack auth error: {err}")
            raise RuntimeError(f"Slack {method} error: {err}")
        return js

    async def detect_sauna_user(self) -> str:
        """Определить user_id Sauna-бота по DM-каналу."""
        js = await self._call("conversations.info", {"channel": self.dm})
        user = (js.get("channel") or {}).get("user", "")
        if user:
            self._sauna_user_id = user
        return self._sauna_user_id

    async def post_message(self, text: str) -> str:
        js = await self._call("chat.postMessage", {"channel": self.dm, "text": text})
        return js.get("ts", "")

    async def fetch_responses(self, thread_ts: str, after_ts: str = "0") -> list[dict[str, Any]]:
        """Забрать новые ответы Sauna в треде нашего сообщения."""
        after = float(after_ts or "0")
        js = await self._call(
            "conversations.replies",
            {"channel": self.dm, "ts": thread_ts, "limit": "100"},
        )
        out = []
        for m in js.get("messages", []):
            if m.get("ts") == thread_ts:
                continue
            if float(m["ts"]) <= after:
                continue
            if m.get("user") == self._sauna_user_id or m.get("bot_id"):
                out.append({"ts": m["ts"], "text": slack_to_text(m.get("text") or "")})
        return out

    async def find_bot_user_id(self) -> str:
        """Найти user_id Sauna-бота в DM."""
        js = await self._call("conversations.info", {"channel": self.dm})
        user = (js.get("channel") or {}).get("user", "")
        if user:
            self._sauna_user_id = user
        return self._sauna_user_id
