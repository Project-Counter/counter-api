"""Validating HTTP responses against the specification."""

import json
from dataclasses import dataclass, field
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError, best_match
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from ..spec import SPEC_URI, Operation, ResponseSpec, Spec

PASS = "PASS"
FAIL = "FAIL"
ERROR = "ERROR"
SKIP = "SKIP"

MAX_MESSAGE = 300


@dataclass
class SchemaError:
    path: str
    message: str
    schema_path: str

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "message": self.message, "schema_path": self.schema_path}


@dataclass
class ValidationResult:
    outcome: str
    status_code: int | None = None
    matched_response: str | None = None
    exception_code: int | None = None
    exception_message: str | None = None
    problems: list[str] = field(default_factory=list)
    schema_errors: list[SchemaError] = field(default_factory=list)
    schema_error_count: int = 0

    @property
    def label(self) -> str:
        if self.outcome == PASS and self.exception_code is not None:
            return f"PASS (exception {self.exception_code})"
        return self.outcome


def _shorten(text: str, limit: int = MAX_MESSAGE) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _media_type(content_type: str | None) -> str | None:
    if not content_type:
        return None
    return content_type.split(";", 1)[0].strip().lower()


class ResponseValidator:
    def __init__(self, spec: Spec, max_errors: int = 20):
        self.spec = spec
        self.max_errors = max_errors
        resource = Resource.from_contents(spec.document, default_specification=DRAFT202012)
        self.registry = Registry().with_resource(SPEC_URI, resource)
        self._validators: dict[str, Draft202012Validator] = {}

    def validator_for(self, pointer: str) -> Draft202012Validator:
        if pointer not in self._validators:
            self._validators[pointer] = Draft202012Validator(
                {"$ref": f"{SPEC_URI}{pointer}"},
                registry=self.registry,
                format_checker=Draft202012Validator.FORMAT_CHECKER,
            )
        return self._validators[pointer]

    @staticmethod
    def match_response(op: Operation, status: int) -> ResponseSpec | None:
        code = str(status)
        if code in op.responses:
            return op.responses[code]
        wildcard = f"{code[0]}XX"
        for key, resp in op.responses.items():
            if key.upper() == wildcard:
                return resp
        return op.responses.get("default")

    def validate(
        self,
        op: Operation,
        status: int,
        content_type: str | None,
        body: bytes,
    ) -> ValidationResult:
        result = ValidationResult(outcome=PASS, status_code=status)

        resp = self.match_response(op, status)
        if resp is None:
            result.outcome = FAIL
            declared = ", ".join(sorted(op.responses))
            result.problems.append(f"HTTP status {status} is not declared for this endpoint (declared: {declared})")
            # Still try to extract exception information for the report.
            self._extract_exception(result, body)
            return result
        result.matched_response = resp.status

        if not resp.schema_pointers:
            return result

        media = _media_type(content_type)
        pointer = resp.schema_pointers.get(media or "")
        if pointer is None:
            result.outcome = FAIL
            result.problems.append(
                f"Content-Type {content_type or '(missing)'!s} is not one of the declared types "
                f"({', '.join(resp.schema_pointers)})"
            )
            if len(resp.schema_pointers) == 1:
                pointer = next(iter(resp.schema_pointers.values()))
            else:
                return result

        try:
            data = json.loads(body)
        except (ValueError, UnicodeDecodeError) as exc:
            result.outcome = FAIL
            result.problems.append(f"Response body is not valid JSON: {exc}")
            return result

        self._extract_exception(result, data)

        errors = sorted(
            self.validator_for(pointer).iter_errors(data),
            key=lambda e: (list(map(str, e.absolute_path)), e.message),
        )
        if errors:
            result.outcome = FAIL
            result.schema_error_count = len(errors)
            result.schema_errors = [self._describe(e) for e in errors[: self.max_errors]]
        return result

    @staticmethod
    def _describe(error: ValidationError) -> SchemaError:
        message = error.message
        if error.context:
            best = best_match(error.context)
            if best is not None:
                where = best.json_path
                message = f"{message} — closest match failed at {where}: {best.message}"
        schema_path = "/".join(str(p) for p in error.relative_schema_path)
        return SchemaError(path=error.json_path, message=_shorten(message), schema_path=schema_path)

    @staticmethod
    def _extract_exception(result: ValidationResult, data: Any) -> None:
        if isinstance(data, bytes):
            try:
                data = json.loads(data)
            except (ValueError, UnicodeDecodeError):
                return
        candidates = data if isinstance(data, list) else [data]
        for item in candidates:
            if isinstance(item, dict) and isinstance(item.get("Code"), int) and "Message" in item:
                result.exception_code = item["Code"]
                result.exception_message = str(item.get("Message"))
                return
