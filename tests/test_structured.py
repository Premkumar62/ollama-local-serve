from app.structured import extract_tool_calls, parse_and_validate_json

SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string"}, "score": {"type": "integer"}},
    "required": ["title", "score"],
}


def test_valid_json_matches_schema():
    res = parse_and_validate_json('{"title": "ok", "score": 5}', SCHEMA)
    assert res.valid is True
    assert res.parsed == {"title": "ok", "score": 5}
    assert res.errors == []


def test_fenced_json_is_extracted_and_validated():
    res = parse_and_validate_json('```json\n{"title": "hi", "score": 1}\n```', SCHEMA)
    assert res.valid is True
    assert res.parsed["title"] == "hi"


def test_invalid_schema_reports_errors():
    res = parse_and_validate_json('{"title": "missing-score"}', SCHEMA)
    assert res.valid is False
    assert res.errors


def test_invalid_json_text_fails_cleanly():
    res = parse_and_validate_json("not json at all", SCHEMA)
    assert res.valid is False
    assert "not valid JSON" in res.errors[0]


def test_extract_tool_calls():
    ollama_resp = {
        "message": {
            "role": "assistant",
            "tool_calls": [
                {"function": {"name": "get_weather", "arguments": {"city": "Berlin"}}},
                {"function": {"name": "get_time"}},
            ],
        }
    }
    calls = extract_tool_calls(ollama_resp)
    assert calls == [
        {"name": "get_weather", "arguments": {"city": "Berlin"}},
        {"name": "get_time", "arguments": {}},
    ]
