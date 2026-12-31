"""Generate invalid documents from the valid examples of the specification.

The generator walks a valid document together with the schema it is valid against and
derives, for every place in the document, the routine ways to break it:

* ``required`` – remove a property that a schema applying there requires,
* ``closed``   – add an unknown property to an object closed by ``additionalProperties:
  false`` or ``unevaluatedProperties: false``,
* ``enum``     – replace a value restricted by ``enum`` with one outside of it,
* ``const``    – replace a value restricted by ``const`` with another one.

Each mutation comes with the errors that may legitimately report it, so a test can check
that the document is rejected for the right reason.

Only the schemas that apply to the document are used: all ``allOf`` branches, the
``oneOf``/``anyOf`` branches the value is valid against and the ``then``/``else`` branch
selected by ``if``.
"""

import copy
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from spec_testing import SPEC, VALIDATOR, token

UNKNOWN_PROPERTY = "Unexpected_Property"


@dataclass(frozen=True)
class Node:
    """A schema applying to a place in the document."""

    pointer: str
    # Applies only because of the value (oneOf/anyOf branch, if/then/else).
    conditional: bool


@dataclass
class Mutation:
    kind: str
    source: str  # the example the mutation was derived from
    path: str  # JSON pointer of the changed place
    detail: str
    document: Any
    # (path, keyword) pairs; the document must produce at least one of them.
    expect: list[tuple[str, str]]
    conditional: bool
    schemas: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return f"{self.source}: {self.kind} {self.path or '/'}{self.detail}"


def _schema(pointer: str) -> Any:
    return SPEC.resolve(pointer)


def _is_valid(pointer: str, value: Any) -> bool:
    return VALIDATOR.validator_for(pointer).is_valid(value)


def applicable(pointer: str, value: Any, conditional: bool = False, seen: frozenset = frozenset()) -> Iterator[Node]:
    """The schema at ``pointer`` and the subschemas of it that apply to ``value``."""
    if pointer in seen:
        return
    seen = seen | {pointer}
    schema = _schema(pointer)
    if not isinstance(schema, dict):
        return
    yield Node(pointer, conditional)
    if "$ref" in schema:
        yield from applicable(schema["$ref"], value, conditional, seen)
    for i, _ in enumerate(schema.get("allOf", [])):
        yield from applicable(f"{pointer}/allOf/{i}", value, conditional, seen)
    for keyword in ("oneOf", "anyOf"):
        for i, _ in enumerate(schema.get(keyword, [])):
            branch = f"{pointer}/{keyword}/{i}"
            if _is_valid(branch, value):
                yield from applicable(branch, value, True, seen)
    if "if" in schema:
        branch = "then" if _is_valid(f"{pointer}/if", value) else "else"
        if branch in schema:
            yield from applicable(f"{pointer}/{branch}", value, True, seen)


def _children(nodes: list[Node], value: Any) -> Iterator[tuple[str | int, list[Node]]]:
    """For each property / item of ``value``: the schemas that apply to it directly."""
    if isinstance(value, dict):
        for name in value:
            subs: list[Node] = []
            for node in nodes:
                schema = _schema(node.pointer)
                matched = False
                if name in schema.get("properties", {}):
                    subs.append(Node(f"{node.pointer}/properties/{token(name)}", node.conditional))
                    matched = True
                for pattern in schema.get("patternProperties", {}):
                    if re.search(pattern, name):
                        subs.append(Node(f"{node.pointer}/patternProperties/{token(pattern)}", node.conditional))
                        matched = True
                if not matched and isinstance(schema.get("additionalProperties"), dict):
                    subs.append(Node(f"{node.pointer}/additionalProperties", node.conditional))
            yield name, subs
    elif isinstance(value, list):
        for i in range(len(value)):
            subs = []
            for node in nodes:
                schema = _schema(node.pointer)
                prefix = schema.get("prefixItems", [])
                if i < len(prefix):
                    subs.append(Node(f"{node.pointer}/prefixItems/{i}", node.conditional))
                elif isinstance(schema.get("items"), dict):
                    subs.append(Node(f"{node.pointer}/items", node.conditional))
            yield i, subs


def _other_value(value: Any, allowed: list[Any]) -> Any:
    """A value of the same JSON type as ``value`` that is not in ``allowed``."""
    if isinstance(value, bool):
        candidates: list[Any] = [not value]
    elif isinstance(value, int):
        candidates = [value + 100_000, -value - 100_000]
    elif isinstance(value, float):
        candidates = [value + 0.5]
    elif isinstance(value, str):
        candidates = [f"{value}_Invalid", "Invalid_Value"]
    elif isinstance(value, list):
        candidates = [[*value, *value] if value else ["Invalid_Value"], []]
    elif isinstance(value, dict):
        candidates = [{**value, UNKNOWN_PROPERTY: 1}, {}]
    else:
        candidates = ["Invalid_Value"]
    for candidate in candidates:
        if candidate not in allowed:
            return candidate
    return None


def _set(document: Any, path: list[str | int], value: Any) -> Any:
    doc = copy.deepcopy(document)
    target = doc
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return doc


def _remove(document: Any, path: list[str | int]) -> Any:
    doc = copy.deepcopy(document)
    target = doc
    for key in path[:-1]:
        target = target[key]
    del target[path[-1]]
    return doc


def _walk(document: Any, schema_pointer: str, source: str) -> Iterator[Mutation]:
    """Yield the mutations of ``document`` (valid against ``schema_pointer``)."""
    stack: list[tuple[list[str | int], Any, list[Node]]] = [([], document, [Node(schema_pointer, False)])]
    while stack:
        path, value, roots = stack.pop()
        nodes: list[Node] = []
        for root in roots:
            for node in applicable(root.pointer, value, root.conditional):
                if node not in nodes:
                    nodes.append(node)
        where = "".join("/" + token(p) for p in path)
        schemas = {n.pointer: _schema(n.pointer) for n in nodes}

        # enum / const on this value
        for kind in ("enum", "const"):
            restricting = [n for n in nodes if kind in schemas[n.pointer]]
            if not restricting or not path:
                continue
            allowed = [
                v for n in restricting
                for v in (schemas[n.pointer]["enum"] if kind == "enum" else [schemas[n.pointer]["const"]])
            ]
            other = _other_value(value, allowed)
            if other is None:
                continue
            yield Mutation(
                kind=kind,
                source=source,
                path=where,
                detail=f" = {other!r}"[:60],
                document=_set(document, path, other),
                expect=[(where, kind)],
                conditional=all(n.conditional for n in restricting),
                schemas=[n.pointer for n in restricting],
            )

        if isinstance(value, dict):
            # required
            required: dict[str, list[Node]] = {}
            for n in nodes:
                for name in schemas[n.pointer].get("required", []):
                    required.setdefault(name, []).append(n)
            for name, by in required.items():
                if name not in value:
                    continue
                yield Mutation(
                    kind="required",
                    source=source,
                    path=where,
                    detail=f" -{name}",
                    document=_remove(document, [*path, name]),
                    expect=[(where, "required")],
                    conditional=all(n.conditional for n in by),
                    schemas=[n.pointer for n in by],
                )
            # closed objects
            closing = [
                (n, keyword)
                for n in nodes
                for keyword in ("additionalProperties", "unevaluatedProperties")
                if schemas[n.pointer].get(keyword) is False
            ]
            if closing and UNKNOWN_PROPERTY not in value:
                yield Mutation(
                    kind="closed",
                    source=source,
                    path=where,
                    detail=f" +{UNKNOWN_PROPERTY}",
                    document=_set(document, [*path, UNKNOWN_PROPERTY], 1),
                    expect=sorted({(where, keyword) for _, keyword in closing}),
                    conditional=all(n.conditional for n, _ in closing),
                    schemas=[n.pointer for n, _ in closing],
                )

        for key, subs in _children(nodes, value):
            child = value[key]
            if subs:
                stack.append(([*path, key], child, subs))


def mutations() -> list[Mutation]:
    """Mutations of the examples of the component schemas, without repetitions.

    A mutation counts as a repetition if the same kind of change was already made to a
    value governed by the same set of schemas, e.g. removing ``Release`` from the header
    of TR_J1 and from the header of the TR_J1_Report_Header example.
    """
    result: list[Mutation] = []
    seen: set[tuple] = set()
    for name, schema in SPEC.document["components"]["schemas"].items():
        for i, example in enumerate(schema.get("examples", [])):
            pointer = f"#/components/schemas/{token(name)}"
            for mutation in _walk(example, pointer, f"{name}/{i}"):
                detail = mutation.detail if mutation.kind in ("required",) else ""
                key = (mutation.kind, detail, frozenset(mutation.schemas))
                if key in seen:
                    continue
                seen.add(key)
                result.append(mutation)
    return result
