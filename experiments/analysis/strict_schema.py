"""Free schema counts against the Assignment 3 Part A fallback; no provider claims."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from agent.tools import definitions, STRICT_LOCAL_KEYWORDS

SOURCE = "https://github.com/jxiong321/agentic-ai-homework-3/blob/06d64142ff3dd8dd875bbb9cf75113b5fd40582a/tools/audit_limits.yaml"
LIMITS = {"strict_tools": 20, "optional_params": 0, "union_params": 16,
          "properties_per_tool": 100, "object_depth": 5}


def inspect(schema):
    result = {"properties": 0, "optional_params": 0, "union_params": 0,
              "object_depth": 0, "open_objects": 0, "unsupported_keywords": []}
    def walk(node, depth=0):
        if not isinstance(node, dict):
            return
        result["unsupported_keywords"].extend(sorted(set(node) & STRICT_LOCAL_KEYWORDS))
        if node.get("type") == "object" or "properties" in node:
            depth += 1
            result["object_depth"] = max(result["object_depth"], depth)
            result["open_objects"] += node.get("additionalProperties") is not False
            props, required = node.get("properties", {}), set(node.get("required", []))
            result["properties"] += len(props)
            result["optional_params"] += len(set(props) - required)
            for prop in props.values():
                typ = prop.get("type")
                result["union_params"] += bool(isinstance(typ, list) and len(typ) > 1 or
                                               "anyOf" in prop or "oneOf" in prop)
                walk(prop, depth)
        if isinstance(node.get("items"), dict):
            walk(node["items"], depth)
        for key in ("anyOf", "oneOf"):
            for branch in node.get(key, []):
                walk(branch, depth)
    walk(schema)
    return result


def report():
    candidates = [t for t in definitions(switch=lambda _: "on") if t.get("strict")]
    counts = {t["name"]: inspect(t["input_schema"]) for t in candidates}
    fits = (len(counts) <= LIMITS["strict_tools"] and
            sum(c["optional_params"] for c in counts.values()) <= LIMITS["optional_params"] and
            sum(c["union_params"] for c in counts.values()) <= LIMITS["union_params"] and
            all(c["properties"] <= LIMITS["properties_per_tool"] and c["object_depth"] <= LIMITS["object_depth"]
                and not c["open_objects"] and not c["unsupported_keywords"] for c in counts.values()))
    return {"source": SOURCE, "source_limits_read": "2026-08", "read_date": "2026-11-01",
            "limits": LIMITS, "candidate_tools": len(counts), "counts": counts, "fits_fallback": fits,
            "active_strict_tools": sum(bool(t.get("strict")) for t in definitions()),
            "limitation": "This is a local course-budget audit, not a provider enforcement test."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = report()
    text = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
    print(text, end="")
    raise SystemExit(0 if result["fits_fallback"] else 1)
