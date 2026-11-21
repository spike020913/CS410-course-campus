"""Prepare a judgment worksheet or score BM25 against completed judgments."""

import argparse
import csv
from math import log2
from pathlib import Path
from statistics import mean

from coursecompass import CourseIndex, load_courses


QUERIES = Path(__file__).parent / "evaluation" / "queries.csv"
FIELDS = ("query_id", "query", "course_id", "title", "description", "source_url", "grade")


def read_queries():
    with QUERIES.open(encoding="utf-8", newline="") as stream:
        return {r["query_id"]: r["query"] for r in csv.DictReader(stream)}


def prepare(path, index, queries):
    # Present candidates in course order so rank does not cue the reviewer.
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELDS)
        for qid, query in queries.items():
            matches = sorted(index.search(query), key=lambda m: m.course.code)
            for match in matches:
                c = match.course
                writer.writerow((qid, query, c.code, c.title, c.description, c.source_url, ""))


def read_grades(path, index, queries):
    grades = {qid: {} for qid in queries}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"query_id", "course_id", "grade"} <= set(reader.fieldnames or ()):
            raise ValueError("The worksheet needs query_id, course_id, and grade columns.")
        for line, row in enumerate(reader, start=2):
            qid = row["query_id"]
            course = index.by_alias.get(row["course_id"].strip().upper())
            if qid not in queries or course is None:
                raise ValueError(f"Unknown query or course on line {line}.")
            if course.code in grades[qid]:
                raise ValueError(f"Duplicate judgment on line {line}.")
            if row["grade"] not in {"0", "1", "2"}:
                raise ValueError(f"Enter a relevance grade of 0, 1, or 2 on line {line}.")
            grades[qid][course.code] = int(row["grade"])
    return grades


def metrics_at_five(ranked_codes, judgments):
    grades = [judgments[code] for code in ranked_codes[:5]]
    ideal = sorted(judgments.values(), reverse=True)[:5]

    def dcg(values):
        return sum((2**grade - 1) / log2(rank + 1) for rank, grade in enumerate(values, start=1))

    idcg = dcg(ideal)
    return sum(grade > 0 for grade in grades) / 5, dcg(grades) / idcg if idcg else 0.0


def score(index, queries, judgments):
    results = []
    for qid, query in queries.items():
        codes = [match.course.code for match in index.search(query)]
        missing = set(codes) - judgments[qid].keys()
        if missing:
            raise ValueError(f"{qid} needs judgments for {', '.join(sorted(missing))}.")
        results.append((qid, *metrics_at_five(codes, judgments[qid])))
    print("query_id   Precision@5   nDCG@5")
    for qid, precision, ndcg in results:
        print(f"{qid:9}  {precision:8.3f}   {ndcg:.3f}")
    print(f"Mean       {mean(p for _, p, _ in results):8.3f}   {mean(n for _, _, n in results):.3f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "score"))
    parser.add_argument("worksheet", type=Path)
    args = parser.parse_args()
    index = CourseIndex(load_courses())
    queries = read_queries()
    try:
        if args.action == "prepare":
            prepare(args.worksheet, index, queries)
        else:
            score(index, queries, read_grades(args.worksheet, index, queries))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
