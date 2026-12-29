"""JSON Schema validation for structured outputs and tool call extraction."""

import json
import re
from dataclasses import dataclass, field
from typing import Any

import jsonschema

_FENCED_JSON = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


@dataclass
class ValidationResult:
    valid: bool
    parsed: Any = None
    errors: list[str] = field(default_factory=list)


def parse_and_validate_json(content: str, schema: dict[str, Any]) -> ValidationResult:
    """Parse model output as JSON and validate it against a JSON Schema."""
    raw = content.strip()
    if not raw:
        return ValidationResult(valid=False, errors=["Empty response content"])

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        match = _FENCED_JSON.search(raw)
        if not match:
            return ValidationResult(valid=False, errors=["Response is not valid JSON"])
        try:
            parsed = json.loads(match.group(1).strip())
        except json.JSONDecodeError as exc:
            return ValidationResult(valid=False, errors=[f"Invalid JSON: {exc.msg}"])

    try:
        jsonschema.validate(instance=parsed, schema=schema)
    except jsonschema.SchemaError as exc:
        return ValidationResult(valid=False, parsed=parsed, errors=[f"Invalid schema: {exc.message}"])
    except jsonschema.ValidationError as exc:
        return ValidationResult(valid=False, parsed=parsed, errors=[exc.message])

    return ValidationResult(valid=True, parsed=parsed)


def extract_tool_calls(ollama_response: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract normalized tool calls from an Ollama /api/chat response."""
    raw_calls = ollama_response.get("message", {}).get("tool_calls") or []
    result: list[dict[str, Any]] = []
    for call in raw_calls:
        fn = call.get("function") or {}
        result.append(
            {
                "name": fn.get("name", "unknown"),
                "arguments": fn.get("arguments") or {},
            }
        )
    return result
