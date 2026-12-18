from copy import deepcopy
from datetime import UTC, datetime
from uuid import uuid4

from pydantic import ValidationError

from contract.experiments import Point, SweepHistory
from registry import METHODS
from registry.preprocessing import UnusableSample


def setter(param, params, method):
    """Validate a path against the parent once; never traverse arbitrary input keys."""
    if param == "confidence_level":
        if param not in method.params_schema.model_fields:
            raise ValueError("This method has no confidence_level")
        return lambda value: params.update(confidence_level=value)
    processing = params.get("preprocessing", {})
    if param == "outliers.threshold":
        rule = processing.get("outliers")
        if not rule:
            raise ValueError(
                "Configure outliers on the parent before sweeping threshold"
            )
        return lambda value: rule.update(threshold=value)
    index = int(param.split(".")[1])
    filters = processing.get("filters", [])
    if index >= len(filters):
        raise ValueError(f"Unknown parent filter index {index}")
    return lambda value: filters[index].update(value=value)


def point(value, result):
    main = {
        "describe": "mean",
        "ols_simple": "slope",
        "ols_multiple": "r_squared",
        "logistic": "odds_ratio_x",
    }
    target = main.get(result.method)
    stat = next((s for s in result.stats if s.name == target), None)
    if not stat and result.stats:
        stat = result.stats[0]
    # A bootstrap interval may target a different quantity from the raw
    # test statistic (e.g. probability of superiority vs. Mann-Whitney U).
    if stat and not stat.ci:
        stat = next((s for s in result.stats if s.note == "bootstrap"), stat)
    ci = stat.ci if stat else None
    return Point(
        value=value,
        estimate=stat.value if stat else None,
        ci_lower=ci.lower if ci else None,
        ci_upper=ci.upper if ci else None,
        p=result.test.p if result.test else None,
        n_used=result.data_issues.n_used,
        status=result.status,
        error=result.error,
    )


def sweep(parent, body, df):
    method = METHODS[parent.method]
    params = deepcopy(parent.provenance.execution_params)
    change = setter(body.param, params, method)
    points = []
    for value in body.values:
        change(value)
        instance = method(
            parent.session_id,
            parent.question,
            parent.provenance.dataset_hash,
            parent.id,
        )
        try:
            result = instance.run(df, parent.design, params)
            points.append(point(value, result))
        except (ValueError, ArithmeticError) as exc:
            reason = str(exc)
            if isinstance(exc, ValidationError):
                reason = "; ".join(e["msg"] for e in exc.errors())
            n_used = exc.n_used if isinstance(exc, UnusableSample) else None
            points.append(
                Point(
                    value=value,
                    estimate=None,
                    ci_lower=None,
                    ci_upper=None,
                    p=None,
                    n_used=n_used,
                    status="error",
                    error=reason,
                )
            )
    key = uuid4().hex
    return SweepHistory(
        id=key,
        sweep_id=key,
        parent_id=parent.id,
        session_id=parent.session_id,
        param=body.param,
        method=parent.method,
        points=points,
        timestamp=datetime.now(UTC),
    )
