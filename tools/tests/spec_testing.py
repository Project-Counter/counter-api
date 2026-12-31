"""Helpers shared by the tests of the specification (test_spec_*.py)."""

import copy
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jsonpatch
from jsonschema.exceptions import ValidationError

from counter_api_tools.openapi_check.validate import ResponseValidator
from counter_api_tools.spec import DEFAULT_SPEC_PATH, Spec

SPEC = Spec.load()
VALIDATOR = ResponseValidator(SPEC)


def token(key: str | int) -> str:
    """Escape one JSON pointer token."""
    return str(key).replace("~", "~0").replace("/", "~1")


def pointer(error: ValidationError) -> str:
    """JSON pointer of the failing value in the document."""
    return "".join("/" + token(p) for p in error.absolute_path)


def all_errors(errors: Iterable[ValidationError]) -> Iterator[ValidationError]:
    """The errors and, recursively, the errors of the oneOf/anyOf branches below them."""
    for error in errors:
        yield error
        yield from all_errors(error.context or [])


def describe(errors: list[ValidationError], limit: int = 30) -> str:
    lines = [f"  {pointer(e) or '/'} [{e.validator}] {e.message[:200]}" for e in all_errors(errors)]
    return "\n".join(lines[:limit]) or "  (none)"


# --------------------------------------------------------------------------- embedded examples

# Keywords whose value is a schema / a list of schemas / a map of schemas.
_SUBSCHEMA = {"items", "additionalProperties", "unevaluatedProperties", "unevaluatedItems",
              "not", "if", "then", "else", "contains", "propertyNames"}
_SUBSCHEMA_LIST = {"allOf", "anyOf", "oneOf", "prefixItems"}
_SUBSCHEMA_MAP = {"properties", "patternProperties", "$defs", "dependentSchemas"}


def _schema_examples(schema: Any, pointer: str) -> Iterator[tuple[str, str, Any]]:
    """Yield (example pointer, schema pointer, example) for a schema and its subschemas."""
    if not isinstance(schema, dict):
        return
    for i, example in enumerate(schema.get("examples", []) if isinstance(schema.get("examples"), list) else []):
        yield f"{pointer}/examples/{i}", pointer, example
    for key, value in schema.items():
        if key in _SUBSCHEMA:
            yield from _schema_examples(value, f"{pointer}/{key}")
        elif key in _SUBSCHEMA_LIST and isinstance(value, list):
            for i, sub in enumerate(value):
                yield from _schema_examples(sub, f"{pointer}/{key}/{i}")
        elif key in _SUBSCHEMA_MAP and isinstance(value, dict):
            for name, sub in value.items():
                yield from _schema_examples(sub, f"{pointer}/{key}/{token(name)}")


def _document_examples(node: Any, pointer: str) -> Iterator[tuple[str, str, Any]]:
    """Walk the OpenAPI document outside of schemas."""
    if isinstance(node, list):
        for i, item in enumerate(node):
            yield from _document_examples(item, f"{pointer}/{i}")
        return
    if not isinstance(node, dict):
        return
    if isinstance(node.get("schema"), dict):
        # Media type or parameter object: its examples validate against its schema.
        schema_pointer = f"{pointer}/schema"
        if "example" in node:
            yield f"{pointer}/example", schema_pointer, node["example"]
        for name, example in (node.get("examples") or {}).items():
            if "$ref" in example:
                example = SPEC.resolve(example["$ref"])
            if "value" in example:
                yield f"{pointer}/examples/{token(name)}/value", schema_pointer, example["value"]
    for key, value in node.items():
        child = f"{pointer}/{token(key)}"
        if child == "#/components/schemas":
            for name, schema in value.items():
                yield from _schema_examples(schema, f"{child}/{token(name)}")
        elif key == "schema" and isinstance(value, dict):
            yield from _schema_examples(value, child)
        elif key != "examples":
            yield from _document_examples(value, child)


def embedded_examples() -> list[tuple[str, str, Any]]:
    """(example pointer, schema pointer, example) of every example in the specification."""
    return list(_document_examples(SPEC.document, "#"))


# --------------------------------------------------------------------------- tests/ directory

TESTS_DIR = DEFAULT_SPEC_PATH.parents[1] / "tests"
VALID_DIR = TESTS_DIR / "valid"
CASES_DIR = TESTS_DIR / "cases"


def load(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def rel(path: Path) -> str:
    return path.relative_to(TESTS_DIR).as_posix()


def resolve_base(base: str) -> Any:
    if base.startswith("#"):
        return SPEC.resolve(base)
    return load(TESTS_DIR / base)


@dataclass
class Case:
    schema: str
    file: str
    description: str
    document: Any
    valid: bool
    expect: list[dict[str, str]]
    known_limitation: str | None

    @property
    def id(self) -> str:
        return f"{self.file}::{self.description}"


def valid_documents() -> list[tuple[str, Path]]:
    return [(path.parent.name, path) for path in sorted(VALID_DIR.glob("*/*.json"))]


def case_files() -> list[tuple[str, Path]]:
    return [(path.parent.name, path) for path in sorted(CASES_DIR.glob("*/*.json"))]


def cases() -> list[Case]:
    cases = []
    for schema, path in case_files():
        group = load(path)
        base = resolve_base(group["base"]) if "base" in group else None
        for raw in group["cases"]:
            if "patch" in raw:
                document = jsonpatch.apply_patch(copy.deepcopy(base), raw["patch"])
            else:
                document = raw["data"]
            cases.append(
                Case(
                    schema=schema,
                    file=rel(path),
                    description=raw["description"],
                    document=document,
                    valid=raw["valid"],
                    expect=raw.get("expect", []),
                    known_limitation=raw.get("known_limitation"),
                )
            )
    return cases
