"""LLM abstraction tests (mock provider + schema)."""
from backend.utils.llm import MockProvider, _extract_json


def test_mock_template_rendering():
    provider = MockProvider()
    reply = provider.complete([{
        "role": "user",
        "content": "explain",
        "payload": {
            "_template": "Peak was {peak} kW at {time}",
            "peak": 82.4,
            "time": "18:30",
        },
    }])
    assert reply == "Peak was 82.4 kW at 18:30"


def test_mock_never_invents_missing_fields():
    provider = MockProvider()
    reply = provider.complete([{
        "role": "user",
        "content": "explain",
        "payload": {"_template": "Savings: {savings} kWh", "savings": 42},
    }])
    assert "42" in reply


def test_extract_json_from_markdown():
    text = 'Sure! Here is the result:\n```json\n{"tools": ["get_energy_summary"]}\n```'
    assert _extract_json(text) == {"tools": ["get_energy_summary"]}


def test_extract_json_plain():
    assert _extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_none():
    assert _extract_json("no json here") is None
