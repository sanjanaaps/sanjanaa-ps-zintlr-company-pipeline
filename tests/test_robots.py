from company_pipeline.robots import RobotsPolicy


def test_actual_style_pdf_wildcard_and_end_anchor():
    policy = RobotsPolicy("User-agent: *\nDisallow: /*.pdf$\nAllow: *", "CompanyPipeline/1.0")
    assert not policy.allowed("https://www.zaubacorp.com/docs/a.pdf")
    assert policy.allowed("https://www.zaubacorp.com/companies-ZA-1")


def test_agent_specific_longest_rule_and_delay():
    policy = RobotsPolicy("""User-agent: *
Disallow: /
User-agent: CompanyPipeline
Disallow: /private
Allow: /private/public
Crawl-delay: 3
""", "CompanyPipeline/1.0")
    assert policy.allowed("https://www.zaubacorp.com/a")
    assert not policy.allowed("https://www.zaubacorp.com/private/a")
    assert policy.allowed("https://www.zaubacorp.com/private/public/a")
    assert policy.delay == 3
