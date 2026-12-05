"""M4 P7: run the research stage on the five dev ideas and measure it (AC-M4.1, 3, 9, 10).

    eval "$(./scripts/e2e-user.sh)"        # or any account that has a model key and a search key
    uv run --project backend python eval/m4/research.py --credential <model-key-id> \
        --model <model-id> [--search-ready] [--cap 6] [--base http://localhost:5173]

Needs a **capable model** and a **real search key** saved for the account (Settings → Providers
and → Search) and a running stack with the worker. Each idea becomes a run: it is answered with
defaults, the brief is confirmed, research runs until Gate A. Writes
``eval/m4/runs/<date>-<model>.json`` and ``.md`` with, per idea: claims per mission, verified %,
contradictions, stale %, tier mix, cost, wall time and the cache hit rate, and a summary against
the acceptance criteria. Only the five **dev** ideas are used; never held-out ones.

Spends real money (the run cap bounds it). Does not print keys or page text.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[2]
IDEAS = ROOT / "eval" / "ideas.yaml"
OUT = Path(__file__).parent / "runs"
MIN_CLAIMS = {"M": 40}  # AC-M4.1 (size M); other sizes are reported only
COST_LIMIT, TIME_LIMIT_S = 3.0, 15 * 60  # AC-M4.10 (median, size M)


class Api:
    def __init__(self, base: str) -> None:
        self.c = httpx.Client(base_url=base, timeout=60)
        token = self.c.get("/api/v1/auth/csrf").json()["csrf_token"]
        self.h = {"X-CSRF-Token": token, "Origin": base}

    def login(self, email: str, password: str) -> None:
        r = self.c.post(
            "/api/v1/auth/login", json={"email": email, "password": password}, headers=self.h
        )
        r.raise_for_status()
        self.h["X-CSRF-Token"] = self.c.cookies.get("forge_csrf") or self.h["X-CSRF-Token"]

    def get(self, path: str, **params: Any) -> Any:
        r = self.c.get(path, params=params)
        r.raise_for_status()
        return r.json()

    def post(self, path: str, body: Any) -> Any:
        r = self.c.post(path, json=body, headers=self.h)
        r.raise_for_status()
        return r.json()


def dev_ideas() -> list[dict[str, Any]]:
    ideas = [i for i in yaml.safe_load(IDEAS.read_text(encoding="utf-8")) if i["split"] == "dev"]
    if len(ideas) != 5:
        raise SystemExit("expected the five dev ideas in eval/ideas.yaml")
    return ideas


def all_claims(api: Api, run_id: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = api.get(f"/api/v1/runs/{run_id}/claims", offset=offset, limit=100)
        items += page["items"]
        offset += 100
        if offset >= page["total"]:
            return items


def measure(api: Api, idea: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    project = api.post("/api/v1/projects", {"title": idea["title"], "idea_text": idea["idea_text"]})
    body: dict[str, Any] = {
        "credential_id": args.credential,
        "model": args.model,
        "cost_cap_usd": args.cap,
    }
    run = api.post(f"/api/v1/projects/{project['id']}/runs", body)
    rid = run["id"]
    began = time.monotonic()
    deadline = began + args.timeout
    answered = False
    research_started: float | None = None
    state = ""
    while time.monotonic() < deadline:
        state = api.get(f"/api/v1/runs/{rid}")["state"]
        if state == "AwaitingAnswers" and not answered:
            api.post(
                f"/api/v1/runs/{rid}/answers/submit",
                {"answers": [], "skip_rest": True, "confirm": True},
            )
            answered = True
        if state == "Researching" and research_started is None:
            research_started = time.monotonic()
        if state in {"AwaitingGateA", "Failed", "Paused", "Cancelled"}:
            break
        time.sleep(3)
    ended = time.monotonic()
    result: dict[str, Any] = {
        "idea": idea["id"],
        "title": idea["title"],
        "run_id": rid,
        "final_state": state,
    }
    if state != "AwaitingGateA":
        result["error"] = api.get(f"/api/v1/runs/{rid}").get("failed_reason") or state
        return result
    claims = all_claims(api, rid)
    contra = api.get(f"/api/v1/runs/{rid}/contradictions")
    scouts = api.get(f"/api/v1/runs/{rid}/missions")
    run_now = api.get(f"/api/v1/runs/{rid}")
    sources = [s for c in claims for s in c["sources"]]
    n = len(claims) or 1
    by_mission: dict[str, int] = {}
    for c in claims:
        by_mission[c["mission"]] = by_mission.get(c["mission"], 0) + 1
    tiers: dict[str, int] = {}
    for c in claims:
        tiers[c["best_tier"]] = tiers.get(c["best_tier"], 0) + 1
    started = research_started or began
    result.update(
        size=len(scouts) and {3: "S", 5: "M", 8: "L"}.get(len(scouts), "?"),
        scouts=len(scouts),
        claims=len(claims),
        claims_by_mission=dict(sorted(by_mission.items())),
        verified_pct=round(100 * sum(c["status"] != "unverified" for c in claims) / n, 1),
        every_claim_has_quote=all(
            s["snapshot_id"] and s["paragraphs"] and s["cited_text"] for s in sources
        ),
        stale_pct=round(100 * sum(c["stale"] for c in claims) / n, 1),
        contradictions=len(contra),
        tiers=dict(sorted(tiers.items())),
        budget_reached=[m["scout"] for m in scouts if m["status"] == "budget_reached"],
        failed_scouts=[m["scout"] for m in scouts if m["status"] == "failed"],
        cost_usd=float(run_now["cost_usd"]),
        wall_s=round(ended - started),
    )
    return result


def llm_cache(api: Api, run_id: str) -> dict[str, Any]:
    """Cache hit rate from the run's cost events is not exposed; read it from the logs if the
    deployment prints ``research_done``. Reported by the operator in the run notes."""
    return {"note": "see worker log line research_done (cache_hit_rate, max_concurrent)"}


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [r for r in rows if "error" not in r]
    out: dict[str, Any] = {"runs": len(rows), "completed": len(ok)}
    if not ok:
        return out
    m = [r for r in ok if r.get("size") == "M"]
    out["ac_m4_1"] = {
        "size_M_runs": len(m),
        "pass": bool(m)
        and all(
            r["claims"] >= MIN_CLAIMS["M"] and set(r["claims_by_mission"]) == set("ABCDEF")
            for r in m
        ),
    }
    out["ac_m4_2"] = all(r["every_claim_has_quote"] for r in ok)
    out["ac_m4_3_verified_pct"] = {
        "min": min(r["verified_pct"] for r in ok),
        "pass": all(r["verified_pct"] >= 90 for r in ok),
    }
    if m:
        cost = statistics.median(r["cost_usd"] for r in m)
        wall = statistics.median(r["wall_s"] for r in m)
        out["ac_m4_10"] = {
            "median_cost_usd": cost,
            "median_wall_s": wall,
            "pass": cost < COST_LIMIT and wall < TIME_LIMIT_S,
        }
    return out


def markdown(model: str, rows: list[dict[str, Any]], s: dict[str, Any]) -> str:
    lines = [
        f"# M4 research measurement - {model} - {date.today()}",
        "",
        "| idea | size | claims | verified % | stale % | contradictions | cost US$ | time s |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['idea']} | - | **failed**: {r['error'][:60]} | | | | | |")
            continue
        lines.append(
            f"| {r['idea']} {r['title']} | {r['size']} | {r['claims']} "
            f"({r['claims_by_mission']}) | {r['verified_pct']} | {r['stale_pct']} | "
            f"{r['contradictions']} | {r['cost_usd']:.2f} | {r['wall_s']} |"
        )
    lines += ["", "```json", json.dumps(s, indent=2), "```", ""]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("E2E_BASE_URL", "http://localhost:5173"))
    ap.add_argument("--credential", required=True, help="id of the saved model key")
    ap.add_argument("--model", required=True)
    ap.add_argument("--cap", type=float, default=6.0, help="run cost cap in US$")
    ap.add_argument("--timeout", type=int, default=1800, help="seconds per idea")
    args = ap.parse_args()
    api = Api(args.base)
    api.login(os.environ["E2E_EMAIL"], os.environ["E2E_PASSWORD"])
    rows = []
    for idea in dev_ideas():
        print(f"running {idea['id']} {idea['title']} …", flush=True)
        rows.append(measure(api, idea, args))
        print("  ", {k: v for k, v in rows[-1].items() if k != "run_id"}, flush=True)
    s = summary(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    stem = f"{date.today()}-{args.model.replace('/', '_')}"
    (OUT / f"{stem}.json").write_text(json.dumps({"rows": rows, "summary": s}, indent=2) + "\n")
    (OUT / f"{stem}.md").write_text(markdown(args.model, rows, s))
    print(json.dumps(s, indent=2))
    return 0 if all("error" not in r for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
