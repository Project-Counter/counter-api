"""Collecting request parameters and deciding whether an endpoint can be queried."""

import datetime as dt
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from .spec import Operation, Spec

# Parameters that have a dedicated command line flag and environment variable.
NAMED_PARAMS = (
    "customer_id",
    "requestor_id",
    "api_key",
    "platform",
    "begin_date",
    "end_date",
)

SECRET_PARAMS = {"api_key"}


def env_var_name(param: str) -> str:
    return f"COUNTER_{param.upper()}"


def default_month(today: dt.date | None = None) -> str:
    """The month before last (``yyyy-mm``).

    Data for the previous month is often not available yet at the start of a
    month, so the month before that is a safer default.
    """
    today = today or dt.date.today()
    index = today.year * 12 + (today.month - 1) - 2
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


class ParamError(ValueError):
    pass


@dataclass
class ParamSource:
    value: str
    origin: str  # "default", "env", "flag", "-p", "--ai"


@dataclass
class Params:
    """Parameter values, global and scoped to individual operations."""

    values: dict[str, ParamSource] = field(default_factory=dict)
    # operation path -> name -> value
    scoped: dict[str, dict[str, ParamSource]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @classmethod
    def collect(
        cls,
        spec: Spec,
        flags: Mapping[str, str | None],
        extra: list[str],
        env: Mapping[str, str] | None = None,
        today: dt.date | None = None,
    ) -> Params:
        """Merge parameters: defaults < environment < named flags < ``-p`` options."""
        env = os.environ if env is None else env
        params = cls()
        month = default_month(today)
        params.values["begin_date"] = ParamSource(month, "default")
        params.values["end_date"] = ParamSource(month, "default")

        for name in NAMED_PARAMS:
            value = env.get(env_var_name(name))
            if value:
                params.values[name] = ParamSource(value, "env")
        for name, value in flags.items():
            if value is not None and value != "":
                params.values[name] = ParamSource(value, "flag")

        known = spec.all_parameter_names()
        for item in extra:
            params._add_extra(spec, item, known)
        return params

    def _add_extra(self, spec: Spec, item: str, known: set[str]) -> None:
        if "=" not in item:
            raise ParamError(f"Invalid parameter {item!r}: expected name=value or endpoint:name=value")
        key, value = item.split("=", 1)
        scope = None
        if ":" in key:
            scope_name, key = key.split(":", 1)
            op = spec.find_operation(scope_name)
            if op is None:
                raise ParamError(f"Unknown endpoint {scope_name!r} in parameter {item!r}")
            scope = op
        key = key.strip()
        if not key:
            raise ParamError(f"Invalid parameter {item!r}: empty name")
        if key not in known:
            self.warnings.append(f"Parameter {key!r} is not defined by any endpoint in the specification")
        elif scope is not None and scope.param(key) is None:
            self.warnings.append(f"Parameter {key!r} is not defined for endpoint {scope.path}")
        source = ParamSource(value, "-p")
        if scope is None:
            self.values[key] = source
        else:
            self.scoped.setdefault(scope.path, {})[key] = source

    def for_operation(self, op: Operation) -> tuple[dict[str, str], list[str]]:
        """Return (query parameters to send, names of given parameters that are ignored)."""
        merged = {**self.values, **self.scoped.get(op.path, {})}
        query: dict[str, str] = {}
        ignored: list[str] = []
        for name, source in merged.items():
            p = op.param(name)
            if p is None:
                if source.origin != "default":
                    ignored.append(name)
                continue
            if p.location != "query":
                ignored.append(name)
                continue
            query[name] = source.value
        return query, ignored

    def missing_required(self, op: Operation) -> list[str]:
        query, _ = self.for_operation(op)
        return [p.name for p in op.required_params if p.name not in query]

    def value_warnings(self, op: Operation) -> list[str]:
        """Check parameter values against the parameter schemas (warnings only)."""
        query, _ = self.for_operation(op)
        warnings = []
        for name, value in query.items():
            p = op.param(name)
            if p is None:
                continue
            if p.enum:
                # Some filters accept lists separated by "|".
                bad = [v for v in value.split("|") if v not in p.enum]
                if bad:
                    warnings.append(
                        f"{name}={value!r}: {', '.join(map(repr, bad))} not in allowed values {p.enum}"
                    )
                continue
            if p.schema.get("type", "string") != "string" or "$ref" in json.dumps(p.schema):
                continue
            error = best_match(Draft202012Validator(p.schema).iter_errors(value))
            if error is not None:
                warnings.append(f"{name}={value!r} does not match the parameter schema: {error.message}")
        return warnings


def redact(query: Mapping[str, str]) -> dict[str, str]:
    return {k: ("***" if k in SECRET_PARAMS and v else v) for k, v in query.items()}
