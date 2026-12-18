from evidence.prices import money_mentions

def test_literal_amounts_and_context():
    quotes=money_mentions("Coffee brewer US$129.95. Delivery $4.99; ₹1,23,456.00; £19.99; €20")
    assert [(q["cents"], q["currency"]) for q in quotes] == [(12995,"USD"),(499,"DOLLAR_UNSPECIFIED"),(12345600,"INR"),(1999,"GBP"),(2000,"EUR")]
    assert "Coffee brewer" in quotes[0]["context"]

def test_never_extract_malformed_partial_or_zero():
    assert money_mentions("$12.3 $0 $100.000 $123,45") == []
    assert len(money_mentions(" ".join("$"+str(i) for i in range(1,40))))==12

def test_shopping_one_use_and_cost_guard(tmp_path, monkeypatch):
    from evidence.monid import MonidClient, MonidError
    import pytest
    monkeypatch.chdir(tmp_path)
    (tmp_path / "var").mkdir()
    marker = tmp_path / "var/allow-paid-shopping-once"
    price = {"type":"PER_CALL","amount":{"value":0.00015,"currency":"USD"}}
    calls=[]
    def request(path, payload):
        calls.append(path)
        if path.endswith("discover"):
            return {"results":[{"provider":"litescrape","endpoint":"/google/shopping","price":price}]}
        if path.endswith("inspect"):
            return {"price":price,"input":{"queryParams":{"properties":{"q":{},"gl":{},"num":{}}}}}
        assert not marker.exists()
        return {"status":"COMPLETED","providerResponse":{"httpStatus":200},"price":price,
                "billing":{"reportedCost":None},"cost":{"value":0.00015,"currency":"USD"},
                "output":{"shopping_results":[{"title":"Moka pot","price":"$24.99","source":"Seller","link":"https://example.com/pot"}]},"runId":"test"}
    c=MonidClient(request=request)
    assert not c.shopping("moka pot","us")["enabled"]
    marker.touch()
    assert c.shopping("moka pot","us")["enabled"]
    data=c.shopping("moka pot","us",True)
    assert data["quotes"][0]["cents"] == 2499
    assert data["receipt"]["reported_cost"]["value"] == .00015
    with pytest.raises(MonidError,match="disarmed"):
        c.shopping("moka pot","us",True)
    assert calls.count("/v1/run")==1
    marker.touch()
    price["amount"]["value"]=1
    with pytest.raises(MonidError,match="ceiling"):
        c.shopping("moka pot","us",True)
    assert marker.exists()
    assert calls.count("/v1/run")==1

def test_primary_product_price_candidates():
    from evidence.prices import product_price_mentions
    text = "Moka pot Price reduced from $54.99 to Price Drop Alert. Free shipping on orders $59+\n## You May Also Like\nOther item $26.99"
    prices = list(product_price_mentions(text))
    assert [p["cents"] for p in prices] == [5499]
    assert prices[0]["historical"] is True
