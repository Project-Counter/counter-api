import datetime as dt

import pytest

from counter_api_tools.client import build_base_url
from counter_api_tools.openapi_check.cli import assess, select_operations
from counter_api_tools.params import ParamError, Params, default_month


def test_operations_enumerated(spec):
    assert len(spec.operations) == 20
    tr = spec.find_operation("tr")
    assert tr.path == "/r51/reports/tr"
    assert {p.name for p in tr.required_params} == {"customer_id", "begin_date", "end_date"}
    assert tr.responses["200"].schema_pointers == {
        "application/json": "#/components/responses/200_TR/content/application~1json/schema"
    }


@pytest.mark.parametrize(
    "name,path",
    [
        ("status", "/r51/status"),
        ("reports", "/r51/reports"),
        ("/r51/reports/tr_j1", "/r51/reports/tr_j1"),
        ("reports/pr", "/r51/reports/pr"),
        ("get-r51-reports-ir_m1", "/r51/reports/ir_m1"),
        ("TR_B3", "/r51/reports/tr_b3"),
    ],
)
def test_find_operation(spec, name, path):
    assert spec.find_operation(name).path == path


def test_unknown_endpoint(spec):
    with pytest.raises(ParamError, match="Unknown endpoint"):
        select_operations(spec, ["nope"])


@pytest.mark.parametrize(
    "today,expected",
    [(dt.date(2026, 12, 1), "2026-10"), (dt.date(2026, 1, 15), "2025-11"), (dt.date(2026, 2, 28), "2025-12")],
)
def test_default_month(today, expected):
    assert default_month(today) == expected


def test_precedence_and_scoping(spec):
    params = Params.collect(
        spec,
        {"customer_id": "flag-cust", "api_key": None},
        ["metric_type=Total_Item_Requests", "tr:item_id=10.1/x", "status:platform=P"],
        env={"COUNTER_CUSTOMER_ID": "env-cust", "COUNTER_API_KEY": "secret"},
        today=dt.date(2026, 12, 1),
    )
    tr_query, _ = params.for_operation(spec.find_operation("tr"))
    assert tr_query["customer_id"] == "flag-cust"
    assert tr_query["api_key"] == "secret"
    assert tr_query["begin_date"] == tr_query["end_date"] == "2026-10"
    assert tr_query["item_id"] == "10.1/x"
    pr_query, ignored = params.for_operation(spec.find_operation("pr"))
    assert "item_id" not in pr_query and "item_id" not in ignored
    status_query, ignored = params.for_operation(spec.find_operation("status"))
    assert status_query == {"platform": "P"}
    assert "customer_id" in ignored and "begin_date" not in ignored


def test_unknown_param_warns(spec):
    params = Params.collect(spec, {}, ["foo=bar"], env={})
    assert any("foo" in w for w in params.warnings)


def test_invalid_param_syntax(spec):
    with pytest.raises(ParamError):
        Params.collect(spec, {}, ["novalue"], env={})


def test_sufficiency(spec):
    params = Params.collect(spec, {}, [], env={})
    decisions = {op.short_name: assess(op, params).decision for op in spec.operations}
    assert decisions["status"] == "READY"
    assert all(d == "SKIP" for name, d in decisions.items() if name != "status")

    params = Params.collect(spec, {"customer_id": "c"}, [], env={})
    assert all(assess(op, params).decision == "READY" for op in spec.operations)


def test_enum_warning(spec):
    params = Params.collect(spec, {"customer_id": "c"}, ["granularity=Weekly", "access_type=Open|Controlled"], env={})
    warnings = assess(spec.find_operation("tr"), params).warnings
    assert len(warnings) == 1 and "Weekly" in warnings[0]


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://x.org/counter", "https://x.org/counter"),
        ("https://x.org/counter/", "https://x.org/counter"),
        ("https://x.org/counter/r51", "https://x.org/counter"),
        ("https://x.org/counter/r51/", "https://x.org/counter"),
    ],
)
def test_base_url(url, expected):
    assert build_base_url(url) == expected
