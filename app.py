"""Run the local CourseCompass web interface or a single command-line search."""

import argparse
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlencode
from wsgiref.simple_server import make_server

from coursecompass import CourseIndex, load_courses


TEMPLATE = Path(__file__).with_name("search.html").read_text(encoding="utf-8")
EXAMPLES = ("design experiments", "find patterns in text", "make music with computers")


def result_card(match):
    course = match.course
    aliases = ", ".join(code for code in course.aliases if code != course.code)
    cross_list = f"<small>Also listed as {escape(aliases)}</small>" if aliases else ""
    excerpt = escape(match.excerpt or "The catalog provides no description for this course.")
    note = "<small>Limited catalog description</small>" if course.low_content else ""
    return f"""
    <li><article>
      <div class="meta"><b>{escape(course.code)}</b> <span>Last seen {escape(course.term.title())}</span></div>
      <h3><a href="{escape(course.source_url)}">{escape(course.title)}</a></h3>
      {cross_list}<p>{excerpt}</p>{note}
      <details><summary>Prerequisites</summary><p>{escape(course.prerequisites or "Not listed in this catalog record.")}</p></details>
    </article></li>"""


def web_app(index):
    examples = " · ".join(
        f'<a href="?{escape(urlencode({"q": example}))}">{escape(example)}</a>'
        for example in EXAMPLES
    )

    def respond(environ, start_response):
        if environ["PATH_INFO"] != "/":
            start_response("404 Not Found", [("Content-Type", "text/plain")])
            return [b"Page not found"]
        query = parse_qs(environ["QUERY_STRING"]).get("q", [""])[0].strip()[:500]
        results = ""
        if query:
            matches = index.search(query)
            if matches:
                cards = "".join(result_card(match) for match in matches)
                results = f'<h2>Top matches <span>({len(matches)})</span></h2><ol>{cards}</ol>'
            else:
                results = "<h2>No matching courses</h2><p>Try a topic from a course description or a course number such as CS 410.</p>"
        page = TEMPLATE.format_map(dict(query=escape(query), results=results, examples=examples))
        start_response("200 OK", [("Content-Type", "text/html; charset=utf-8")])
        return [page.encode("utf-8")]

    return respond


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", help="Print the top five results and exit")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    index = CourseIndex(load_courses())
    if args.query is not None:
        matches = index.search(args.query)
        for rank, match in enumerate(matches, start=1):
            course = match.course
            print(f"{rank}. {course.code} | {course.title}")
            print(match.excerpt or "No catalog description.")
            print(f"Prerequisites: {course.prerequisites or 'Not listed in the catalog record.'}")
            print(course.source_url, end="\n\n")
        if not matches:
            print("No matching courses.")
        return
    with make_server("127.0.0.1", args.port, web_app(index)) as server:
        print(f"CourseCompass is running at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
