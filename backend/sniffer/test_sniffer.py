"""Run with DIG_PATH set:  python backend/sniffer/test_sniffer.py"""
import os
import sys

sys.path[:0] = [os.path.dirname(__file__), os.environ["DIG_PATH"]]
import sniffer  # noqa: E402

rent = {"place": "United States", "unit": "%", "points": [{"label": "2022", "value": "8.3%"}, {"label": "2025", "value": "2.9%"}]}
ok, why = sniffer.figures(rent, {"a": "2022", "b": "2025", "move": "down", "question": "Did rent rises slow after 2022?"})
assert ok and ok["change"] == "down 5.4 points", (ok, why)
assert sniffer.figures(rent, {"a": "2022", "b": "2025", "move": "down", "question": "Did rent rises slow in the UK?"})[0] is None
assert sniffer.figures(rent, {"a": "2022", "b": "2025", "move": "down", "question": "Did US rent rises slow?"})[0]
assert sniffer.figures(rent, {"a": "2022", "b": "2025", "move": "up", "question": "Did rent rises speed up?"})[0] is None
assert sniffer.figures(rent, {"a": "2022", "b": "2030", "move": "down", "question": "x"})[0] is None
assert "united states" not in sniffer.places_in("Do they tell us the truth?")
crowd = {"place": "Europe", "unit": "index", "points": [{"label": "1997", "value": "88,2"}, {"label": "2026", "value": "120,2"}]}
assert sniffer.figures(crowd, {"a": "1997", "b": "2026", "move": "up", "question": "Did crowds shrink?"})[0]["change"] == "up 36%"
homes = {"place": "England", "unit": "homes", "points": [{"label": "2012/13", "value": "26,101"}, {"label": "2024/25", "value": "43,058"}]}
assert sniffer.figures(homes, {"a": "2012/13", "b": "2024/25", "move": "flat", "question": "x"})[0] is None
cities = {"place": "many", "unit": "", "points": [{"label": "Germany", "value": "3.0"}, {"label": "United Kingdom", "value": "2.2"}]}
assert sniffer.figures(cities, {"a": "Germany", "b": "United Kingdom", "move": "down", "question": "Does the UK build less than Germany?"})[0]["change"] == "27% lower"
print("PASS figures are worked out in code; wrong directions and wrong countries are refused")
