"""Loading the OpenAPI specification and enumerating its operations."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SPEC_URI = "urn:counter-api-openapi"

# tools/src/counter_api_tools/spec.py -> repository root
_REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SPEC_PATH = _REPO_ROOT / "schema" / "COUNTER_API.json"


@dataclass
class Parameter:
    name: str
    location: str
    required: bool
    schema: dict[str, Any]
    description: str = ""

    @property
    def enum(self) -> list[str] | None:
        return self.schema.get("enum")


@dataclass
class ResponseSpec:
    status: str
    description: str
    # media type -> JSON pointer (within the spec) of the schema
    schema_pointers: dict[str, str] = field(default_factory=dict)


@dataclass
class Operation:
    method: str
    path: str
    operation_id: str
    summary: str
    parameters: list[Parameter]
    responses: dict[str, ResponseSpec]

    @property
    def short_name(self) -> str:
        """Last path segment, e.g. ``tr_j1``, ``status``, ``reports``."""
        return self.path.rstrip("/").rsplit("/", 1)[-1]

    @property
    def is_report(self) -> bool:
        return "/reports/" in self.path

    @property
    def report_id(self) -> str | None:
        return self.short_name.upper() if self.is_report else None

    @property
    def required_params(self) -> list[Parameter]:
        return [p for p in self.parameters if p.required]

    def param(self, name: str) -> Parameter | None:
        for p in self.parameters:
            if p.name == name:
                return p
        return None


def _escape(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


class Spec:
    def __init__(self, document: dict[str, Any], source: str = "<memory>"):
        self.document = document
        self.source = source
        self.operations = self._build_operations()

    @classmethod
    def load(cls, path: str | Path | None = None) -> Spec:
        if path is None:
            path = os.environ.get("COUNTER_SPEC") or DEFAULT_SPEC_PATH
        path = Path(path)
        with path.open(encoding="utf-8") as fh:
            return cls(json.load(fh), source=str(path))

    @property
    def version(self) -> str:
        return str(self.document.get("info", {}).get("version", "?"))

    def resolve(self, pointer: str) -> Any:
        """Resolve a local JSON pointer such as ``#/components/parameters/x``."""
        if not pointer.startswith("#"):
            raise ValueError(f"Only local references are supported: {pointer}")
        node: Any = self.document
        for raw in pointer.lstrip("#").strip("/").split("/"):
            if not raw:
                continue
            token = raw.replace("~1", "/").replace("~0", "~")
            node = node[int(token)] if isinstance(node, list) else node[token]
        return node

    def _deref(self, obj: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
        """Follow ``$ref`` chains, returning the target object and its pointer."""
        pointer = None
        seen = set()
        while isinstance(obj, dict) and "$ref" in obj:
            pointer = obj["$ref"]
            if pointer in seen:
                raise ValueError(f"Circular reference: {pointer}")
            seen.add(pointer)
            obj = self.resolve(pointer)
        return obj, pointer

    def _build_operations(self) -> list[Operation]:
        ops: list[Operation] = []
        for path, item in self.document.get("paths", {}).items():
            shared = item.get("parameters", [])
            for method, op in item.items():
                if method not in {"get", "post", "put", "patch", "delete", "head", "options"}:
                    continue
                params: dict[tuple[str, str], Parameter] = {}
                for raw in [*shared, *op.get("parameters", [])]:
                    p, _ = self._deref(raw)
                    params[(p["name"], p["in"])] = Parameter(
                        name=p["name"],
                        location=p["in"],
                        required=bool(p.get("required", False)),
                        schema=p.get("schema", {}),
                        description=p.get("description", ""),
                    )
                responses: dict[str, ResponseSpec] = {}
                for status, raw in op.get("responses", {}).items():
                    resp, resp_ptr = self._deref(raw)
                    if resp_ptr is None:
                        resp_ptr = "#/paths/{}/{}/responses/{}".format(
                            _escape(path), method, _escape(status)
                        )
                    pointers = {
                        media: f"{resp_ptr}/content/{_escape(media)}/schema"
                        for media, content in resp.get("content", {}).items()
                        if "schema" in content
                    }
                    responses[status] = ResponseSpec(
                        status=status,
                        description=resp.get("description", ""),
                        schema_pointers=pointers,
                    )
                ops.append(
                    Operation(
                        method=method.upper(),
                        path=path,
                        operation_id=op.get("operationId", f"{method} {path}"),
                        summary=op.get("summary", ""),
                        parameters=list(params.values()),
                        responses=responses,
                    )
                )
        return ops

    def all_parameter_names(self) -> set[str]:
        return {p.name for op in self.operations for p in op.parameters}

    def find_operation(self, name: str) -> Operation | None:
        """Find an operation by path, short name or operationId (case-insensitive)."""
        key = name.strip()
        lowered = key.lower()
        for op in self.operations:
            if key == op.path or lowered == op.operation_id.lower():
                return op
        # Allow the path without the version prefix, e.g. "reports/tr" or "/reports/tr"
        for op in self.operations:
            if op.path.lower().endswith("/" + lowered.strip("/")):
                return op
        for op in self.operations:
            if lowered == op.short_name.lower():
                return op
        return None
