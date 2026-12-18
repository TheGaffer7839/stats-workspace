import operator
from typing import get_args

import numpy as np
import pandas as pd

from contract import Step
from contract.experiments import Outliers, Transform
from registry.resampling import BOOTSTRAP, PERMUTATION

OPERATORS = {
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


class UnusableSample(ValueError):
    def __init__(self, n_used, reason):
        self.n_used = n_used
        super().__init__(f"Preprocessing left {n_used} usable rows. {reason}")


def support(method):
    return {
        "filters": True,
        "outliers": list(get_args(Outliers.model_fields["method"].annotation)),
        "transforms": list(get_args(Transform.model_fields["fn"].annotation)),
        "resampling": [
            name
            for name, methods in (
                ("bootstrap", BOOTSTRAP),
                ("permutation", PERMUTATION),
            )
            if method in methods
        ],
    }


def column(df, name, numeric=False):
    if name not in df:
        raise ValueError(f"Unknown column: {name}")
    x = df[name]
    if numeric:
        if x.dtype.kind not in "iuf" or not np.isfinite(x.dropna()).all():
            raise ValueError(f"{name} must be finite and numeric")
        return x.astype(float)
    return x


def filter_rows(df, rule):
    x = column(df, rule.column)
    try:
        mask = (
            x.isin(rule.value) if rule.op == "in" else OPERATORS[rule.op](x, rule.value)
        )
    except TypeError as exc:
        raise ValueError(f"Invalid {rule.op} operand for column {rule.column}") from exc
    return df.loc[x.notna() & mask]


def outlier_mask(x, rule):
    if rule.method == "iqr":
        q1, q3 = x.quantile([0.25, 0.75])
        span = rule.threshold * (q3 - q1)
        return (x < q1 - span) | (x > q3 + span)
    if rule.method == "zscore":
        return (x - x.mean()).abs() > rule.threshold * x.std(ddof=0)
    deviation = (x - x.median()).abs()
    # Compare without dividing, including when the median absolute deviation is zero.
    return 0.6744897501960817 * deviation > rule.threshold * deviation.median()


def transform(x, fn):
    if fn == "standardize":
        sd = x.std(ddof=0)
        if not np.isfinite(sd) or sd == 0:
            raise ValueError(f"standardize requires nonzero variance in {x.name}")
        return (x - x.mean()) / sd
    invalid, domain = {
        "log": (x <= 0, "positive"),
        "log1p": (x <= -1, "greater than -1"),
        "sqrt": (x < 0, "nonnegative"),
    }[fn]
    if invalid.any():
        raise ValueError(f"{fn} requires {domain} values in {x.name}")
    return {"log": np.log, "log1p": np.log1p, "sqrt": np.sqrt}[fn](x)


def prepare(df, names, config):
    frame = df.copy()
    steps = []

    def record(name, before):
        steps.append(Step(step=name, n_dropped=before - len(frame)))
        if frame.empty:
            raise UnusableSample(0, f"No observations remain after {name}")

    for i, rule in enumerate(config.filters):
        before = len(frame)
        frame = filter_rows(frame, rule)
        record(f"filters.{i} {rule.model_dump_json()}", before)
    if config.outliers:
        rule = config.outliers
        before = len(frame)
        remove = pd.Series(False, index=frame.index)
        for name in rule.columns:
            remove |= outlier_mask(column(frame, name, True), rule)
        frame = frame.loc[~remove]
        record(f"outliers {rule.model_dump_json()}", before)

    before = len(frame)
    frame = frame.dropna(subset=names).copy()
    record("Complete cases on selected columns", before)
    missing = before - len(frame)
    for i, t in enumerate(config.transforms):
        frame[t.column] = transform(column(frame, t.column, True), t.fn)
        record(f"transforms.{i} {t.model_dump_json()}", len(frame))
    return frame, steps, missing
