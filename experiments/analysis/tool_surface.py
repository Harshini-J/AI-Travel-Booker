"""Measure definition overhead using actual API-reported prompt tokens; never estimates."""

import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import ROOT
from harness.backends import make_backend
from harness.client import ModelClient
from harness.pricing import PriceSheet
from harness.settings import load_settings
from agent.tools import definitions


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    settings = load_settings()
    surfaces = {
        "first_draft": definitions(first_draft=True),
        "rewritten": [{k: v for k, v in t.items() if k != "strict"} for t in definitions()],
    }
    if args.dry_run:
        print(
            json.dumps(
                {
                    "model": settings.model,
                    "tool_counts": {k: len(v) for k, v in surfaces.items()},
                    "paid_calls": 3,
                }
            )
        )
        return
    if Path(args.output).exists():
        raise SystemExit("Output already exists; choose a new evidence filename. No calls made.")
    import os

    if not os.environ.get(settings.api_key_env or "OPENAI_API_KEY"):
        raise SystemExit("API key environment variable is not set; no calls made.")
    client = ModelClient(
        make_backend(settings.provider, settings), PriceSheet(ROOT / "pricing.yaml")
    )
    prompt = [{"role": "user", "content": "Reply with OK. Do not call any tools."}]
    rows = {}
    for name, tools in {"without_tools": [], **surfaces}.items():
        r = client.create(
            system="Tool definition cost measurement.", messages=prompt, tools=tools
        )
        rows[name] = {
            "prompt_tokens": r.usage.prompt_tokens,
            "output_tokens": r.usage.output_tokens,
            "model": r.model,
            "cost_usd": r.cost_usd,
        }
    baseline = rows["without_tools"]["prompt_tokens"]
    for name in surfaces:
        rows[name]["definition_tokens"] = rows[name]["prompt_tokens"] - baseline
    output = {
        "calls": 3,
        "method": "Same one-message request, API-reported prompt-token difference; rewritten loop-selection surface (strict booking arguments use a separate single-tool request).",
        "measurements": rows,
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
