import hashlib
import json
from datetime import UTC, datetime
from importlib.metadata import version
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pandas as pd
import pingouin as pg
import statsmodels.api as sm
from pydantic import Field
from scipy import stats
from statsmodels.stats.diagnostic import het_breuschpagan
from statsmodels.stats.proportion import proportions_ztest

from contract import (
    CI,
    Alternative,
    Assumption,
    Data,
    Design,
    Effect,
    Group,
    Model,
    Param,
    Result,
    Stat,
    Step,
    Test,
)
from contract.experiments import Preprocessing
from registry.preprocessing import UnusableSample, prepare, support
from registry.resampling import supplement

METHODS = {}
VERSIONS = {k: version(k) for k in ("numpy", "pandas", "scipy", "pingouin", "statsmodels")}
ALL = {"independent", "paired", "repeated", "unknown", "not_applicable"}


class Inference(Model):
    confidence_level: float = Field(default=0.95, ge=0.5, le=0.999)


class WelchParams(Inference):
    group_a: str | None = None
    group_b: str | None = None


class OneSampleParams(Inference):
    mu_0: float


class ZParams(OneSampleParams):
    sigma: float = Field(gt=0)


def unknown(check, detail, consequence):
    return Assumption(check=check, passed=None, detail=detail, consequence=consequence)


def normality(x, label):
    check = f"Normality of {label}"
    consequence = "Skew and outliers can affect inference."
    if not 3 <= len(x) <= 5000 or np.ptp(x) == 0:
        return unknown(
            check, "Shapiro-Wilk requires 3–5000 nonconstant observations.", consequence
        )
    p = stats.shapiro(x).pvalue
    return Assumption(
        check=check,
        passed=bool(p >= 0.05),
        detail=f"Shapiro-Wilk p={p:.5g} at 0.05. Small samples have low power.",
        consequence=consequence,
    )


class Blocked(ValueError):
    pass


def equal_variances(*samples, label="groups"):
    lev = stats.levene(*samples)
    return Assumption(
        check=f"Equal variances across {label} (Levene)",
        passed=bool(lev.pvalue >= 0.05),
        detail=f"Levene p={lev.pvalue:.5g} at 0.05.",
        consequence="Variance-pooled tests are sensitive to unequal variances, especially with unequal group sizes.",
    )


def split_two_groups(f, c):
    """Order a group/value frame as (group_a, group_b) and return their values."""
    labels = f.group.astype(str)
    levels = sorted(labels.unique())
    if len(levels) != 2:
        raise Blocked("Exactly two groups required.")
    if c.group_a is None and c.group_b is None:
        c.group_a, c.group_b = levels
    if {c.group_a, c.group_b} != set(levels):
        raise ValueError("Specify both distinct group labels.")
    order = [c.group_a, c.group_b]
    a, b = [f.value[labels == k].to_numpy() for k in order]
    if min(len(a), len(b)) < 2:
        raise Blocked("Need at least two observations per group.")
    return order, a, b


def ols_diagnostics(m, exog, label):
    bp = het_breuschpagan(m.resid, exog)
    return [
        Assumption(
            check="Homoscedasticity (Breusch-Pagan)",
            passed=bool(bp[1] >= 0.05),
            detail=f"Breusch-Pagan p={bp[1]:.5g} at 0.05.",
            consequence="Heteroscedasticity inflates standard errors and distorts p-values.",
        ),
        normality(m.resid, f"{label} residuals"),
    ]


def contingency_table(f):
    """Pivot long-form (row, col, count) data into a matrix in first-seen order."""
    if f.duplicated(subset=["row", "col"]).any():
        raise Blocked("Duplicate row/column combinations.")
    rows = list(dict.fromkeys(f["row"]))
    cols = list(dict.fromkeys(f["col"]))
    tab = f.pivot(index="row", columns="col", values="count").loc[rows, cols]
    if tab.isna().any().any():
        raise Blocked("Table has missing row/column combinations.")
    counts = tab.to_numpy(dtype=float)
    if (counts < 0).any():
        raise Blocked("Counts must be nonnegative.")
    return tab, counts


class Method:
    id: str
    category: str
    required_roles: tuple[str, ...]
    compatible_designs = ALL
    params_schema = Model
    inferential: bool = False
    binary_roles: frozenset = frozenset()
    categorical_roles: frozenset = frozenset()
    offer_group_comparison: bool = True

    def __init_subclass__(cls):
        if cls.id in METHODS:
            raise ValueError("duplicate method")
        METHODS[cls.id] = cls

    def __init__(self, session_id, question, dataset_hash, parent_id=None):
        self.context = {
            "session_id": session_id,
            "question": question,
            "parent_id": parent_id,
        }
        self.dataset_hash = dataset_hash

    def run(self, df: pd.DataFrame, design: Design, params: dict) -> Result:
        params = params.copy()
        processing = Preprocessing.model_validate(params.pop("preprocessing", {}))
        resampling = processing.resampling
        if resampling and resampling.kind not in support(self.id)["resampling"]:
            raise ValueError(f"{resampling.kind} is not supported for {self.id}")
        config = self.params_schema.model_validate(params)
        roles = {v.role: v.name for v in design.variables}
        names = list(roles.values())
        if (
            len(set(names)) != len(design.variables)
            or set(roles) != set(self.required_roles)
            or not set(names) <= set(df.columns)
        ):
            raise ValueError(
                f"Expected distinct columns for roles {self.required_roles}"
            )
        if design.unit_id is not None and design.unit_id not in df:
            raise ValueError("Unknown unit_id")
        policy = "Complete cases on selected columns"
        options = processing.model_dump(exclude_defaults=True)
        if options:
            prepared, steps, missing = prepare(df, names, processing)
        else:
            prepared = df[names].dropna()
            steps = []
            missing = len(df) - len(prepared)
        frame = prepared[names].rename(columns={v: k for k, v in roles.items()})
        dropped = len(df) - len(frame)
        warnings = (
            [f"Dropped {missing} incomplete rows. Missingness may bias estimates."]
            if missing
            else []
        )
        checks = []
        output = {"stats": [], "data": {}, "views": []}
        extra = []
        design = design.model_copy(update={"groups": None})
        try:
            if design.sampling not in self.compatible_designs or (
                self.inferential and not design.confirmed
            ):
                raise Blocked("Confirm independent sampling before inference.")
            if self.inferential:
                if design.unit_id is not None:
                    ids = df.loc[frame.index, design.unit_id]
                    if ids.isna().any() or ids.duplicated().any():
                        raise Blocked(
                            "Independent observations require unique, complete unit IDs."
                        )
                checks.append(
                    unknown(
                        "Independence",
                        "User-confirmed design. Independence cannot be verified from values.",
                        "Dependence invalidates standard errors.",
                    )
                )
            if not len(frame):
                raise Blocked("No complete observations.")
            for role in roles:
                if role == "group" or role in self.categorical_roles:
                    continue
                x = frame[role]
                if x.dtype.kind not in "iuf" or not np.isfinite(x).all():
                    raise Blocked(f"{role} requires finite numeric values.")
                frame[role] = x.astype(float)
            checks.append(
                Assumption(
                    check="Finite numeric measurements",
                    passed=True,
                    detail=f"Checked {len(frame)} complete rows.",
                    consequence="Required for numerical summaries.",
                )
            )
            output = self.compute(frame, config, checks, design)
            extra = self.extra_alternatives(frame, config, checks, design, output)
            if self.inferential != ("test" in output):
                raise RuntimeError("Method returned inconsistent test metadata")
            if resampling:
                output["stats"].append(supplement(self.id, frame, config, resampling))
                steps.append(
                    Step(step=f"resampling {resampling.model_dump_json()}", n_dropped=0)
                )
            if self.inferential and options:
                # Only a change to the analyzed sample or measurements is a new test.
                original = df[names].dropna()
                used = prepared[names]
                if not used.equals(original):
                    test = output["test"]
                    digest = hashlib.sha256(test.hypothesis_id.encode())
                    digest.update(
                        pd.util.hash_pandas_object(
                            used[sorted(names)], index=True
                        ).values.tobytes()
                    )
                    test.hypothesis_id = digest.hexdigest()
        except Blocked as exc:
            if options:
                raise UnusableSample(len(frame), str(exc)) from exc
            output["error"] = str(exc)
            checks.append(
                Assumption(
                    check="Eligibility",
                    passed=False,
                    detail=str(exc),
                    consequence="Calculation blocked.",
                )
            )
        values = config.model_dump(exclude_none=True)
        schema = self.params_schema.model_json_schema()["properties"]
        controls = {
            k: Param(
                value=v,
                type="string" if isinstance(v, str) else "number",
                min=schema[k].get("minimum"),
                max=schema[k].get("maximum"),
                editable=True,
            )
            for k, v in values.items()
        }
        alternatives = []
        if self.inferential:
            alternatives.append(
                Alternative(
                    method="describe",
                    why="Summarize each measurement without inference.",
                    compatible_with_design=True,
                )
            )
        elif (
            self.offer_group_comparison
            and design.sampling == "independent"
            and design.confirmed
        ):
            alternatives.append(
                Alternative(
                    method="welch_t",
                    why="If a two-level grouping column is available, compare independent means.",
                    compatible_with_design=True,
                )
            )
        alternatives.extend(extra)
        status = (
            "blocked"
            if "error" in output
            else "warning"
            if warnings or any(a.passed is False for a in checks)
            else "success"
        )
        return Result(
            **self.context,
            id=uuid4().hex,
            method=self.id,
            status=status,
            design=design,
            params=controls,
            assumptions=checks,
            alternatives=alternatives,
            diagnostics=[],
            data_issues={
                "missing_by_column": df.isna().sum().to_dict(),
                "n_input": len(df),
                "n_used": len(frame),
                "n_dropped": dropped,
                "steps": steps or None,
                "policy": policy,
                "warnings": warnings,
            },
            provenance={
                "dataset_hash": self.dataset_hash,
                "code": f"registry.{type(self).__name__}.compute@1",
                "lib_versions": VERSIONS,
                "timestamp": datetime.now(UTC),
                "preprocessing": [step.step for step in steps] or [policy],
                "execution_params": values
                | ({"preprocessing": options} if options else {}),
                "seed": resampling.seed if resampling else None,
                "method_version": "1",
            },
            **output,
        )

    def extra_alternatives(self, frame, config, checks, design, output):
        """Alternatives suggested after a successful compute; design-compatible only."""
        return []

    def test(self, d, c, r, statistic, df, null):
        identity = [
            self.dataset_hash,
            self.id,
            sorted(v.name for v in d.variables)
            if self.id == "pearson"
            else sorted((v.role, v.name) for v in d.variables),
            c.model_dump(exclude={"confidence_level", "group_a", "group_b"}),
        ]
        return Test(
            statistic=float(statistic),
            df=float(df) if df is not None else None,
            p=float(r.pvalue),
            alternative="two-sided",
            null_hypothesis=null,
            hypothesis_id=hashlib.sha256(
                json.dumps(identity, sort_keys=True).encode()
            ).hexdigest(),
            family_id=self.context["session_id"],
        )


def payload(component, kind, schema, rows):
    return {
        "data": {
            "observations": Data(kind=kind, schema=schema, values_or_artifact_ref=rows)
        },
        "views": [
            {"component": component, "data_ref": "observations", "emphasis": "primary"}
        ],
    }


class Describe(Method):
    """Summarize the center, spread and range of a numeric column."""

    id = "describe"
    category = "descriptive"
    required_roles = ("value",)

    def compute(self, f, c, checks, d):
        x = f.value
        checks.append(
            unknown(
                "Representativeness",
                "Sampling coverage cannot be inferred from measurements.",
                "Summaries apply to observed rows.",
            )
        )
        summary = x.describe().to_dict()
        return dict(
            stats=[
                Stat(
                    name=k,
                    value=None if pd.isna(v) else v,
                    note="Sample SD requires two observations." if pd.isna(v) else None,
                )
                for k, v in summary.items()
            ],
            **payload(
                "describe.distribution",
                "values",
                {"value": "number"},
                f.to_dict("records"),
            ),
        )


class Welch(Method):
    """Compare two independent group means without assuming equal variances."""

    id = "welch_t"
    category = "comparison"
    required_roles = ("value", "group")
    compatible_designs = frozenset({"independent"})
    params_schema = WelchParams
    inferential = True

    def compute(self, f, c, checks, d):
        labels = f.group.astype(str)
        levels = sorted(labels.unique())
        if len(levels) != 2:
            raise Blocked("Exactly two groups required.")
        if c.group_a is None and c.group_b is None:
            c.group_a, c.group_b = levels
        if {c.group_a, c.group_b} != set(levels):
            raise ValueError("Specify both distinct group labels.")
        order = [c.group_a, c.group_b]
        a, b = [f.value[labels == k].to_numpy() for k in order]
        d.groups = [Group(label=k, n=len(x)) for k, x in zip(order, [a, b])]
        if min(len(a), len(b)) < 2 or (np.ptp(a) == np.ptp(b) == 0):
            raise Blocked("Need two observations per group and nonzero standard error.")
        checks.extend(normality(x, k) for k, x in zip(order, [a, b]))
        r = stats.ttest_ind(a, b, equal_var=False)
        lo, hi = r.confidence_interval(c.confidence_level)
        ci = CI(
            lower=float(lo),
            upper=float(hi),
            level=c.confidence_level,
            method="Welch-Satterthwaite",
        )
        return dict(
            stats=[
                Stat(
                    name="mean_difference",
                    value=float(a.mean() - b.mean()),
                    ci=ci,
                    note=f"{order[0]} minus {order[1]}",
                ),
                Stat(name="mean_a", value=float(a.mean())),
                Stat(name="mean_b", value=float(b.mean())),
            ],
            effect=Effect(
                name="Hedges g (pooled SD)",
                value=float(pg.compute_effsize(a, b, eftype="hedges")),
            ),
            test=self.test(d, c, r, r.statistic, r.df, "Equal population means"),
            **payload(
                "compare.groups",
                "groups",
                {"label": "string", "values": "array"},
                [{"label": k, "values": x.tolist()} for k, x in zip(order, [a, b])],
            ),
        )


class Pearson(Method):
    """Measure the strength and direction of a linear relationship."""

    id = "pearson"
    category = "association"
    required_roles = ("x", "y")
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        if len(f) < 3 or min(f.nunique()) < 2:
            raise Blocked("Need three complete pairs and two nonconstant variables.")
        checks.extend(
            [
                unknown(
                    "Linearity",
                    "Inspect the scatter plot for curvature.",
                    "Correlation can miss nonlinear associations.",
                ),
                unknown(
                    "Bivariate normality",
                    "Marginal checks cannot establish joint normality.",
                    "The exact null test assumes bivariate normality.",
                ),
            ]
        )
        r = stats.pearsonr(f.x, f.y)
        ci = None
        if len(f) > 3 and abs(r.statistic) < 1:
            lo, hi = r.confidence_interval(c.confidence_level)
            ci = CI(
                lower=float(lo),
                upper=float(hi),
                level=c.confidence_level,
                method="Fisher z",
            )
        return dict(
            stats=[Stat(name="r", value=float(r.statistic), ci=ci)],
            effect=Effect(name="Pearson r", value=float(r.statistic), ci=ci),
            test=self.test(
                d, c, r, r.statistic, len(f) - 2, "Zero population correlation"
            ),
            **payload(
                "relationship.scatter",
                "points",
                {"x": "number", "y": "number"},
                f.to_dict("records"),
            ),
        )


class Student(Method):
    """Compare two independent group means assuming equal variances."""

    id = "student_t"
    category = "comparison"
    required_roles = ("value", "group")
    compatible_designs = frozenset({"independent"})
    params_schema = WelchParams
    inferential = True

    def compute(self, f, c, checks, d):
        order, a, b = split_two_groups(f, c)
        d.groups = [Group(label=k, n=len(x)) for k, x in zip(order, [a, b])]
        if np.ptp(a) == np.ptp(b) == 0:
            raise Blocked("Need nonzero variation for a pooled-variance test.")
        checks.extend(normality(x, k) for k, x in zip(order, [a, b]))
        checks.append(equal_variances(a, b))
        r = stats.ttest_ind(a, b, equal_var=True)
        lo, hi = r.confidence_interval(c.confidence_level)
        return dict(
            stats=[
                Stat(
                    name="mean_difference",
                    value=float(a.mean() - b.mean()),
                    ci=CI(
                        lower=float(lo),
                        upper=float(hi),
                        level=c.confidence_level,
                        method="Pooled variance",
                    ),
                    note=f"{order[0]} minus {order[1]}",
                ),
                Stat(name="mean_a", value=float(a.mean())),
                Stat(name="mean_b", value=float(b.mean())),
            ],
            effect=Effect(
                name="Hedges g (pooled SD)",
                value=float(pg.compute_effsize(a, b, eftype="hedges")),
            ),
            test=self.test(d, c, r, r.statistic, r.df, "Equal population means"),
            **payload(
                "compare.groups",
                "groups",
                {"label": "string", "values": "array"},
                [{"label": k, "values": x.tolist()} for k, x in zip(order, [a, b])],
            ),
        )

    def extra_alternatives(self, frame, config, checks, design, output):
        if any(a.check.startswith("Equal variances") and a.passed is False for a in checks):
            return [
                Alternative(
                    method="welch_t",
                    why="Levene suggests unequal variances; Welch's t test does not pool them.",
                    compatible_with_design=True,
                )
            ]
        return []


class MannWhitney(Method):
    """Compare the ranks of observations in two independent groups."""

    id = "mann_whitney"
    category = "comparison"
    required_roles = ("value", "group")
    compatible_designs = frozenset({"independent"})
    params_schema = WelchParams
    inferential = True

    def compute(self, f, c, checks, d):
        order, a, b = split_two_groups(f, c)
        d.groups = [Group(label=k, n=len(x)) for k, x in zip(order, [a, b])]
        if np.ptp(a) == np.ptp(b) == 0:
            raise Blocked("Need nonzero variation to rank.")
        checks.append(
            unknown(
                "Similar distribution shapes",
                "U is interpreted as a location shift only when group shapes are similar.",
                "Otherwise U tests stochastic dominance, not medians.",
            )
        )
        r = stats.mannwhitneyu(a, b, alternative="two-sided")
        return dict(
            stats=[
                Stat(
                    name="U_statistic",
                    value=float(r.statistic),
                    note=f"U for {order[0]} (first sample).",
                )
            ],
            test=self.test(
                d, c, r, r.statistic, None, "Identical distributions (no stochastic dominance)"
            ),
            **payload(
                "compare.groups",
                "groups",
                {"label": "string", "values": "array"},
                [{"label": k, "values": x.tolist()} for k, x in zip(order, [a, b])],
            ),
        )


class Paired(Method):
    """Test whether the average change within matched pairs differs from zero."""

    id = "paired_t"
    category = "comparison"
    required_roles = ("pre", "post")
    compatible_designs = frozenset({"paired"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        pre = f.pre.to_numpy()
        post = f.post.to_numpy()
        diff = post - pre
        if len(diff) < 2 or np.ptp(diff) == 0:
            raise Blocked("Need at least two pairs and nonzero variance in differences.")
        checks.append(normality(diff, "paired differences"))
        r = stats.ttest_rel(post, pre)
        lo, hi = r.confidence_interval(c.confidence_level)
        return dict(
            stats=[
                Stat(
                    name="mean_difference",
                    value=float(diff.mean()),
                    ci=CI(
                        lower=float(lo),
                        upper=float(hi),
                        level=c.confidence_level,
                        method="Paired t",
                    ),
                    note="post minus pre",
                ),
                Stat(name="mean_pre", value=float(pre.mean())),
                Stat(name="mean_post", value=float(post.mean())),
            ],
            test=self.test(
                d, c, r, r.statistic, r.df, "Mean paired difference equals zero"
            ),
            **payload(
                "compare.paired",
                "values",
                {"pre": "number", "post": "number"},
                [{"pre": float(p), "post": float(q)} for p, q in zip(pre, post)],
            ),
        )

    def extra_alternatives(self, frame, config, checks, design, output):
        if any(
            a.check.startswith("Normality of paired differences") and a.passed is False
            for a in checks
        ):
            return [
                Alternative(
                    method="wilcoxon",
                    why="Paired differences fail normality; the signed-rank test needs no normality.",
                    compatible_with_design=True,
                )
            ]
        return []


class Wilcoxon(Method):
    """Test for a shift within matched pairs using signed ranks."""

    id = "wilcoxon"
    category = "comparison"
    required_roles = ("pre", "post")
    compatible_designs = frozenset({"paired"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        diff = f.post.to_numpy() - f.pre.to_numpy()
        nonzero = diff != 0
        if not nonzero.any():
            raise Blocked("No nonzero paired differences.")
        r = stats.wilcoxon(f.post, f.pre)
        ranks = stats.rankdata(np.abs(diff[nonzero]))
        signed = diff[nonzero]
        return dict(
            stats=[
                Stat(
                    name="W_statistic",
                    value=float(r.statistic),
                    note="min(W+, W-), the convention scipy reports.",
                ),
                Stat(name="W_plus", value=float(ranks[signed > 0].sum())),
                Stat(name="W_minus", value=float(ranks[signed < 0].sum())),
            ],
            test=self.test(
                d,
                c,
                r,
                r.statistic,
                None,
                "Distribution of paired differences is symmetric about zero",
            ),
            **payload(
                "compare.paired",
                "values",
                {"pre": "number", "post": "number"},
                [
                    {"pre": float(p), "post": float(q)}
                    for p, q in zip(f.pre, f.post)
                ],
            ),
        )


class OneSample(Method):
    """Compare a sample mean with a specified reference value."""

    id = "one_sample_t"
    category = "comparison"
    required_roles = ("value",)
    compatible_designs = frozenset({"independent"})
    params_schema = OneSampleParams
    inferential = True

    def compute(self, f, c, checks, d):
        x = f.value.to_numpy()
        if len(x) < 2 or np.ptp(x) == 0:
            raise Blocked("Need at least two observations with nonzero variance.")
        checks.append(normality(x, "sample"))
        r = stats.ttest_1samp(x, c.mu_0)
        lo, hi = r.confidence_interval(c.confidence_level)
        return dict(
            stats=[
                Stat(
                    name="mean",
                    value=float(x.mean()),
                    ci=CI(
                        lower=float(lo),
                        upper=float(hi),
                        level=c.confidence_level,
                        method="t",
                    ),
                    note="Sample mean.",
                ),
                Stat(
                    name="mean_difference",
                    value=float(x.mean() - c.mu_0),
                    note=f"Sample mean minus mu_0={c.mu_0:g}.",
                ),
            ],
            test=self.test(
                d, c, r, r.statistic, r.df, f"Population mean equals mu_0={c.mu_0:g}"
            ),
            **payload(
                "describe.distribution",
                "values",
                {"value": "number"},
                f.to_dict("records"),
            ),
        )


class ZTest(Method):
    """Compare a sample mean with a reference using a known population standard deviation."""

    id = "z_test"
    category = "comparison"
    required_roles = ("value",)
    compatible_designs = frozenset({"independent"})
    params_schema = ZParams
    inferential = True

    def compute(self, f, c, checks, d):
        x = f.value.to_numpy()
        n = len(x)
        if n < 2:
            raise Blocked("Need at least two observations.")
        checks.append(normality(x, "sample"))
        checks.append(
            unknown(
                "Known population SD",
                "sigma is supplied as a parameter; it cannot be verified from data.",
                "A wrong sigma invalidates z and its p-value.",
            )
        )
        se = c.sigma / np.sqrt(n)
        z = float((x.mean() - c.mu_0) / se)
        p = float(2 * stats.norm.sf(abs(z)))
        zcrit = stats.norm.ppf(1 - (1 - c.confidence_level) / 2)
        r = SimpleNamespace(pvalue=p)
        return dict(
            stats=[
                Stat(
                    name="mean",
                    value=float(x.mean()),
                    ci=CI(
                        lower=float(x.mean() - zcrit * se),
                        upper=float(x.mean() + zcrit * se),
                        level=c.confidence_level,
                        method="Known-sigma z",
                    ),
                ),
                Stat(
                    name="z_statistic",
                    value=z,
                    note=f"z = (mean - {c.mu_0:g}) / ({c.sigma:g}/sqrt({n})).",
                ),
            ],
            test=self.test(
                d, c, r, z, None, f"Population mean equals mu_0={c.mu_0:g}"
            ),
            **payload(
                "describe.distribution",
                "values",
                {"value": "number"},
                f.to_dict("records"),
            ),
        )


class Spearman(Method):
    """Measure whether two variables tend to move together using ranks."""

    id = "spearman"
    category = "association"
    required_roles = ("x", "y")
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        if len(f) < 3 or min(f.nunique()) < 2:
            raise Blocked("Need three complete pairs and two nonconstant variables.")
        checks.append(
            unknown(
                "Monotonicity",
                "Spearman measures monotonic association; inspect the scatter plot.",
                "Strong non-monotonic associations can be missed.",
            )
        )
        r = stats.spearmanr(f.x, f.y)
        return dict(
            stats=[Stat(name="rho", value=float(r.statistic))],
            effect=Effect(name="Spearman rho", value=float(r.statistic)),
            test=self.test(
                d, c, r, r.statistic, len(f) - 2, "Zero population rank correlation"
            ),
            **payload(
                "relationship.scatter",
                "points",
                {"x": "number", "y": "number"},
                f.to_dict("records"),
            ),
        )


class Kendall(Method):
    """Measure how often pairs of observations agree in their ordering."""

    id = "kendall"
    category = "association"
    required_roles = ("x", "y")
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        if len(f) < 3 or min(f.nunique()) < 2:
            raise Blocked("Need three complete pairs and two nonconstant variables.")
        checks.append(
            unknown(
                "Monotonicity",
                "Kendall tau measures monotonic association; inspect the scatter plot.",
                "Strong non-monotonic associations can be missed.",
            )
        )
        r = stats.kendalltau(f.x, f.y)
        return dict(
            stats=[Stat(name="tau", value=float(r.statistic))],
            effect=Effect(name="Kendall tau", value=float(r.statistic)),
            test=self.test(
                d, c, r, r.statistic, None, "Zero population rank correlation (tau)"
            ),
            **payload(
                "relationship.scatter",
                "points",
                {"x": "number", "y": "number"},
                f.to_dict("records"),
            ),
        )


class OLSimple(Method):
    """Estimate how a numeric outcome changes with one predictor."""

    id = "ols_simple"
    category = "regression"
    required_roles = ("x", "y")
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        if len(f) < 3 or f.x.nunique() < 2:
            raise Blocked("Need at least three observations with varying x.")
        checks.append(
            unknown(
                "Linearity",
                "Inspect residual plots for curvature.",
                "A nonlinear mean function biases coefficients.",
            )
        )
        xv = f.x.to_numpy()
        yv = f.y.to_numpy()
        exog = sm.add_constant(xv)
        m = sm.OLS(yv, exog).fit()
        checks.extend(ols_diagnostics(m, exog, "simple regression"))
        return dict(
            stats=[
                Stat(name="intercept", value=float(m.params[0])),
                Stat(name="slope", value=float(m.params[1])),
                Stat(name="slope_stderr", value=float(m.bse[1])),
                Stat(name="r_squared", value=float(m.rsquared)),
            ],
            test=self.test(
                d,
                c,
                SimpleNamespace(pvalue=float(m.pvalues[1])),
                float(m.tvalues[1]),
                len(f) - 2,
                "Slope equals zero",
            ),
            **payload(
                "regression.line",
                "points",
                {"x": "number", "y": "number"},
                f.to_dict("records"),
            ),
        )


class OLSMultiple(Method):
    """Estimate how a numeric outcome relates to two predictors together."""

    id = "ols_multiple"
    category = "regression"
    required_roles = ("x1", "x2", "y")
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        xv = np.column_stack([f.x1.to_numpy(), f.x2.to_numpy()])
        yv = f.y.to_numpy()
        exog = sm.add_constant(xv)
        if np.linalg.matrix_rank(exog) < exog.shape[1]:
            raise Blocked("Predictors are collinear; the design matrix is rank-deficient.")
        if len(f) < exog.shape[1] + 1:
            raise Blocked("Not enough observations to estimate the model.")
        checks.append(
            unknown(
                "Linearity",
                "Inspect residual plots for curvature.",
                "A nonlinear mean function biases coefficients.",
            )
        )
        m = sm.OLS(yv, exog).fit()
        checks.extend(ols_diagnostics(m, exog, "multiple regression"))
        return dict(
            stats=[
                Stat(name="intercept", value=float(m.params[0])),
                Stat(name="x1_coef", value=float(m.params[1])),
                Stat(name="x2_coef", value=float(m.params[2])),
                Stat(name="intercept_p", value=float(m.pvalues[0])),
                Stat(name="x1_p", value=float(m.pvalues[1])),
                Stat(name="x2_p", value=float(m.pvalues[2])),
                Stat(name="r_squared", value=float(m.rsquared)),
                Stat(name="adj_r_squared", value=float(m.rsquared_adj)),
                Stat(name="df_resid", value=int(m.df_resid)),
            ],
            test=self.test(
                d,
                c,
                SimpleNamespace(pvalue=float(m.f_pvalue)),
                float(m.fvalue),
                float(m.df_resid),
                "All slope coefficients equal zero",
            ),
            **payload(
                "regression.points",
                "points",
                {"x1": "number", "x2": "number", "y": "number"},
                f.to_dict("records"),
            ),
        )


class Logistic(Method):
    """Model the probability of a binary outcome using a numeric predictor."""

    binary_roles = frozenset({"y"})
    id = "logistic"
    category = "regression"
    required_roles = ("x", "y")
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        xv = f.x.to_numpy()
        yv = f.y.to_numpy()
        classes = set(np.unique(yv))
        if classes != {0.0, 1.0}:
            raise Blocked("Outcome y must be binary 0/1 with both classes present.")
        if len(f) < 3:
            raise Blocked("Need at least three observations.")
        checks.append(
            unknown(
                "Logit linearity",
                "The log-odds must be linear in x; inspect a logit plot.",
                "Nonlinearity biases coefficients.",
            )
        )
        exog = sm.add_constant(xv)
        ml = sm.Logit(yv, exog).fit(disp=0)
        checks.append(
            Assumption(
                check="Model convergence",
                passed=bool(ml.converged),
                detail=f"Newton-Raphson MLE converged={bool(ml.converged)}.",
                consequence="Without convergence, coefficients and p-values are unreliable.",
            )
        )
        return dict(
            stats=[
                Stat(name="intercept", value=float(ml.params[0])),
                Stat(name="x_coef", value=float(ml.params[1])),
                Stat(name="intercept_p", value=float(ml.pvalues[0])),
                Stat(name="x_p", value=float(ml.pvalues[1])),
                Stat(name="odds_ratio_x", value=float(np.exp(ml.params[1]))),
                Stat(name="log_likelihood", value=float(ml.llf)),
                Stat(
                    name="pseudo_r2",
                    value=float(ml.prsquared),
                    note="McFadden pseudo R-squared.",
                ),
            ],
            test=self.test(
                d,
                c,
                SimpleNamespace(pvalue=float(ml.pvalues[1])),
                float(ml.tvalues[1]),
                None,
                "Slope (log-odds ratio) equals zero",
            ),
            **payload(
                "regression.points",
                "points",
                {"x": "number", "y": "number"},
                [{"x": float(x), "y": float(y)} for x, y in zip(xv, yv)],
            ),
        )


class OneWayANOVA(Method):
    """Compare group means across levels of one factor."""

    id = "one_way_anova"
    category = "anova"
    required_roles = ("value", "group")
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        labels = f.group.astype(str)
        levels = sorted(labels.unique())
        if len(levels) < 2:
            raise Blocked("At least two groups required.")
        samples = [f.value[labels == k].to_numpy() for k in levels]
        d.groups = [Group(label=k, n=len(x)) for k, x in zip(levels, samples)]
        if min(map(len, samples)) < 2:
            raise Blocked("Each group needs at least two observations.")
        checks.extend(normality(x, k) for k, x in zip(levels, samples))
        checks.append(equal_variances(*samples))
        an = pg.anova(f, dv="value", between="group")
        row = an.iloc[0]
        return dict(
            stats=[
                Stat(name="F_statistic", value=float(row["F"])),
                Stat(name="df1", value=int(row["ddof1"])),
                Stat(name="df2", value=int(row["ddof2"])),
            ],
            effect=Effect(name="eta squared", value=float(row["np2"])),
            test=self.test(
                d,
                c,
                SimpleNamespace(pvalue=float(row["p_unc"])),
                float(row["F"]),
                float(row["ddof2"]),
                "All group means are equal",
            ),
            **payload(
                "compare.groups",
                "groups",
                {"label": "string", "values": "array"},
                [{"label": k, "values": x.tolist()} for k, x in zip(levels, samples)],
            ),
        )


class TwoWayANOVA(Method):
    """Compare means across two factors and examine their interaction."""

    id = "two_way_anova"
    category = "anova"
    required_roles = ("factor_A", "factor_B", "value")
    categorical_roles = frozenset({"factor_A", "factor_B"})
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        an = pg.anova(f, dv="value", between=["factor_A", "factor_B"])
        if len(an) != 4:
            raise Blocked("Expected two main effects, their interaction, and a residual.")
        rA, rB, rAB, rR = (an.iloc[i] for i in range(4))
        if not str(rR["Source"]).strip().lower().startswith("residual"):
            raise Blocked("Unexpected ANOVA table structure.")
        centered = f.value - f.value.groupby([f.factor_A, f.factor_B]).transform("mean")
        checks.append(normality(centered, "two-way residuals"))
        cells = [
            f.value[(f.factor_A == x) & (f.factor_B == y)].to_numpy()
            for x in f.factor_A.unique()
            for y in f.factor_B.unique()
        ]
        checks.append(equal_variances(*cells, label="cells"))
        return dict(
            stats=[
                Stat(name="A", value=float(rA["F"])),
                Stat(name="A_p", value=float(rA["p_unc"])),
                Stat(name="A_eta_squared", value=float(rA["np2"]), note="Partial eta squared (pingouin np2)."),
                Stat(name="B", value=float(rB["F"])),
                Stat(name="B_p", value=float(rB["p_unc"])),
                Stat(name="B_eta_squared", value=float(rB["np2"]), note="Partial eta squared (pingouin np2)."),
                Stat(name="A_x_B", value=float(rAB["F"])),
                Stat(name="A_x_B_p", value=float(rAB["p_unc"])),
                Stat(name="A_x_B_eta_squared", value=float(rAB["np2"]), note="Partial eta squared (pingouin np2)."),
                Stat(name="residual_df", value=int(rR["DF"])),
                Stat(name="residual_MS", value=float(rR["MS"])),
            ],
            test=self.test(
                d,
                c,
                SimpleNamespace(pvalue=float(rAB["p_unc"])),
                float(rAB["F"]),
                float(rR["DF"]),
                "No interaction between factors",
            ),
            **payload(
                "anova.cells",
                "values",
                {"factor_A": "string", "factor_B": "string", "value": "number"},
                [
                    {"factor_A": str(x), "factor_B": str(y), "value": float(v)}
                    for x, y, v in zip(f.factor_A, f.factor_B, f.value)
                ],
            ),
        )


class Kruskal(Method):
    """Compare ranks across independent groups."""

    id = "kruskal"
    category = "anova"
    required_roles = ("value", "group")
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        labels = f.group.astype(str)
        levels = sorted(labels.unique())
        if len(levels) < 2:
            raise Blocked("At least two groups required.")
        samples = [f.value[labels == k].to_numpy() for k in levels]
        d.groups = [Group(label=k, n=len(x)) for k, x in zip(levels, samples)]
        if sum(map(len, samples)) < 3:
            raise Blocked("Need at least three observations in total.")
        checks.append(
            unknown(
                "Similar distribution shapes",
                "Kruskal-Wallis is a location test when group shapes are similar.",
                "Otherwise H tests stochastic dominance, not medians.",
            )
        )
        r = stats.kruskal(*samples)
        return dict(
            stats=[Stat(name="H_statistic", value=float(r.statistic))],
            test=self.test(
                d,
                c,
                r,
                r.statistic,
                float(len(levels) - 1),
                "Identical distribution locations across groups",
            ),
            **payload(
                "compare.groups",
                "groups",
                {"label": "string", "values": "array"},
                [{"label": k, "values": x.tolist()} for k, x in zip(levels, samples)],
            ),
        )


class ChiSquare(Method):
    """Test whether two categorical variables are associated using cell counts."""

    id = "chi_square"
    category = "association"
    required_roles = ("row", "col", "count")
    categorical_roles = frozenset({"row", "col"})
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        _, counts = contingency_table(f)
        if counts.shape[0] < 2 or counts.shape[1] < 2:
            raise Blocked("Table needs at least two rows and two columns.")
        expected = np.outer(counts.sum(axis=1), counts.sum(axis=0)) / counts.sum()
        checks.append(
            Assumption(
                check="Expected cell counts >= 5",
                passed=bool((expected >= 5).all()),
                detail=f"Minimum expected count {expected.min():.4g}.",
                consequence="Small expected counts invalidate the chi-square approximation.",
            )
        )
        r = stats.chi2_contingency(counts)
        return dict(
            stats=[Stat(name="chi2_statistic", value=float(r.statistic))],
            test=self.test(
                d, c, r, r.statistic, float(r.dof), "Row and column variables are independent"
            ),
            **payload(
                "association.table",
                "values",
                {"row": "string", "col": "string", "count": "number"},
                [
                    {"row": str(x), "col": str(y), "count": float(v)}
                    for x, y, v in zip(f["row"], f["col"], f["count"])
                ],
            ),
        )

    def extra_alternatives(self, frame, config, checks, design, output):
        if not any(
            a.check == "Expected cell counts >= 5" and a.passed is False for a in checks
        ):
            return []
        _, counts = contingency_table(frame)
        if counts.shape != (2, 2):
            return []
        return [
            Alternative(
                method="fisher_exact",
                why="Expected counts are below 5; Fisher's exact test is valid for 2x2 tables.",
                compatible_with_design=True,
            )
        ]


class FisherExact(Method):
    """Test for association in a two-by-two table of counts."""

    id = "fisher_exact"
    category = "association"
    required_roles = ("row", "col", "count")
    categorical_roles = frozenset({"row", "col"})
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        _, counts = contingency_table(f)
        if counts.shape != (2, 2):
            raise Blocked("Fisher's exact test requires a 2x2 table.")
        if not np.allclose(counts, np.round(counts)):
            raise Blocked("Counts must be whole numbers.")
        orr, p = stats.fisher_exact(np.rint(counts).astype(int), alternative="two-sided")
        return dict(
            stats=[
                Stat(
                    name="odds_ratio",
                    value=float(orr),
                    note="Odds ratio (row1col1*row2col2)/(row1col2*row2col1).",
                )
            ],
            test=self.test(
                d,
                c,
                SimpleNamespace(pvalue=float(p)),
                float(orr),
                None,
                "Row and column variables are independent (odds ratio = 1)",
            ),
            **payload(
                "association.table",
                "values",
                {"row": "string", "col": "string", "count": "number"},
                [
                    {"row": str(x), "col": str(y), "count": float(v)}
                    for x, y, v in zip(f["row"], f["col"], f["count"])
                ],
            ),
        )


class ProportionsZ(Method):
    """Compare success rates in two independent groups."""

    id = "proportions_z"
    category = "comparison"
    required_roles = ("group", "successes", "trials")
    compatible_designs = frozenset({"independent"})
    params_schema = WelchParams
    inferential = True

    def compute(self, f, c, checks, d):
        labels = f.group.astype(str)
        levels = sorted(labels.unique())
        if len(levels) != 2:
            raise Blocked("Exactly two groups required.")
        if c.group_a is None and c.group_b is None:
            c.group_a, c.group_b = levels
        if {c.group_a, c.group_b} != set(levels):
            raise ValueError("Specify both distinct group labels.")
        order = [c.group_a, c.group_b]
        s, n = [], []
        for k in order:
            sub = f[labels == k]
            if len(sub) != 1:
                raise Blocked("Each group needs exactly one successes/trials row.")
            s_i, n_i = float(sub.successes.iloc[0]), float(sub.trials.iloc[0])
            if not (0 <= s_i <= n_i) or n_i <= 0:
                raise Blocked("Successes must be between 0 and trials, with trials > 0.")
            s.append(s_i)
            n.append(n_i)
        d.groups = [Group(label=k, n=int(ni)) for k, ni in zip(order, n)]
        failures = [int(ni - si) for si, ni in zip(s, n)]
        checks.append(
            Assumption(
                check="Normal approximation (success-failure counts)",
                passed=bool(min(s) >= 5 and min(failures) >= 5),
                detail=f"Successes {s}, failures {failures}; rule of thumb is >= 5 per group.",
                consequence="Few successes or failures make the normal approximation unreliable.",
            )
        )
        z, p = proportions_ztest(np.array(s), np.array(n), alternative="two-sided")
        return dict(
            stats=[
                Stat(
                    name="z_statistic",
                    value=float(z),
                    note=f"{order[0]} vs {order[1]}, pooled variance.",
                )
            ],
            test=self.test(
                d, c, SimpleNamespace(pvalue=float(p)), float(z), None, "Equal population proportions"
            ),
            **payload(
                "compare.proportions",
                "values",
                {"label": "string", "successes": "number", "trials": "number"},
                [
                    {"label": k, "successes": si, "trials": ni}
                    for k, si, ni in zip(order, s, n)
                ],
            ),
        )


class Shapiro(Method):
    """Check whether a sample is consistent with a normal distribution."""

    id = "shapiro"
    category = "normality"
    required_roles = ("value",)
    compatible_designs = frozenset({"independent"})
    params_schema = Inference
    inferential = True

    def compute(self, f, c, checks, d):
        x = f.value.to_numpy()
        if not 3 <= len(x) <= 5000:
            raise Blocked("Shapiro-Wilk requires 3-5000 observations.")
        checks.append(
            Assumption(
                check="Sample size for Shapiro-Wilk",
                passed=True,
                detail=f"n={len(x)} is within the valid 3-5000 range.",
                consequence="Outside this range scipy refuses to compute W.",
            )
        )
        r = stats.shapiro(x)
        return dict(
            stats=[Stat(name="W_statistic", value=float(r.statistic))],
            test=self.test(
                d, c, r, r.statistic, None, "Sample comes from a normal distribution"
            ),
            **payload(
                "describe.distribution",
                "values",
                {"value": "number"},
                f.to_dict("records"),
            ),
        )


from registry import probability  # noqa: E402,F401  (registers probability methods)
from registry import trend  # noqa: E402,F401  (registers linear_trend)
