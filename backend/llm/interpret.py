import re
from bisect import bisect_left
from decimal import Decimal, InvalidOperation

from pydantic import Field

from contract import Model
from llm.client import structured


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


def screen(draft, result, values):
    bad = []
    violations = []

    def clean(text):
        kept = []
        for sentence in BOUNDARY.split(text.strip()):
            unsupported = [
                t for t in NUMBER.findall(sentence) if not matches(t, values)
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


def interpret(client, result, snapshot):
    payload = {"result": result.model_dump(mode="json"), "integrity": snapshot}
    values = sorted(set(numbers(payload)))
    instruction = (
        "Explain the stored result in plain language. Give one or two TLDR sentences, a short technical paragraph and caveats including failed assumptions. "
        "Only quote existing numeric values. Never infer significance without a test p-value. "
        "The server adds the adjusted p-values separately. Do not write adjustment sentences. "
        "Do not describe a blocked run as completed."
    )
    for attempt in range(2):
        draft = structured(client, Explanation, instruction, payload)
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
                + f" Adjusted p-values are {row['bonferroni']:.6g} (Bonferroni) and {row['bh']:.6g} (BH)."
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
