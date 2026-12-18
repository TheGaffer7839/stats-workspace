"""Audit must compare source observations, never merely a successful HTTP status."""
import pytest

from scripts.audit_world_bank import audit, observations


def row(code, value, year="2024"):
    return {"countryiso3code": code, "country": {"value": code}, "value": value,
            "date": year, "indicator": {"id": "SP.POP.TOTL"}}


def mock_http(other=20):
    def get(url):
        if "/indicator/" not in url:
            return 200, [{"pages": 1}, [
                {"id": c, "region": {"id": "EU", "value": "Europe"},
                 "incomeLevel": {"value": "High"}} for c in ("PRT", "GRC")]]
        info = {"pages": 1, "lastupdated": "2026-01-01"}
        if "/all/" in url:
            return 200, [info, [row("PRT", 30), row("GRC", 20), row("PRT", 999, "2023")]]
        return 200, [info, [row("PRT", 30)] if "/PRT/" in url else [row("GRC", other)]]
    return get


def test_matching_values(capsys):
    assert audit(mock_http())
    assert "GRC: bulk=20 adapter=20 direct=20 | MATCH" in capsys.readouterr().out


def test_mismatch_is_failure(capsys):
    assert not audit(mock_http(25))
    assert "GRC: bulk=20 adapter=20 direct=25 | MISMATCH" in capsys.readouterr().out


def test_duplicate_is_not_silently_selected():
    with pytest.raises(ValueError, match="Duplicate observation"):
        observations([{}, [row("PRT", 30), row("PRT", 31)]])
