from pathlib import Path

from kit.loader import load, parse_amount, parse_date, propose_mapping

EXPORT = Path(__file__).resolve().parent.parent / "data" / "prospect_export"


def test_parsers():
    assert parse_amount("($1,200.50)") == -1200.5 and parse_amount("$9,400.00") == 9400.0 and parse_amount("n/a") is None
    assert parse_date("09/15/2025") == "2025-09-15" and parse_date("15-Sep-2025") == "2025-09-15" and parse_date("2025-13-40") is None


def test_mapping_fuzzy_and_unmapped():
    m = propose_mapping("customers", ["Cust No", "Anticipated Mthly Volume", "Full Name"])
    assert m["expected_monthly_volume_usd"]["column"] == "Anticipated Mthly Volume" and m["expected_monthly_volume_usd"]["confidence"] < 1
    assert propose_mapping("transactions", ["Value Dt"])["date"]["column"] is None


def test_first_pass_blocks_then_one_edit_loads(tmp_path):
    first = load(EXPORT, tmp_path / "a")
    assert "transactions.date" in first["missing_required_fields"] and first["alerts_ready"] == []
    fixed = load(EXPORT, tmp_path / "b", EXPORT / "mapping_fix.yml")
    issues = " | ".join(i["issue"] for i in fixed["issues"])
    assert len(fixed["alerts_ready"]) == 13 and len(fixed["alerts_blocked"]) == 2
    for planted in ["duplicate alert id", "could not be read", "not in the customer file", "no expected monthly volume", "not in the transaction file"]:
        assert planted in issues
