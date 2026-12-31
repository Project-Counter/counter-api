"""Requesting and checking AI usage (COUNTER Best Practice on Generative and Agentic AI).

The best practice (https://www.countermetrics.org/code-of-practice/best-practice/bp-ai/)
adds the Access_Method ``Agent`` and AI Metric_Types to the PR, DR, TR and IR reports.
AI usage is only returned when it is explicitly called for with both the
``access_method`` and the ``metric_type`` filters, and never in Standard Views.

The metric lists are taken from the specification (``AI_Metric_Type`` and the
``Metric_Type`` enumeration of each ``<REPORT>_Report_Filters`` schema), so they
follow the schema that is being tested.
"""

import json
from collections import Counter
from collections.abc import Iterator
from typing import Any

from ..params import ParamError, Params, ParamSource
from ..spec import Operation, Spec

WITH = "with"
ONLY = "only"
AI_MODES = (WITH, ONLY)

AGENT = "Agent"
AI_REPORTS = ("PR", "DR", "TR", "IR")
AI_METRIC_TYPE_SCHEMA = "AI_Metric_Type"
EXCEPTION_INVALID_FILTER_VALUE = 3060

ORIGIN = "--ai"


def supports_ai(op: Operation) -> bool:
    """Whether AI usage can be requested from the operation (master reports only)."""
    return op.is_report and op.report_id in AI_REPORTS


def is_standard_view(op: Operation) -> bool:
    return op.is_report and op.report_id not in AI_REPORTS


def _schemas(spec: Spec) -> dict[str, Any]:
    return spec.document.get("components", {}).get("schemas", {})


def ai_metric_types(spec: Spec) -> list[str]:
    schema = _schemas(spec).get(AI_METRIC_TYPE_SCHEMA)
    enum = schema.get("enum") if isinstance(schema, dict) else None
    if not enum:
        raise ParamError(
            f"--ai needs a specification with the AI usage extension "
            f"(components/schemas/{AI_METRIC_TYPE_SCHEMA} not found in the spec)"
        )
    return list(enum)


def _find_property(spec: Spec, schema: Any, name: str, depth: int = 0) -> Any:
    """Find a property definition in a schema, following ``allOf`` and local ``$ref``."""
    if depth > 10 or not isinstance(schema, dict):
        return None
    if "$ref" in schema:
        try:
            return _find_property(spec, spec.resolve(schema["$ref"]), name, depth + 1)
        except (KeyError, IndexError, ValueError):
            return None
    prop = schema.get("properties", {}).get(name)
    if prop is not None:
        return prop
    for sub in schema.get("allOf", []):
        found = _find_property(spec, sub, name, depth + 1)
        if found is not None:
            return found
    return None


def report_metric_types(spec: Spec, report_id: str) -> list[str]:
    """All Metric_Types allowed in the Report_Filters of a report, in spec order."""
    filters = _schemas(spec).get(f"{report_id}_Report_Filters")
    prop = _find_property(spec, filters, "Metric_Type")
    items = prop.get("items", {}) if isinstance(prop, dict) else {}
    if isinstance(items, dict) and "$ref" in items:
        items = spec.resolve(items["$ref"])
    enum = items.get("enum") if isinstance(items, dict) else None
    if not enum:
        raise ParamError(f"Cannot determine the Metric_Types of report {report_id} from the specification")
    return list(enum)


def requested_values(spec: Spec, op: Operation, mode: str) -> dict[str, str]:
    """access_method and metric_type to send to a master report in the given mode."""
    all_metrics = report_metric_types(spec, op.report_id)
    ai = set(ai_metric_types(spec))
    if mode == ONLY:
        metrics = [m for m in all_metrics if m in ai]
        access = AGENT
    else:
        metrics = all_metrics
        access = f"Regular|TDM|{AGENT}"
    return {"access_method": access, "metric_type": "|".join(metrics)}


def _user_value(params: Params, op: Operation, name: str) -> ParamSource | None:
    source = params.scoped.get(op.path, {}).get(name) or params.values.get(name)
    if source is None or source.origin == "default":
        return None
    return source


def apply(params: Params, spec: Spec, ops: list[Operation], mode: str) -> None:
    """Add the AI usage filters to the master reports, as parameters scoped to each of them.

    Values given explicitly by the user (``-p``) take precedence; ``Access_Method``
    is added to ``attributes_to_show`` so that AI usage is reported in separate rows.
    """
    overridden: set[str] = set()
    for op in ops:
        if not supports_ai(op):
            continue
        scoped = params.scoped.setdefault(op.path, {})
        for name, value in requested_values(spec, op, mode).items():
            if op.param(name) is None:
                continue
            if _user_value(params, op, name) is not None:
                overridden.add(name)
                continue
            scoped[name] = ParamSource(value, ORIGIN)
        if op.param("attributes_to_show") is not None:
            current = _user_value(params, op, "attributes_to_show")
            shown = [a for a in (current.value.split("|") if current else []) if a]
            if "Access_Method" not in shown:
                shown.append("Access_Method")
                scoped["attributes_to_show"] = ParamSource("|".join(shown), ORIGIN)
    for name in sorted(overridden):
        params.warnings.append(f"{name} given explicitly, the value is used instead of the one added by --ai {mode}")


# --- Checks of the returned report that the schema cannot express -------------------


def _attribute_rows(node: Any, in_component: bool = False) -> Iterator[tuple[dict[str, Any], bool]]:
    """Yield (Attribute_Performance entry, is_component) for all rows of a report."""
    if isinstance(node, list):
        for item in node:
            yield from _attribute_rows(item, in_component)
    elif isinstance(node, dict):
        for key, value in node.items():
            if key == "Attribute_Performance" and isinstance(value, list):
                for row in value:
                    if isinstance(row, dict):
                        yield row, in_component
            elif isinstance(value, (list, dict)) and key != "Report_Header":
                yield from _attribute_rows(value, in_component or key == "Components")


def _as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, str):
        return value.split("|")
    return []


def check_report(op: Operation, mode: str, query: dict[str, str], body: bytes, ai_metrics: list[str]) -> tuple[list[str], list[str]]:
    """Return (warnings, notes) for a report response requested with --ai."""
    warnings: list[str] = []
    notes: list[str] = []
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return warnings, notes
    if not isinstance(data, dict) or not isinstance(data.get("Report_Header"), dict):
        return warnings, notes
    header = data["Report_Header"]

    for exc in header.get("Exceptions") or []:
        if isinstance(exc, dict) and exc.get("Code") == EXCEPTION_INVALID_FILTER_VALUE:
            detail = f": {exc['Data']}" if exc.get("Data") else ""
            notes.append(
                f"Exception {EXCEPTION_INVALID_FILTER_VALUE} in the report header – the platform apparently does "
                f"not support (some of) the requested AI usage filters{detail}. AI checks skipped."
            )
            return warnings, notes

    requested_access = [v for v in query.get("access_method", "").split("|") if v]
    requested_metrics = [v for v in query.get("metric_type", "").split("|") if v]
    requested_ai = [m for m in requested_metrics if m in ai_metrics]

    filters = header.get("Report_Filters") if isinstance(header.get("Report_Filters"), dict) else {}
    if AGENT in requested_access and AGENT not in _as_list(filters.get("Access_Method")):
        warnings.append(f"Report_Filters do not list Access_Method {AGENT} although it was requested")
    listed_metrics = set(_as_list(filters.get("Metric_Type")))
    missing = [m for m in requested_ai if m not in listed_metrics]
    if missing:
        warnings.append("Report_Filters do not list the requested AI Metric_Type(s): " + ", ".join(missing))

    access_counts: Counter[str] = Counter()
    without_access = 0
    for row, is_component in _attribute_rows(data.get("Report_Items", [])):
        if is_component:
            continue
        access = row.get("Access_Method")
        if access is None:
            without_access += 1
        else:
            access_counts[str(access)] += 1

    shows_access = "Access_Method" in query.get("attributes_to_show", "").split("|")
    if shows_access and without_access:
        warnings.append(
            f"{without_access} row(s) without the Access_Method attribute although attributes_to_show=Access_Method was requested"
        )
    if set(requested_access) == {AGENT}:
        other = {k: v for k, v in access_counts.items() if k != AGENT}
        if other:
            detail = ", ".join(f"{v} {k}" for k, v in sorted(other.items()))
            warnings.append(f"only Access_Method {AGENT} was requested, but the report contains other rows ({detail})")
    if AGENT in requested_access and access_counts and not access_counts.get(AGENT):
        notes.append(f"no rows with Access_Method {AGENT} (no AI usage) in the report")
    elif access_counts.get(AGENT):
        notes.append(f"{access_counts[AGENT]} row(s) with Access_Method {AGENT}")
    return warnings, notes
