"""Pool three top-five rankings and evaluate them against shared judgments."""

import argparse
import csv
from math import log2
from pathlib import Path
from statistics import mean

from coursecompass import METHODS, CourseIndex, load_courses
from semantic import SemanticUnavailable


QUERIES = Path(__file__).parent / "evaluation" / "queries.csv"
FIELDS = ("query_id", "query", "course_id", "title", "description", "source_url", "grade")


def read_queries():
    with QUERIES.open(encoding="utf-8", newline="") as stream:
        return {r["query_id"]: r["query"] for r in csv.DictReader(stream)}


def prepare(path, index, queries):
    if path.exists():
        raise FileExistsError(f"Worksheet already exists: {path}")
    rows = []
    for qid, query in queries.items():
        candidates = {match.course.code: match.course for method in METHODS
                      for match in index.search(query, method=method)}
        for code in sorted(candidates):
            c = candidates[code]
            rows.append((qid, query, code, c.title, c.description, c.source_url, ""))
    # Open only after all rankings succeed. Hide the method and rank from graders.
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELDS)
        writer.writerows(rows)
    print(f"Wrote {len(rows)} unique query/course pairs to {path}.")


def read_grades(path, index, queries):
    grades = {qid: {} for qid in queries}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"query_id", "course_id", "grade"} <= set(reader.fieldnames or ()):
            raise ValueError("The worksheet needs query_id, course_id, and grade columns.")
        for line, row in enumerate(reader, start=2):
            qid = row["query_id"]
            course = index.by_alias.get((row["course_id"] or "").strip().upper())
            if qid not in queries or course is None:
                raise ValueError(f"Unknown query or course on line {line}.")
            if "query" in row and row["query"] != queries[qid]:
                raise ValueError(f"Query text differs from {qid} on line {line}.")
            if course.code in grades[qid]:
                raise ValueError(f"Duplicate judgment on line {line}.")
            if row["grade"] not in {"0", "1", "2"}:
                raise ValueError(f"Enter a relevance grade of 0, 1, or 2 on line {line}.")
            grades[qid][course.code] = int(row["grade"])
    return grades


def reconcile(first_path, second_path, output_path, index, queries):
    if first_path.resolve() == second_path.resolve():
        raise ValueError("Supply two independently graded worksheets.")
    first = read_grades(first_path, index, queries)
    second = read_grades(second_path, index, queries)
    rows = []
    disagreements = 0
    for qid, query in queries.items():
        if first[qid].keys() != second[qid].keys():
            raise ValueError(f"The reviewers graded different sets of courses for {qid}.")
        for code in sorted(first[qid]):
            a, b = first[qid][code], second[qid][code]
            c = index.by_alias[code]
            rows.append((qid, query, code, c.title, c.description, c.source_url,
                         a, b, a if a == b else ""))
            disagreements += a != b
    with output_path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow((*FIELDS[:-1], "reviewer_a", "reviewer_b", "grade"))
        writer.writerows(rows)
    print(f"Saved both ratings for {len(rows)} pairs; discuss the {disagreements} blank final grades.")


def metrics_at_five(ranked_codes, judgments):
    grades = [judgments[code] for code in ranked_codes[:5]]
    ideal = sorted(judgments.values(), reverse=True)[:5]

    def dcg(values):
        return sum((2**grade - 1) / log2(rank + 1) for rank, grade in enumerate(values, start=1))

    idcg = dcg(ideal)
    return sum(grade > 0 for grade in grades) / 5, dcg(grades) / idcg if idcg else 0.0


def score(index, queries, judgments):
    results = {method: [] for method in METHODS}
    for qid, query in queries.items():
        for method in METHODS:
            codes = [m.course.code for m in index.search(query, method=method)]
            missing = set(codes) - judgments[qid].keys()
            if missing:
                raise ValueError(f"{qid} ({method}) needs judgments for {', '.join(sorted(missing))}.")
            results[method].append((qid, *metrics_at_five(codes, judgments[qid])))
    print("query_id  method      Precision@5  nDCG@5")
    for method, rows in results.items():
        for qid, precision, ndcg in rows:
            print(f"{qid:9} {method:10}  {precision:9.3f}  {ndcg:.3f}")
    for method, rows in results.items():
        print(f"Mean      {method:10}  {mean(p for _, p, _ in rows):9.3f}  {mean(n for _, _, n in rows):.3f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("prepare", "score"):
        actions.add_parser(name).add_argument("worksheet", type=Path)
    merge = actions.add_parser("reconcile", help="Compare two independently graded copies")
    merge.add_argument("reviewer_a", type=Path)
    merge.add_argument("reviewer_b", type=Path)
    merge.add_argument("worksheet", type=Path)
    args = parser.parse_args()
    index = CourseIndex(load_courses())
    queries = read_queries()
    try:
        if args.action == "prepare":
            prepare(args.worksheet, index, queries)
        elif args.action == "reconcile":
            reconcile(args.reviewer_a, args.reviewer_b, args.worksheet, index, queries)
        else:
            score(index, queries, read_grades(args.worksheet, index, queries))
    except (OSError, ValueError, SemanticUnavailable) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
