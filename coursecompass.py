"""Catalog normalization, BM25 search, semantic search and rank fusion."""

import csv
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from semantic import SemanticIndex


CATALOG = Path(__file__).with_name("spring2025-fall2026-STAT-CS-INFO-classes.csv")
METHODS = ("bm25", "semantic", "hybrid")
STOP_WORDS = set("""
    a about an and are as at be by can class classes could course courses do does
    for from how i in into is it learn like me my of on or that the their to
    understand want what where which with would
""".split())


@dataclass(frozen=True)
class Course:
    code: str
    title: str
    description: str
    prerequisites: str
    source_url: str
    term: str
    aliases: tuple[str, ...]
    low_content: bool

    @property
    def catalog_note(self):
        if self.title.lower().endswith("special topics"):
            return "Topic varies by section. Check the linked schedule for the specific offering."
        return "Limited catalog description" if self.low_content else ""


def catalog_description(cleaned, raw):
    cleaned = cleaned.strip()
    raw = (raw or "").strip()
    if len(cleaned) < 40 and len(raw) > len(cleaned):
        return raw
    return cleaned


def load_courses(path=CATALOG):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))

    # Some cross-listings are one-sided, e.g. STAT 361 points to CS 361.
    neighbors = defaultdict(set)
    for row in rows:
        code = row["course_id"]
        for alias in filter(None, row["cross_list_group"].split("|")):
            neighbors[code].add(alias)
            neighbors[alias].add(code)

    by_code = {row["course_id"]: row for row in rows}
    courses = []
    visited = set()
    for code in by_code:
        if code in visited:
            continue
        group = set()
        pending = [code]
        while pending:
            current = pending.pop()
            if current not in group:
                group.add(current)
                pending.extend(neighbors[current] - group)
        visited.update(group)
        members = [by_code[key] for key in sorted(group) if key in by_code]
        row = max(members, key=lambda r: (r["low_content"] == "FALSE", len(r["description"])))
        courses.append(Course(
            row["course_id"], row["title"],
            catalog_description(row["description"], row.get("raw_description")), row["prerequisites"],
            row["source_url"], row["last_seen_term"], tuple(sorted(group)),
            row["low_content"] == "TRUE",
        ))
    return courses


@dataclass(frozen=True)
class Match:
    course: Course
    excerpt: str


class CourseIndex:
    def __init__(self, courses):
        self.courses = list(courses)
        self.semantic = None
        self.by_alias = {alias: c for c in self.courses for alias in c.aliases}
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.execute("""
            CREATE VIRTUAL TABLE docs USING fts5(
                title, description, tokenize='porter unicode61'
            )
        """)
        self.db.executemany(
            "INSERT INTO docs(rowid, title, description) VALUES (?, ?, ?)",
            ((i, c.title, c.description) for i, c in enumerate(self.courses, start=1)),
        )

    def search(self, query, limit=5, method="bm25"):
        if method not in METHODS:
            raise ValueError(f"Unknown retrieval method: {method}")
        if limit < 1 or not self.courses:
            return []
        code = re.fullmatch(r"([A-Za-z]+)\s*(\d{3})", query.strip())
        if code:
            course = self.by_alias.get(f"{code[1].upper()} {code[2]}")
            return [Match(course, opening(course.description))] if course else []

        words = dict.fromkeys(re.findall(r"[a-z0-9]+", query.lower()))
        terms = [f'"{word}"' for word in words if word not in STOP_WORDS]
        if not terms:
            return []
        if method == "bm25":
            return self._bm25(terms, limit)
        if self.semantic is None:
            self.semantic = SemanticIndex(self.courses)
        # Fuse deeper lists than the displayed five so consensus below rank 5 counts.
        depth = max(20, limit) if method == "hybrid" else limit
        vector = self.semantic.encode_query(query)
        courses = self.semantic.rank(vector, depth)
        if method == "hybrid":
            lexical = [m.course for m in self._bm25(terms, depth)]
            courses = fuse(lexical, courses, limit)
        return [Match(c, self.semantic.excerpt(c, vector)) for c in courses]

    def _bm25(self, terms, limit):
        rows = self.db.execute("""
            SELECT rowid, snippet(docs, 1, '', '', ' … ', 36)
            FROM docs WHERE docs MATCH ?
            ORDER BY bm25(docs, 3.0, 1.0), rowid LIMIT ?
        """, (" OR ".join(terms), limit))
        return [Match(self.courses[i - 1], excerpt) for i, excerpt in rows]


def fuse(lexical, semantic, limit):
    scores = defaultdict(float)
    for ranking in (lexical, semantic):
        for rank, course in enumerate(ranking, start=1):
            scores[course] += 1 / (60 + rank)
    return sorted(scores, key=lambda c: (-scores[c], c.code))[:limit]


def opening(description):
    words = description.split()
    return " ".join(words[:36]) + (" …" if len(words) > 36 else "")
