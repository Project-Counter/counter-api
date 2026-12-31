import json

import httpx
import pytest
import respx

from counter_api_tools import client as client_mod
from counter_api_tools.openapi_check.cli import main

BASE = "https://counter.example.org/api"


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(client_mod.time, "sleep", lambda _s: None)


def run_json(capsys, *args):
    code = main([BASE, *args, "--json", "--retry-wait", "0"])
    out = capsys.readouterr().out
    return code, json.loads(out)


@respx.mock
def test_all_endpoints_with_discovery(capsys, examples):
    respx.get(f"{BASE}/r51/status").respond(200, json=[examples["Status"]])
    respx.get(f"{BASE}/r51/members").respond(200, json=[examples["Member"]])
    respx.get(f"{BASE}/r51/platforms").respond(200, json=[examples["Platform"]])
    reports = [r for r in [examples["Report"]] if r["Report_ID"] == "PR"]
    respx.get(f"{BASE}/r51/reports").respond(200, json=reports)
    pr = respx.get(f"{BASE}/r51/reports/pr").respond(400, json={"Code": 3020, "Message": "Invalid Date Arguments"})

    code, doc = run_json(capsys, "--customer-id", "C1", "--api-key", "topsecret")
    by_path = {e["endpoint"]: e for e in doc["endpoints"]}
    assert by_path["/r51/reports"]["outcome"] == "PASS"
    assert by_path["/r51/reports/pr"]["label"] == "PASS (exception 3020)"
    assert by_path["/r51/reports/tr"]["outcome"] == "SKIP"
    assert "not supported" in by_path["/r51/reports/tr"]["reason"]
    assert pr.calls.last.request.url.params["customer_id"] == "C1"
    assert "topsecret" not in json.dumps(doc)
    assert doc["summary"]["SKIP"] == 15
    assert code == (1 if doc["summary"]["FAIL"] else 0)


@respx.mock
def test_explicit_endpoint_retries_202(capsys, examples):
    route = respx.get(f"{BASE}/r51/reports/tr").mock(
        side_effect=[
            httpx.Response(202, json={"Code": 1011, "Message": "Report Queued for Processing"}),
            httpx.Response(200, json=examples["TR"]),
        ]
    )
    code, doc = run_json(capsys, "tr", "--customer-id", "C1", "--begin-date", "2024-01", "--end-date", "2024-03")
    assert route.call_count == 2
    (entry,) = doc["endpoints"]
    assert entry["outcome"] == "PASS"
    assert entry["request"]["attempts"] == 2
    assert entry["parameters"]["begin_date"] == "2024-01"
    assert code == 0


@respx.mock
def test_invalid_response_fails(capsys, tmp_path):
    respx.get(f"{BASE}/r51/status").respond(200, json=[{"Bogus": True}])
    code = main([BASE, "status", "--save-dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 1
    assert "FAIL" in out
    assert (tmp_path / "r51_status.json").read_text() == '[{"Bogus":true}]'
    meta = json.loads((tmp_path / "r51_status.meta.json").read_text())
    assert meta["status_code"] == 200


def test_skipped_explicit_endpoint(capsys):
    code, doc = run_json(capsys, "members")
    assert doc["endpoints"][0]["outcome"] == "SKIP"
    assert code == 0


def test_unknown_endpoint_exit_code(capsys):
    assert main([BASE, "bogus"]) == 2
