from evidence.plans import compare_plans
from evidence.tables import parse_tables

def test_extract_explicit_terms_only():
    html = """<table><tr><th>Country</th><th>1-Month (Individual)</th><th>3-Month (Individual)</th><th>12-Month (Individual)</th><th>12-Month (Family)</th></tr>
    <tr><td>United States</td><td>$3.99 USD</td><td>$7.99 USD</td><td>$19.99 USD</td><td>$34.99 USD</td></tr>
    <tr><td>Canada</td><td colspan="4">See regional pricing</td></tr></table>"""
    result = compare_plans(parse_tables(html)[0])
    assert len(result) == 1
    assert result[0]["region"] == "United States"
    assert [(p["months"], p["cents"]) for p in result[0]["plans"]] == [(1,399),(3,799),(12,1999)]

def test_reject_ambiguous_currency_or_tier():
    rows = [["Country","1-Month (Individual)","12-Month (Family)"],["US","$4.00 USD","$20.00 USD"]]
    assert compare_plans({"rows": rows}) == []
    rows[0][2] = "12-Month (Individual)"
    rows[1][2] = "$20.00"
    assert compare_plans({"rows": rows}) == []

def test_reject_merged_price_row():
    rows = [["Country","1-Month (Individual)","12-Month (Individual)"],["US","$4.00 USD","$20.00 USD"]]
    assert compare_plans({"rows":rows, "complex_rows":[1]}) == []

def test_row_oriented_us_prices():
    rows = [["Plan", "Term", "U.S. price"], ["Individual", "1 month", "$3.99"],
            ["Individual", "3 months", "$7.99"], ["Individual", "12 months", "$19.99"],
            ["Family", "12 months", "$34.99"]]
    result = compare_plans({"rows": rows})
    assert len(result) == 1 and result[0]["region"] == "United States"
    assert [(p["months"], p["cents"]) for p in result[0]["plans"]] == [(1,399),(3,799),(12,1999)]
    rows[0][2] = "Price"
    assert compare_plans({"rows": rows}) == []

def test_duplicate_or_ambiguous_row_tier_rejected():
    rows = [["Plan", "Term", "US price"], ["Individual", "1 month", "$3.99"],
            ["Individual", "12 months", "$19.99"], ["Individual", "12 months", "$29.99"]]
    assert compare_plans({"rows": rows}) == []
    rows[-1] = ["Individual", "1 week", "$1.99"]
    assert compare_plans({"rows": rows}) == []
