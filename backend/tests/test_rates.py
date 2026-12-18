import unittest
from evidence.comparison import compare_rates


class Rates(unittest.TestCase):
    def setUp(self):
        self.table = {"simple": True, "rows": [
            ["Player", "1995", "1996", "1997", "Combined"],
            ["Jeter", "12/48", "183/582", "190/654", "385/1284"],
            ["Justice", "104/411", "45/140", "163/495", "312/1046"]]}

    def test_reversal(self):
        r = compare_rates(self.table)
        self.assertEqual(r["pooled"], [385/1284, 312/1046])
        self.assertLess(r["equal"][0], r["equal"][1])
        self.assertTrue(0 < r["crossing"] < 1)

    def test_no_reversal(self):
        self.table["rows"][1] = ["A", "1/1", "2/2", "3/3", "6/6"]
        self.assertIsNone(compare_rates(self.table)["crossing"])

    def test_invalid(self):
        for value in ["12/0", "49/48", "12/47", "missing"]:
            self.table["rows"][1][1] = value
            with self.assertRaises(ValueError):
                compare_rates(self.table)

class SegmentRates(unittest.TestCase):
    def setUp(self):
        self.rows = [
            ["City","AA - on time","AA - late","AW - on time","AW - late"],
            ["Los Angeles","497","62","694","117"],
            ["Phoenix","221","12","4840","415"],
            ["San Diego","212","20","383","65"],
            ["San Francisco","503","102","320","129"],
            ["Seattle","1841","305","201","61"],
            ["Total","3274","501","6438","787"] ]
    def test_historical_airlines(self):
        c=compare_rates({"simple":True,"rows":self.rows})
        self.assertEqual(c["metric"],"On-time arrival rate")
        self.assertEqual(c["segment_label"],"City")
        self.assertEqual(c["pooled"],[3274/3775,6438/7225])
        self.assertGreater(c["equal"][0],c["equal"][1])
        self.assertTrue(0<c["crossing"]<1)
    def test_refuse_inconsistent_total(self):
        self.rows[-1][1]="3275"
        with self.assertRaises(ValueError):
            compare_rates({"simple":True,"rows":self.rows})
    def test_refuse_ambiguous_headers(self):
        self.rows[0][2]="AA - maybe"
        with self.assertRaises(ValueError):
            compare_rates({"simple":True,"rows":self.rows})
