"""Data-driven tests of the specification with valid and invalid documents.

The test data lives in the ``tests`` directory at the repository root (see its README):

* ``tests/valid/<Schema>/*.json`` – complete documents that must validate against the
  component schema ``<Schema>``;
* ``tests/cases/<Schema>/*.json`` – groups of valid and invalid cases, written as JSON
  Patches of a valid base document. Invalid cases state which errors they must produce.
"""

import pytest
from jsonschema import Draft202012Validator
from spec_testing import (
    SPEC,
    TESTS_DIR,
    VALIDATOR,
    Case,
    all_errors,
    case_files,
    cases,
    describe,
    load,
    pointer,
    rel,
    resolve_base,
    valid_documents,
)

SCHEMAS = SPEC.document["components"]["schemas"]
VALID_DOCUMENTS = valid_documents()
CASE_FILES = case_files()
CASES = cases()


def _schema_validator(schema: str) -> Draft202012Validator:
    return VALIDATOR.validator_for(f"#/components/schemas/{schema}")


def _case_param(case: Case):
    marks = []
    if case.known_limitation:
        marks.append(pytest.mark.xfail(reason=case.known_limitation, strict=True))
    return pytest.param(case, id=case.id, marks=marks)


# --------------------------------------------------------------------------- meta checks


@pytest.mark.parametrize(
    ("schema", "path"), [pytest.param(s, p, id=rel(p)) for s, p in VALID_DOCUMENTS + CASE_FILES]
)
def test_directory_names_a_schema(schema, path):
    assert schema in SCHEMAS, f"{rel(path)}: there is no component schema {schema!r}"


@pytest.mark.parametrize(("schema", "path"), [pytest.param(s, p, id=rel(p)) for s, p in CASE_FILES])
def test_case_file_is_well_formed(schema, path):
    group = load(path)
    format_schema = load(TESTS_DIR / "case-file.schema.json")
    errors = list(Draft202012Validator(format_schema).iter_errors(group))
    assert not errors, "\n".join(f"{e.json_path}: {e.message}" for e in errors)

    descriptions = [case["description"] for case in group["cases"]]
    duplicates = {d for d in descriptions if descriptions.count(d) > 1}
    assert not duplicates, f"duplicate case descriptions: {sorted(duplicates)}"

    if any("patch" in case for case in group["cases"]):
        assert "base" in group, "cases with a patch need a base document"


@pytest.mark.parametrize(
    ("schema", "path"), [pytest.param(s, p, id=rel(p)) for s, p in CASE_FILES if "base" in load(p)]
)
def test_case_base_is_valid(schema, path):
    """A broken base would make all its invalid cases fail for the wrong reason."""
    base = load(path)["base"]
    errors = list(_schema_validator(schema).iter_errors(resolve_base(base)))
    assert not errors, f"base {base} is not a valid {schema}:\n{describe(errors)}"


# --------------------------------------------------------------------------- the tests


@pytest.mark.parametrize(("schema", "path"), [pytest.param(s, p, id=rel(p)) for s, p in VALID_DOCUMENTS])
def test_valid_document(schema, path):
    errors = list(_schema_validator(schema).iter_errors(load(path)))
    assert not errors, f"{rel(path)} is not a valid {schema}:\n{describe(errors)}"


@pytest.mark.parametrize("case", [_case_param(c) for c in CASES])
def test_case(case: Case):
    errors = list(_schema_validator(case.schema).iter_errors(case.document))

    if case.valid:
        assert not errors, f"expected a valid {case.schema}, got:\n{describe(errors)}"
        return

    if case.known_limitation:
        # Expected to fail (xfail) as long as the specification accepts the document.
        assert errors, "the specification accepts the document"
        return

    assert errors, f"expected an invalid {case.schema}, but the document validates"
    found = {(pointer(e), e.validator) for e in all_errors(errors)}
    missing = [f"{x['path'] or '/'} [{x['keyword']}]" for x in case.expect if (x["path"], x["keyword"]) not in found]
    assert not missing, (
        f"the document is invalid, but not for the expected reason.\n"
        f"Missing errors: {', '.join(missing)}\nReported errors:\n{describe(errors)}"
    )
