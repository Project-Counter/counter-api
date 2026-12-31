"""Write every document of the specification test suite to one JSON file.

The file lets other JSON Schema validators (see tests/ajv/) run exactly the documents and
expectations of the Python test suite:

    uv run python tests/export_spec_tests.py OUT.json

It holds a list of tests with these fields:

* ``id``               – a readable name, unique in the file;
* ``schema``           – JSON pointer of the schema in schema/COUNTER_API.json;
* ``document``         – the document to validate;
* ``valid``            – whether the document must be accepted;
* ``expect_all``       – [path, keyword] errors that must all be reported (hand-written cases);
* ``expect_any``       – [path, keyword] errors of which one must be reported (generated cases);
* ``known_limitation`` – the specification accepts this invalid document because JSON
  Schema cannot express the rule; a validator that rejects it is reported.
"""

import json
import sys
from typing import Any

from spec_mutations import mutations
from spec_testing import cases, embedded_examples, load, rel, valid_documents


def tests() -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for example_pointer, schema_pointer, example in embedded_examples():
        result.append(
            {"id": f"example {example_pointer.lstrip('#/')}", "schema": schema_pointer, "document": example,
             "valid": True}
        )
    for schema, path in valid_documents():
        result.append(
            {"id": rel(path), "schema": f"#/components/schemas/{schema}", "document": load(path), "valid": True}
        )
    for case in cases():
        test: dict[str, Any] = {
            "id": case.id,
            "schema": f"#/components/schemas/{case.schema}",
            "document": case.document,
            "valid": case.valid,
        }
        if case.expect:
            test["expect_all"] = [[e["path"], e["keyword"]] for e in case.expect]
        if case.known_limitation:
            test["known_limitation"] = case.known_limitation
        result.append(test)
    for mutation in mutations():
        result.append(
            {
                "id": f"generated {mutation.id}",
                "schema": "#/components/schemas/" + mutation.source.rsplit("/", 1)[0],
                "document": mutation.document,
                "valid": False,
                "expect_any": [list(e) for e in mutation.expect],
            }
        )
    ids = [t["id"] for t in result]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise SystemExit(f"duplicate test ids: {duplicates}")
    return result


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: export_spec_tests.py OUT.json")
    data = tests()
    with open(sys.argv[1], "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    print(f"{len(data)} tests written to {sys.argv[1]}")


if __name__ == "__main__":
    main()
