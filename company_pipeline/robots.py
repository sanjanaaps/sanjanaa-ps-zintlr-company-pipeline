"""Robots rules with longest-match precedence, wildcards and crawl delays.

urllib.robotparser does not implement the wildcard/end-anchor rules used by
ZaubaCorp's robots.txt. This small parser supports those explicitly.
"""
import re
from urllib.parse import urlsplit, unquote


class RobotsPolicy:
    def __init__(self, content: str, user_agent: str):
        groups = []
        agents, rules, delays = [], [], []
        directives_started = False
        for line in content.splitlines() + ["User-agent: __end__"]:
            line = line.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = (part.strip() for part in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if directives_started:
                    groups.append((agents, rules, delays))
                    agents, rules, delays = [], [], []
                    directives_started = False
                agents.append(value.lower())
            elif agents:
                directives_started = True
                if key in ("allow", "disallow") and value:
                    rules.append((key == "allow", value))
                elif key == "crawl-delay":
                    try:
                        delay = float(value)
                        if 0 <= delay <= 86400:
                            delays.append(delay)
                    except ValueError:
                        pass
        product = user_agent.split("/", 1)[0].lower()
        def score(group):
            return max((0 if a == "*" else len(a) for a in group[0]
                        if a == "*" or a in product), default=-1)
        best = max((score(g) for g in groups), default=-1)
        selected = [g for g in groups if score(g) == best and best >= 0]
        self.rules = [r for g in selected for r in g[1]]
        self.delay = max((d for g in selected for d in g[2]), default=0)

    def allowed(self, url: str) -> bool:
        parsed = urlsplit(url)
        path = unquote(parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
        matched = []
        for allow, pattern in self.rules:
            terminal = pattern.endswith("$")
            pattern = unquote(pattern[:-1] if terminal else pattern)
            regex = "^" + ".*".join(re.escape(part) for part in pattern.split("*"))
            if terminal:
                regex += "$"
            if re.search(regex, path):
                matched.append((len(pattern.replace("*", "")), allow))
        return max(matched)[1] if matched else True
