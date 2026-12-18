"""Probability of crossing a threshold: empirical, conditional and model-based."""

from typing import Literal

import numpy as np
from scipy import stats
from statsmodels.stats.proportion import proportion_confint

from contract import CI, Assumption, Data, Group, Stat
from registry import Blocked, Inference, Method, unknown

DESIGNS = frozenset({"independent", "repeated", "unknown", "not_applicable"})
SMALL_GROUP = 5


class ThresholdParams(Inference):
    threshold: float
    direction: Literal["above", "below"] = "above"


class ConditionalParams(ThresholdParams):
    condition_value: str | None = None


def hits(x, c):
    return x > c.threshold if c.direction == "above" else x < c.threshold


def sign(c):
    return ">" if c.direction == "above" else "<"


def wilson(k, n, level):
    lo, hi = proportion_confint(int(k), int(n), alpha=1 - level, method="wilson")
    # Wilson bounds are exactly 0 or 1 at the boundaries; drop float noise.
    lo = 0.0 if k == 0 else max(0.0, float(lo))
    hi = 1.0 if k == n else min(1.0, float(hi))
    return CI(lower=lo, upper=hi, level=level,
              method="Wilson score")


def exchangeable():
    return unknown(
        "Independence and stable conditions",
        "Treating past observations as exchangeable with the next one cannot be "
        "verified from the values.",
        "Trends, habits or day-of-week effects make the share a poor forecast for a specific future observation.",
    )


def sample_size(n, label="the sample"):
    return Assumption(
        check="Sample size",
        passed=bool(n >= 10),
        detail=f"n={n} in {label}. "
        + ("" if n >= 10 else "With fewer than 10 observations the interval is wide and one observation moves the estimate a lot."),
        consequence="Small samples give imprecise probabilities.",
    )


def boundary_note(k, n):
    if k == 0:
        return " None crossed the threshold; that does not show it cannot happen."
    if k == n:
        return " All crossed the threshold; that does not show it always will."
    return ""


def share(x, c):
    k = int(hits(x, c).sum())
    n = len(x)
    return k, n, Stat(
        name="probability",
        value=k / n,
        ci=wilson(k, n, c.confidence_level),
        note=f"{k} of {n} observations {sign(c)} {c.threshold:g}.{boundary_note(k, n)}",
    )


class EmpiricalThreshold(Method):
    """Estimate the chance a value is above or below a threshold from the observed share, with a Wilson interval."""

    id = "empirical_threshold"
    category = "probability"
    required_roles = ("value",)
    compatible_designs = DESIGNS
    params_schema = ThresholdParams
    offer_group_comparison = False

    def compute(self, f, c, checks, d):
        x = f.value.to_numpy()
        k, n, p = share(x, c)
        checks.extend([exchangeable(), sample_size(n)])
        return dict(
            stats=[p, Stat(name="count", value=k), Stat(name="n", value=n),
                   Stat(name="threshold", value=c.threshold, note=f"{c.direction}, strict")],
            data={"observations": Data(
                kind="threshold_values",
                schema={"value": "number", "crosses": "string"},
                values_or_artifact_ref=[
                    {"value": float(v), "crosses": "yes" if h else "no"}
                    for v, h in zip(x, hits(x, c))
                ],
            )},
            views=[{"component": "probability.threshold", "data_ref": "observations",
                    "emphasis": "primary"}],
        )


class ConditionalProbability(Method):
    """Estimate the chance a value crosses a threshold within each level of a condition column (for example only Saturdays)."""

    id = "conditional_probability"
    category = "probability"
    required_roles = ("value", "condition")
    categorical_roles = frozenset({"condition"})
    compatible_designs = DESIGNS
    params_schema = ConditionalParams
    offer_group_comparison = False

    def compute(self, f, c, checks, d):
        labels = f.condition.astype(str).str.strip()
        levels = list(dict.fromkeys(labels))
        if c.condition_value is not None:
            match = [lv for lv in levels if lv.lower() == c.condition_value.strip().lower()]
            if not match:
                raise Blocked(f"No rows where the condition equals '{c.condition_value}'.")
            c.condition_value = match[0]
        x = f.value.to_numpy()
        rows, out = [], []
        for lv in levels:
            sub = x[(labels == lv).to_numpy()]
            k = int(hits(sub, c).sum())
            ci = wilson(k, len(sub), c.confidence_level)
            rows.append({"label": lv, "crosses": float(k), "n": float(len(sub)),
                         "probability": k / len(sub), "lower": ci.lower, "upper": ci.upper})
        d.groups = [Group(label=r["label"], n=int(r["n"])) for r in rows]
        focus = [r for r in rows if c.condition_value in (None, r["label"])]
        for r in focus:
            k, n = int(r["crosses"]), int(r["n"])
            out.append(Stat(
                name=f"probability_given_{r['label']}",
                value=r["probability"],
                ci=CI(lower=r["lower"], upper=r["upper"], level=c.confidence_level,
                      method="Wilson score"),
                note=f"{k} of {n} rows where condition = {r['label']} {sign(c)} {c.threshold:g}.{boundary_note(k, n)}",
            ))
            out.append(Stat(name=f"n_{r['label']}", value=n))
        _, _, overall = share(x, c)
        overall.name = "probability_all_rows"
        out.append(overall)
        small = [r for r in focus if r["n"] < SMALL_GROUP]
        checks.append(Assumption(
            check=f"Group size (n ≥ {SMALL_GROUP})",
            passed=not small,
            detail="; ".join(f"{r['label']} has n={int(r['n'])}" for r in small)
            + (" — too few observations to estimate a chance for this group." if small else "")
            or f"Every reported group has at least {SMALL_GROUP} rows.",
            consequence="With fewer than 5 observations a conditional probability is close to a guess; compare it with the all-rows estimate.",
        ))
        checks.append(exchangeable())
        return dict(
            stats=out,
            data={"groups": Data(
                kind="conditional_shares",
                schema={k: "string" if k == "label" else "number" for k in rows[0]},
                values_or_artifact_ref=rows,
            )},
            views=[{"component": "probability.conditional", "data_ref": "groups",
                    "emphasis": "primary"}],
        )


def ks(x, cdf):
    """Kolmogorov–Smirnov distance between the sample and a (possibly mixed) CDF."""
    x = np.sort(x)
    n = len(x)
    f = cdf(x)
    upper = np.arange(1, n + 1) / n
    lower = np.arange(0, n) / n
    # For atoms (zeros), compare against the CDF just below the point too.
    f_below = cdf(np.nextafter(x, -np.inf))
    return float(max(np.max(np.abs(upper - f)), np.max(np.abs(lower - f_below))))


class DistributionTail(Method):
    """Fit normal, lognormal and gamma models and report each model's chance of crossing a threshold, with goodness of fit."""

    id = "distribution_tail"
    category = "probability"
    required_roles = ("value",)
    compatible_designs = DESIGNS
    params_schema = ThresholdParams
    offer_group_comparison = False

    def compute(self, f, c, checks, d):
        x = f.value.to_numpy(dtype=float)
        n = len(x)
        if n < 3 or np.ptp(x) == 0:
            raise Blocked("Fitting a distribution needs at least 3 non-constant values.")
        t = c.threshold
        above = c.direction == "above"
        stats_out, rows, curves = [], [], []
        grid = np.linspace(min(0.0, x.min()), max(x.max(), t) * 1.4 + 1e-9, 120)

        def tail(cdf):
            p = 1 - cdf(np.array([t]))[0] if above else cdf(np.nextafter(np.array([t]), -np.inf))[0]
            return float(min(1.0, max(0.0, p)))

        # Normal: fitted on every value.
        mu, sd = stats.norm.fit(x)
        fits = {"normal": (lambda v: stats.norm.cdf(v, mu, sd),
                           lambda v: stats.norm.pdf(v, mu, sd),
                           f"mean={mu:.4g}, sd={sd:.4g}", 2, None)}
        negative_mass = float(stats.norm.cdf(0, mu, sd))
        positive = x[x > 0]
        zeros = int((x == 0).sum())
        reasons = {}
        if (x < 0).any():
            reasons["lognormal"] = reasons["gamma"] = "needs values ≥ 0"
        elif len(positive) < 3 or np.ptp(positive) == 0:
            reasons["lognormal"] = reasons["gamma"] = "needs at least 3 different positive values"
        else:
            share_pos = len(positive) / n
            hurdle = (f"; zeros handled as a separate {zeros}/{n} share (hurdle)" if zeros else "")
            s, _, scale = stats.lognorm.fit(positive, floc=0)
            a, _, gscale = stats.gamma.fit(positive, floc=0)

            def mixed(dist):
                # P(X ≤ v) = P(zero) + P(positive) · F(v) for v ≥ 0.
                return lambda v: np.where(np.asarray(v) < 0, 0.0,
                                          (1 - share_pos) + share_pos * dist(np.asarray(v)))

            fits["lognormal"] = (
                mixed(lambda v: stats.lognorm.cdf(v, s, 0, scale)),
                lambda v: share_pos * stats.lognorm.pdf(v, s, 0, scale),
                f"sigma={s:.4g}, scale={scale:.4g}{hurdle}", 2 + bool(zeros), zeros)
            fits["gamma"] = (
                mixed(lambda v: stats.gamma.cdf(v, a, 0, gscale)),
                lambda v: share_pos * stats.gamma.pdf(v, a, 0, gscale),
                f"shape={a:.4g}, scale={gscale:.4g}{hurdle}", 2 + bool(zeros), zeros)
        values = {}
        for name in ("normal", "lognormal", "gamma"):
            if name not in fits:
                stats_out.append(Stat(name=f"p_{name}", value=None,
                                      note=f"{name} not fitted: {reasons[name]}."))
                continue
            cdf, pdf, desc, _, _ = fits[name]
            p = tail(cdf)
            d_ks = ks(x, cdf)
            values[name] = p
            stats_out.append(Stat(
                name=f"p_{name}", value=p,
                note=f"P(X {sign(c)} {t:g}) under a fitted {name} ({desc}).",
            ))
            stats_out.append(Stat(
                name=f"ks_distance_{name}", value=d_ks,
                note="Kolmogorov–Smirnov distance to the data (0 = perfect). No p-value: parameters were estimated from the same data.",
            ))
            rows.append({"model": name, "probability": p, "ks_distance": d_ks})
            curves.append({"model": name, "x": grid.tolist(),
                           "density": np.nan_to_num(pdf(grid)).tolist()})
        k = int(hits(x, c).sum())
        stats_out.append(Stat(name="p_empirical", value=k / n,
                              note=f"{k} of {n} observations, for reference."))
        spread = max(values.values()) - min(values.values())
        stats_out.append(Stat(
            name="model_spread", value=spread,
            note="Largest minus smallest model probability: how much the answer depends on the chosen model.",
        ))
        checks.append(Assumption(
            check="Model choice",
            passed=bool(spread <= 0.05),
            detail=f"Model probabilities range over {spread:.3g}."
            + (" The answer depends on which distribution you assume." if spread > 0.05 else ""),
            consequence="Report the range, not a single model's number.",
        ))
        checks.append(Assumption(
            check="Goodness of fit",
            passed=None,
            detail=f"With n={n}, fit statistics cannot reliably tell these models apart."
            if n < 30 else "KS distances are descriptive; no formal test is run.",
            consequence="Tail probabilities beyond the observed range are extrapolations.",
        ))
        if "normal" in values and (x >= 0).all() and negative_mass > 0.05:
            checks.append(Assumption(
                check="Normal model support",
                passed=False,
                detail=f"The fitted normal puts {negative_mass:.0%} of its probability below 0 for values that cannot be negative.",
                consequence="The normal tail probability is unreliable for this data.",
            ))
        if t > x.max() and above or t < x.min() and not above:
            checks.append(Assumption(
                check="Threshold inside the observed range",
                passed=False,
                detail=f"{t:g} lies outside the observed values; model tails are extrapolated.",
                consequence="Small changes in the model change the answer a lot.",
            ))
        checks.append(exchangeable())
        checks.append(sample_size(n))
        return dict(
            stats=stats_out,
            data={
                "models": Data(kind="tail_models",
                               schema={"model": "string", "probability": "number", "ks_distance": "number"},
                               values_or_artifact_ref=rows),
                "curves": Data(kind="density_curves",
                               schema={"model": "string", "x": "array", "density": "array"},
                               values_or_artifact_ref=curves),
                "observations": Data(kind="values", schema={"value": "number"},
                                     values_or_artifact_ref=[{"value": float(v)} for v in x]),
            },
            views=[{"component": "probability.tail", "data_ref": "models", "emphasis": "primary"}],
        )
