"""Tests for --ai: requested filters, the AI usage schema extension and the extra checks."""

import copy
import json

import pytest
import respx

from counter_api_tools.openapi_check import ai
from counter_api_tools.openapi_check.cli import assess, main
from counter_api_tools.openapi_check.validate import ResponseValidator
from counter_api_tools.params import Params

BASE = "https://counter.example.org/api"
JSON = "application/json"
MONTHS = {"2022-01": 3, "2022-02": 2, "2022-03": 1}
AI_ITEM_METRICS = [
    "Total_AI_Investigations",
    "Unique_AI_Investigations",
    "Total_AI_Requests",
    "Unique_AI_Requests",
    "Total_Retrieved_Investigations",
    "Total_Retrieved_Requests",
]


def perf(*metrics):
    return {m: dict(MONTHS) for m in metrics}


def validate(spec, op, body):
    return ResponseValidator(spec).validate(spec.find_operation(op), 200, JSON, json.dumps(body).encode())


def with_ai_header(report, access="Regular|TDM|Agent", metrics=AI_ITEM_METRICS):
    report["Report_Header"]["Report_Filters"]["Access_Method"] = access.split("|")
    report["Report_Header"]["Report_Filters"]["Metric_Type"] = list(metrics)
    return report


def agent_row(template, *metrics):
    row = copy.deepcopy(template)
    row["Access_Method"] = "Agent"
    row["Performance"] = perf(*metrics)
    return row


# --- Requested filters ---------------------------------------------------------------


def test_ai_metric_types_from_spec(spec):
    assert ai.ai_metric_types(spec) == ["AI_Responses_Generated", *AI_ITEM_METRICS]


def test_requested_values_only(spec):
    pr = ai.requested_values(spec, spec.find_operation("pr"), ai.ONLY)
    assert pr == {"access_method": "Agent", "metric_type": "|".join(["AI_Responses_Generated", *AI_ITEM_METRICS])}
    for name in ("dr", "tr", "ir"):
        values = ai.requested_values(spec, spec.find_operation(name), ai.ONLY)
        assert values["metric_type"].split("|") == AI_ITEM_METRICS


def test_requested_values_with_lists_all_metrics(spec):
    tr = ai.requested_values(spec, spec.find_operation("tr"), ai.WITH)
    assert tr["access_method"] == "Regular|TDM|Agent"
    metrics = tr["metric_type"].split("|")
    assert metrics == ai.report_metric_types(spec, "TR")
    assert {"Total_Item_Requests", "No_License", "Total_AI_Requests"} <= set(metrics)
    assert "AI_Responses_Generated" not in metrics
    assert "Searches_Platform" in ai.requested_values(spec, spec.find_operation("pr"), ai.WITH)["metric_type"]


def test_apply_scopes_filters_to_master_reports(spec):
    params = Params.collect(spec, {"customer_id": "c"}, [], env={})
    ai.apply(params, spec, spec.operations, ai.ONLY)
    tr, _ = params.for_operation(spec.find_operation("tr"))
    assert tr["access_method"] == "Agent"
    assert tr["attributes_to_show"] == "Access_Method"
    for name in ("tr_j1", "pr_p1", "status", "reports"):
        query, _ = params.for_operation(spec.find_operation(name))
        assert "access_method" not in query and "metric_type" not in query
    assert params.warnings == []


def test_apply_user_values_take_precedence(spec):
    params = Params.collect(
        spec,
        {"customer_id": "c"},
        ["access_method=Agent", "tr:metric_type=Total_AI_Requests", "attributes_to_show=YOP"],
        env={},
    )
    ai.apply(params, spec, spec.operations, ai.WITH)
    tr, _ = params.for_operation(spec.find_operation("tr"))
    assert tr["access_method"] == "Agent"
    assert tr["metric_type"] == "Total_AI_Requests"
    assert tr["attributes_to_show"] == "YOP|Access_Method"
    ir, _ = params.for_operation(spec.find_operation("ir"))
    assert "Total_Item_Requests" in ir["metric_type"]
    assert any("access_method given explicitly" in w for w in params.warnings)
    assert any("metric_type given explicitly" in w for w in params.warnings)


def test_standard_views_skipped_only_in_only_mode(spec):
    params = Params.collect(spec, {"customer_id": "c"}, [], env={})
    tr_j1 = spec.find_operation("tr_j1")
    assert assess(tr_j1, params, ai.ONLY).decision == "SKIP"
    assert assess(tr_j1, params, ai.WITH).decision == "READY"
    assert assess(spec.find_operation("tr"), params, ai.ONLY).decision == "READY"


@pytest.mark.parametrize("value,warns", [("Agent", False), ("Agent|Regular|TDM", False), ("Agnet", True), ("Regular|", True)])
def test_access_method_pattern_warning(spec, value, warns):
    params = Params.collect(spec, {"customer_id": "c"}, [f"access_method={value}"], env={})
    warnings = assess(spec.find_operation("tr"), params).warnings
    assert bool(warnings) == warns, warnings


# --- The AI usage schema extension ---------------------------------------------------


def test_tr_with_agent_row_valid(spec, examples):
    tr = with_ai_header(copy.deepcopy(examples["TR"]))
    rows = tr["Report_Items"][0]["Attribute_Performance"]
    rows.append(agent_row(rows[0], *AI_ITEM_METRICS))
    result = validate(spec, "tr", tr)
    assert result.outcome == "PASS", result.schema_errors


def test_pr_ai_responses_generated_on_platform_row(spec, examples):
    pr = with_ai_header(copy.deepcopy(examples["PR"]), metrics=["AI_Responses_Generated"])
    pr["Report_Items"][0]["Attribute_Performance"].append(
        {"Data_Type": "Platform", "Access_Method": "Agent", "Performance": perf("AI_Responses_Generated")}
    )
    result = validate(spec, "pr", pr)
    assert result.outcome == "PASS", result.schema_errors


@pytest.mark.parametrize(
    "case",
    ["ai_metric_on_regular_row", "regular_metric_on_agent_row", "ai_responses_generated_in_tr"],
)
def test_tr_invalid_ai_usage(spec, examples, case):
    tr = with_ai_header(copy.deepcopy(examples["TR"]))
    rows = tr["Report_Items"][0]["Attribute_Performance"]
    if case == "ai_metric_on_regular_row":
        rows[0]["Performance"]["Total_AI_Requests"] = dict(MONTHS)
    elif case == "regular_metric_on_agent_row":
        rows.append(agent_row(rows[0], "Total_AI_Requests", "Total_Item_Requests"))
    else:
        rows.append(agent_row(rows[0], "AI_Responses_Generated"))
    assert validate(spec, "tr", tr).outcome == "FAIL"


def test_dr_agent_on_database_row_invalid(spec, examples):
    dr = with_ai_header(copy.deepcopy(examples["DR"]))
    dr["Report_Items"][0]["Attribute_Performance"] = [
        {"Data_Type": "Database_Full", "Access_Method": "Agent", "Performance": perf("Total_AI_Investigations")}
    ]
    assert validate(spec, "dr", dr).outcome == "FAIL"


def _components(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "Components":
                yield from value
            else:
                yield from _components(value)
    elif isinstance(node, list):
        for item in node:
            yield from _components(item)


@pytest.mark.parametrize("metric,outcome", [("Total_AI_Requests", "PASS"), ("Unique_AI_Investigations", "FAIL")])
def test_ir_component_ai_metrics(spec, metric, outcome):
    """Components only have the Total AI metrics (uses the AI example of the IR schema)."""
    ir = copy.deepcopy(next(e for e in spec.document["components"]["schemas"]["IR"]["examples"] if "Agent" in json.dumps(e)))
    components = list(_components(ir))
    assert components
    for component in components:
        for row in component["Attribute_Performance"]:
            row["Performance"] = perf(metric)
    result = validate(spec, "ir", ir)
    assert result.outcome == outcome, result.schema_errors


# --- Checks the schema cannot express --------------------------------------------------


def run_check(spec, report, query, mode=ai.ONLY, op="tr"):
    return ai.check_report(
        spec.find_operation(op), mode, query, json.dumps(report).encode(), ai.ai_metric_types(spec)
    )


ONLY_QUERY = {
    "access_method": "Agent",
    "metric_type": "|".join(AI_ITEM_METRICS),
    "attributes_to_show": "Access_Method",
}


def agent_only_tr(examples):
    tr = with_ai_header(copy.deepcopy(examples["TR"]), access="Agent")
    for item in tr["Report_Items"]:
        item["Attribute_Performance"] = [agent_row(item["Attribute_Performance"][0], *AI_ITEM_METRICS)]
    return tr


def test_check_clean_report(spec, examples):
    warnings, notes = run_check(spec, agent_only_tr(examples), ONLY_QUERY)
    assert warnings == []
    assert any("Access_Method Agent" in n for n in notes)


def test_check_regular_rows_in_only_mode(spec, examples):
    tr = agent_only_tr(examples)
    tr["Report_Items"][0]["Attribute_Performance"].append(copy.deepcopy(examples["TR"]["Report_Items"][0]["Attribute_Performance"][0]))
    warnings, _ = run_check(spec, tr, ONLY_QUERY)
    assert any("1 Regular" in w for w in warnings)


def test_check_report_filters_not_echoed(spec, examples):
    tr = agent_only_tr(examples)
    tr["Report_Header"]["Report_Filters"] = {"Begin_Date": "2022-01-01", "End_Date": "2022-03-31"}
    warnings, _ = run_check(spec, tr, ONLY_QUERY)
    assert any("Access_Method Agent" in w for w in warnings)
    assert any("Total_AI_Requests" in w for w in warnings)


def test_check_rows_without_access_method(spec, examples):
    tr = agent_only_tr(examples)
    del tr["Report_Items"][0]["Attribute_Performance"][0]["Access_Method"]
    warnings, _ = run_check(spec, tr, ONLY_QUERY)
    assert any("without the Access_Method attribute" in w for w in warnings)


def test_check_no_agent_rows_is_a_note(spec, examples):
    tr = with_ai_header(copy.deepcopy(examples["TR"]))
    query = {**ONLY_QUERY, "access_method": "Regular|TDM|Agent"}
    warnings, notes = run_check(spec, tr, query, mode=ai.WITH)
    assert warnings == []
    assert any("no rows with Access_Method Agent" in n for n in notes)


def test_check_exception_3060(spec, examples):
    tr = copy.deepcopy(examples["TR"])
    tr["Report_Header"]["Exceptions"] = [
        {"Code": 3060, "Message": "Invalid ReportFilter Value", "Data": "Access_Method=Agent ignored"}
    ]
    warnings, notes = run_check(spec, tr, ONLY_QUERY)
    assert warnings == []
    assert len(notes) == 1 and "3060" in notes[0] and "Access_Method=Agent ignored" in notes[0]


# --- CLI -------------------------------------------------------------------------------


@respx.mock
def test_cli_ai_only(capsys, spec, examples):
    tr = respx.get(f"{BASE}/r51/reports/tr").respond(200, json=agent_only_tr(examples))
    code = main([BASE, "tr", "tr_j1", "--customer-id", "C1", "--ai", "only", "--json"])
    doc = json.loads(capsys.readouterr().out)
    assert doc["ai_mode"] == "only"
    by_path = {e["endpoint"]: e for e in doc["endpoints"]}
    assert by_path["/r51/reports/tr_j1"]["outcome"] == "SKIP"
    entry = by_path["/r51/reports/tr"]
    assert entry["outcome"] == "PASS", entry
    assert "warnings" not in entry
    assert entry["notes"]
    sent = tr.calls.last.request.url.params
    assert sent["access_method"] == "Agent"
    assert sent["metric_type"].split("|") == AI_ITEM_METRICS
    assert sent["attributes_to_show"] == "Access_Method"
    assert code == 0


def test_cli_ai_from_env(capsys, monkeypatch):
    monkeypatch.setenv("COUNTER_AI", "bogus")
    assert main([BASE, "tr"]) == 2
    assert "COUNTER_AI" in capsys.readouterr().out
