import pytest

from utils import try_parse_json, normalize_values, hash_bytes


def test_try_parse_json_simple_json_block():
    text = 'Please return: ```json {"chart_type":"bar","data":{"labels":["A","B"],"values":[1,2]}}```'
    parsed = try_parse_json(text)
    assert isinstance(parsed, dict)
    assert parsed.get("chart_type") == "bar"
    assert parsed["data"]["labels"] == ["A", "B"]
    assert parsed["data"]["values"] == [1, 2]


def test_try_parse_json_trailing_commas_and_brackets():
    text = '```json { "data": [1,2,], "labels": ["x", "y",], } ```'
    parsed = try_parse_json(text)
    assert isinstance(parsed, dict)
    assert parsed.get("data") == [1, 2]
    assert parsed.get("labels") == ["x", "y"]


def test_try_parse_json_python_style_literal():
    text = "{'a': 10, 'b': 'ok'}"
    parsed = try_parse_json(text)
    assert isinstance(parsed, dict)
    assert parsed["a"] == 10
    assert parsed["b"] == "ok"


def test_try_parse_json_no_json_returns_none():
    assert try_parse_json("no json here") is None


def test_normalize_values_mixed_types():
    vals = ["1,000", "2.5", "3", None, "NaN", "foo", 4]
    normalized = normalize_values(vals)
    # Expect numeric coercion where possible; non-numeric -> 0.0
    assert normalized == [1000.0, 2.5, 3.0, 0.0, 0.0, 0.0, 4.0]


def test_normalize_values_empty_list():
    assert normalize_values([]) == []


def test_hash_bytes_is_sha1_hex():
    b = b"abc"
    h = hash_bytes(b)
    assert isinstance(h, str)
    assert len(h) == 40
    # deterministic
    assert h == hash_bytes(b)
