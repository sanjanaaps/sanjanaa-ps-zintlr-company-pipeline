"""Label-based parsing of legacy tables and current list-style profiles."""
import re
from urllib.parse import urljoin, urlsplit, urlunsplit
from bs4 import BeautifulSoup
from .transform import ALIASES, CIN_PATTERN, label_key

ORIGIN = "https://www.zaubacorp.com"


def canonical_url(value: str, base: str = ORIGIN) -> str | None: #converts a url into a standardized canonical url return type is str or none
    parsed = urlsplit(urljoin(base, value)) # join relative urls and then split into its components 
    if parsed.scheme != "https" or parsed.netloc.lower() not in ("www.zaubacorp.com", "zaubacorp.com"):
        return None
    return urlunsplit(("https", "www.zaubacorp.com", parsed.path or "/", parsed.query, ""))


def profile_url(url: str) -> bool:
    return bool(re.search(rf"(?:-|/){CIN_PATTERN}/?$", urlsplit(url).path, re.I))


def links(html: str, base: str) -> tuple[list[str], list[str]]:
    profiles, listings = [], []
    for anchor in BeautifulSoup(html, "html.parser").select("a[href]"):
        url = canonical_url(anchor["href"], base)
        if not url:
            continue
        if profile_url(url):
            profiles.append(url)
        elif re.match(r"^/(?:companies-|company-list|companysearchresults/)", urlsplit(url).path):
            listings.append(url)
    return list(dict.fromkeys(profiles)), list(dict.fromkeys(listings))


def parse_profile(html: str) -> list[dict[str, str]]:
    """Preserve original label/value text. Do not infer missing data from the URL."""
    soup = BeautifulSoup(html, "html.parser")
    fields = []
    seen = set()

    def add(label, value):
        key = label_key(label)
        if key in ALIASES and key not in seen:
            fields.append({"label": label, "value": value})
            seen.add(key)

    for row in soup.select("tr"):
        cells = row.find_all(["th", "td"], recursive=False)
        if len(cells) == 2:
            add(cells[0].get_text(), cells[1].get_text())
    for term in soup.select("dt"):
        value = term.find_next_sibling("dd")
        if value:
            add(term.get_text(), value.get_text())
    # Support list/div label-value pairs without relying on a cosmetic CSS class.
    for container in soup.select("li, div"):
        children = container.find_all(recursive=False)
        if len(children) == 2:
            add(children[0].get_text(), children[1].get_text())
    # Some list layouts have direct text followed by a span (or vice versa).
    labels = sorted(ALIASES, key=len, reverse=True)
    for item in soup.select("li"):
        strings = list(item.strings)
        if len(strings) >= 2:
            add(strings[0], "".join(strings[1:]))
        # A completely flat list can still be split at a known label boundary.
        content = item.get_text()
        for match in re.finditer(r"\s+|:\s*", content):
            if label_key(content[:match.start()]) in labels:
                add(content[:match.start()], content[match.end():])
                break
    if not any(ALIASES.get(label_key(f["label"])) == "company_name" for f in fields):
        title = soup.find("h1")
        if title:
            add("Company Name", title.get_text())
    return fields
