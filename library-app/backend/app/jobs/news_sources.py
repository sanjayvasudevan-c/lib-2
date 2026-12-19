"""News sources of the Tech Weekly draft job. The offline fixture source is the default; the live sources
(GitHub search, Hacker News via Algolia, RSS) are used only when TECH_WEEKLY_LIVE=1 and never in tests."""
from __future__ import annotations

import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Callable

# Offline items: example.org URLs, original wording, a few deliberate duplicates and noise to exercise dedup and scoring.
FIXTURE_ITEMS: list[dict] = [
    {"kind": "news", "title": "A gentle path into containers for first-years", "url": "https://example.org/news/containers-intro?utm_source=feed", "source": "Example Dev Blog", "summary": "containers beginner guide docker", "topics": ["virtualization-containers"], "points": 240},
    {"kind": "news", "title": "A gentle path into containers for first-years", "url": "https://www.example.org/news/containers-intro/", "source": "Example Dev Blog", "summary": "same story, other link", "topics": ["virtualization-containers"], "points": 90},
    {"kind": "news", "title": "Startup raises funding for yet another chat app", "url": "https://example.org/news/chat-app-funding", "source": "Example Business", "summary": "funding round valuation", "topics": [], "points": 400},
    {"kind": "news", "title": "Free course: Git from the ground up", "url": "https://example.org/news/git-course", "source": "Example Learn", "summary": "free course git tutorial for student projects", "topics": ["version-control-git"], "points": 310},
    {"kind": "news", "title": "Reading a stack trace without panic", "url": "https://example.org/news/stack-traces", "source": "Example Dev Blog", "summary": "python guide debugging beginner", "topics": ["python-programming"], "points": 180},
    {"kind": "news", "title": "How password hashing really works", "url": "https://example.org/news/password-hashing", "source": "Example Security", "summary": "security guide learn", "topics": ["cyber-security"], "points": 260},
    {"kind": "news", "title": "Linux kernel release notes, in plain words", "url": "https://example.org/news/kernel-notes", "source": "Example Weekly", "summary": "linux release overview", "topics": ["linux-unix"], "points": 150},
    {"kind": "news", "title": "Why your SQL query is slow: three checks", "url": "https://example.org/news/slow-sql", "source": "Example Data", "summary": "database tutorial algorithm index", "topics": ["sql-queries"], "points": 220},
    {"kind": "news", "title": "Open source internships to watch this season", "url": "https://example.org/news/oss-internships", "source": "Example Careers", "summary": "open source internship student career", "topics": ["software-engineering"], "points": 330},
    {"kind": "news", "title": "Small language models you can run on a laptop", "url": "https://example.org/news/small-models", "source": "Example AI", "summary": "machine learning learn", "topics": ["machine-learning"], "points": 500},
    {"kind": "repo", "title": "example-org/learn-docker-by-doing", "url": "https://example.org/repos/learn-docker-by-doing", "source": "GitHub", "summary": "tutorial docker beginner", "topics": ["virtualization-containers"], "stars": 4200, "language": "Shell", "license": "MIT"},
    {"kind": "repo", "title": "example-org/python-project-ideas", "url": "https://example.org/repos/python-project-ideas?ref=trending", "source": "GitHub", "summary": "python student projects free", "topics": ["python-programming"], "stars": 2600, "language": "Python", "license": "Apache-2.0"},
    {"kind": "repo", "title": "example-org/algorithms-visualised", "url": "https://example.org/repos/algorithms-visualised", "source": "GitHub", "summary": "algorithm learn", "topics": ["data-structures-algorithms"], "stars": 3100, "language": "JavaScript", "license": "MIT"},
    {"kind": "repo", "title": "example-org/tiny-shell", "url": "https://example.org/repos/tiny-shell", "source": "GitHub", "summary": "a small unix shell, linux guide", "topics": ["linux-unix"], "stars": 1200, "language": "C", "license": "MIT"},
    {"kind": "repo", "title": "example-org/sql-practice-sets", "url": "https://example.org/repos/sql-practice-sets", "source": "GitHub", "summary": "database tutorial free", "topics": ["sql-queries"], "stars": 900, "language": "SQL", "license": "CC0-1.0"},
    {"kind": "repo", "title": "example-org/ctf-for-beginners", "url": "https://example.org/repos/ctf-for-beginners", "source": "GitHub", "summary": "security beginner learn", "topics": ["cyber-security"], "stars": 1800, "language": "Python", "license": "GPL-3.0"},
    {"kind": "repo", "title": "example-org/ml-from-scratch", "url": "https://example.org/repos/ml-from-scratch", "source": "GitHub", "summary": "machine learning learn python", "topics": ["machine-learning"], "stars": 5200, "language": "Python", "license": "MIT"},
    {"kind": "repo", "title": "example-org/web-starter-kit", "url": "https://example.org/repos/web-starter-kit", "source": "GitHub", "summary": "web javascript tutorial", "topics": ["web-development"], "stars": 700, "language": "TypeScript", "license": ""},
]


class FixtureSource:
    name = "fixture"

    def fetch(self, now: datetime) -> list[dict]:
        return [dict(i) for i in FIXTURE_ITEMS]


def _get(url: str, headers: dict | None = None) -> str:  # pragma: no cover - network, live only
    req = urllib.request.Request(url, headers={"User-Agent": "tech-weekly-job", **(headers or {})})
    # audit:allow live fetch is the full-edition internal job; admin local uses FixtureSource
    with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 - https URLs built below
        return r.read().decode("utf-8", "replace")


class GitHubSource:
    name = "GitHub"

    def __init__(self, http_get: Callable[..., str] = _get, token: str | None = None) -> None:
        self.http_get, self.token = http_get, token

    def fetch(self, now: datetime) -> list[dict]:
        since = (now - timedelta(days=7)).date().isoformat()
        url = f"https://api.github.com/search/repositories?q=created:%3E={since}+stars:%3E50&sort=stars&order=desc&per_page=30"
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        data = json.loads(self.http_get(url, headers))
        return [{"kind": "repo", "title": r["full_name"], "url": r["html_url"], "source": "GitHub", "summary": r.get("description") or "",
                 "topics": [], "stars": r.get("stargazers_count"), "language": r.get("language"),
                 "license": (r.get("license") or {}).get("spdx_id"), "publishedAt": r.get("created_at")} for r in data.get("items", [])]


class HackerNewsSource:
    name = "Hacker News"

    def __init__(self, http_get: Callable[..., str] = _get) -> None:
        self.http_get = http_get

    def fetch(self, now: datetime) -> list[dict]:
        since = int((now - timedelta(days=7)).timestamp())
        url = f"https://hn.algolia.com/api/v1/search?tags=story&numericFilters=points%3E150,created_at_i%3E{since}&hitsPerPage=30"
        data = json.loads(self.http_get(url))
        return [{"kind": "news", "title": h["title"], "url": h["url"], "source": "Hacker News", "summary": "", "topics": [],
                 "points": h.get("points"), "publishedAt": h.get("created_at")} for h in data.get("hits", []) if h.get("url") and h.get("title")]


class RssSource:
    def __init__(self, feeds: list[tuple[str, str]], http_get: Callable[..., str] = _get) -> None:
        self.feeds, self.http_get, self.name = feeds, http_get, "RSS"

    def fetch(self, now: datetime) -> list[dict]:
        out = []
        for label, url in self.feeds:
            root = ET.fromstring(self.http_get(url))
            for item in root.iter("item"):
                title, link = item.findtext("title"), item.findtext("link")
                if title and link:
                    desc = re.sub(r"<[^>]+>", " ", item.findtext("description") or "")
                    out.append({"kind": "news", "title": title.strip(), "url": link.strip(), "source": label, "summary": desc[:300], "topics": []})
        return out


def live_enabled() -> bool:
    return os.environ.get("TECH_WEEKLY_LIVE") == "1"


def default_sources() -> list:
    """The fixture source unless TECH_WEEKLY_LIVE=1 (then GitHub, Hacker News and the feeds in TECH_WEEKLY_FEEDS)."""
    if not live_enabled():
        return [FixtureSource()]
    feeds = [tuple(f.split("|", 1)) for f in os.environ.get("TECH_WEEKLY_FEEDS", "").split(",") if "|" in f]
    return [GitHubSource(token=os.environ.get("GITHUB_TOKEN")), HackerNewsSource(), RssSource(feeds)]
