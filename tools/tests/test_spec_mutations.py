"""Routine invalid documents, generated from the examples of the specification.

See spec_mutations.py for how they are derived. Every mutation must be rejected, and
for the expected reason: one of the expected errors must be among the reported ones.
"""

import pytest
from spec_mutations import mutations
from spec_testing import VALIDATOR, all_errors, describe, pointer

MUTATIONS = mutations()


def test_mutations_are_generated():
    kinds = {m.kind for m in MUTATIONS}
    assert kinds == {"required", "closed", "enum", "const"}


@pytest.mark.parametrize("mutation", [pytest.param(m, id=m.id) for m in MUTATIONS])
def test_mutation_is_rejected(mutation):
    schema = "#/components/schemas/" + mutation.source.rsplit("/", 1)[0]
    errors = list(VALIDATOR.validator_for(schema).iter_errors(mutation.document))
    assert errors, f"the specification accepts the mutated document (schemas: {mutation.schemas})"
    found = {(pointer(e), e.validator) for e in all_errors(errors)}
    assert found & set(mutation.expect), (
        f"rejected, but not for the expected reason.\n"
        f"Expected one of: {mutation.expect}\nReported errors:\n{describe(errors)}"
    )
