"""Verify registry methods against tests/fixtures/reference_fixtures.json.

Every fixture except bonferroni/bh is run through the registry and each
expected value must match within the fixture's absolute tolerance. The
multiple-testing fixtures are checked against the integrity module, which
owns those corrections (they are deliberately not registry methods).
"""

import json
from pathlib import Path

import pandas as pd
import pytest

from contract import Design, Variable
from integrity import snapshot
from registry import METHODS

FIXTURES = json.loads(
    (Path(__file__).parent / "fixtures" / "reference_fixtures.json").read_text()
)["fixtures"]
BY_METHOD = {f["method"]: f for f in FIXTURES}
MULTIPLE = ("bonferroni", "bh")
REGISTRY_METHODS = tuple(m for m in BY_METHOD if m not in MULTIPLE)


def design(role_columns, sampling="independent"):
    return Design(
        sampling=sampling,
        variables=[Variable(name=col, role=role) for role, col in role_columns.items()],
        confirmed=True,
    )


# ---- builders: fixture input -> (DataFrame, Design, params) ----


def two_groups(fixture):
    inp = fixture["input"]
    a, b = inp["group_a"], inp["group_b"]
    df = pd.DataFrame({"group": ["A"] * len(a) + ["B"] * len(b), "value": [*a, *b]})
    params = {"group_a": "A", "group_b": "B"}
    if "confidence_level" in inp:
        params["confidence_level"] = inp["confidence_level"]
    return df, design({"group": "group", "value": "value"}), params


def paired(fixture):
    inp = fixture["input"]
    assert inp.get("difference", "post_minus_pre") == "post_minus_pre"
    df = pd.DataFrame({"pre": inp["pre"], "post": inp["post"]})
    params = {}
    if "confidence_level" in inp:
        params["confidence_level"] = inp["confidence_level"]
    return df, design({"pre": "pre", "post": "post"}, "paired"), params


def single_sample(fixture):
    inp = fixture["input"]
    df = pd.DataFrame({"value": inp["sample"]})
    params = {}
    for key in ("mu_0", "sigma", "confidence_level"):
        if key in inp:
            params[key] = inp[key]
    return df, design({"value": "value"}), params


def x_y(fixture):
    inp = fixture["input"]
    df = pd.DataFrame({"x": inp["x"], "y": inp["y"]})
    params = {"confidence_level": inp["confidence_level"]} if "confidence_level" in inp else {}
    return df, design({"x": "x", "y": "y"}), params


def ols_multiple(fixture):
    inp = fixture["input"]
    df = pd.DataFrame({"x1": inp["x1"], "x2": inp["x2"], "y": inp["y"]})
    return df, design({"x1": "x1", "x2": "x2", "y": "y"}), {}


def group_dict(fixture):
    groups = fixture["input"]["groups"]
    df = pd.DataFrame(
        {
            "group": [g for g, xs in groups.items() for _ in xs],
            "value": [x for xs in groups.values() for x in xs],
        }
    )
    return df, design({"group": "group", "value": "value"}), {}


def two_way(fixture):
    inp = fixture["input"]
    df = pd.DataFrame(
        {"factor_A": inp["factor_A"], "factor_B": inp["factor_B"], "value": inp["value"]}
    )
    return (
        df,
        design({"factor_A": "factor_A", "factor_B": "factor_B", "value": "value"}),
        {},
    )


def contingency(fixture, key):
    table = fixture["input"][key]
    rows = [
        {"row": f"r{i + 1}", "col": f"c{j + 1}", "count": count}
        for i, row in enumerate(table)
        for j, count in enumerate(row)
    ]
    return (
        pd.DataFrame(rows),
        design({"row": "row", "col": "col", "count": "count"}),
        {},
    )


def proportions(fixture):
    inp = fixture["input"]
    assert inp.get("alternative", "two-sided") == "two-sided"
    df = pd.DataFrame(
        {"group": ["A", "B"], "successes": inp["successes"], "trials": inp["trials"]}
    )
    return (
        df,
        design({"group": "group", "successes": "successes", "trials": "trials"}),
        {"group_a": "A", "group_b": "B"},
    )


BUILDERS = {
    "welch_t": two_groups,
    "student_t": two_groups,
    "mann_whitney": two_groups,
    "paired_t": paired,
    "wilcoxon": paired,
    "one_sample_t": single_sample,
    "z_test": single_sample,
    "shapiro": single_sample,
    "pearson": x_y,
    "spearman": x_y,
    "kendall": x_y,
    "ols_simple": x_y,
    "logistic": x_y,
    "ols_multiple": ols_multiple,
    "one_way_anova": group_dict,
    "kruskal": group_dict,
    "two_way_anova": two_way,
    "chi_square": lambda f: contingency(f, "contingency_table"),
    "fisher_exact": lambda f: contingency(f, "table_2x2"),
    "proportions_z": proportions,
}


# ---- mapping: fixture expected key -> flat result field ----


def flat_values(result):
    values = {}
    for s in result.stats:
        values[s.name] = s.value
        if s.ci is not None:
            values[f"{s.name}_ci_lower"] = s.ci.lower
            values[f"{s.name}_ci_upper"] = s.ci.upper
    if result.test is not None:
        values["test_statistic"] = result.test.statistic
        values["test_df"] = result.test.df
        values["test_p"] = result.test.p
    if result.effect is not None:
        values["effect_value"] = result.effect.value
    return values


GROUP_T = {
    "mean_difference": "mean_difference",
    "t_statistic": "test_statistic",
    "df": "test_df",
    "p_value": "test_p",
    "ci_lower": "mean_difference_ci_lower",
    "ci_upper": "mean_difference_ci_upper",
}

EXPECTED_FIELDS = {
    "welch_t": GROUP_T | {"hedges_g": "effect_value"},
    "student_t": GROUP_T | {"hedges_g": "effect_value"},
    "mann_whitney": {"U_statistic": "U_statistic", "p_value": "test_p"},
    "paired_t": GROUP_T,
    "wilcoxon": {
        "W_statistic": "W_statistic",
        "p_value": "test_p",
        "W_plus": "W_plus",
        "W_minus": "W_minus",
    },
    "one_sample_t": {
        "mean_difference": "mean_difference",
        "t_statistic": "test_statistic",
        "df": "test_df",
        "p_value": "test_p",
        "ci_lower": "mean_ci_lower",
        "ci_upper": "mean_ci_upper",
    },
    "z_test": {
        "z_statistic": "z_statistic",
        "p_value": "test_p",
        "ci_lower": "mean_ci_lower",
        "ci_upper": "mean_ci_upper",
    },
    "pearson": {
        "r": "r",
        "p_value": "test_p",
        "df": "test_df",
        "ci_lower": "r_ci_lower",
        "ci_upper": "r_ci_upper",
    },
    "spearman": {"rho": "rho", "p_value": "test_p", "df": "test_df"},
    "kendall": {"tau": "tau", "p_value": "test_p"},
    "ols_simple": {
        "intercept": "intercept",
        "slope": "slope",
        "slope_stderr": "slope_stderr",
        "slope_t": "test_statistic",
        "slope_p_value": "test_p",
        "r_squared": "r_squared",
    },
    "ols_multiple": {
        "intercept": "intercept",
        "x1_coef": "x1_coef",
        "x2_coef": "x2_coef",
        "intercept_p": "intercept_p",
        "x1_p": "x1_p",
        "x2_p": "x2_p",
        "r_squared": "r_squared",
        "adj_r_squared": "adj_r_squared",
        "F_statistic": "test_statistic",
        "F_p_value": "test_p",
        "df_resid": "df_resid",
    },
    "logistic": {
        "intercept": "intercept",
        "x_coef": "x_coef",
        "intercept_p": "intercept_p",
        "x_p": "x_p",
        "odds_ratio_x": "odds_ratio_x",
        "log_likelihood": "log_likelihood",
        "pseudo_r2": "pseudo_r2",
        "converged": "@converged",
    },
    "one_way_anova": {
        "F_statistic": "test_statistic",
        "df1": "df1",
        "df2": "df2",
        "p_value": "test_p",
        "eta_squared": "effect_value",
    },
    "two_way_anova": {
        "A.F": "A",
        "A.p_value": "A_p",
        "A.eta_squared": "A_eta_squared",
        "B.F": "B",
        "B.p_value": "B_p",
        "B.eta_squared": "B_eta_squared",
        "A_x_B.F": "A_x_B",
        "A_x_B.p_value": "A_x_B_p",
        "A_x_B.eta_squared": "A_x_B_eta_squared",
        "residual.df": "residual_df",
        "residual.MS": "residual_MS",
    },
    "kruskal": {"H_statistic": "H_statistic", "df": "test_df", "p_value": "test_p"},
    "chi_square": {"chi2_statistic": "chi2_statistic", "df": "test_df", "p_value": "test_p"},
    "fisher_exact": {"odds_ratio": "odds_ratio", "p_value": "test_p"},
    "proportions_z": {"z_statistic": "z_statistic", "p_value": "test_p"},
    "shapiro": {"W_statistic": "W_statistic", "p_value": "test_p"},
}


def flatten(expected, prefix=""):
    out = {}
    for key, value in expected.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(flatten(value, prefix=f"{name}."))
        else:
            out[name] = value
    return out


def run(fixture):
    method = fixture["method"]
    df, d, params = BUILDERS[method](fixture)
    return METHODS[method]("fixture-session", f"reference fixture: {method}", "fixture-hash").run(
        df, d, params
    )


def test_registry_covers_fixture_methods():
    assert set(BUILDERS) | set(MULTIPLE) == set(BY_METHOD)
    for method in REGISTRY_METHODS:
        assert method in METHODS
        assert METHODS[method].category == BY_METHOD[method]["category"]
    for method in MULTIPLE:
        assert method not in METHODS


@pytest.mark.parametrize("method", REGISTRY_METHODS)
def test_reference_fixture(method):
    fixture = BY_METHOD[method]
    result = run(fixture)
    assert result.method == method
    assert result.status in ("success", "warning")
    assert result.test is not None and result.test.alternative == "two-sided"
    fields = EXPECTED_FIELDS[method]
    flat = flatten(fixture["expected"])
    assert set(fields) == set(flat), "fixture keys and result mapping disagree"
    values = flat_values(result)
    tol = fixture["tolerance"]["absolute"]
    for key, expected in flat.items():
        field = fields[key]
        if field == "@converged":
            convergence = [a for a in result.assumptions if "convergen" in a.check.lower()]
            assert len(convergence) == 1, f"{method}: no convergence assumption"
            assert convergence[0].passed is bool(expected), f"{method}.converged"
            continue
        assert field in values, f"{method}: result does not report '{field}'"
        got = values[field]
        assert got is not None, f"{method}.{key}: value is None"
        assert got == pytest.approx(expected, abs=tol), f"{method}.{key}: {got} != {expected}"


@pytest.mark.parametrize("method", MULTIPLE)
def test_multiple_testing_fixtures_match_integrity(method):
    fixture = BY_METHOD[method]
    p_values = fixture["input"]["p_values"]
    snap = snapshot([{"p": p} for p in p_values])
    adjusted = [row[method] for row in snap["tests"]]
    expected = fixture["expected"]["adjusted_p_values"]
    tol = fixture["tolerance"]["absolute"]
    assert len(adjusted) == len(expected)
    for got, want in zip(adjusted, expected):
        assert got == pytest.approx(want, abs=tol)


# ---- design gating: only design-compatible methods run ----


@pytest.mark.parametrize("method", ["welch_t", "student_t", "mann_whitney"])
def test_independent_methods_reject_paired_design(method):
    df, d, params = BUILDERS[method](BY_METHOD[method])
    result = METHODS[method]("s", "q", "h").run(df, d.model_copy(update={"sampling": "paired"}), params)
    assert result.status == "blocked" and result.test is None


@pytest.mark.parametrize("method", ["paired_t", "wilcoxon"])
def test_paired_methods_reject_independent_design(method):
    df, d, params = BUILDERS[method](BY_METHOD[method])
    result = METHODS[method]("s", "q", "h").run(df, d.model_copy(update={"sampling": "independent"}), params)
    assert result.status == "blocked" and result.test is None


# ---- alternatives: design-compatible only ----


def test_paired_normality_failure_suggests_wilcoxon_not_mann_whitney():
    # The paired fixture data genuinely fails the normality check (Shapiro
    # p ~ 0.011 on the differences), so the fallback must fire here.
    result = run(BY_METHOD["paired_t"])
    normality = [a for a in result.assumptions if a.check.startswith("Normality of paired differences")]
    assert normality and normality[0].passed is False
    alts = {a.method: a for a in result.alternatives}
    assert alts["wilcoxon"].compatible_with_design is True
    assert "mann_whitney" not in alts  # never an independent-samples test for a paired design


def test_chi_square_small_expected_counts_suggest_fisher_for_2x2():
    df = pd.DataFrame(
        {"row": ["r1", "r1", "r2", "r2"], "col": ["c1", "c2", "c1", "c2"], "count": [8, 2, 3, 7]}
    )
    result = METHODS["chi_square"]("s", "q", "h").run(
        df, design({"row": "row", "col": "col", "count": "count"}), {}
    )
    counts = [a for a in result.assumptions if a.check == "Expected cell counts >= 5"]
    assert counts and counts[0].passed is False
    alts = {a.method: a for a in result.alternatives}
    assert alts["fisher_exact"].compatible_with_design is True


def test_chi_square_small_expected_counts_no_fisher_for_larger_tables():
    df = pd.DataFrame(
        {"row": ["r1"] * 3 + ["r2"] * 3, "col": ["c1", "c2", "c3"] * 2, "count": [8, 2, 5, 3, 7, 4]}
    )
    result = METHODS["chi_square"]("s", "q", "h").run(
        df, design({"row": "row", "col": "col", "count": "count"}), {}
    )
    counts = [a for a in result.assumptions if a.check == "Expected cell counts >= 5"]
    assert counts and counts[0].passed is False
    assert "fisher_exact" not in {a.method for a in result.alternatives}


def test_student_t_unequal_variances_suggest_welch():
    df = pd.DataFrame(
        {
            "group": ["A"] * 8 + ["B"] * 8,
            "value": [1, 3, 2, 4, 3, 5, 2, 4, 10, 10.1, 9.9, 10.0, 10.1, 9.9, 10.0, 10.1],
        }
    )
    result = METHODS["student_t"]("s", "q", "h").run(
        df, design({"group": "group", "value": "value"}), {}
    )
    levene = [a for a in result.assumptions if a.check.startswith("Equal variances")]
    assert levene and levene[0].passed is False
    alts = {a.method: a for a in result.alternatives}
    assert alts["welch_t"].compatible_with_design is True