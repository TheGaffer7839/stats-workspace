"""Linear trend of a measurement over time (dates, months or years)."""

import re
from types import SimpleNamespace

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.stattools import durbin_watson

from contract import CI, Assumption, Data, Stat
from registry import Blocked, Inference, Method, normality, unknown

DESIGNS = frozenset({"independent", "repeated", "unknown", "not_applicable"})
DATE = re.compile(r"\d{4}-\d{2}(-\d{2})?([ T].*)?")
YEAR = re.compile(r"\d{4}")


def time_axis(series):
    """Decimal years for date-like values, the numbers themselves otherwise.

    Returns (x, unit) where unit is "year" when x is in years. Raises Blocked
    when any value is neither a date (YYYY-MM-DD / YYYY-MM) nor a number.
    """
    if series.dtype.kind in "iuf":
        x = series.astype(float)
        if ((x == x.round()) & x.between(1800, 2200)).all():
            return x, "year"
        return x, "step"
    text = series.astype(str).str.strip()
    if text.map(lambda v: bool(YEAR.fullmatch(v))).all():
        return text.astype(float), "year"
    if not text.map(lambda v: bool(DATE.fullmatch(v))).all():
        raise Blocked("The time column needs a date (YYYY-MM-DD or YYYY-MM) or a year in every row.")
    parsed = pd.to_datetime(text, errors="coerce", format="mixed")
    if parsed.isna().any():
        raise Blocked("Some dates in the time column could not be read.")
    days = np.where(parsed.dt.is_leap_year, 366.0, 365.0)
    return parsed.dt.year + (parsed.dt.day_of_year - 1) / days, "year"


class LinearTrend(Method):
    """Fit a straight-line trend of a measurement over time (dates, months or years) and report the change per year with its interval."""

    id = "linear_trend"
    category = "trend"
    required_roles = ("time", "value")
    categorical_roles = frozenset({"time"})
    compatible_designs = DESIGNS
    params_schema = Inference
    inferential = True
    offer_group_comparison = False

    def compute(self, f, c, checks, d):
        x, unit = time_axis(f.time)
        order = np.argsort(x.to_numpy(), kind="stable")
        t = x.to_numpy(dtype=float)[order]
        y = f.value.to_numpy(dtype=float)[order]
        labels = f.time.astype(str).to_numpy()[order]
        distinct = len(np.unique(t))
        if distinct < 3:
            raise Blocked(
                f"A trend needs at least 3 distinct time points; this column has {distinct}."
            )
        model = sm.OLS(y, sm.add_constant(t - t[0])).fit()
        slope = float(model.params[1])
        lo, hi = (float(v) for v in model.conf_int(1 - c.confidence_level)[1])
        span = float(t[-1] - t[0])
        fitted = model.fittedvalues
        per = "per year" if unit == "year" else "per time step"
        dw = float(durbin_watson(model.resid))
        checks.append(Assumption(
            check="Independent residuals (Durbin-Watson)",
            passed=bool(1.5 <= dw <= 2.5),
            detail=f"Durbin-Watson = {dw:.3g}. Values well below 2 mean neighbouring points move together, as daily series usually do.",
            consequence="With autocorrelated points the interval and p-value look more certain than they are.",
        ))
        checks.append(normality(model.resid, "trend residuals"))
        checks.append(unknown(
            "Straight-line shape",
            "Only a straight line is fitted; curves, jumps and seasonality are not modelled.",
            "The slope is the average drift, not a forecast.",
        ))
        stats_out = [
            Stat(name="slope", value=slope, unit=per,
                 ci=CI(lower=lo, upper=hi, level=c.confidence_level, method="OLS t interval")),
            Stat(name="fitted_start", value=float(fitted[0]), note=f"Fitted value at {labels[0]}."),
            Stat(name="fitted_end", value=float(fitted[-1]), note=f"Fitted value at {labels[-1]}."),
            Stat(name="fitted_change", value=float(fitted[-1] - fitted[0]),
                 note=f"Fitted change over the span ({span:.3g} {'years' if unit == 'year' else 'steps'})."),
            Stat(name="r_squared", value=float(model.rsquared)),
            Stat(name="n", value=len(y)),
        ]
        return dict(
            stats=stats_out,
            test=self.test(
                d, c, SimpleNamespace(pvalue=float(model.pvalues[1])),
                model.tvalues[1], model.df_resid, "No linear trend over time (slope = 0)",
            ),
            data={"observations": Data(
                kind="time_series",
                schema={"time": "string", "t": "number", "value": "number", "fitted": "number"},
                values_or_artifact_ref=[
                    {"time": str(lab), "t": float(tt), "value": float(v), "fitted": float(fv)}
                    for lab, tt, v, fv in zip(labels, t, y, fitted)
                ],
            )},
            views=[{"component": "trend.line", "data_ref": "observations", "emphasis": "primary"}],
        )
