"""Human readable and JSON output."""

import json
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from ..client import FetchResult
from ..params import Params, redact
from ..spec import Operation
from .validate import ERROR, FAIL, PASS, SKIP, ValidationResult

READY = "READY"

STYLES = {PASS: "green", FAIL: "bold red", ERROR: "bold magenta", SKIP: "yellow", READY: "cyan"}


@dataclass
class EndpointRun:
    op: Operation
    decision: str  # READY or SKIP
    reason: str = ""
    query: dict[str, str] = field(default_factory=dict)
    ignored: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    fetch: FetchResult | None = None
    validation: ValidationResult | None = None
    saved_to: str | None = None

    @property
    def outcome(self) -> str:
        if self.decision == SKIP:
            return SKIP
        if self.fetch is not None and self.fetch.error:
            return ERROR
        if self.validation is None:
            return SKIP
        return self.validation.outcome

    @property
    def label(self) -> str:
        if self.validation is not None and self.outcome not in (SKIP, ERROR):
            return self.validation.label
        return self.outcome


def summarize(runs: list[EndpointRun]) -> dict[str, int]:
    counts = Counter(run.outcome for run in runs)
    return {key: counts.get(key, 0) for key in (PASS, FAIL, ERROR, SKIP)}


def exit_code(runs: list[EndpointRun]) -> int:
    summary = summarize(runs)
    return 1 if summary[FAIL] or summary[ERROR] else 0


class HumanReporter:
    def __init__(self, console: Console, verbose: bool = False):
        self.console = console
        self.verbose = verbose

    def header(
        self, spec_source: str, spec_version: str, base_url: str, params: Params, ai_mode: str | None = None
    ) -> None:
        self.console.print(f"[bold]COUNTER API check[/] against spec {escape(spec_source)} (version {spec_version})")
        self.console.print(f"Server: {escape(base_url)}")
        shown = redact({k: v.value for k, v in params.values.items()})
        parts = [f"{k}={escape(shown[k])} [dim]({params.values[k].origin})[/]" for k in sorted(shown)]
        if parts:
            self.console.print("Parameters: " + ", ".join(parts))
        if ai_mode is not None:
            self.console.print(
                f"AI usage: [bold]{ai_mode}[/] [dim](filters added to PR, DR, TR and IR; use -v to see them)[/]"
            )
        for path, scoped in params.scoped.items():
            sv = redact({k: v.value for k, v in scoped.items() if v.origin != "--ai"})
            if not sv:
                continue
            self.console.print(f"  only for {escape(path)}: " + ", ".join(f"{k}={escape(v)}" for k, v in sv.items()))
        for warning in params.warnings:
            self.warn(warning)
        self.console.print()

    def warn(self, message: str) -> None:
        self.console.print(f"[yellow]warning:[/] {escape(message)}")

    def info(self, message: str) -> None:
        self.console.print(f"[dim]{escape(message)}[/]")

    def plan(self, runs: list[EndpointRun]) -> None:
        table = Table(title="Endpoints", title_justify="left", show_lines=False)
        table.add_column("Endpoint")
        table.add_column("Decision")
        table.add_column("Reason / parameters sent")
        for run in runs:
            if run.decision == SKIP:
                detail = run.reason
            else:
                detail = ", ".join(sorted(redact(run.query))) or "(no parameters)"
            table.add_row(
                escape(run.op.path),
                f"[{STYLES[run.decision]}]{run.decision}[/]",
                escape(detail),
            )
        self.console.print(table)
        self.console.print()

    def result(self, run: EndpointRun) -> None:
        style = STYLES.get(run.outcome, "")
        fetch = run.fetch
        meta = ""
        if fetch is not None and fetch.status_code is not None:
            meta = f"HTTP {fetch.status_code}, {fetch.elapsed:.1f}s"
            if fetch.attempts > 1:
                meta += f", {fetch.attempts} attempts"
        self.console.print(f"[{style}]{escape(run.label):<22}[/] {escape(run.op.path)} [dim]{meta}[/]")
        if self.verbose and fetch is not None:
            self.console.print(f"    [dim]GET {escape(fetch.url)}[/]")
            if run.ignored:
                self.console.print(f"    [dim]ignored (not defined for this endpoint): {', '.join(run.ignored)}[/]")
            if run.saved_to:
                self.console.print(f"    [dim]saved to {escape(run.saved_to)}[/]")
        if self.verbose and run.query:
            for name in ("access_method", "metric_type", "attributes_to_show"):
                if name in run.query:
                    self.console.print(f"    [dim]{name}={escape(run.query[name])}[/]")
        for warning in run.warnings:
            self.console.print(f"    [yellow]warning:[/] {escape(warning)}")
        for note in run.notes:
            self.console.print(f"    [dim]note: {escape(note)}[/]")
        if fetch is not None and fetch.error:
            self.console.print(f"    {escape(fetch.error)}")
        v = run.validation
        if v is None:
            return
        if v.exception_code is not None:
            self.console.print(f"    exception {v.exception_code}: {escape(v.exception_message or '')}")
        for problem in v.problems:
            self.console.print(f"    [red]✗[/] {escape(problem)}")
        for err in v.schema_errors:
            self.console.print(f"    [red]✗[/] {escape(err.path)}: {escape(err.message)}")
        hidden = v.schema_error_count - len(v.schema_errors)
        if hidden > 0:
            self.console.print(f"    … and {hidden} more schema error(s) (use --max-errors to show more)")

    def summary(self, runs: list[EndpointRun]) -> None:
        s = summarize(runs)
        self.console.print()
        self.console.print(
            "Summary: "
            + ", ".join(f"[{STYLES[k]}]{v} {k}[/]" for k, v in s.items())
        )


def to_json(
    runs: list[EndpointRun],
    spec_source: str,
    spec_version: str,
    base_url: str,
    params: Params,
    notes: list[str],
    ai_mode: str | None = None,
) -> str:
    def run_dict(run: EndpointRun) -> dict[str, Any]:
        d: dict[str, Any] = {
            "endpoint": run.op.path,
            "operation_id": run.op.operation_id,
            "decision": run.decision,
            "outcome": run.outcome,
            "label": run.label,
        }
        if run.reason:
            d["reason"] = run.reason
        if run.decision == READY:
            d["parameters"] = redact(run.query)
        if run.ignored:
            d["ignored_parameters"] = run.ignored
        if run.warnings:
            d["warnings"] = run.warnings
        if run.notes:
            d["notes"] = run.notes
        if run.fetch is not None:
            d["request"] = {
                "url": run.fetch.url,
                "status_code": run.fetch.status_code,
                "content_type": run.fetch.content_type,
                "attempts": run.fetch.attempts,
                "elapsed_seconds": round(run.fetch.elapsed, 3),
            }
            if run.fetch.error:
                d["error"] = run.fetch.error
        if run.saved_to:
            d["saved_to"] = run.saved_to
        v = run.validation
        if v is not None:
            d["validation"] = {
                "matched_response": v.matched_response,
                "exception": (
                    {"code": v.exception_code, "message": v.exception_message}
                    if v.exception_code is not None
                    else None
                ),
                "problems": v.problems,
                "schema_error_count": v.schema_error_count,
                "schema_errors": [e.as_dict() for e in v.schema_errors],
            }
        return d

    doc = {
        "spec": {"source": spec_source, "version": spec_version},
        "server": base_url,
        "ai_mode": ai_mode,
        "parameters": redact({k: v.value for k, v in params.values.items()}),
        "warnings": params.warnings,
        "notes": notes,
        "endpoints": [run_dict(r) for r in runs],
        "summary": summarize(runs),
    }
    return json.dumps(doc, indent=2, ensure_ascii=False)
