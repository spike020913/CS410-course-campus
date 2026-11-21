# CourseCompass

CourseCompass helps UIUC students discover courses by describing what they want to learn. It searches the CS, STAT, and INFO records in the included Spring 2025–Fall 2026 catalog snapshot. Each result links to the catalog entry for the displayed term.

## Progress Report

We estimate that CourseCompass is about 75% complete. A student can now enter a learning goal in a local web interface, see up to five courses ranked by BM25, and inspect a catalog excerpt, the listed prerequisites, and the original UIUC course page. The supplied CSV contains 256 records across three departments. After resolving cross-listings, we index 253 distinct courses. For example, a search for STAT 361 opens the fuller CS 361 record. We also flag records with limited descriptions so students can tell when the catalog offers little evidence for a match.

We drafted 12 student-style queries and ran them through the baseline. For “I want to make music with computers,” the first two results were INFO 448 (Computer Music) and INFO 424 (Musical Informatics). The query about analyzing customer reviews exposed a vocabulary gap. Neither CS 410 (Text Information Systems) nor CS 447 (Natural Language Processing) appeared in the top five. These examples give us a concrete comparison to revisit when semantic search is available. The evaluation script can prepare a grading worksheet and calculate Precision@5 and nDCG@5 once the team supplies relevance judgments.

**Remaining 25%.** We will encode course titles, descriptions, and queries with a pretrained sentence embedding model, then test a hybrid ranking that combines its results with BM25. For each of the 12 queries, we will pool and deduplicate the top five courses from all three methods. Team members will grade the pooled courses against the learning goal and resolve disagreements before calculating the final metrics. We will compare the rankings on the same judgments and use examples such as the customer-review query to explain where semantic matching helps and where it introduces unrelated courses.

## Run the prototype

Use Python 3.10 or later with SQLite FTS5 enabled. The prototype uses the Python standard library. Keep the supplied CSV beside the Python files and run these commands from the repository directory.

```sh
python app.py
```

Open [CourseCompass on localhost](http://127.0.0.1:8000). To run a single search in the terminal, use the following command.

```sh
python app.py --query "I want to make music with computers"
```

BM25 searches titles and descriptions with English stemming. Title matches have a weight of 3 and description matches a weight of 1. Exact course numbers also work, including cross-listed aliases such as STAT 361. Prerequisites and term information come from the record linked in the result.

## Evaluate the baseline

```sh
python evaluate.py prepare judgments.csv
```

Open the resulting CSV and grade each course against its query. Use **2** when the learning goal is a central topic, **1** when the course covers a useful part of the goal, and **0** when the catalog gives no evidence of relevance. Candidates appear in course-number order within each query. The worksheet can include additional judged courses from other methods to establish a shared comparison pool.

```sh
python evaluate.py score judgments.csv
python -m unittest
```

Precision@5 counts grades 1 and 2 as relevant and divides by five. nDCG@5 uses exponential gain and the five best grades in the judgment pool as its ideal ranking. A query with zero ideal gain receives zero nDCG. The script reports per-query scores and their mean and requires a judgment for every retrieved top-five course.
