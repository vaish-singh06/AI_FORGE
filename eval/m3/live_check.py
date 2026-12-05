"""M3 P7: run the manual test plan TC-M3.1 to TC-M3.7 against a running stack.

    eval "$(./scripts/e2e-user.sh)"
    uv run --project backend python eval/m3/live_check.py [--base URL] [--internet]

Uses the dev mock search providers and mock pages (``docker compose --profile e2e``). With
``--internet`` TC-M3.3 also fetches a real Wikipedia page and a real vendor pricing page (two
polite requests through FORGE's own fetcher, robots.txt respected). Prints one line per check
and exits non-zero if any fails. Uses a throwaway account; deletes the search keys it adds.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from typing import Any

import httpx

MOCK = "http://mock-llm:8080/pages"
RESULTS: list[tuple[str, bool, str]] = []


def check(tc: str, ok: bool, detail: str) -> None:
    RESULTS.append((tc, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {tc}: {detail}")


class Api:
    def __init__(self, base: str) -> None:
        self.c = httpx.Client(base_url=base, timeout=60)
        token = self.c.get("/api/v1/auth/csrf").json()["csrf_token"]
        self.h = {"X-CSRF-Token": token, "Origin": base}

    def get(self, path: str) -> Any:
        r = self.c.get(path)
        r.raise_for_status()
        return r.json()

    def send(self, method: str, path: str, body: Any = None) -> httpx.Response:
        return self.c.request(method, path, json=body, headers=self.h)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("E2E_BASE_URL", "http://localhost:5173"))
    ap.add_argument("--internet", action="store_true")
    args = ap.parse_args()
    api = Api(args.base)
    r = api.send(
        "POST",
        "/api/v1/auth/login",
        {"email": os.environ["E2E_EMAIL"], "password": os.environ["E2E_PASSWORD"]},
    )
    if r.status_code != 200:
        print(f"sign-in failed: {r.status_code} {r.text[:200]}")
        return 2
    api.h["X-CSRF-Token"] = api.c.cookies.get("forge_csrf") or api.h["X-CSRF-Token"]
    stamp = str(int(time.time()))
    keys = []
    for preset, label in (("mock", f"A {stamp}"), ("mock-brave", f"B {stamp}")):
        r = api.send(
            "POST",
            "/api/v1/search/credentials",
            {"provider": preset, "label": label, "api_key": "live-check-key-0000"},
        )
        keys.append(r.json()["id"])
    project = api.send(
        "POST",
        "/api/v1/projects",
        {"title": "M3 live check", "idea_text": "invoicing for small shops, live M3 check"},
    ).json()
    run = api.send("POST", f"/api/v1/projects/{project['id']}/runs", {"start": False}).json()
    rid = run["id"]

    def fetch(*urls: str) -> list[dict[str, Any]]:
        r = api.send("POST", f"/api/v1/runs/{rid}/sources", {"urls": list(urls)})
        r.raise_for_status()
        return r.json()

    try:
        # TC-M3.1
        q = "open source invoice software for small businesses"
        out = api.send("POST", "/api/v1/search", {"query": q, "n": 10, "run_id": rid}).json()
        res = out["results"]
        check(
            "TC-M3.1",
            len(res) >= 5 and all(x["provider"] and x["rank"] and x["snippet"] for x in res),
            f"{len(res)} results from {out['provider']}, ranks {[x['rank'] for x in res][:5]}…, "
            f"snippet[0]={res[0]['snippet'][:40]!r}",
        )
        # TC-M3.2 (mock: the primary answers 503 for this query; revoked keys: integration test)
        out = api.send(
            "POST", "/api/v1/search", {"query": "provider down " + q, "n": 10, "run_id": rid}
        ).json()
        check(
            "TC-M3.2",
            out["provider"] == "mock-brave" and bool(out["warnings"]),
            f"results from {out['provider']}, warnings {out['warnings']}",
        )
        # TC-M3.3
        spa = fetch(f"{MOCK}/spa.html")[0]
        detail = f"SPA → {spa['status']}: {spa['reason']} (no renderer key on this account)"
        ok = spa["status"] == "unavailable" and spa["reason"] == "js_required"
        if args.internet:
            live = fetch("https://en.wikipedia.org/wiki/Invoice", "https://github.com/pricing")
            detail += "; " + "; ".join(
                f"{x['url']} → {x['status']} {x['reason'] or ''}".strip() for x in live
            )
            srcs = {s["url"]: s for s in api.get(f"/api/v1/runs/{rid}/sources")}
            for x in live:
                s = srcs.get(x["url"])
                if s:
                    words, how = s["word_count"], s["extractor"]
                    detail += f" [{s['tier']} {s['tier_rule']}, {words} words, {how}]"
            ok = ok and all(x["status"] == "ok" for x in live)
        check("TC-M3.3", ok, detail)
        # TC-M3.4
        before = api.get(f"/api/v1/runs/{rid}/retrieval")["fetches_used"]
        a = fetch(f"{MOCK}/research/1.html?live={stamp}")[0]
        b = fetch(f"{MOCK}/research/1.html?live={stamp}&utm_source=x#top")[0]
        after = api.get(f"/api/v1/runs/{rid}/retrieval")["fetches_used"]
        check(
            "TC-M3.4",
            a["status"] == "ok"
            and b["cached"]
            and a["snapshot_id"] == b["snapshot_id"]
            and after - before == 1,
            f"first ok (snapshot {a['snapshot_id'][:12]}…), second cached={b['cached']}, "
            f"HTTP fetches counted: {after - before}",
        )
        # TC-M3.5
        bad = fetch("http://127.0.0.1:8000", "file:///etc/passwd")
        check(
            "TC-M3.5",
            all(x["status"] == "refused" for x in bad),
            "; ".join(f"{x['url']} → refused: {x['reason']}" for x in bad),
        )
        events = api.get(f"/api/v1/runs/{rid}/events")
        refused = [e for e in events if e["type"] == "fetch_refused"]
        check("TC-M3.5 (logged)", len(refused) >= 2, f"{len(refused)} fetch_refused events")
        # TC-M3.6
        fetch(f"{MOCK}/research/2.html?live={stamp}", f"{MOCK}/research/3.html?live={stamp}")
        srcs = {s["url"]: s for s in api.get(f"/api/v1/runs/{rid}/sources")}
        dated = srcs[f"{MOCK}/research/2.html?live={stamp}"]
        undated = srcs[f"{MOCK}/research/3.html?live={stamp}"]
        check(
            "TC-M3.6",
            dated["published_at"] == "2026-09-02" and undated["published_at"] is None,
            f"dated → {dated['published_at']} ({dated['date_source']}); "
            f"undated → {undated['published_at'] or 'unknown'}",
        )
        # TC-M3.7 on a fresh run
        run2 = api.send("POST", f"/api/v1/projects/{project['id']}/runs", {"start": False}).json()
        api.send("PATCH", f"/api/v1/runs/{run2['id']}/retrieval", {"fetch_budget": 3})
        urls = [f"{MOCK}/research/{1 + i % 3}.html?b={stamp}-{i}" for i in range(5)]
        r = api.send("POST", f"/api/v1/runs/{run2['id']}/sources", {"urls": urls}).json()
        statuses = sorted((x["status"], x["reason"]) for x in r)
        ev = [e["type"] for e in api.get(f"/api/v1/runs/{run2['id']}/events")]
        check(
            "TC-M3.7",
            [s for s, _ in statuses].count("ok") == 3
            and [x for x in statuses if x[0] == "refused"] == [("refused", "budget")] * 2
            and ev.count("budget_exhausted") == 1,
            f"{statuses}; budget_exhausted events: {ev.count('budget_exhausted')}",
        )
    finally:
        for k in keys:
            api.send("DELETE", f"/api/v1/search/credentials/{k}")
    failed = [tc for tc, ok, _ in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
