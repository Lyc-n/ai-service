"""Vercel serverless function entry point for Marindal AI Service.

Wraps the FastAPI app (app.main:app) as a Vercel Python serverless handler.

Usage:
- Vercel project root = this ai-service folder.
- Set env vars in Vercel Project Settings > Environment Variables:
    GEMINI_API_KEY, DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME
  (Do NOT commit a .env file — it is gitignored.)
"""

from __future__ import annotations

import base64
import json
import os
import sys
from urllib.parse import parse_qsl, urlencode

# Make ai-service root importable (app/, ml/, config, models)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Load .env as a local fallback. On Vercel there is no committed .env;
# runtime vars come from Project Settings > Environment Variables.
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"), override=False)

from app.main import app  # noqa: E402  FastAPI ASGI application


def _raw_body(event):
    """Return request body as bytes from an API-Gateway-style event."""
    body = event.get("body")
    if body is None:
        return b""
    if isinstance(body, bytes):
        return body
    if isinstance(body, str):
        if event.get("isBase64Encoded"):
            return base64.b64decode(body)
        return body.encode("utf-8")
    return str(body).encode("utf-8")


def _query_string(event):
    qs = event.get("queryStringParameters") or {}
    if isinstance(qs, dict):
        return urlencode(qs).encode("utf-8")
    if isinstance(qs, str):
        return qs.encode("utf-8")
    return b""


def _headers(event):
    headers = event.get("headers") or {}
    out = []
    for k, v in headers.items():
        if v is None:
            continue
        out.append((str(k).lower().encode("latin-1"), str(v).encode("latin-1")))
    return out


async def _run_asgi(scope, receive, send):
    await app(scope, receive, send)


def handler(event, context):
    """Vercel Python serverless handler.

    Accepts an API-Gateway-style event:
        httpMethod, path, headers, queryStringParameters, body, isBase64Encoded
    Returns an API-Gateway-style response:
        statusCode, headers, body, isBase64Encoded
    """
    method = event.get("httpMethod", "GET")
    path = event.get("path") or event.get("rawPath") or "/"
    if not path.startswith("/"):
        path = "/" + path

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "https",
        "path": path,
        "raw_path": path.encode("latin-1"),
        "query_string": _query_string(event),
        "root_path": "",
        "headers": _headers(event),
        "client": ["0.0.0.0", 0],
        "server": ["vercel", 443],
    }

    body_bytes = _raw_body(event)
    chunks: list[bytes] = []
    start: dict = {}

    async def receive():
        return {"type": "http.request", "body": body_bytes, "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            start.update(
                status=message.get("status", 200),
                headers=message.get("headers", []),
            )
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b"") or b"")

    import asyncio

    try:
        asyncio.run(_run_asgi(scope, receive, send))
    except RuntimeError:
        # An event loop may already be running in some serverless containers.
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(_run_asgi(scope, receive, send))
        finally:
            loop.close()

    headers = {}
    for k, v in start.get("headers", []):
        headers[k.decode("latin-1", errors="replace")] = v.decode(
            "latin-1", errors="replace"
        )

    return {
        "statusCode": start.get("status", 200),
        "headers": headers,
        "body": b"".join(chunks).decode("utf-8", errors="replace"),
        "isBase64Encoded": False,
    }


# Entry-point aliases that Vercel / WSGI-style loaders may look for.
application = handler
app_handler = handler
