"""Evidence-backed derived measures and scoped lookups."""

import re
from brain.timing import TracedPool as ThreadPoolExecutor, timed
from decimal import Decimal, DecimalException

import pandas as pd

from contract import Model
from llm.client import ProviderError, structured
from sources import SourceFetchError, fetch_entry
from sources.names import mentions
from sources.public_data import INDICATORS

from .decision import calculate, offers


class Indicators(Model):
    codes: list[str]


def scoped(frame, question, item):
    if "iso3" not in frame or "country" not in frame:
        return frame
    names = mentions(
        question, frame.country, "country", dict(zip(frame.iso3, frame.country))
    )
    if (
        names is None
        or (not names and any(e.named and e.kind == "country" for e in item.entities))
        or (not names and item.comparison in ("lookup", "versus"))
        or (item.comparison == "versus" and len(names) < 2)
    ):
        return frame.iloc[:0]
    if names:
        return frame[frame.country.isin(names)]
    return frame


def combine(plan, question, parts):
    """Combine matched observations only. Never fill a missing component with zero."""
    values = [part["value"] for part in parts]
    try:
        # A zero component is a failed lookup, not an observation: no estimate on it.
        if any(float(v) == 0 for v in values):
            return None
        # The same observation returned for two different components (e.g. two years) is one
        # lookup answering twice, not a change of zero.
        if len(values) > 1 and len({float(v) for v in values}) == 1:
            return None
    except (TypeError, ValueError):
        return None
    periods = {part["period"] for part in parts if part.get("period")}
    if len(periods) > 1 or len(parts) != len(plan.parts) or not plan.steps:
        return None
    refs = {token.strip("{}") for step in plan.steps for token in (step.a, step.b)}
    if not all(f"p{i + 1}" in refs for i in range(len(parts))):
        return None
    try:
        line, table = calculate(plan, question, values)
    except (ValueError, DecimalException):
        return None
    table["rows"] = [
        [f"p{i + 1}", part["label"], part.get("period", ""), str(part["value"])]
        for i, part in enumerate(parts)
    ] + table["rows"]
    return {
        "status": "answered",
        "line": "Estimate — " + line,
        "kind": "estimate",
        "table": table,
        "source": {"name": "Combined published observations"},
        "references": [part["source"] for part in parts],
        "offers": offers(plan),
        "caveats": [
            plan.assumption
            or "The inputs are assumed to cover the same population and period. This is a calculation, not a directly reported total."
        ],
    }


@timed("derived")
def derived(plan, question, item, client, http, lookup):
    if plan.crossover or plan.prices or len(plan.parts) < 2:
        return None
    try:
        choice = structured(
            client,
            Indicators,
            "Map each part to an exact registered World Bank indicator in order, matching units, geography and period. If any does not fit, return an empty codes list.",
            {"questions": plan.parts, "indicators": INDICATORS},
            180,
        )
        if len(choice.codes) == len(plan.parts) and all(
            c in INDICATORS for c in choice.codes
        ):
            years = set(re.findall(r"\b(?:19|20)\d\d\b", question))
            if len(years) > 1:
                return None
            year = int(next(iter(years), 0))

            def one(code):
                data = fetch_entry(
                    "world-bank", {"indicator": code, "year": year}, http
                )
                df = pd.DataFrame(data.rows, columns=data.columns)
                rows = scoped(df, question, item)
                return rows.set_index(["iso3", "year"]), data.meta["url"]

            with ThreadPoolExecutor(3) as pool:
                tables = list(pool.map(one, choice.codes))
            common = tables[0][0].index
            for frame, _ in tables[1:]:
                common = common.intersection(frame.index)
            if len(common) != 1 and item.comparison != "rank":
                return None
            answers = []
            for key in common:
                parts = []
                for (frame, url), code in zip(tables, choice.codes):
                    row = frame.loc[key]
                    parts.append(
                        {
                            "value": row["value"],
                            "period": str(key[1]),
                            "label": f"{row.country} · {row.indicator} ({row.unit})",
                            "source": {"name": f"World Bank · {code}", "url": url},
                        }
                    )
                answer = validate_measure(
                    plan,
                    question,
                    parts,
                    choice.codes,
                    row.country,
                    key[1],
                )
                if answer:
                    answers.append(
                        (float(answer["table"]["rows"][-1][-1]), row.country, answer)
                    )
            if answers:
                answers.sort(key=lambda x: x[0], reverse=item.direction != "lowest")
                _, name, answer = answers[0]
                if len(answers) > 1:
                    answer["line"] = f"{name} — " + answer["line"]
                    answer["caveats"].append(
                        f"Ranked only the {len(answers)} countries with complete inputs."
                    )
                return answer
        if item.comparison not in ("rank", "versus"):
            with ThreadPoolExecutor(3) as pool:
                parts = list(pool.map(lookup, plan.parts))
            if all(parts):
                return combine(plan, question, parts)
    except (ProviderError, SourceFetchError, LookupError, ValueError):
        return None


class Search:
    """Preserve evidence receipts, interleave different search formulations."""

    def __init__(self, discovery, item):
        self.discovery = discovery
        self.monid = discovery.monid
        self.item = item

    def search(self, query, **kwargs):
        item = self.item
        focused = " ".join(
            [e.name for e in item.entities if e.named]
            + [item.measure, item.time.chosen]
        )
        variants = list(
            dict.fromkeys(
                q.strip()
                for q in [query, focused, item.topic or item.restatement]
                if q.strip()
            )
        )

        def run(q):
            try:
                return self.discovery.search(q, **kwargs)
            except (RuntimeError, ValueError, TimeoutError, OSError):
                return {}

        with ThreadPoolExecutor(3) as pool:
            replies = list(pool.map(run, variants))
        found = [r for r in replies if r.get("sources")]
        if not found:
            return {"status": "none"}
        urls = {}
        for i in range(3):
            for reply in found:
                if i < len(reply["sources"]):
                    s = reply["sources"][i]
                    urls.setdefault(s["url"], s)
        return {
            **found[0],
            "sources": list(urls.values()),
            "receipts": [r["receipt"] for r in found],
        }


@timed("retry_parts")
def retry_parts(question, client, plan):
    from .decision import PROMPT, Decision

    try:
        alternative = structured(
            client,
            Decision,
            PROMPT
            + " No exact observation was usable. Replan as external. Break the target into independently obtainable measurements and steps when possible. If impossible supply a simpler proxy question.",
            {"question": question, "previous_parts": plan.parts},
            1000,
        )
        if alternative.path == "external":
            return alternative
    except ProviderError:
        pass
    return plan


def validate_measure(plan, question, parts, codes, name, year):
    # Unit-based identity. Combine a base count and a compatible rate, never
    # describe the unscaled product of a percentage and its denominator.
    from .decision import Step

    units = [INDICATORS[c][1] for c in codes]
    if len(parts) == 2 and "people" in units:
        index = units.index("people")
        rate = 1 - index
        label = INDICATORS[codes[rate]][0]
        if units[rate] == "% of total population" or units[rate] == "% of population":
            op, unit = "percent_of", "people"
        elif label.endswith("per person") or label.lower().endswith("per capita"):
            op, unit = "multiply", units[rate]
        else:
            return combine(plan, question, parts)
        step = Step(op=op, a=f"p{index + 1}", b=f"p{rate + 1}", label="Estimated total")
        clean = plan.model_copy(update={"steps": [step], "answer": "{s1}"})
        answer = combine(clean, question, parts)
        if answer:
            raw = Decimal(answer["table"]["rows"][-1][-1])
            description = label.removesuffix(" per person").removesuffix(" per capita")
            answer["line"] = (
                f"Estimate for {name} ({year}) — {description}: {raw:,.0f} {unit}."
            )
        return answer
    return combine(plan, question, parts)
