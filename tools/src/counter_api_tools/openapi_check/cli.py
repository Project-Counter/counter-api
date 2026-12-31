"""Command line interface."""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from rich.console import Console

from .. import __version__
from ..client import Client, build_base_url, save_response
from ..params import NAMED_PARAMS, ParamError, Params, env_var_name
from ..spec import Operation, Spec
from . import ai
from .report import READY, EndpointRun, HumanReporter, exit_code, to_json
from .validate import SKIP, ResponseValidator

REPORT_LIST_PATH_SUFFIX = "/reports"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="counter-openapi-check",
        description=(
            "Query a COUNTER API server and validate its responses against the COUNTER "
            "OpenAPI specification. Without ENDPOINT arguments all endpoints are assessed: "
            "the ones with enough parameters are queried, the others are skipped."
        ),
        epilog=(
            "Named parameters can also be given as environment variables: "
            + ", ".join(env_var_name(n) for n in NAMED_PARAMS)
            + ". begin_date/end_date default to the month before last."
        ),
    )
    parser.add_argument("url", help="base URL of the COUNTER API server (with or without the trailing /r51)")
    parser.add_argument(
        "endpoints",
        nargs="*",
        metavar="ENDPOINT",
        help="endpoint(s) to check: path (/r51/reports/tr), short name (tr, status) or operationId",
    )
    group = parser.add_argument_group("request parameters")
    for name in NAMED_PARAMS:
        group.add_argument(
            "--" + name.replace("_", "-"),
            dest=name,
            metavar=name.upper(),
            help=f"value of the {name} parameter (env: {env_var_name(name)})",
        )
    group.add_argument(
        "-p",
        "--param",
        dest="extra",
        action="append",
        default=[],
        metavar="[ENDPOINT:]NAME=VALUE",
        help="any other parameter defined in the spec, e.g. -p metric_type='Total_Item_Requests|Unique_Item_Requests'; "
        "prefix with an endpoint (tr:item_id=...) to send it only to that endpoint. Repeatable.",
    )
    group.add_argument(
        "--ai",
        choices=ai.AI_MODES,
        default=None,
        help="also request AI usage (COUNTER Best Practice on Generative and Agentic AI): 'with' requests "
        "regular and AI usage (access_method=Regular|TDM|Agent and all Metric_Types), 'only' requests AI usage only "
        "(access_method=Agent and the AI Metric_Types) and skips Standard Views. Applies to PR, DR, TR and IR. "
        "(env: COUNTER_AI)",
    )
    behaviour = parser.add_argument_group("behaviour")
    behaviour.add_argument(
        "--no-discover",
        action="store_true",
        help="do not use /reports to skip report endpoints the server does not support",
    )
    behaviour.add_argument("--retry-202", type=int, default=3, metavar="N", help="retries when a report is queued (default: 3)")
    behaviour.add_argument(
        "--retry-wait", type=float, default=10.0, metavar="SECONDS", help="wait between retries (default: 10)"
    )
    behaviour.add_argument("--timeout", type=float, default=60.0, metavar="SECONDS", help="request timeout (default: 60)")
    behaviour.add_argument("--max-errors", type=int, default=20, metavar="N", help="schema errors shown per endpoint (default: 20)")
    behaviour.add_argument("--spec", type=Path, help="path to the OpenAPI spec (default: schema/COUNTER_API.json of this repository)")
    output = parser.add_argument_group("output")
    output.add_argument("--json", action="store_true", help="print machine-readable JSON to stdout")
    output.add_argument("--save-dir", type=Path, metavar="DIR", help="save raw response bodies and metadata into DIR")
    output.add_argument("-v", "--verbose", action="store_true", help="show request URLs and more details")
    output.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def select_operations(spec: Spec, names: Sequence[str]) -> list[Operation]:
    if not names:
        return list(spec.operations)
    selected: list[Operation] = []
    unknown: list[str] = []
    for name in names:
        op = spec.find_operation(name)
        if op is None:
            unknown.append(name)
        elif op not in selected:
            selected.append(op)
    if unknown:
        valid = ", ".join(op.short_name for op in spec.operations)
        raise ParamError(f"Unknown endpoint(s): {', '.join(unknown)}. Valid names: {valid}")
    return selected


def assess(op: Operation, params: Params, ai_mode: str | None = None) -> EndpointRun:
    if ai_mode == ai.ONLY and ai.is_standard_view(op):
        return EndpointRun(op=op, decision=SKIP, reason="--ai only: AI usage is not available in Standard Views")
    query, ignored = params.for_operation(op)
    missing = params.missing_required(op)
    if missing:
        return EndpointRun(op=op, decision=SKIP, reason="missing required: " + ", ".join(missing))
    return EndpointRun(op=op, decision=READY, query=query, ignored=ignored, warnings=params.value_warnings(op))


def supported_report_ids(run: EndpointRun) -> set[str] | None:
    """Report IDs listed by a successful /reports response, or None if unusable."""
    if run.fetch is None or run.fetch.status_code != 200:
        return None
    try:
        data = json.loads(run.fetch.body)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, list):
        return None
    ids = {
        item["Report_ID"].strip().upper()
        for item in data
        if isinstance(item, dict) and isinstance(item.get("Report_ID"), str)
    }
    return ids or None


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    json_mode = args.json
    console = Console(stderr=json_mode, highlight=False)
    reporter = HumanReporter(console, verbose=args.verbose)

    try:
        spec = Spec.load(args.spec)
    except (OSError, ValueError) as exc:
        console.print(f"[red]error:[/] cannot load spec: {exc}")
        return 2

    ai_mode = args.ai or os.environ.get("COUNTER_AI") or None
    ai_metrics: list[str] = []
    try:
        if ai_mode is not None and ai_mode not in ai.AI_MODES:
            raise ParamError(f"Invalid COUNTER_AI value {ai_mode!r}: expected one of {', '.join(ai.AI_MODES)}")
        params = Params.collect(spec, {n: getattr(args, n) for n in NAMED_PARAMS}, args.extra)
        ops = select_operations(spec, args.endpoints)
        if ai_mode is not None:
            ai_metrics = ai.ai_metric_types(spec)
            ai.apply(params, spec, ops, ai_mode)
    except ParamError as exc:
        console.print(f"[red]error:[/] {exc}")
        return 2

    base_url = build_base_url(args.url, spec.operations[0].path if spec.operations else "/r51")
    explicit = bool(args.endpoints)
    notes: list[str] = []

    if not json_mode:
        reporter.header(spec.source, spec.version, base_url, params, ai_mode)
    else:
        for warning in params.warnings:
            reporter.warn(warning)

    validator = ResponseValidator(spec, max_errors=args.max_errors)
    client = Client(
        base_url,
        timeout=args.timeout,
        retry_202=max(args.retry_202, 0),
        retry_wait=max(args.retry_wait, 0.0),
        log=reporter.info,
    )

    def execute(run: EndpointRun) -> None:
        run.fetch = client.fetch(run.op, run.query)
        if args.save_dir is not None:
            run.saved_to = str(save_response(args.save_dir, run.op, run.fetch))
        if run.fetch.error is None:
            run.validation = validator.validate(
                run.op, run.fetch.status_code, run.fetch.content_type, run.fetch.body
            )
            if ai_mode is not None and ai.supports_ai(run.op) and run.fetch.status_code == 200:
                warnings, ai_notes = ai.check_report(run.op, ai_mode, run.query, run.fetch.body, ai_metrics)
                run.warnings.extend(warnings)
                run.notes.extend(ai_notes)

    runs = [assess(op, params, ai_mode) for op in ops]

    try:
        # Discovery: use /reports to skip reports the server does not offer.
        if not explicit and not args.no_discover:
            list_run = next(
                (r for r in runs if r.op.path.endswith(REPORT_LIST_PATH_SUFFIX) and not r.op.is_report),
                None,
            )
            if list_run is None or list_run.decision != READY:
                notes.append("Report discovery not possible: /reports cannot be queried with the given parameters")
            else:
                execute(list_run)
                ids = supported_report_ids(list_run)
                if ids is None:
                    notes.append("Report discovery failed: /reports did not return a usable report list; querying all reports")
                else:
                    notes.append("Server lists reports: " + ", ".join(sorted(ids)))
                    for run in runs:
                        if run.op.is_report and run.decision == READY and run.op.report_id not in ids:
                            run.decision = SKIP
                            run.reason = "not supported by server (not listed in /reports)"

        if not json_mode:
            for note in notes:
                reporter.info(note)
            reporter.plan(runs)
            console.rule("Results")

        for run in runs:
            if run.decision == READY and run.fetch is None:
                execute(run)
            if not json_mode and run.decision == READY:
                reporter.result(run)
    except KeyboardInterrupt:
        console.print("[red]interrupted[/]")
        return 130
    finally:
        client.close()

    if json_mode:
        print(to_json(runs, spec.source, spec.version, base_url, params, notes, ai_mode))
    else:
        reporter.summary(runs)
    return exit_code(runs)


if __name__ == "__main__":
    sys.exit(main())
