from copy import deepcopy
import pytest
from company_pipeline.transform import amount, date_string, clean_record, clean_records


@pytest.mark.parametrize("value,expected", [
    ("₹ 10,00,000.00", 1000000), ("Rs. 0", 0), ("INR 1.25 crore", 12500000),
    ("2 lakh", 200000), ("100.25", 100.25), ("1 million", 1000000),
])
def test_amount(value, expected):
    assert amount(value) == expected


@pytest.mark.parametrize("value", ["unknown", "-1", "NaN", "Infinity", "10 USD", "9" * 40])
def test_bad_amount(value):
    with pytest.raises(ValueError):
        amount(value)


@pytest.mark.parametrize("value", ["2015-08-19", "19/08/2015", "19 August 2015", "19 Aug, 2015"])
def test_dates(value):
    assert date_string(value) == "2015-08-19"


def test_invalid_date():
    with pytest.raises(ValueError):
        date_string("31/02/2020")


def test_clean_preserves_raw_and_leading_zero(raw):
    original = deepcopy(raw)
    record = clean_record(raw)
    assert record["cin"] == "U12345KA2015PTC012345"
    assert record["company_name"] == "Synthetic Test Company"
    assert record["registration_number"] == "012345"
    assert record["authorized_capital"] == 1000000
    assert raw == original


def test_duplicates_rejections_and_newest_wins(raw):
    newer = deepcopy(raw)
    newer["scraped_at"] = "2026-12-16T00:00:00+00:00"
    newer["fields"][2]["value"] = "Dormant"
    invalid = deepcopy(raw)
    invalid["fields"][0]["value"] = "BAD-CIN"
    records, report = clean_records([newer, raw, invalid])
    assert len(records) == 1
    assert records[0]["company_status"] == "Dormant"
    assert report["duplicates_removed"] == 1
    assert len(report["rejected"]) == 1


def test_optional_bad_amount_is_reported(raw):
    raw["fields"][-1]["value"] = "undisclosed"
    record = clean_record(raw)
    assert "paid_up_capital" not in record
    assert record["quality_warnings"]


def test_missing_mandatory_rejected(raw):
    raw["fields"] = raw["fields"][1:]
    with pytest.raises(ValueError, match="Missing mandatory"):
        clean_record(raw)
