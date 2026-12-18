import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from scipy import stats
from statsmodels.stats.proportion import proportion_confint

from api import create_app
from contract import Design, Variable
from registry import METHODS
from registry.catalogue import catalogue

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MINUTES = [120.0, 90.0, 240.0, 420.0, 30.0, 10.0, 0.0]


def frame():
    return pd.DataFrame({"day": DAYS, "time_min": MINUTES})


def design(**roles):
    return Design(
        sampling="repeated",
        confirmed=True,
        variables=[Variable(role=k, name=v) for k, v in roles.items()],
    )


def run(method, params, **roles):
    return METHODS[method]("s", "q", "hash").run(frame(), design(**roles), params)


def stat(result, name):
    return next(s for s in result.stats if s.name == name)


def test_methods_registered_as_descriptive_probability():
    ids = {m["id"]: m for m in catalogue()}
    for key in ("empirical_threshold", "conditional_probability", "distribution_tail"):
        assert ids[key]["category"] == "probability"
        assert ids[key]["inferential"] is False
        assert ids[key]["params_schema"]["threshold"]["required"]
    assert ids["conditional_probability"]["required_roles"] == {
        "value": "numeric",
        "condition": "categorical",
    }


def test_empirical_threshold_share_and_wilson_interval():
    r = run("empirical_threshold", {"threshold": 300}, value="time_min")
    p = stat(r, "probability")
    lo, hi = proportion_confint(1, 7, alpha=0.05, method="wilson")
    assert p.value == pytest.approx(1 / 7)
    assert (p.ci.lower, p.ci.upper) == pytest.approx((lo, hi))
    assert p.ci.method == "Wilson score"
    assert "1 of 7" in p.note
    assert r.test is None
    assert r.status == "warning"  # n=7 is flagged as small
    checks = {a.check: a.passed for a in r.assumptions}
    assert checks["Independence and stable conditions"] is None
    assert checks["Sample size"] is False
    assert not any(a.method == "welch_t" for a in r.alternatives)
    rows = r.data["observations"].values_or_artifact_ref
    assert [x["crosses"] for x in rows].count("yes") == 1


def test_empirical_threshold_below_and_boundary_note():
    r = run("empirical_threshold", {"threshold": 0, "direction": "below"}, value="time_min")
    p = stat(r, "probability")
    assert p.value == 0
    assert p.ci.lower == 0 and p.ci.upper > 0
    assert "does not show it cannot happen" in p.note


def test_conditional_probability_warns_on_small_group():
    r = run(
        "conditional_probability",
        {"threshold": 300, "condition_value": "Saturday"},
        value="time_min",
        condition="day",
    )
    sat = stat(r, "probability_given_saturday")
    assert sat.value == 0
    assert stat(r, "n_saturday").value == 1
    assert stat(r, "probability_all_rows").value == pytest.approx(1 / 7)
    size = next(a for a in r.assumptions if a.check.startswith("Group size"))
    assert size.passed is False and "saturday has n=1" in size.detail
    assert r.status == "warning"
    assert {g.label: g.n for g in r.design.groups}["saturday"] == 1
    assert r.params["condition_value"].value == "saturday"


def test_conditional_probability_all_levels_and_unknown_level():
    r = run("conditional_probability", {"threshold": 100}, value="time_min", condition="day")
    names = [s.name for s in r.stats if s.name.startswith("probability_given_")]
    assert len(names) == 7
    blocked = run(
        "conditional_probability",
        {"threshold": 100, "condition_value": "funday"},
        value="time_min",
        condition="day",
    )
    assert blocked.status == "blocked" and "funday" in blocked.error


def test_distribution_tail_matches_scipy_and_reports_spread():
    r = run("distribution_tail", {"threshold": 300}, value="time_min")
    x = np.array(MINUTES)
    mu, sd = stats.norm.fit(x)
    assert stat(r, "p_normal").value == pytest.approx(stats.norm.sf(300, mu, sd))
    pos = x[x > 0]
    s, _, scale = stats.lognorm.fit(pos, floc=0)
    expected = (len(pos) / len(x)) * stats.lognorm.sf(300, s, 0, scale)
    assert stat(r, "p_lognormal").value == pytest.approx(expected)
    assert "hurdle" in stat(r, "p_gamma").note
    probs = [stat(r, f"p_{m}").value for m in ("normal", "lognormal", "gamma")]
    assert stat(r, "model_spread").value == pytest.approx(max(probs) - min(probs))
    assert stat(r, "p_empirical").value == pytest.approx(1 / 7)
    for m in ("normal", "lognormal", "gamma"):
        assert 0 <= stat(r, f"ks_distance_{m}").value <= 1
    fit = next(a for a in r.assumptions if a.check == "Goodness of fit")
    assert fit.passed is None
    assert r.test is None
    assert {row["model"] for row in r.data["models"].values_or_artifact_ref} == {
        "normal",
        "lognormal",
        "gamma",
    }


def test_distribution_tail_refuses_positive_models_for_negative_values():
    df = pd.DataFrame({"v": [-3.0, 1.0, 2.0, 5.0, 8.0]})
    r = METHODS["distribution_tail"]("s", "q", "h").run(
        df, design(value="v"), {"threshold": 4}
    )
    assert stat(r, "p_lognormal").value is None
    assert "needs values ≥ 0" in stat(r, "p_lognormal").note
    assert stat(r, "p_normal").value is not None


def test_distribution_tail_blocks_tiny_samples():
    df = pd.DataFrame({"v": [1.0, 1.0]})
    r = METHODS["distribution_tail"]("s", "q", "h").run(
        df, design(value="v"), {"threshold": 4}
    )
    assert r.status == "blocked"


def test_probability_runs_do_not_count_as_tests(tmp_path):
    with TestClient(create_app(tmp_path / "db.sqlite")) as client:
        raw = "day,time_min\n" + "".join(f"{d},{m:g}\n" for d, m in zip(DAYS, MINUTES))
        ds = client.post("/datasets", files={"file": ("t.csv", raw.encode())}).json()
        body = {
            "dataset_id": ds["dataset_id"],
            "question": "chance over 300?",
            "method": "empirical_threshold",
            "design": json.loads(design(value="time_min").model_dump_json()),
            "params": {"threshold": 300},
        }
        r = client.post("/runs", json=body)
        assert r.status_code == 200, r.text
        assert r.json()["stats"][0]["value"] == pytest.approx(1 / 7)
        child = client.post(f"/runs/{r.json()['id']}/rerun", json={"params": {"threshold": 100}})
        assert child.json()["stats"][0]["value"] == pytest.approx(3 / 7)
        assert client.get(f"/sessions/{ds['session_id']}/integrity").json()[
            "session_test_count"
        ] == 0
