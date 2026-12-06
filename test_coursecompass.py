import math
import csv
from contextlib import redirect_stdout
from importlib.util import find_spec
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode
from unittest.mock import patch

from app import web_app
from coursecompass import METHODS, CourseIndex, catalog_description, fuse, load_courses
from evaluate import metrics_at_five, prepare, read_grades, reconcile, score
from semantic import FILES, MODEL_DIR, SemanticUnavailable


class CatalogSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = CourseIndex(load_courses())

    @classmethod
    def tearDownClass(cls):
        cls.index.db.close()

    def test_one_sided_alias_uses_description_and_source_from_same_record(self):
        match, = self.index.search("stat361")
        self.assertEqual(match.course.code, "CS 361")
        self.assertIn("probability", match.excerpt.lower())
        self.assertTrue(match.course.source_url.endswith("/CS/361"))

    def test_short_description_fallback_boundaries(self):
        raw = "x" * 80
        self.assertEqual(catalog_description(" " + "x" * 39, raw), raw)
        self.assertEqual(catalog_description("x" * 40, raw), "x" * 40)
        self.assertEqual(catalog_description(" short ", " raw "), "short")
        self.assertEqual(catalog_description("", None), "")
        course = self.index.by_alias["CS 397"]
        self.assertIn("Consent of instructor", course.description)
        self.assertIn(course, [m.course for m in self.index.search("consent", limit=253)])
        self.assertEqual(self.index.search("high-dimensional statistics")[0].course.code, "STAT 572")

    def test_music_query_retrieves_catalog_evidence(self):
        matches = self.index.search("I want to make music with computers.")
        self.assertEqual(matches[0].course.code, "INFO 448")
        self.assertIn("music", matches[0].excerpt.lower())
        self.assertEqual(len({m.course.code for m in matches}), 5)

    def test_empty_unknown_and_punctuation_queries(self):
        for query in ("", "??", "I want to", "zzqqq", "CS 000"):
            with self.subTest(query=query):
                self.assertEqual(self.index.search(query), [])

    def test_exact_codes_and_empty_queries_bypass_model(self):
        with patch("coursecompass.SemanticIndex", side_effect=AssertionError):
            for method in METHODS:
                self.assertEqual(self.index.search("STAT361", method=method)[0].course.code, "CS 361")
                self.assertEqual(self.index.search("??", method=method), [])
                self.assertEqual(self.index.search("CS 000", method=method), [])

    def test_fusion_uses_both_lists_and_keeps_unique_courses(self):
        a, b, c = self.index.courses[:3]
        combined = fuse([a, b], [c, b], 3)
        self.assertEqual(combined[0], b)
        self.assertCountEqual(combined, [a, b, c])

    def test_missing_model_is_visible_in_web_interface(self):
        with patch("coursecompass.SemanticIndex", side_effect=SemanticUnavailable("Run setup.")):
            env = {"PATH_INFO": "/", "QUERY_STRING": urlencode({"q": "music", "method": "hybrid"})}
            statuses = []
            page = web_app(self.index)(env, lambda status, headers: statuses.append(status))
            self.assertEqual(statuses, ["503 Service Unavailable"])
            self.assertIn(b"Run setup", page[0])


class GradingTests(unittest.TestCase):
    def test_independent_ratings_and_consensus(self):
        with TemporaryDirectory(dir=Path.cwd()) as tmp, redirect_stdout(StringIO()):
            first, second, merged = (Path(tmp) / name for name in ("a.csv", "b.csv", "final.csv"))
            fields = "query_id,course_id,grade\n"
            first.write_text(fields + "q,CS 410,2\nq,CS 397,0\n", encoding="utf-8")
            second.write_text(fields + "q,CS 397,1\nq,CS 410,2\n", encoding="utf-8")
            index = CourseIndex(load_courses())
            self.addCleanup(index.db.close)
            queries = {"q": "search engines"}
            reconcile(first, second, merged, index, queries)
            with merged.open(encoding="utf-8-sig", newline="") as stream:
                rows = {r["course_id"]: r for r in csv.DictReader(stream)}
            self.assertEqual(rows["CS 410"]["grade"], "2")
            self.assertEqual([rows["CS 397"][k] for k in ("reviewer_a", "reviewer_b", "grade")], ["0", "1", ""])
            with self.assertRaisesRegex(ValueError, "grade"):
                read_grades(merged, index, queries)
            second.write_text(fields + "q,CS 410,2\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different sets"):
                reconcile(first, second, merged, index, queries)

    def test_discount_and_ideal_use_all_judged_courses(self):
        precision, ndcg = metrics_at_five(["A", "B"], {"A": 0, "B": 1, "C": 2})
        discount = 1 / math.log2(3)
        self.assertEqual(precision, 0.2)
        self.assertAlmostEqual(ndcg, discount / (3 + discount))

    def test_zero_gain_query(self):
        self.assertEqual(metrics_at_five(["A"], {"A": 0}), (0.0, 0.0))


@unittest.skipUnless(
    all(find_spec(name) for name in ("onnxruntime", "numpy", "tokenizers"))
    and all((MODEL_DIR / name).is_file() for name in FILES),
    "Install requirements and run python semantic.py for model integration tests.",
)
class SemanticIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = CourseIndex(load_courses())

    @classmethod
    def tearDownClass(cls):
        cls.index.db.close()

    def test_retrieval_and_excerpts_use_real_model_and_catalog(self):
        query = "How do search engines find the right web pages?"
        for method in ("semantic", "hybrid"):
            matches = self.index.search(query, method=method)
            self.assertIn("CS 410", [m.course.code for m in matches])
            self.assertEqual(len({m.course.code for m in matches}), 5)
            for m in matches:
                self.assertIn(m.excerpt.strip("… "), " ".join(m.course.description.split()))

    def test_pool_and_score_workflow(self):
        queries = {"q": "How do search engines find the right web pages?"}
        with TemporaryDirectory(dir=Path.cwd()) as temp, redirect_stdout(StringIO()) as output:
            path = Path(temp) / "judgments.csv"
            prepare(path, self.index, queries)
            with self.assertRaises(FileExistsError):
                prepare(path, self.index, queries)
            with self.assertRaisesRegex(ValueError, "grade"):
                read_grades(path, self.index, queries)
            with path.open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            expected = {m.course.code for method in METHODS
                        for m in self.index.search(queries["q"], method=method)}
            self.assertEqual([r["course_id"] for r in rows], sorted(expected))
            with path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=rows[0])
                writer.writeheader()
                for row in rows:
                    writer.writerow(dict(row, grade="2" if row["course_id"] == "CS 410" else "0"))
            grades = read_grades(path, self.index, queries)
            score(self.index, queries, grades)
            self.assertEqual(output.getvalue().count("Mean "), 3)
            del grades["q"]["CS 410"]
            with self.assertRaisesRegex(ValueError, "needs judgments"):
                score(self.index, queries, grades)
