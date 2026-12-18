import re
from bisect import bisect_left
from decimal import Decimal, InvalidOperation

from pydantic import Field

from contract import Model
from llm.client import ProviderError, structured


class Explanation(Model):
    tldr: str = Field(min_length=1)
    technical: str = Field(min_length=1)
    caveats: list[str]


class Interpretation(Model):
    tldr: str
    technical: str
    caveats: list[str]
    warning: bool


NUMBER = re.compile(
    r"[+\-−]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+\-−]?\d+)?(?:\s*%)?"
)
BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n+")
SIGNIFICANCE = re.compile(
    r"\bsignifican(?:ce|t|tly)\b|\breject(?:s|ed|ing)? (?:the )?null\b|\bp(?:[- ]value)?\s*[<≤=>≥]|\bstatistically meaningful\b",
    re.IGNORECASE,
)
ADJUSTED = re.compile(
    r"\b(?:adjusted|corrected)\s+p\b|\b(?:Bonferroni|BH)\b", re.IGNORECASE
)


def numbers(obj):
    if isinstance(obj, dict):
        for value in obj.values():
            yield from numbers(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from numbers(value)
    elif type(obj) in (int, float):
        yield Decimal(str(obj))


def matches(token, values):
    # Use half a displayed unit in the final decimal place. Counts must be exact.
    raw = token.replace("−", "-").replace(",", "").rstrip("%").strip()
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return False
    if abs(value.as_tuple().exponent) > 1000:
        return False
    tolerance = (
        Decimal(0)
        if raw.lstrip("+-").isdigit() and "%" not in token
        else Decimal("0.5").scaleb(value.as_tuple().exponent)
    )
    if "%" in token:
        value /= 100
        tolerance /= 100
    i = bisect_left(values, value)
    return any(abs(x - value) <= tolerance for x in values[max(0, i - 1) : i + 1])


# "p < 0.001" is a bound, not a value: allowed only when the test p is below it.
BELOW_FLOOR = re.compile(r"[<≤]\s*0?\.001\b")


def screen(draft, result, values):
    bad = []
    violations = []
    below_floor = bool(result.test and result.test.p < 0.001)

    def clean(text):
        kept = []
        for sentence in BOUNDARY.split(text.strip()):
            scanned = BELOW_FLOOR.sub(" ", sentence) if below_floor else sentence
            unsupported = [
                t for t in NUMBER.findall(scanned) if not matches(t, values)
            ]
            if unsupported:
                bad.extend(unsupported)
            elif result.test is None and SIGNIFICANCE.search(sentence):
                violations.append("No test p-value. Remove significance statements.")
            elif ADJUSTED.search(sentence):
                # Keep adjustment reporting tied to this hypothesis, even when
                # another hypothesis's adjusted value exists in the snapshot.
                continue
            elif sentence:
                kept.append(sentence)
        return " ".join(kept)

    tldr = clean(draft.tldr)
    technical = clean(draft.technical)
    caveats = [s for text in draft.caveats if (s := clean(text))]
    return tldr, technical, caveats, bad, violations


P_FLOOR = 0.001
INTERPRET_MAX_TOKENS = 700


def display(x):
    """Round a measured value for prose: 2 decimals from 1 up, else 3 significant figures."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return x
    if isinstance(x, int) or x == 0:
        return x
    if abs(x) >= 1:
        return round(x, 2)
    return float(f"{x:.3g}")


def display_p(p):
    if p < P_FLOOR:
        return "< 0.001"
    return round(p, 3) if p >= 0.01 else round(p, 4)


def ci(c):
    return None if c is None else [display(c.lower), display(c.upper), c.level]


def facts(result, snapshot):
    """Only what the text needs, rounded for display. The full Result stays the grounding source."""
    d = result.design
    out = {
        "question": result.question,
        "method": result.method,
        "status": result.status,
        "design": {
            "sampling": d.sampling,
            "unit": d.unit,
            "variables": {v.role: v.name for v in d.variables},
            "groups": {g.label: g.n for g in d.groups or []},
        },
        "params": {
            k: display(p.value)
            for k, p in result.params.items()
            if not isinstance(p.value, str) or len(p.value) < 40
        },
        "stats": [
            {
                k: v
                for k, v in {
                    "name": st.name,
                    "value": display(st.value),
                    "ci": ci(st.ci),
                    "unit": st.unit,
                }.items()
                if v is not None
            }
            for st in result.stats
        ],
        "tests_in_session": snapshot.get("session_test_count"),
    }
    if result.error:
        out["error"] = result.error
    if result.effect:
        e = result.effect
        out["effect"] = {
            "name": e.name,
            "value": display(e.value),
            "ci": ci(e.ci),
            "magnitude": e.magnitude,
        }
    if result.test:
        t = result.test
        out["test"] = {
            "statistic": display(t.statistic),
            "df": display(t.df),
            "p": display_p(t.p),
            "alternative": t.alternative,
            "null_hypothesis": t.null_hypothesis,
        }
    if result.assumptions:
        out["assumptions"] = {a.check: a.passed for a in result.assumptions}
    if result.data_issues:
        out["rows"] = {
            "used": result.data_issues.n_used,
            "dropped": result.data_issues.n_dropped,
        }
    return out


def grounded_values(result, snapshot, payload):
    values = set(numbers(result.model_dump(mode="json")))
    values |= set(numbers(snapshot))
    # Rounded display forms are derived from the Result, so they count too.
    values |= set(numbers(payload))
    # Prose often moves a sign into words ("6.54 points lower"); magnitudes stay grounded.
    values |= {abs(v) for v in values}
    return sorted(values)


def fmt_p(p):
    shown = display_p(p)
    return shown if isinstance(shown, str) else f"{shown:g}"


def interpret(client, result, snapshot):
    payload = {"result": facts(result, snapshot)}
    values = grounded_values(result, snapshot, payload)
    instruction = (
        "Explain this statistical result in plain language. "
        "tldr: one or two short sentences. technical: at most three sentences. caveats: at most three short items. "
        "Numbers are already rounded: quote them exactly as given, and write p as given (e.g. p < 0.001). Never compute or invent numbers. "
        "Never claim significance without a test p. Do not mention adjusted p-values. Do not describe a blocked run as completed."
    )
    for attempt in range(2):
        try:
            draft = structured(
                client, Explanation, instruction, payload, INTERPRET_MAX_TOKENS
            )
        except ProviderError:
            if not attempt:
                raise
            # Keep the screened first draft; unsupported sentences are already removed.
            break
        tldr, technical, caveats, bad, violations = screen(draft, result, values)
        if not bad and not violations:
            break
        if not attempt:
            payload = {
                **payload,
                "previous": draft.model_dump(),
                "ungrounded_numbers": bad,
                "violations": violations,
                "request": "Rewrite without unsupported claims or numbers.",
            }

    tldr = " ".join(BOUNDARY.split(tldr)[:2])
    if result.test:
        row = next(
            (
                r
                for r in snapshot["tests"]
                if r["hypothesis_id"] == result.test.hypothesis_id
            ),
            None,
        )
        if row:
            technical = (
                technical
                + f" Adjusted p-values are {fmt_p(row['bonferroni'])} (Bonferroni) and {fmt_p(row['bh'])} (BH)."
            ).strip()
    for assumption in result.assumptions:
        if assumption.passed is False:
            caveats.append(
                f"Failed assumption — {assumption.check}. {assumption.consequence}"
            )
    if result.data_issues:
        caveats.extend(result.data_issues.warnings)
    return Interpretation(
        tldr=tldr,
        technical=technical,
        caveats=list(dict.fromkeys(caveats)),
        warning=bool(bad or violations),
    )
