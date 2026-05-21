from __future__ import annotations

from app.llm import parse_llm_json_response, strip_json_fences


def test_strip_json_fences() -> None:
    raw = """```json
{"intent": "chat", "reply": "Hi", "confidence": 0.8}
```"""

    assert strip_json_fences(raw) == '{"intent": "chat", "reply": "Hi", "confidence": 0.8}'


def test_parse_llm_json_response_normalizes_fields() -> None:
    result = parse_llm_json_response(
        """```json
{
  "intent": "create_reminder",
  "reply": "Sure.",
  "reminder_text": "email Drew",
  "remind_at": "2026-05-22T09:00:00-07:00",
  "memory_to_save": null,
  "memory_query": null,
  "confidence": 2
}
```"""
    )

    assert result["intent"] == "create_reminder"
    assert result["reminder_text"] == "email Drew"
    assert result["confidence"] == 1.0


def test_parse_llm_json_response_falls_back_on_invalid_json() -> None:
    result = parse_llm_json_response("not json")

    assert result["intent"] == "unknown"
    assert result["confidence"] == 0
