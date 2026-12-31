import copy
import json

import pytest

from counter_api_tools.openapi_check.validate import ResponseValidator

JSON = "application/json; charset=utf-8"


def run(spec, op, status, body, content_type=JSON):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return ResponseValidator(spec).validate(spec.find_operation(op), status, content_type, raw)


def test_valid_tr(spec, examples):
    result = run(spec, "tr", 200, examples["TR"])
    assert result.outcome == "PASS", result.schema_errors


@pytest.mark.parametrize("name", ["PR", "DR", "TR", "IR"])
def test_all_report_examples_valid(spec, name):
    for example in spec.document["components"]["schemas"][name].get("examples", []):
        result = run(spec, name.lower(), 200, example)
        assert result.outcome == "PASS", result.schema_errors


def test_invalid_tr(spec, examples):
    body = copy.deepcopy(examples["TR"])
    del body["Report_Header"]
    body["Unexpected"] = 1
    result = run(spec, "tr", 200, body)
    assert result.outcome == "FAIL"
    assert result.schema_error_count >= 1


def test_valid_exception(spec):
    result = run(spec, "tr", 400, {"Code": 3020, "Message": "Invalid Date Arguments"})
    assert result.outcome == "PASS"
    assert result.label == "PASS (exception 3020)"


def test_wrong_exception_for_status(spec):
    result = run(spec, "tr", 400, {"Code": 1011, "Message": "Report Queued for Processing"})
    assert result.outcome == "FAIL"
    assert result.exception_code == 1011


def test_undeclared_status(spec):
    result = run(spec, "tr", 500, {"Code": 1000, "Message": "Service Not Available"})
    assert result.outcome == "FAIL"
    assert "not declared" in result.problems[0]


def test_wrong_content_type(spec):
    result = run(spec, "status", 200, [], content_type="text/html")
    assert result.outcome == "FAIL"
    assert any("Content-Type" in p for p in result.problems)


def test_not_json(spec):
    result = run(spec, "status", 200, b"<html>")
    assert result.outcome == "FAIL"
    assert "not valid JSON" in result.problems[0]


def test_max_errors(spec):
    validator = ResponseValidator(spec, max_errors=1)
    body = json.dumps([{"Foo": 1}, {"Bar": 2}]).encode()
    result = validator.validate(spec.find_operation("reports"), 200, JSON, body)
    assert result.schema_error_count > 1
    assert len(result.schema_errors) == 1
