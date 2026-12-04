"""Official MCP 2.3 server, modern stateless JSON/HTTP transport (2026-07-28).

The registry constructs a request-scoped server in this process. HTTP is carried
through ASGI, so no listening port, persistent handshake, session, roots, sampling
or logging capability is needed. All domain state remains in the sandbox and
agent checkpoints. The same ASGI app can be served over a local socket.
"""
import asyncio
import contextvars
from concurrent.futures import ThreadPoolExecutor
import json
import os
import uuid

import anyio
import httpx2
from jsonschema import Draft202012Validator
from mcp import types
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError
from mcp.types.version import LATEST_MODERN_VERSION

from agent import replay
from agent.bounds import BoundReached
from agent.tools import base_definitions
from sandbox.errors import SandboxError

PROTOCOL = LATEST_MODERN_VERSION
SDK_VERSION = "2.3.0"


class ProtocolError(RuntimeError):
    pass


class ExecutionError(SandboxError):
    def __init__(self, value):
        self.code = value.get("code", "internal_error")
        super().__init__(value.get("message", "Tool execution failed"), value.get("fix", "Review this call."))


class ToolsPaused(SandboxError):
    code = "tools_paused"


def check_operator_pause():
    path = os.environ.get("TRAVEL_TOOL_PAUSE_FILE")
    if not path:
        return
    try:
        os.lstat(path)
    except FileNotFoundError:
        return
    except OSError:
        raise ToolsPaused("Cannot verify the operator pause file.",
                          "Ask the operator to check the configured path.")
    raise ToolsPaused("Tool execution is paused by the operator.",
                      "Wait for the operator to resume tool execution.")


def build_app(invoke, writes):
    def definitions():
        result = base_definitions()
        for item in result:
            if item["name"] in writes:
                schema = item["input_schema"]
                schema["properties"]["_key"] = {"type": "string", "minLength": 1}
                schema["required"].append("_key")
        return result

    async def list_tools(ctx, params):
        return types.ListToolsResult(tools=[types.Tool(name=t["name"], description=t["description"],
                                                       input_schema=t["input_schema"]) for t in definitions()])

    async def call_tool(ctx, params):
        table = {t["name"]: t for t in definitions()}
        if params.name not in table:
            raise MCPError(-32602, "Unknown tool")
        args = dict(params.arguments or {})
        errors = list(Draft202012Validator(table[params.name]["input_schema"]).iter_errors(args))
        if errors:
            raise MCPError(-32602, "Arguments do not match the tool schema")
        key = args.pop("_key", None)
        try:
            check_operator_pause()
            result = invoke(params.name, args, key)
            return types.CallToolResult(content=[types.TextContent(text=json.dumps(result))],
                                        structured_content={"result": result})
        except SandboxError as exc:
            value = {"code": exc.code, "message": exc.message, "fix": exc.fix, "retryable": False}
        except (TimeoutError, ConnectionError) as exc:
            value = {"code": "transient", "message": "Tool temporarily unavailable", "fix": "Retry only after reconciliation", "retryable": True}
        except Exception as exc:
            if getattr(exc, "agent_bound", False):
                value = {"code": "agent_bound", "reason": exc.reason}
            elif type(exc).__name__ == "HeldDraft":
                value = {"code": "draft_held_at_bound", "message": str(exc), "fix": "Review the draft."}
            else:
                value = {"code": "internal_error", "message": "Tool execution failed", "fix": "Review the trace and recorded effects."}
        return types.CallToolResult(content=[types.TextContent(text=json.dumps(value))],
                                    structured_content=value, is_error=True)

    server = Server("travel-tools", version="2", on_list_tools=list_tools, on_call_tool=call_tool)
    return server.streamable_http_app(json_response=True, stateless_http=True)


async def request(app, method, params=None, ident=None):
    ident = ident or uuid.uuid4().hex
    body = {"jsonrpc": "2.0", "id": ident, "method": method,
            "params": {**(params or {}), "_meta": {
                "io.modelcontextprotocol/protocolVersion": PROTOCOL,
                "io.modelcontextprotocol/clientInfo": {"name": "travel-registry", "version": "2"},
                "io.modelcontextprotocol/clientCapabilities": {}}}}
    headers = {"accept": "application/json, text/event-stream", "content-type": "application/json",
               "mcp-protocol-version": PROTOCOL, "mcp-method": method}
    if params and "name" in params:
        headers["mcp-name"] = params["name"]
    async with app.router.lifespan_context(app):
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://127.0.0.1:8000") as client:
            response = await client.post("/mcp", json=body, headers=headers)
    if "mcp-session-id" in response.headers:
        raise ProtocolError("Stateless server issued a session ID")
    payload = response.json()
    if payload.get("id") != ident or (response.status_code != 200 and "error" not in payload):
        raise ProtocolError("Invalid MCP response envelope")
    return payload


def _unwind(exc):
    if isinstance(exc, replay.Paused):
        raise exc
    for child in getattr(exc, "exceptions", ()):
        _unwind(child)


def call(name, args, key, invoke, writes, trace):
    ident = uuid.uuid4().hex
    app = build_app(invoke, writes)
    wire_args = {**args, **({"_key": key} if name in writes else {})}
    trace.event("mcp_request", request_id=ident, method="tools/call", tool=name, key=key, protocol=PROTOCOL)
    try:
        def invoke_request():
            return anyio.run(request, app, "tools/call", {"name": name, "arguments": wire_args}, ident)
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            payload = invoke_request()
        else:
            # Code programs call the same registry from an MCP callback. Preserve
            # run, checkpoint and budget context across the nested transport.
            context = contextvars.copy_context()
            def nested_request():
                import sniffio
                token = sniffio.current_async_library_cvar.set(None)
                try:
                    return invoke_request()
                finally:
                    sniffio.current_async_library_cvar.reset(token)
            with ThreadPoolExecutor(max_workers=1) as pool:
                payload = pool.submit(context.run, nested_request).result()
    except BaseException as exc:
        _unwind(exc)
        raise
    if "error" in payload:
        trace.event("mcp_protocol_error", request_id=ident, error=payload["error"])
        raise ProtocolError(str(payload["error"]))
    result = payload["result"]
    trace.event("mcp_result", request_id=ident, tool=name, is_error=result.get("isError", False))
    data = result.get("structuredContent")
    if result.get("isError"):
        if data.get("code") == "agent_bound":
            raise BoundReached(data["reason"])
        if data.get("retryable"):
            raise TimeoutError(data["message"])
        raise ExecutionError(data)
    return data["result"]


def list_tools():
    from agent.registry import WRITES
    app = build_app(lambda *_: None, WRITES)
    return anyio.run(request, app, "tools/list")["result"]["tools"]
