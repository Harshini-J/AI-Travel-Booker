"""The plan: its step schema and the constants others import.

The schema is agent/plan_schema.json. It is also the input_schema of the planner's
submit_plan tool. The validator, planner, reviser and executor are added here.

A plan is {"version": int, "steps": [step, ...]}. A step is
{id, action, tool, args_json, depends_on, expected_result, outcome, checkpoint, status}.
"""

from __future__ import annotations

import json
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("plan_schema.json")

FILL = "$fill"  # an args_json value that waits on an earlier step's result
OUTCOME_KINDS = ("count_at_least", "field_present", "status_equals", "record_created")
STATUSES = ("pending", "done", "failed")


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text())
