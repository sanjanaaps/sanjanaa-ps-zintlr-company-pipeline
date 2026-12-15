from company_pipeline.parser import parse_profile, links, canonical_url
from company_pipeline.transform import clean_record


def test_legacy_and_current_layout(raw):
    for tag, row_tag, cell_tag in (("table", "tr", "td"), ("ul", "li", "span"), ("div", "div", "div")):
        html = f"<{tag}>" + "".join(
            f"<{row_tag}><{cell_tag}>{f['label']}</{cell_tag}><{cell_tag}>{f['value']}</{cell_tag}></{row_tag}>"
            for f in raw["fields"]) + f"</{tag}>"
        fields = parse_profile(html)
        assert fields[0]["value"] == raw["fields"][0]["value"]
        assert clean_record({**raw, "fields": fields})["date_of_incorporation"] == "2015-08-19"


def test_missing_fields_not_inferred_from_profile_url():
    assert parse_profile("<h1>Unavailable</h1>") == [{"label": "Company Name", "value": "Unavailable"}]


def test_discovery_current_legacy_pagination_and_offsite():
    html = '''<a href="/TEST-U12345KA2015PTC012345">Current</a>
    <a href="/company/TEST/U12345KA2015PTC012345">Legacy</a>
    <a href="/companies-ZA-2">Next</a><a href="/companies-ZA-2">2</a>
    <a href="https://evil.invalid/TEST-U12345KA2015PTC012345">Offsite</a>
    <a href="/SYNTHETIC-LLP-AAA-1111">LLP is not a CIN company</a>'''
    profiles, pages = links(html, "https://www.zaubacorp.com/companies-ZA-1")
    assert len(profiles) == 2
    assert pages == ["https://www.zaubacorp.com/companies-ZA-2"]
    assert canonical_url("https://www.zaubacorp.com.evil.invalid/") is None
