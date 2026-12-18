from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from contract import Model, optional

Value = int | float | str
FilterValue = Value | list[Value]


class Filter(Model):
    column: str
    op: Literal["==", "!=", "<", "<=", ">", ">=", "in"]
    value: FilterValue

    @model_validator(mode="after")
    def check_operand(self):
        if (self.op == "in") != isinstance(self.value, list):
            raise ValueError(
                "Only 'in' requires a list. Other operators require a scalar."
            )
        return self


class Outliers(Model):
    method: Literal["iqr", "zscore", "modified_z"]
    threshold: float = Field(gt=0)
    columns: list[str] = Field(min_length=1)


class Transform(Model):
    column: str
    fn: Literal["log", "log1p", "sqrt", "standardize"]


class Resampling(Model):
    kind: Literal["bootstrap", "permutation"]
    n_resamples: int = Field(ge=200, le=10000)
    seed: int


class Preprocessing(Model):
    filters: list[Filter] = Field(default_factory=list)
    outliers: Outliers | None = None
    transforms: list[Transform] = Field(default_factory=list)
    resampling: Resampling | None = None


class SweepRequest(Model):
    param: str = Field(
        pattern=r"^(confidence_level|outliers\.threshold|filters\.[0-9]+\.value)$"
    )
    values: list[FilterValue] = Field(min_length=1, max_length=25)


class Point(Model):
    value: FilterValue
    estimate: float | None
    ci_lower: float | None
    ci_upper: float | None
    p: float | None
    n_used: int | None
    status: Literal["success", "warning", "error", "blocked"]
    error: str | None = optional()


class Sweep(Model):
    sweep_id: str
    param: str
    exploratory: Literal[True] = True
    points: list[Point]


class SweepHistory(Sweep):
    id: str
    parent_id: str
    session_id: str
    method: str
    timestamp: datetime
