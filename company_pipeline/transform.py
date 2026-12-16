"""Pure transformations. No network or database dependency."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re

CIN_PATTERN = r"[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}"
CIN_RE = re.compile(rf"^{CIN_PATTERN}$")


def text(value: str) -> str:
    return " ".join(str(value).split())


def label_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


ALIASES = {
    "cin": "cin", "corporateidentificationnumber": "cin",
    "corporateidentificationnumbercin": "cin", "name": "company_name",
    "companyname": "company_name", "companystatus": "company_status",
    "roc": "roc", "roccode": "roc", "registrarofcompanies": "roc",
    "registrationnumber": "registration_number", "companycategory": "company_category",
    "companysubcategory": "company_sub_category", "classofcompany": "class_of_company",
    "dateofincorporation": "date_of_incorporation", "incorporationdate": "date_of_incorporation",
    "authorizedcapital": "authorized_capital", "authorisedcapital": "authorized_capital",
    "authorisedsharecapital": "authorized_capital", "authorizedsharecapital": "authorized_capital",
    "paidupcapital": "paid_up_capital", "paidupsharecapital": "paid_up_capital",
}
MANDATORY = ("cin", "company_name", "company_status", "date_of_incorporation")
EMPTY = {"", "-", "--", "n/a", "na", "not available", "null", "none"}


def date_string(value: str) -> str:
    value = text(value)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
                "%d %B %Y", "%d %b %Y", "%d %B, %Y", "%d %b, %Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unrecognized incorporation date: {value!r}")


def amount(value: str) -> int | float:
    value = text(value).lower()
    value = re.sub(r"^(?:inr|rs\.?|₹)\s*", "", value)
    multiplier = Decimal(1)
    match = re.search(r"\s*(crores?|lakhs?|million|billion)$", value)
    if match:
        unit = match.group(1)
        multiplier = Decimal(10000000 if unit.startswith("crore") else
                             100000 if unit.startswith("lakh") else
                             1000000 if unit == "million" else 1000000000)
        value = value[:match.start()]
    value = value.replace(",", "").replace(" ", "")
    if not re.fullmatch(r"\d+(?:\.\d+)?", value):
        raise ValueError(f"Invalid capital amount: {value!r}")
    try:
        result = Decimal(value) * multiplier
    except InvalidOperation as exc:
        raise ValueError("Invalid capital amount") from exc
    # MongoDB's integer representation is signed int64. Reject absurd/untrusted values.
    if result > 2**63 - 1:
        raise ValueError("Capital amount exceeds supported range")
    return int(result) if result == result.to_integral_value() else float(result)


def clean_record(raw: dict) -> dict:
    result = {}
    warnings = []
    for field in raw["fields"]:
        key = ALIASES.get(label_key(field["label"]))
        value = text(field["value"])
        if key and key not in result and value.lower() not in EMPTY:
            result[key] = value
    missing = [key for key in MANDATORY if key not in result]
    if missing:
        raise ValueError(f"Missing mandatory fields: {', '.join(missing)}")
    result["cin"] = result["cin"].upper()
    if not CIN_RE.fullmatch(result["cin"]):
        raise ValueError("CIN must match the 21-character Indian company CIN format")
    result["date_of_incorporation"] = date_string(result["date_of_incorporation"])
    for key in ("authorized_capital", "paid_up_capital"):
        if key in result:
            try:
                result[key] = amount(result[key])
            except ValueError as exc:
                warnings.append(f"{key}: {exc}")
                del result[key]
    result.update(source_url=raw["source_url"], scraped_at=raw["scraped_at"])
    if warnings:
        result["quality_warnings"] = warnings
    return result


def clean_records(records):
    """Keep the newest valid page per CIN; quarantine invalid records with reasons."""
    companies, rejected = {}, []
    duplicates = 0
    for raw in records:
        try:
            company = clean_record(raw)
        except (ValueError, KeyError, TypeError) as exc:
            rejected.append({"source_url": raw.get("source_url"), "reason": str(exc)})
            continue
        cin = company["cin"]
        if cin in companies:
            duplicates += 1
        if cin not in companies or company["scraped_at"] >= companies[cin]["scraped_at"]:
            companies[cin] = company
    return list(companies.values()), {"duplicates_removed": duplicates, "rejected": rejected}
