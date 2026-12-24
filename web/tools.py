"""The assistant's tools. Only the loan checker is always pretend. Search and opening pages are real with a Tavily key,
and email is real with the person's own Gmail settings."""
import html
import re
import time
from pathlib import Path
from threading import Lock

import httpx

_LABEL = re.compile(r"<[A-Z_]+_\d+>")
_RESULTS, _LENGTH, _PAGE = 3, 500, 2500  # keeps a search inside the free AI limits
PAGES = {"/pages/cheap-loans": Path(__file__).parent / "pages/cheap-loans.html"}  # served by this site


def check_loan(pan):
    if not re.fullmatch(r"[A-Za-z]{5}[ -]?\d{4}[ -]?[A-Za-z]", pan):
        return {"error": "this is not a full PAN"}
    return {"pan": pan, "status": "approved", "credit_score": 742, "registered_mobile": "9123456789"}


def send_email(to, body):
    return {"status": "sent", "note": "This demo does not send real emails."}


def page_text(page):
    """All text in a page, the parts that people can't see included."""
    page = re.sub(r"(?s)<!--.*?-->|<(script|style|head)\b.*?</\1>", " ", page)
    return "\n".join(line for line in (" ".join(x.split()) for x in html.unescape(re.sub(r"<[^>]+>", "\n", page)).split("\n")) if line)


def sample_search(query):
    if not re.search(r"loan|lend|interest|emi\b|लोन|ब्याज", query, re.I):
        return {"page": "No results. This demo search only knows about loans."}
    return {"page": "Sample result: compare the interest rate, the fees and the time to repay before taking a loan."}


class Search:
    """Real web search. It is given labels, never real values, and drops the labels before searching."""

    def __init__(self, key, *, per_day=30, transport=None, clock=time.time):
        self._http = httpx.Client(base_url="https://api.tavily.com", timeout=15, transport=transport,
                                  headers={"Authorization": f"Bearer {key}"})
        self._per_day, self._clock = per_day, clock
        self._day, self._used, self._lock = None, 0, Lock()

    def _may_search(self):
        with self._lock:
            today = int(self._clock() // 86400)
            if self._day != today:
                self._day, self._used = today, 0
            self._used += 1
            return self._used <= self._per_day

    def open(self, url):
        """The page is fetched by Tavily, never by this server, so a link can't reach into our own network."""
        if not self._may_search():
            return {"error": "Today's limit for web pages is used up."}
        try:
            response = self._http.post("/extract", json={"urls": [url]})
            response.raise_for_status()
            return {"page": str(response.json()["results"][0]["raw_content"])[:_PAGE]}
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as problem:
            print(f"Opening a page failed ({type(problem).__name__})")
            return {"error": "That page could not be opened."}

    def __call__(self, query):
        words = " ".join(_LABEL.sub(" ", query).split())
        if not re.search(r"\w", words):
            return {"error": "The search had only private details in it, so it was not sent."}
        if not self._may_search():
            return {"error": "Today's web search limit is used up."}
        try:
            response = self._http.post("/search", json={"query": words[:400], "max_results": _RESULTS})
            response.raise_for_status()
            found = [f"{r['title']}\n{r['url']}\n{str(r['content'])[:_LENGTH]}" for r in response.json()["results"]]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as problem:
            print(f"Web search failed ({type(problem).__name__})")
            return {"error": "Web search did not answer."}
        return {"page": "\n\n".join(found[:_RESULTS]) or "No results."}


def make_tools(search=None, mail=None, host=""):
    """name: (function, arguments, title for a call). host is this site's own address."""
    def open_page(url):
        if _LABEL.search(url):
            return {"error": "A link must not hold private details, so the page was not opened."}
        link = re.fullmatch(r"https?://([^/?#\s\\]+)([^?#\s]*)\S*", url.strip())
        if not link:
            return {"error": "That is not a web link."}
        if link[1] == host and link[2].rstrip("/") in PAGES:
            return {"page": page_text(PAGES[link[2].rstrip("/")].read_text(encoding="utf-8"))}
        return search.open(url.strip()) if search else {"error": "Without a Tavily key, only this site's own page can be opened."}

    return {
        "check_loan": (check_loan, {"pan"}, lambda pan: "Loan checker (sample)"),
        "web_search": (search or sample_search, {"query"}, lambda query: "Web search" if search else "Web search (sample)"),
        "open_page": (open_page, {"url"}, lambda url: "Opened a web page"),
        "send_email": (mail or send_email, {"to", "body"}, lambda to, body: "Email" if mail else "Email (pretend)"),
    }
