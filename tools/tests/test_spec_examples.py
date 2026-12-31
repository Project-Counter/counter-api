"""Every example embedded in the specification must validate against its schema.

Covered are the ``examples`` of all schemas (component schemas and the schemas nested in
them, parameters and media types) and the ``example``/``examples`` of media types and
parameters.
"""

import pytest
from spec_testing import SPEC, VALIDATOR, embedded_examples

EXAMPLES = embedded_examples()


def test_examples_are_found():
    component_examples = sum(
        len(schema.get("examples", [])) for schema in SPEC.document["components"]["schemas"].values()
    )
    assert component_examples > 0
    assert len(EXAMPLES) >= component_examples


@pytest.mark.parametrize(
    ("schema_pointer", "example"),
    [pytest.param(schema_pointer, example, id=pointer.lstrip("#/")) for pointer, schema_pointer, example in EXAMPLES],
)
def test_embedded_example(schema_pointer, example):
    errors = list(VALIDATOR.validator_for(schema_pointer).iter_errors(example))
    assert not errors, "\n".join(f"{e.json_path}: {e.message}" for e in errors[:10])
