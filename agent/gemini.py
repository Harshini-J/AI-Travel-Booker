"""Selective schema enforcement for Gemini, without claiming compatibility strict support.

Ordinary requests retain the compatibility API. A request offering exactly one
strict tool uses native generateContent/ANY, whose documented contract constrains
arguments to its schema. Mixed requests must make their tool choice separately.
Every create here performs one metered model request; no hidden repair calls.
"""
import os
import time
import uuid

import httpx
from jsonschema import Draft202012Validator
from harness.backends import OpenAICompatibleBackend, throttled, with_retries
from harness.client import Usage

# A provider's server error (500, 502, 503, 504) or a dropped connection is temporary: the same request, a moment
# later, usually works. The harness retries only rate limits (429, 529, "overloaded"), so one InternalServerError
# used to end a turn as service_error and leave a saved unfinished run that answered every later turn "use /resume"
# (m2-build: t06 twice, and the whole of s01). Three retries, 2, 4 and 8 seconds, counted as throttled time.
SERVER_RETRIES = 3
SERVER_DELAYS = (2.0, 4.0, 8.0)
_TEMPORARY_NAMES = {"InternalServerError", "APIConnectionError", "APITimeoutError", "ReadTimeout", "ConnectTimeout",
                    "ConnectError", "RemoteProtocolError", "ReadError", "WriteError", "PoolTimeout"}


def is_temporary_server_error(error: Exception) -> bool:
    """A 5xx answer or a connection that failed or timed out. Never a 4xx (the request is wrong), never a rate limit
    (the harness waits those out) and never a quota."""
    status = getattr(error, "status_code", None) or getattr(getattr(error, "response", None), "status_code", None)
    if isinstance(status, int):
        return 500 <= status < 600
    return type(error).__name__ in _TEMPORARY_NAMES


def with_server_retries(call, *, sleep=None):
    """call(), tried again after a temporary server error, up to SERVER_RETRIES times; any other error, or the last
    one, is raised unchanged. Each wait is counted against the run in progress (throttled)."""
    sleep = sleep or time.sleep
    for attempt in range(SERVER_RETRIES + 1):
        try:
            return call()
        except Exception as exc:
            if attempt == SERVER_RETRIES or not is_temporary_server_error(exc):
                raise
            start = time.monotonic()
            try:
                sleep(SERVER_DELAYS[attempt])
            finally:
                throttled(time.monotonic() - start)


def native_request(settings, system, messages, tools):
    if len(tools) != 1 or not tools[0].get("strict"):
        raise ValueError("native strict generation requires one selected strict tool")
    if any(m["role"] != "user" or not isinstance(m["content"], str) for m in messages):
        raise ValueError("strict argument requests must be standalone text, not conversation replay")
    tool = tools[0]
    return {
        "systemInstruction": {"parts": [{"text": system or "Generate the selected tool's arguments."}]},
        "contents": [{"role": "user", "parts": [{"text": m["content"]}]} for m in messages],
        "tools": [{"functionDeclarations": [{"name": tool["name"],
                    "description": tool.get("description", ""),
                    "parametersJsonSchema": tool["input_schema"]}]}],
        "toolConfig": {"functionCallingConfig": {"mode": "ANY", "allowedFunctionNames": [tool["name"]]}},
        "generationConfig": {"maxOutputTokens": settings.max_tokens},
    }


def native_response(data, tool, model):
    candidate = (data.get("candidates") or [{}])[0]
    parts = candidate.get("content", {}).get("parts", [])
    blocks = []
    rejected = candidate.get("finishReason", "STOP") != "STOP"
    for part in parts:
        if part.get("functionCall"):
            call = part["functionCall"]
            if call.get("name") != tool["name"] or not Draft202012Validator(tool["input_schema"]).is_valid(call.get("args")):
                rejected = True
                continue
            blocks.append({"type": "tool_use", "id": "native_" + uuid.uuid4().hex,
                           "name": call["name"], "input": call["args"]})
        elif part.get("text") and not part.get("thought"):
            blocks.append({"type": "text", "text": part["text"]})
    usage = data.get("usageMetadata", {})
    cached = usage.get("cachedContentTokenCount", 0)
    if rejected:
        blocks = [{"type": "text", "text": "Strict response rejected: invalid arguments or incomplete generation. No tool executed."}]
    return blocks, "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn", data.get("modelVersion", model), Usage(
        input_tokens=max(0, usage.get("promptTokenCount", 0) - cached),
        output_tokens=usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
        cache_read_input_tokens=cached)


class SelectiveGeminiBackend(OpenAICompatibleBackend):
    name = "gemini-selective-strict"

    def create(self, *, system, messages, tools):
        return with_server_retries(lambda: self._create_once(system=system, messages=messages, tools=tools))

    def _create_once(self, *, system, messages, tools):
        if not any(t.get("strict") for t in tools or []):
            return super().create(system=system, messages=messages, tools=tools)
        s = self.settings
        payload = native_request(s, system, messages, tools)
        def send():
            response = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{s.model}:generateContent",
                headers={"x-goog-api-key": os.environ[s.api_key_env or "GEMINI_API_KEY"]},
                json=payload, timeout=60)
            response.raise_for_status()
            return response.json()
        return native_response(with_retries(send), tools[0], s.model)
