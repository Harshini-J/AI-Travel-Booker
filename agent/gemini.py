"""Selective schema enforcement for Gemini, without claiming compatibility strict support.

Ordinary requests retain the compatibility API. A request offering exactly one
strict tool uses native generateContent/ANY, whose documented contract constrains
arguments to its schema. Mixed requests must make their tool choice separately.
Every create here performs one metered model request; no hidden repair calls.
"""
import os
import uuid

import httpx
from jsonschema import Draft202012Validator
from harness.backends import OpenAICompatibleBackend, with_retries
from harness.client import Usage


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
