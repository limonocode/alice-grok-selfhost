"""Bounded xAI transport and the instance's private key file."""

from dataclasses import dataclass
import json
import os
import re
from tempfile import NamedTemporaryFile
from urllib import error, request


RESPONSES_URL = "https://api.x.ai/v1/responses"


@dataclass(frozen=True)
class GrokReply:
    text: str = ""
    status: str = "completed"
    http_status: int | None = None
    response_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cached_tokens: int | None = None


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def count(value):
    return value if type(value) is int and 0 <= value <= 10_000_000 else None


def token_counts(body):
    usage = body.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    details = usage.get("input_tokens_details")
    if not isinstance(details, dict):
        details = {}
    return {
        "input_tokens": count(usage.get("input_tokens")),
        "output_tokens": count(usage.get("output_tokens")),
        "total_tokens": count(usage.get("total_tokens")),
        "cached_tokens": count(details.get("cached_tokens")),
    }


def parse_response(raw):
    body = json.loads(raw)
    if not isinstance(body, dict):
        raise ValueError("Invalid response")
    ident = body.get("id")
    ident = ident if isinstance(ident, str) and re.fullmatch(r"resp_[a-zA-Z0-9_-]{1,120}", ident) else None
    metadata = {"http_status": 200, "response_id": ident, **token_counts(body)}
    if body.get("status") != "completed":
        return GrokReply(status="incomplete", **metadata)
    text = " ".join(block["text"] for item in body.get("output", [])
                    if item.get("type") == "message" for block in item.get("content", [])
                    if block.get("type") == "output_text").strip()
    return GrokReply(text=text, status="completed" if text else "empty", **metadata)


def grok_request(key, prompt, phrase, model):
    payload = {"model": model, "instructions": prompt, "input": phrase, "store": False,
               "tools": [], "max_output_tokens": 240}
    req = request.Request(RESPONSES_URL, data=json.dumps(payload).encode(),
                          headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        with request.build_opener(NoRedirect()).open(req, timeout=2.1) as result:
            raw = result.read(131073)
        if len(raw) > 131072:
            raise ValueError("Response too large")
        return parse_response(raw)
    except error.HTTPError as exc:
        exc.close()
        return GrokReply(status="http_error", http_status=exc.code)
    except OSError:
        return GrokReply(status="transport_error")
    except (ValueError, KeyError, TypeError, AttributeError):
        return GrokReply(status="invalid_response", http_status=200)


class XAIKey:
    def __init__(self, path, fallback=""):
        self.path = path
        self.fallback = fallback

    def get(self):
        try:
            return self.path.read_text(encoding="ascii").strip()
        except FileNotFoundError:
            return self.fallback

    def put(self, value):
        value = value.strip()
        if value and not re.fullmatch(r"[a-zA-Z0-9._-]{16,512}", value):
            raise ValueError("Проверьте формат ключа xAI.")
        with NamedTemporaryFile(mode="w", encoding="ascii", dir=self.path.parent, delete=False) as file:
            path = file.name
            try:
                file.write(value)
                file.flush()
                os.fsync(file.fileno())
                os.replace(path, self.path)
            finally:
                if os.path.exists(path):
                    os.unlink(path)
