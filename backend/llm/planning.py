import json
from uuid import uuid4

import numpy as np
from pydantic import AliasChoices, Field, JsonValue, PositiveInt, ValidationError

from contract import Design, Model, Sampling, Variable, optional
from llm.client import structured
from registry import METHODS, WelchParams
from registry.catalogue import catalogue, roles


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


def profile(df):
    return {
        "columns": list(df),
        "n": len(df),
        "dtypes": df.dtypes.astype(str).to_dict(),
        "missing": df.isna().sum().to_dict(),
        "samples": {
            name: json.loads(df[name].dropna().head(3).to_json(orient="values"))
            for name in df
        },
    }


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


def make_plan(client, question, df):
    key = uuid4().hex
    plan = structured(
        client,
        Plan,
        "Plan a statistical analysis. Copy plan_id and question. Interpret the question in one sentence. Rank compatible methods from the catalogue starting at 1. Use exact role and column names. Never invent a reference mean or population SD. Ask for clarification where needed. Use an empty params object for defaults.",
        {
            "plan_id": key,
            "question": question,
            "profile": profile(df),
            "catalogue": catalogue(),
        },
    )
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
    if not valid:
        raise InvalidPlan(reasons or ["No candidates proposed"])
    return plan.model_copy(
        update={
            "plan_id": key,
            "question": question,
            "candidates": [valid[i] for i in sorted(valid)],
        }
    )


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
