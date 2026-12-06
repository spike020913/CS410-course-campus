# CourseCompass

CourseCompass helps UIUC students discover courses by describing what they want to learn. It searches the CS, STAT, and INFO records in the included Spring 2025–Fall 2026 catalog snapshot. Each result links to the catalog entry for the displayed term.

## Run CourseCompass

From the repository root, create a virtual environment, install the CPU inference dependencies, and download the fixed MiniLM checkpoint once. This project was tested with 64-bit Python 3.14 on Windows and SQLite with FTS5 enabled. Keep the included catalog CSV beside the Python files.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe semantic.py
.\.venv\Scripts\python.exe app.py
```

**macOS or Linux**

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python semantic.py
python app.py
```

Open [CourseCompass on localhost](http://127.0.0.1:8000/). On later runs, repeat only the final command. Stop the server with Ctrl+C. If port 8000 is in use, run `app.py --port 8001` with the same interpreter and open port 8001. The first semantic or hybrid query in a process builds the course embeddings. Subsequent queries reuse them in memory. After setup, queries and course data stay on the local machine.

## Try the three rankings

1. Enter **How do search engines find the right web pages?** Leave **Hybrid (both)** selected and press **Search**. Open a course title to inspect the UIUC source or expand **Prerequisites**.
2. Select **Semantic (meaning)** and search again. In our run, CS 510 (Advanced Information Retrieval) and CS 410 (Text Information Systems) ranked first and second. Switching to **BM25 (keywords)** put CS 469 (Computational Advertising Infrastructure) first.
3. Try **STAT361** in any mode to open the canonical CS 361 record. Try **CS 498** to inspect the special-topics record and its term-specific schedule.

The CLI uses the same search code. In the examples below, `python` refers to the virtual environment interpreter. On Windows you can use `.\.venv\Scripts\python.exe` directly.

```sh
python app.py --method hybrid --query "I want to make music with computers"
python app.py --method semantic --query "How do search engines find the right web pages?"
python app.py --method bm25 --query "design experiments"
```

BM25 also works with just Python and SQLite FTS5. To open the website with BM25 selected by default, run `python app.py --method bm25`.

## How retrieval works

Both rankers always use the course title. After cross-listing resolution, if the trimmed catalog description is under 40 characters, the loader uses the raw description from the same row when it is longer. BM25 indexes the title and selected description in separate weighted fields, and MiniLM encodes them together. A course with two empty descriptions remains searchable by title. Among the 253 courses, 43 have short descriptions and 42 receive longer raw text. Some raw text adds only cross-listing or enrollment information.

- **Catalog.** `coursecompass.py` merges connected cross-listings, including one-sided references. It chooses a representative record with a substantive description where available and keeps that record's prerequisites, last-seen term, and source together. The 256 rows yield 253 searchable courses. A complete course number takes precedence over ranked search.
- **BM25.** An in-memory SQLite FTS5 index searches the title and description with English Porter stemming. Title matches receive weight 3 and description matches weight 1. The query uses its non-stopword terms and FTS5 returns a matching description excerpt.
- **Semantic.** `semantic.py` encodes each title plus description and each English query with a pretrained MiniLM sentence encoder. ONNX Runtime runs the quantized model on CPU. The encoder truncates to 256 tokens, mean-pools token vectors using the attention mask, and normalizes each 384-dimensional vector. A dot product therefore gives cosine similarity. For a long result description, the display selects the most similar overlapping 36-word passage. Setup checks SHA-256 digests before replacing either model file. [MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
- **Hybrid.** Reciprocal rank fusion combines the first 20 BM25 and semantic hits for the top-five display. Each method contributes `1 / (60 + rank)` to each course it retrieves, starting at rank 1. The five largest totals are displayed, with ties broken by course code.
- **Interface.** `app.py` serves `search.html` on localhost and also supports single-query CLI searches. Generic special-topics records link to their last-seen schedule. The supplied CSV has no section titles or term-by-term history, so CS 498 is indexed as *Special Topics*. Recurring named sections would require section-level records.

## Evaluate the three methods

Give two reviewers separate copies of [the prepared worksheet](evaluation/pooled_judgments.csv), or generate a fresh one for the bundled [16 queries](evaluation/queries.csv).

```sh
python evaluate.py prepare judgments.csv
```

The supplied worksheet contains **154 distinct query/course pairs** from 240 ranking positions (16 queries × 3 methods × 5 results). Each query's candidates appear in course-code order, with rank and retrieval method hidden. Two team members independently grade every candidate for each assigned query using the rubric below. Save the two completed copies as `reviewer_a.csv` and `reviewer_b.csv`.

| Grade | Evidence in the course title or description |
| --- | --- |
| 2 | The course directly teaches the requested skill or treats it as a central topic. For a query about building a search engine, a course focused on information retrieval qualifies. |
| 1 | The course explicitly teaches a useful part of the goal, but the main focus is elsewhere. A web advertising course that covers web search qualifies for partial credit on the same query. |
| 0 | The record offers no specific evidence for the goal. A shared word, prerequisite, or generic independent-study title alone earns zero. |

A specific title can establish relevance when the description is sparse. Both reviewers should use the same catalog snapshot. Reconcile the two files, discuss each disagreement using a phrase from the course record, and enter an agreed 0, 1, or 2 in each blank `grade` cell in `consensus.csv`. The file preserves both original ratings and fills in agreements automatically.

```sh
python evaluate.py reconcile reviewer_a.csv reviewer_b.csv consensus.csv
python evaluate.py score consensus.csv
python -m unittest -v
```

The scorer prints per-query and macro-average scores for BM25, semantic, and hybrid. Precision@5 counts grades 1 and 2 as relevant and divides by five. nDCG@5 uses exponential gain and the five best grades in the common pool as the ideal ranking. Zero ideal gain yields zero nDCG. Blank, duplicate, or missing top-five judgments produce an error. The distributed worksheet leaves the grades for human reviewers.

These 16 hand-written queries are case studies. Precision@5 and nDCG@5 summarize performance on this set and cannot establish how the methods perform across all UIUC student interests. For the clinical-dropout query (q08), semantic search now ranks STAT 434 (Survival Analysis) first, but CS 397 (Individual Study) still appears in the top five. For the customer-review query (q01), none of the methods retrieved CS 410 or CS 447 in the top five. Aggregate comparisons require the completed judgments.

## November progress report

<details>
<summary>Original 75% milestone</summary>

We estimate that CourseCompass is about 75% complete. A student can now enter a learning goal in a local web interface, see up to five courses ranked by BM25, and inspect a catalog excerpt, the listed prerequisites, and the original UIUC course page. The supplied CSV contains 256 records across three departments. After resolving cross-listings, we index 253 distinct courses. For example, a search for STAT 361 opens the fuller CS 361 record. We also flag records with limited descriptions so students can tell when the catalog offers little evidence for a match.

We drafted 12 student-style queries and ran them through the baseline. For “I want to make music with computers,” the first two results were INFO 448 (Computer Music) and INFO 424 (Musical Informatics). The query about analyzing customer reviews exposed a vocabulary gap. Neither CS 410 (Text Information Systems) nor CS 447 (Natural Language Processing) appeared in the top five. These examples give us a concrete comparison to revisit when semantic search is available. The evaluation script can prepare a grading worksheet and calculate Precision@5 and nDCG@5 once the team supplies relevance judgments.

**Remaining 25%.** We will encode course titles, descriptions, and queries with a pretrained sentence embedding model, then test a hybrid ranking that combines its results with BM25. For each of the 12 queries, we will pool and deduplicate the top five courses from all three methods. Team members will grade the pooled courses against the learning goal and resolve disagreements before calculating the final metrics. We will compare the rankings on the same judgments and use examples such as the customer-review query to explain where semantic matching helps and where it introduces unrelated courses.

</details>
