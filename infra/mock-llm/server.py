"""A tiny OpenAI-compatible endpoint for end-to-end tests (Compose profile ``e2e``).

Not a language model: it lists one model and answers every chat request with fixed JSON.
It lets CI exercise "add a key → validate → list models → start a run" with no vendor
account and no model download. Keys: ``bad-key`` is rejected; anything else is accepted.

It also mocks two search APIs for M3 (SEARCH_MOCK_URL=http://mock-llm:8080): Tavily
(``POST /tavily/search``, bearer key) and Brave (``GET /brave/res/v1/web/search``). The query
"no results please" returns nothing and a query containing "provider down" makes the Tavily
mock answer 503, so the fallback to the Brave mock can be shown; key ``bad-key`` is rejected.

It also serves a sample idea page at ``/pages/idea.html`` and a redirect to the cloud metadata
address at ``/pages/redirect-metadata``, for the M2 link-input tests (FETCH_ALLOWED_HOSTS).
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELS = {"object": "list", "data": [{"id": "mock-small", "object": "model"}]}
IDEA_PAGE = (
    "<html><head><title>Hostel bill splitting</title></head><body><article>"
    "<h1>Hostel bill splitting</h1>"
    + "<p>Roommates in college hostels share the mess bill, groceries and electricity. "
    "Most groups track it on paper or in chats and argue about who still owes money.</p>" * 4
    + "</article></body></html>"
).encode()


def _search_items(query: str) -> list[dict[str, str]]:
    if "no results" in query.lower():
        return []
    words = [w for w in query.lower().split() if w.isalnum()][:3] or ["topic"]
    slug = "-".join(words)
    return [
        {
            "url": f"https://example.org/{slug}/{i}",
            "title": f"{' '.join(words).title()} — source {i}",
            "content": f"Mock result {i} about {' '.join(words)}.",
            "published_date": f"2026-11-{10 + i:02d}",
        }
        for i in range(1, 8)
    ]


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: object) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authorised(self) -> bool:
        if self.headers.get("Authorization") == "Bearer bad-key":
            self._send(401, {"error": {"message": "invalid api key"}})
            return False
        return True

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, {"ok": True})
        elif self.path == "/pages/idea.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(IDEA_PAGE)))
            self.end_headers()
            self.wfile.write(IDEA_PAGE)
        elif self.path == "/pages/redirect-metadata":
            self.send_response(302)
            self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path.startswith("/brave/res/v1/web/search"):
            from urllib.parse import parse_qs, urlsplit

            if self.headers.get("X-Subscription-Token") in (None, "", "bad-key"):
                self._send(401, {"error": "invalid token"})
                return
            q = parse_qs(urlsplit(self.path).query).get("q", [""])[0]
            items = [
                {"url": i["url"].replace("example.org", "brave.example.org"), "title": i["title"],
                 "description": i["content"]}
                for i in _search_items(q)
            ]  # fmt: skip
            self._send(200, {"web": {"results": items}} if items else {"query": {"original": q}})
        elif self.path == "/v1/models":
            if self._authorised():
                self._send(200, MODELS)
        else:
            self._send(404, {"error": {"message": "not found"}})

    def do_POST(self) -> None:
        length = min(int(self.headers.get("Content-Length") or 0), 1_000_000)
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/tavily/search":
            if self.headers.get("Authorization") == "Bearer bad-key":
                self._send(401, {"detail": {"error": "Unauthorized: missing or invalid API key."}})
                return
            if "provider down" in str(body.get("query", "")).lower():
                self._send(503, {"detail": "unavailable"})
                return
            items = _search_items(str(body.get("query", "")))[: int(body.get("max_results", 5))]
            self._send(200, {"query": body.get("query"), "results": items})
            return
        if self.path != "/v1/chat/completions":
            self._send(404, {"error": {"message": "not found"}})
            return
        if self._authorised():
            self._send(
                200,
                {
                    "model": body.get("model", "mock-small"),
                    "choices": [
                        {
                            "message": {"content": json.dumps({"answer": "mock"})},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                },
            )

    def log_message(self, *args: object) -> None:  # quiet
        return


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()  # noqa: S104 - container only
