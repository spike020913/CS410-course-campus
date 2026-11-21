import math
import unittest

from coursecompass import CourseIndex, load_courses
from evaluate import metrics_at_five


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

    def test_music_query_retrieves_catalog_evidence(self):
        matches = self.index.search("I want to make music with computers.")
        self.assertEqual(matches[0].course.code, "INFO 448")
        self.assertIn("music", matches[0].excerpt.lower())
        self.assertEqual(len({m.course.code for m in matches}), 5)

    def test_empty_unknown_and_punctuation_queries(self):
        for query in ("", "??", "I want to", "zzqqq", "CS 000"):
            with self.subTest(query=query):
                self.assertEqual(self.index.search(query), [])


class GradingTests(unittest.TestCase):
    def test_discount_and_ideal_use_all_judged_courses(self):
        precision, ndcg = metrics_at_five(["A", "B"], {"A": 0, "B": 1, "C": 2})
        discount = 1 / math.log2(3)
        self.assertEqual(precision, 0.2)
        self.assertAlmostEqual(ndcg, discount / (3 + discount))

    def test_zero_gain_query(self):
        self.assertEqual(metrics_at_five(["A"], {"A": 0}), (0.0, 0.0))
