from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    NonNegativeInt,
    PositiveInt,
    model_validator,
)

Sampling = Literal["independent", "paired", "repeated", "not_applicable", "unknown"]
Probability = Annotated[float, Field(ge=0, le=1)]
Scalar = str | int | float | bool


def optional():
    return Field(default=None, exclude_if=lambda x: x is None)


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class Group(Model):
    label: str
    n: NonNegativeInt


class Variable(Model):
    name: str
    role: str
    unit: str | None = optional()


class Design(Model):
    sampling: Sampling
    unit: str | None = optional()
    unit_id: str | None = optional()
    groups: list[Group] | None = optional()
    variables: list[Variable]
    confirmed: bool
    details: dict[str, JsonValue] | None = optional()


class Param(Model):
    value: Scalar
    type: str
    min: float | None = optional()
    max: float | None = optional()
    choices: list[Scalar] | None = optional()
    step: float | None = Field(None, gt=0, exclude_if=lambda x: x is None)
    unit: str | None = optional()
    editable: bool

    @model_validator(mode="after")
    def bounds(self):
        if self.choices is not None and self.value not in self.choices:
            raise ValueError("invalid choice")
        if (self.min is not None or self.max is not None) and (
            type(self.value) not in (int, float)
            or (self.min is not None and self.value < self.min)
            or (self.max is not None and self.value > self.max)
        ):
            raise ValueError("out of range")
        return self


class CI(Model):
    lower: float
    upper: float
    level: float = Field(gt=0, lt=1)
    method: str
    bands_ref: str | None = optional()

    @model_validator(mode="after")
    def ordered(self):
        if self.lower > self.upper:
            raise ValueError("reversed CI")
        return self


class Stat(Model):
    name: str
    value: int | float | str | None
    ci: CI | None = optional()
    unit: str | None = optional()
    note: str | None = optional()
    status: str | None = optional()

    @model_validator(mode="after")
    def reason(self):
        if self.value is None and not self.note:
            raise ValueError("missing null reason")
        return self


class Effect(Model):
    name: str
    value: float
    ci: CI | None = optional()
    magnitude: str | None = optional()


class Test(Model):
    statistic: float
    df: float | None = Field(None, gt=0, exclude_if=lambda x: x is None)
    p: Probability
    alternative: str | None = optional()
    null_hypothesis: str | None = optional()
    p_adjusted: Probability | None = optional()
    correction: str | None = optional()
    hypothesis_id: str
    family_id: str
    correction_revision: PositiveInt | None = optional()
    family_n: PositiveInt | None = optional()
    session_test_count: PositiveInt | None = optional()


class Assumption(Model):
    check: str
    passed: bool | None
    detail: str = Field(min_length=1)
    consequence: str


class Alternative(Model):
    method: str
    why: str
    compatible_with_design: bool


class Diagnostic(Model):
    kind: str
    data_ref: str


class Step(Model):
    step: str
    n_dropped: NonNegativeInt


class DataIssues(Model):
    steps: list[Step] | None = optional()
    missing_by_column: dict[str, NonNegativeInt]
    n_input: NonNegativeInt
    n_used: NonNegativeInt
    n_dropped: NonNegativeInt
    policy: str
    warnings: list[str]

    @model_validator(mode="after")
    def counts(self):
        if (
            self.steps is not None
            and sum(s.n_dropped for s in self.steps) != self.n_dropped
        ):
            raise ValueError("step counts do not match total dropped rows")
        if self.n_input != self.n_used + self.n_dropped or any(
            n > self.n_input for n in self.missing_by_column.values()
        ):
            raise ValueError("invalid row counts")
        return self


class Data(Model):
    kind: str
    schema_: dict[str, Literal["string", "number", "array"]] = Field(alias="schema")
    model_config = ConfigDict(serialize_by_alias=True)
    values_or_artifact_ref: list[dict[str, str | float | list[float]]] | str

    @model_validator(mode="after")
    def validate_rows(self):
        types = {"string": str, "number": float, "array": list}
        rows = self.values_or_artifact_ref
        if isinstance(rows, list):
            for row in rows:
                if row.keys() != self.schema_.keys() or any(
                    not isinstance(row[k], types[t]) for k, t in self.schema_.items()
                ):
                    raise ValueError("row does not match schema")
        return self


class View(Model):
    component: str
    data_ref: str
    emphasis: str


class Provenance(Model):
    dataset_hash: str | None = optional()
    code: str
    lib_versions: dict[str, str]
    timestamp: datetime
    preprocessing: list[str]
    execution_params: dict[str, JsonValue]
    seed: int | None = optional()
    method_version: str


class Result(Model):
    id: str
    parent_id: str | None = optional()
    session_id: str
    question: str
    method: str
    status: Literal["success", "warning", "blocked", "error"]
    error: str | None = optional()
    design: Design
    params: dict[str, Param]
    stats: list[Stat]
    effect: Effect | None = optional()
    test: Test | None = optional()
    assumptions: list[Assumption]
    alternatives: list[Alternative]
    diagnostics: list[Diagnostic]
    data_issues: DataIssues | None = optional()
    data: dict[str, Data]
    views: list[View]
    provenance: Provenance

    @model_validator(mode="after")
    def references(self):
        if self.provenance.dataset_hash is not None and self.data_issues is None:
            raise ValueError("dataset run requires data issues")
        refs = [x.data_ref for x in self.views + self.diagnostics]
        refs.extend(
            s.ci.bands_ref
            for s in [*self.stats, self.effect]
            if s and s.ci and s.ci.bands_ref is not None
        )
        if any(r not in self.data for r in refs):
            raise ValueError("unknown data reference")
        return self
