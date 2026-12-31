import pytest

from counter_api_tools.spec import Spec


@pytest.fixture(scope="session")
def spec() -> Spec:
    return Spec.load()


@pytest.fixture(scope="session")
def examples(spec):
    """First example of each component schema that has examples."""
    return {
        name: schema["examples"][0]
        for name, schema in spec.document["components"]["schemas"].items()
        if schema.get("examples")
    }


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("CUSTOMER_ID", "REQUESTOR_ID", "API_KEY", "PLATFORM", "BEGIN_DATE", "END_DATE", "SPEC", "AI"):
        monkeypatch.delenv(f"COUNTER_{name}", raising=False)
