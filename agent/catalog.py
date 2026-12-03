"""Deferred model tool definitions; server catalogue stays complete and sorted."""
import re
from agent import tools
from harness import runtime

CORE = frozenset({"search_tools", "search_session", "read_thread", "get_trip"})


def search(query):
    terms = re.findall(r"[a-z0-9]+", query.lower())
    table = tools.base_definitions()
    exact = [t for t in table if t["name"] == query.strip().lower()]
    if exact:
        return {"query": query, "matched": True, "tools": exact}
    scored = []
    for tool in table:
        name = tool["name"]
        score = sum(5 if term in name else 1 if term in tool["description"].lower() else 0 for term in terms)
        if score:
            scored.append((score, name, tool))
    scored.sort(key=lambda item: (-item[0], item[1]))
    selected = [item[2] for item in scored[:8]]
    # The first model request remains core-only. A successful broad search is
    # ranked using the already-routed operation, so "trip" cannot hide cancellation.
    from agent import replay
    execution = replay.current()
    if selected and execution:
        intent = execution.state.get("route", {}).get("intent")
        needed = routed_tools(intent, execution.state.get("request", ""))
        preferred = [t for t in table if t["name"] in needed]
        selected = (preferred + [t for t in selected if t["name"] not in needed])[:8]
    return {"query": query, "matched": bool(selected), "tools": selected}


class Catalog:
    def __init__(self, definitions):
        self.table = {tool["name"]: tool for tool in definitions}
        self.names = set(self.table) if runtime.switch("tools.loading", default="all") == "all" else set(CORE) & self.table.keys()

    def offered(self):
        return [self.table[name] for name in sorted(self.names)]

    def include(self, result):
        self.names.update(tool["name"] for tool in result.get("tools", []) if tool["name"] in self.table)


def routed_tools(intent, request):
    """Load the operation already identified by routing, not an entire catalogue."""
    if intent == "cancellation":
        return ["request_cancellation"]
    if (intent == "question" and re.search(r"\bbookings\b", request, re.I)
            and runtime.switch("code_calls.many_results", default="off") == "on"):
        return ["run_code"]
    return []
