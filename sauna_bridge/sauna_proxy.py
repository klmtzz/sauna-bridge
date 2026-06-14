"""OpenAI-совместимый прокси к Sauna AI через Slack.

OpenCode шлёт /v1/chat/completions -> отправляем задачу Sauna'е в Slack DM,
ждём ответа, возвращаем как OpenAI-ответ.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
import uuid
from typing import Any, AsyncGenerator

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse

from .slack_connector import SlackConnector

load_dotenv()


def _req(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if not val:
        raise RuntimeError(f"В .env не задан {name}")
    return val


TOKEN = os.environ.get("SLACK_TOKEN", "").strip()
COOKIE = os.environ.get("SLACK_COOKIE_D", "").strip()
SAUNA_DM = os.environ.get("SAUNA_DM", "").strip()
PROXY_PORT = int(os.environ.get("PROXY_PORT", "8800"))
PROXY_API_KEY = os.environ.get("PROXY_API_KEY", "sauna")
POLL_INTERVAL = float(os.environ.get("POLL_INTERVAL", "2"))
RESP_QUIET = float(os.environ.get("RESP_QUIET", "20"))
RESP_HARD_CAP = float(os.environ.get("RESP_HARD_CAP", "600"))

if not TOKEN or not COOKIE or not SAUNA_DM:
    print("""
Ошибка: заполните .env
  SLACK_TOKEN=<xoxc-...>
  SLACK_COOKIE_D=<xoxd-...>
  SAUNA_DM=<D...>
""", file=sys.stderr, flush=True)
    sys.exit(1)

sc = SlackConnector(TOKEN, COOKIE, SAUNA_DM)


def _msg_text(c: Any) -> str:
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(
            p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text"
        )
    return ""


def _extract_task(messages: list[dict[str, Any]]) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            return _msg_text(m.get("content")).strip()
    return ""


async def _sauna_response(task: str) -> AsyncGenerator[dict[str, Any], None]:
    """Отправить задачу Sauna в Slack DM, ждать ответа в треде, стримить."""
    our_ts = await sc.post_message(task)
    print(f"[sauna] отправлено в DM, ts={our_ts}", flush=True)

    last_ts = "0"
    last_msg_time = time.monotonic()
    started = time.monotonic()
    first_msg = True

    while True:
        try:
            msgs = await sc.fetch_responses(our_ts, last_ts)
        except Exception as e:
            print(f"[sauna] slack error: {e}", flush=True)
            msgs = []

        for m in msgs:
            last_ts = m["ts"]
            if first_msg:
                first_msg = False
                last_msg_time = time.monotonic()
            yield {"type": "delta", "text": m["text"] + "\n\n"}
            last_msg_time = time.monotonic()

        now = time.monotonic()
        quiet = now - last_msg_time

        if not first_msg and quiet >= RESP_QUIET:
            break
        if (now - started) >= RESP_HARD_CAP:
            yield {"type": "delta", "text": "\n[превышено время ожидания Sauna]\n"}
            break

        await asyncio.sleep(POLL_INTERVAL)

    yield {"type": "done", "text": ""}


# ---------- FastAPI ----------

from contextlib import asynccontextmanager


@asynccontextmanager
async def _lifespan(app: FastAPI):
    # Определяем user_id Sauna-бота при старте
    try:
        uid = await sc.find_bot_user_id()
        print(f"[sauna] Sauna user_id: {uid}", flush=True)
    except Exception as e:
        print(f"[sauna] не удалось определить user_id: {e}", flush=True)
    yield
    await sc.aclose()


app = FastAPI(title="sauna-openai-proxy", lifespan=_lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _check_auth(authorization: str | None) -> None:
    if not PROXY_API_KEY:
        return
    if authorization != f"Bearer {PROXY_API_KEY}":
        raise HTTPException(status_code=401, detail="invalid api key")


def _sse(obj: dict[str, Any]) -> str:
    return "data: " + json.dumps(obj, ensure_ascii=False) + "\n\n"


def _chunk(cid: str, created: int, model: str, delta: dict, finish=None) -> dict:
    return {
        "id": cid, "object": "chat.completion.chunk", "created": created,
        "model": model, "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }


def _text_response(text: str, stream: bool, cid: str, created: int, model: str):
    if stream:
        async def g() -> AsyncGenerator[str, None]:
            yield _sse(_chunk(cid, created, model, {"role": "assistant"}))
            if text:
                yield _sse(_chunk(cid, created, model, {"content": text}))
            yield _sse(_chunk(cid, created, model, {}, finish="stop"))
            yield "data: [DONE]\n\n"
        return StreamingResponse(g(), media_type="text/event-stream")
    return JSONResponse({
        "id": cid, "object": "chat.completion", "created": created, "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                      "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    })


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/models")
async def list_models() -> dict[str, Any]:
    return {
        "object": "list",
        "data": [
            {"id": "sauna", "object": "model", "created": 0, "owned_by": "sauna"},
        ]
    }


@app.post("/v1/chat/completions")
async def chat_completions(request: Request, authorization: str | None = Header(default=None)):
    _check_auth(authorization)
    body = await request.json()
    model = body.get("model", "sauna")
    messages = body.get("messages", [])
    stream = bool(body.get("stream", False))

    task = _extract_task(messages)
    if not task:
        return _text_response("Нет задачи для Sauna.", stream, "chatcmpl-" + uuid.uuid4().hex,
                               int(time.time()), model)

    cid = "chatcmpl-" + uuid.uuid4().hex
    created = int(time.time())

    if stream:
        async def event_stream():
            yield _sse(_chunk(cid, created, model, {"role": "assistant"}))
            try:
                full = ""
                async for ev in _sauna_response(task):
                    if ev["type"] == "delta":
                        full += ev["text"]
                        yield _sse(_chunk(cid, created, model, {"content": ev["text"]}))
                    elif ev["type"] == "done" and ev["text"]:
                        full += ev["text"]
                        yield _sse(_chunk(cid, created, model, {"content": ev["text"]}))
            except Exception as e:
                yield _sse(_chunk(cid, created, model, {"content": f"\n[ошибка: {e}]"}))
            yield _sse(_chunk(cid, created, model, {}, finish="stop"))
            yield "data: [DONE]\n\n"
        return StreamingResponse(event_stream(), media_type="text/event-stream")

    full = ""
    async for ev in _sauna_response(task):
        if ev["type"] == "delta":
            full += ev["text"]
    return _text_response(full, False, cid, created, model)


def main() -> None:
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=PROXY_PORT)


if __name__ == "__main__":
    main()
