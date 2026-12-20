import pytest

from brain import findings, reader
from brain.grounding import numeric_value
from brain.markdown_numbers import unescape_numbers
from brain.routes import tidy_numbers
from brain.tables import number_of, range_of
from dig.tools import _markdown_text, markdown_tables


@pytest.mark.parametrize("raw,clean,value", [
    (r"2\.715", "2.715", 2.715),
    (r"1\,234\,567\.89", "1,234,567.89", 1234567.89),
    (r"\-0\.5", "-0.5", -0.5),
    (r"\\-3\\.75", "-3.75", -3.75),
])
def test_page_number(raw, clean, value):
    assert number_of(raw) == numeric_value(raw, "") == value
    assert _markdown_text(raw) == clean
    assert float(tidy_numbers([["price"], [raw], [raw]])[1][0]) == value
    assert findings._numbers(raw) == findings._numbers(clean)
    assert reader._numbers(raw) == reader._numbers(clean)
    assert unescape_numbers(clean) == clean


def test_quote_rejects_truncated_and_unsigned_values():
    docs = [dict(title="Rate", url="https://example.org", text=r"Rate: \-2\.715 percent")]
    for token in ["2", "-2", "2.715", "715", "-2.715"]:
        row = reader.Row(value=token, page=0, quote="Rate: -2.715 percent")
        assert bool(reader.verify([row], docs)) == (token == "-2.715")


def test_ranges_and_markdown_cells():
    assert range_of(r"1\.25 to 2\.75") == (1.25, 2.75)
    table = markdown_tables("|year|price|\n|---|---|\n|2023|2\\.71|\n|2024|3\\.19|")[0]
    assert table["rows"][-1][-1] == "3.19"
    assert unescape_numbers(r"x\.y \*note\*") == r"x\.y \*note\*"
