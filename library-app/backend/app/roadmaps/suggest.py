"""Stage-to-book suggestions: topic overlap + BM25 over stage text + a recency bonus, then a coverage verdict.

Pure functions, no IO. The corpus is built from the published packs (catalog, content, chapters, topics), so a
recompute reads four stored packs and no collection.

Score of a title for a stage = 0.5 * topic overlap + 0.4 * text relevance + 0.1 * recency.
A title is a *candidate* only when it also has lexical evidence (text relevance >= MIN_TEXT): a shared topic tag alone
is too loose (the Docker book carries the same tag as a Kubernetes stage, yet is no help there). Pinned titles always count.
Coverage: none (no candidate), dated (tech stage, fewer than 2 recent candidates and the majority old),
thin (one candidate or about one copy), good (two or more strong candidates).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from app.topics.vocab import normalise_phrase

W_TOPIC, W_TEXT, W_RECENT = 0.5, 0.4, 0.1
MIN_TEXT = 0.12     # normalised BM25 needed to count as lexical evidence
TEXT_SAT = 0.45     # normalised BM25 that earns the full text weight
STRONG_TEXT = 0.6   # without a shared topic tag the text alone must be this relevant
MIN_SCORE = 0.30    # candidate threshold
STRONG_SCORE = 0.50
MAX_SUGGESTED = 8
RECENT_YEARS = 8    # "dated": newest evidence older than this for tech topics
OLD_YEARS = 20      # recency bonus reaches 0 here
K1, B = 1.2, 0.75
TECH_ROOTS = {"programming", "computer-systems", "artificial-intelligence-ml", "networks-and-security",
              "software-engineering-area", "web-technologies", "databases-data", "data-structures-algorithms"}
STOP = set("a an and are as at be by for from in into is it of on or that the this to with your you using use how what "
           "who learn learning basics introduction intro get gets can will its their than then so such about "
           "build building run running work working".split())
_TOKEN = re.compile(r"[a-z0-9+#]+")


def tokens(text: str) -> list[str]:
    """Lowercase word tokens with the same light plural folding as the topic vocabulary; stop words dropped."""
    out = []
    for t in normalise_phrase(text or "").split():
        if t not in STOP and len(t) > 1:
            out.append(t)
    return out


@dataclass
class TitleDoc:
    id: str
    title: str
    authors: str
    year: int | None
    copies: int
    issuable: int
    depts: list[str]
    topics: frozenset
    tf: dict = field(default_factory=dict)
    length: int = 0


class Corpus:
    def __init__(self, titles: list[TitleDoc], topic_rows: list[dict]) -> None:
        self.titles = {t.id: t for t in titles}
        self.topic_rows = {r["slug"]: r for r in topic_rows if r.get("slug")}
        self.df: dict[str, int] = {}
        total = 0
        for t in titles:
            total += t.length
            for term in t.tf:
                self.df[term] = self.df.get(term, 0) + 1
        self.n = len(titles)
        self.avg_len = (total / self.n) if self.n else 1.0
        self.postings: dict[str, list[TitleDoc]] = {}
        for t in titles:
            for term in t.tf:
                self.postings.setdefault(term, []).append(t)
        self._alias = self._alias_index()

    # ---- building ----
    @staticmethod
    def build(catalog: dict | None, content_rows=(), chapters_rows=(), topic_rows=()) -> "Corpus":
        """`catalog` is the decoded catalog pack ({cols, rows, depts, topics}); the rest are pack rows."""
        content = {r["titleId"]: r for r in content_rows if r.get("titleId")}
        chapters = {r["titleId"]: r.get("chapters") or [] for r in chapters_rows if r.get("titleId")}
        titles: list[TitleDoc] = []
        if catalog:
            c = {k: i for i, k in enumerate(catalog["cols"])}
            slugs = catalog.get("topics", [])
            for row in catalog["rows"]:
                tid = row[c["id"]]
                extra = content.get(tid, {})
                text_parts = [row[c["title"]]] * 3  # the title counts three times
                text_parts += [extra.get("hook") or "", extra.get("summary") or "", " ".join(extra.get("keyTopics") or [])]
                text_parts += [x for x in chapters.get(tid, []) if isinstance(x, str)]
                tf: dict[str, int] = {}
                length = 0
                for part in text_parts:
                    for tok in tokens(part):
                        tf[tok] = tf.get(tok, 0) + 1
                        length += 1
                titles.append(TitleDoc(
                    id=tid, title=row[c["title"]], authors=row[c["authors"]], year=row[c["year"]],
                    copies=row[c["copies"]], issuable=row[c["issuable"]],
                    depts=[catalog["depts"][i] for i in row[c["depts"]]],
                    topics=frozenset(slugs[i] for i in row[c["topics"]]) if "topics" in c else frozenset(),
                    tf=tf, length=length))
        return Corpus(titles, list(topic_rows))

    def _alias_index(self) -> dict[str, list[str]]:
        idx: dict[str, list[str]] = {}
        for slug in sorted(self.topic_rows):
            r = self.topic_rows[slug]
            for phrase in {normalise_phrase(r.get("name", "")), normalise_phrase(slug.replace("-", " ")),
                           *(normalise_phrase(a) for a in r.get("aliases") or [])}:
                if phrase:
                    idx.setdefault(phrase, [])
                    if slug not in idx[phrase]:
                        idx[phrase].append(slug)
        return idx

    # ---- topics ----
    def is_tech(self, slugs) -> bool:
        for s in slugs:
            seen = 0
            while s and seen < 5:
                if s in TECH_ROOTS:
                    return True
                s = (self.topic_rows.get(s) or {}).get("parent", "")
                seen += 1
        return False

    def resolve_topics(self, text: str, limit: int = 3) -> list[str]:
        """Topic slugs named by `text` (whole-word alias match, longest phrase first)."""
        toks = normalise_phrase(text).split()
        hits: dict[str, int] = {}
        for i in range(len(toks)):
            for n in range(min(8, len(toks) - i), 0, -1):
                for slug in self._alias.get(" ".join(toks[i:i + n]), []):
                    hits[slug] = max(hits.get(slug, 0), n)
        return [s for s, _ in sorted(hits.items(), key=lambda kv: (-kv[1], kv[0]))][:limit]

    # ---- BM25 ----
    def idf(self, term: str) -> float:
        n = self.df.get(term, 0)
        return math.log(1 + (self.n - n + 0.5) / (n + 0.5))

    def bm25(self, query: dict[str, float]) -> dict[str, float]:
        """Normalised BM25 in [0, 1) per title id for a weighted query (term -> weight). Only titles with a hit are returned."""
        # stage title terms count fully in the ceiling, description terms a third: a long description cannot dilute a
        # title match, and a title that also matches the description words ranks above one matching the name only
        ceiling = sum(w * self.idf(t) * (K1 + 1) * (1.0 if w >= 2 else 0.6) for t, w in query.items()) or 1.0
        out: dict[str, float] = {}
        for term, w in query.items():
            idf = self.idf(term)
            for d in self.postings.get(term, ()):
                f = d.tf[term]
                s = idf * f * (K1 + 1) / (f + K1 * (1 - B + B * d.length / self.avg_len))
                out[d.id] = out.get(d.id, 0.0) + w * s
        return {k: min(1.0, v / ceiling) for k, v in out.items()}


@dataclass
class Candidate:
    id: str
    score: float
    text: float
    topic: float
    year: int | None
    copies: int
    pinned: bool = False


@dataclass
class StageResult:
    suggested: list[str]
    coverage: str
    candidates: list[Candidate]


def stage_query(stage: dict) -> dict[str, float]:
    q: dict[str, float] = {}
    for tok in tokens(stage.get("title", "")):
        q[tok] = max(q.get(tok, 0), 3.0)
    rest = [stage.get("description", ""), *(stage.get("outcomes") or [])]
    for tok in tokens(" ".join(x for x in rest if isinstance(x, str))):
        q[tok] = max(q.get(tok, 0), 1.0)
    return q


def recency(year: int | None, now_year: int) -> float:
    if not year:
        return 0.5
    age = now_year - year
    if age <= RECENT_YEARS:
        return 1.0
    return max(0.0, 1.0 - (age - RECENT_YEARS) / (OLD_YEARS - RECENT_YEARS))


def coverage_of(cands: list[Candidate], tech: bool, now_year: int) -> str:
    if not cands:
        return "none"
    recent = [c for c in cands if not c.year or now_year - c.year <= RECENT_YEARS]
    old = [c for c in cands if c.year and now_year - c.year > RECENT_YEARS]
    if tech and len(recent) < 2 and (not recent or len(old) >= 2):
        return "dated"
    if len(cands) == 1 or sum(c.copies for c in cands) <= 2:
        return "thin"
    return "good" if sum(1 for c in cands if c.score >= STRONG_SCORE or c.pinned) >= 2 else "thin"


def suggest_stage(stage: dict, corpus: Corpus, now_year: int, *, topics: list[str] | None = None) -> StageResult:
    stage_topics = set((stage.get("topics") if topics is None else topics) or [])
    pinned = [t for t in stage.get("pinnedTitleIds") or [] if t in corpus.titles]
    text = corpus.bm25(stage_query(stage))
    cands: dict[str, Candidate] = {}
    pool = set(text) | set(pinned)
    for tid in pool:
        d = corpus.titles[tid]
        topic = len(d.topics & stage_topics) / len(stage_topics) if stage_topics else 0.0
        tx = text.get(tid, 0.0)
        if tid not in pinned and (tx < MIN_TEXT or (topic == 0 and tx < STRONG_TEXT)):
            continue
        score = W_TOPIC * topic + W_TEXT * min(1.0, tx / TEXT_SAT) + W_RECENT * recency(d.year, now_year)
        if tid in pinned or score >= MIN_SCORE:
            cands[tid] = Candidate(tid, round(score, 4), round(tx, 4), round(topic, 4), d.year, d.copies, tid in pinned)
    ranked = sorted(cands.values(), key=lambda c: (not c.pinned, -c.score, -c.copies, c.id))
    tech = corpus.is_tech(stage_topics)
    return StageResult([c.id for c in ranked[:MAX_SUGGESTED]], coverage_of(ranked, tech, now_year), ranked)
