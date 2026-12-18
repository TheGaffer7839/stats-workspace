import json
import re
from uuid import uuid4

import numpy as np
from pydantic import AliasChoices, Field, JsonValue, PositiveInt, ValidationError

from contract import Design, Model, Sampling, Variable, optional
from llm.client import structured
from registry import METHODS, WelchParams
from registry.catalogue import catalogue, roles
from textdata.units import threshold_from_question


class PlanRequest(Model):
    session_id: str
    dataset_id: str
    question: str = Field(min_length=1)


class Candidate(Model):
    method: str
    why: str
    column_roles: dict[str, str]
    params: dict[str, JsonValue]
    rank: PositiveInt


class Proposal(Model):
    sampling: Sampling
    unit: str | None = optional()
    reasoning: str


class Clarification(Model):
    id: str
    text: str
    options: list[str] | None = optional()


class Plan(Model):
    plan_id: str
    question: str
    interpretation: str
    candidates: list[Candidate]
    proposed_design: Proposal
    clarifying_questions: list[Clarification]
    assumptions_to_state: list[str]


class Overrides(Model):
    sampling: Sampling | None = optional()
    unit: str | None = optional()
    unit_id: str | None = optional()
    details: dict[str, JsonValue] | None = optional()


class Confirmation(Model):
    candidate_rank: PositiveInt
    design: Overrides = Field(
        default_factory=Overrides,
        validation_alias=AliasChoices("design", "design_overrides"),
    )
    answers: dict[str, JsonValue] = Field(default_factory=dict)
    # Optional user edit of the candidate's role-to-column mapping.
    column_roles: dict[str, str] | None = optional()


def profile(df, units=None):
    return {
        "units": units or {},
        "columns": list(df),
        "n": len(df),
        "dtypes": df.dtypes.astype(str).to_dict(),
        "missing": df.isna().sum().to_dict(),
        "samples": {
            name: json.loads(df[name].dropna().head(3).to_json(orient="values"))
            for name in df
        },
    }


PLAN_MAX_TOKENS = 1000


def column_kinds(df):
    """Which role kinds each column can fill, using the same rules as validate_candidate."""
    kinds = {}
    for name in df:
        x = df[name].dropna()
        if x.empty:
            continue
        numeric = x.dtype.kind in "iuf" and bool(np.isfinite(x).all())
        k = set()
        if numeric:
            k.add("numeric")
            if set(x) <= {0, 1}:
                k.add("binary")
        if not numeric or x.nunique() <= 2 or not x.is_unique:
            k.add("categorical")
        kinds[name] = k
    return kinds


def feasible(required, kinds):
    # Fill the most constrained roles first with distinct columns.
    order = {"binary": 0, "numeric": 1, "categorical": 2}
    used = set()
    for kind in sorted(required.values(), key=order.get):
        options = [c for c, k in kinds.items() if kind in k and c not in used]
        # Prefer the least flexible column so flexible ones stay free.
        pick = min(options, key=lambda c: len(kinds[c]), default=None)
        if pick is None:
            return False
        used.add(pick)
    return True


def compact_catalogue(df):
    """Short catalogue of methods whose roles the dataset's columns can fill."""
    kinds = column_kinds(df)
    items = []
    for m in catalogue():
        if not feasible(m["required_roles"], kinds):
            continue
        required = {
            k: p["type"]
            for k, p in m["params_schema"].items()
            if p["required"] and p["default"] is None
        }
        about = (m["description"] or "").strip().split("\n")[0].split(". ")[0]
        item = {
            "id": m["id"],
            "roles": m["required_roles"],
            "designs": m["compatible_designs"],
            "about": about[:110],
        }
        if required:
            item["required_params"] = required
        items.append(item)
    return items


def validate_candidate(candidate, sampling, df):
    method = METHODS.get(candidate.method)
    if method is None:
        raise ValueError("unknown method")
    if sampling not in method.compatible_designs:
        raise ValueError(f"incompatible sampling {sampling}")
    expected = roles(method)
    columns = candidate.column_roles
    if columns.keys() != expected.keys() or len(set(columns.values())) != len(columns):
        raise ValueError(f"expected distinct columns for {list(expected)}")
    for role, kind in expected.items():
        name = columns[role]
        if name not in df:
            raise ValueError(f"unknown column {name}")
        x = df[name].dropna()
        numeric = x.dtype.kind in "iuf"
        if x.empty:
            raise ValueError(f"no observed values in {name}")
        if kind == "categorical":
            # CSV numeric category codes are allowed when levels repeat or are binary.
            if numeric and x.nunique() > 2 and x.is_unique:
                raise ValueError(f"{name} needs categorical levels")
        elif (
            not numeric
            or not np.isfinite(x).all()
            or (kind == "binary" and set(x) != {0, 1})
        ):
            raise ValueError(f"{name} must be {kind}")
    try:
        config = method.params_schema.model_validate(candidate.params)
    except ValidationError as exc:
        raise ValueError(
            "; ".join(f"{e['loc']}: {e['msg']}" for e in exc.errors())
        ) from None
    if isinstance(config, WelchParams):
        labels = set(df[list(columns.values())].dropna()[columns["group"]].astype(str))
        if len(labels) != 2 or (
            (config.group_a, config.group_b) != (None, None)
            and {config.group_a, config.group_b} != labels
        ):
            raise ValueError("expected two matching group labels")


PLAN_INSTRUCTION = (
    "Plan a statistical analysis. Copy plan_id and question. interpretation: one sentence. "
    "Rank at most 3 catalogue methods that fit, starting at 1; each why at most 20 words. "
    "Map every role of a method to an exact column name. "
    "sampling must be one of each method's designs; reasoning: one sentence. "
    "At most 2 clarifying questions, only if needed; at most 3 short assumptions. "
    "Never invent a reference mean or population SD. params must be {} unless the method lists required_params; then give only those. "
    "For questions about chance, how likely, odds or probability, rank empirical_threshold, distribution_tail and, "
    "when the question names a group or condition (such as a weekday), conditional_probability with condition_value. "
    "Their params are threshold (a number in the column unit from profile.units) and direction ('above' or 'below')."
)

PROBABILITY = re.compile(
    r"\b(chance|chances|probab\w*|how likely|likelihood|odds|risk of)\b", re.IGNORECASE
)
PROBABILITY_METHODS = ("empirical_threshold", "conditional_probability", "distribution_tail")


def check_plan(plan, df):
    valid = {}
    reasons = []
    for candidate in plan.candidates:
        try:
            validate_candidate(candidate, plan.proposed_design.sampling, df)
            if candidate.rank in valid:
                raise ValueError("duplicate rank")
            valid[candidate.rank] = candidate
        except ValueError as exc:
            reasons.append(f"Rank {candidate.rank} ({candidate.method}): {exc}")
    return valid, reasons


def make_plan(client, question, df, units=None):
    key = uuid4().hex
    payload = {
        "plan_id": key,
        "question": question,
        "profile": profile(df, units),
        "catalogue": compact_catalogue(df),
    }
    for attempt in range(2):
        plan = structured(client, Plan, PLAN_INSTRUCTION, payload, PLAN_MAX_TOKENS)
        valid, reasons = check_plan(plan, df)
        if valid:
            break
        # One retry with the server's reasons. Validation is unchanged.
        payload = {
            **payload,
            "rejected": reasons or ["No candidates proposed"],
            "request": "Every candidate was rejected. Propose valid candidates.",
        }
    plan = plan.model_copy(update={"plan_id": key, "question": question})
    if PROBABILITY.search(question):
        valid = probability_hints(plan, valid, df, units or {})
    if not valid:
        raise InvalidPlan(reasons or ["No candidates proposed"])
    return plan.model_copy(
        update={"candidates": [valid[i] for i in sorted(valid)]}
    )


def mentioned_level(question, df, kinds):
    """A categorical level named in the question, e.g. 'Saturday' in a day column."""
    q = question.lower()
    for name, k in kinds.items():
        if "numeric" in k:
            continue
        for level in df[name].dropna().astype(str).str.strip().unique():
            if len(level) > 1 and re.search(rf"\b{re.escape(level.lower())}\b", q):
                return name, level
    return None


def probability_hints(plan, valid, df, units):
    """Make sure probability questions get the probability methods.

    The model may skip them or misread the threshold, so Python reads the
    threshold from the question and raises a clarifying question when the
    question names a small subgroup. Every added candidate is validated like a
    model candidate.
    """
    kinds = column_kinds(df)
    llm = [c for c in valid.values() if c.method in PROBABILITY_METHODS]
    numeric = [c for c, k in kinds.items() if "numeric" in k and "binary" not in k]
    if llm:
        column = llm[0].column_roles.get("value")
    elif len(units) == 1:
        column = next(iter(units))
    elif len(numeric) == 1:
        column = numeric[0]
    else:
        column = None
    if column not in df:
        plan.clarifying_questions.append(Clarification(
            id="probability_column", text="Which column should the probability be about?",
            options=numeric[:6] or None))
        return valid
    found = threshold_from_question(plan.question, units.get(column))
    params = None
    if found:
        value, direction, phrase = found
        params = {"threshold": value, "direction": direction}
        unit = units.get(column)
        plan.assumptions_to_state.append(
            f"Threshold read from the question: '{phrase}' = {value:g}"
            + (f" {unit}" if unit else "") + f" in {column}."
        )
    elif llm and isinstance(llm[0].params.get("threshold"), (int, float)):
        params = {"threshold": llm[0].params["threshold"],
                  "direction": llm[0].params.get("direction", "above")}
    if params is None:
        plan.clarifying_questions.append(Clarification(
            id="probability_threshold",
            text=f"What threshold for {column}" + (f" (in {units[column]})" if column in units else "") + "?"))
        return valid
    level = mentioned_level(plan.question, df, kinds)
    if level:
        cond, value = level
        n = int((df[cond].astype(str).str.strip() == value).sum())
        plan.clarifying_questions.append(Clarification(
            id="condition_scope",
            text=f"Use only rows where {cond} is {value} (n={n}) or all {len(df)} rows?"
            + (" With so few rows the conditional estimate is very uncertain." if n < 5 else ""),
            options=[f"only {value}", "all rows"],
        ))
    wanted = [("empirical_threshold", {"value": column}, {})]
    if level:
        wanted.append(("conditional_probability", {"value": column, "condition": level[0]},
                       {"condition_value": level[1]}))
    wanted.append(("distribution_tail", {"value": column}, {}))
    out = dict(valid)
    for rank, c in list(out.items()):
        if c.method in PROBABILITY_METHODS:
            extra = {}
            if (
                c.method == "conditional_probability"
                and level
                and c.column_roles.get("condition") == level[0]
                and not c.params.get("condition_value")
            ):
                extra = {"condition_value": level[1]}  # the level the question names
            fixed = c.model_copy(update={"params": {**c.params, **params, **extra}})
            try:
                validate_candidate(fixed, plan.proposed_design.sampling, df)
                out[rank] = fixed
            except ValueError:
                del out[rank]
    present = {c.method for c in out.values()}
    sampling = plan.proposed_design.sampling
    for method, columns, extra in wanted:
        if method in present:
            continue
        candidate = Candidate(
            method=method, column_roles=columns, params={**params, **extra},
            rank=max(out, default=0) + 1,
            why="Added for a probability question: " + {
                "empirical_threshold": "observed share with a Wilson interval.",
                "conditional_probability": f"the share within {level[1] if level else 'a group'}.",
                "distribution_tail": "model-based tail probability and how much it depends on the model.",
            }[method],
        )
        try:
            validate_candidate(candidate, sampling, df)
        except ValueError:
            continue
        out[candidate.rank] = candidate
    return out


class InvalidPlan(ValueError):
    pass


def confirm(plan, body, df=None):
    choice = next((c for c in plan.candidates if c.rank == body.candidate_rank), None)
    if choice is None:
        raise ValueError("Unknown candidate rank")
    fields = (
        plan.proposed_design.model_dump(exclude={"reasoning"})
        | body.design.model_dump()
    )
    if fields["sampling"] not in METHODS[choice.method].compatible_designs:
        raise ValueError("Incompatible design override")
    if body.column_roles is not None and body.column_roles != choice.column_roles:
        # Group labels belong to the old grouping column, so let defaults apply.
        params = {
            k: v for k, v in choice.params.items() if k not in ("group_a", "group_b")
        }
        choice = choice.model_copy(
            update={"column_roles": body.column_roles, "params": params}
        )
        validate_candidate(choice, fields["sampling"], df)
    questions = {q.id: q for q in plan.clarifying_questions}
    for key, value in body.answers.items():
        if key not in questions or (
            questions[key].options and value not in questions[key].options
        ):
            raise ValueError(f"Invalid clarification answer for {key}")
    fields["details"] = {
        **fields.get("details", {}),
        "plan_id": plan.plan_id,
        "candidate_rank": choice.rank,
        "answers": body.answers,
    }
    design = Design(
        **fields,
        confirmed=True,
        variables=[Variable(role=k, name=v) for k, v in choice.column_roles.items()],
    )
    return choice, design
