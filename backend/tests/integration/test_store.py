"""M3 P3: snapshot store, reuse, fetch budget, replay, isolation (AC-P3.1 to AC-P3.6)."""

from __future__ import annotations

import asyncio
import random
import socket
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.core import secrets
from forge.core.config import Settings
from forge.models import ProviderCredential, Run, RunEvent, RunInput
from forge.models.evidence import (
    ClaimSource,
    RunSource,
    Snapshot,
    SnapshotParagraph,
    Source,
)
from forge.models.providers import secret_context
from forge.retrieval import service as retrieval
from forge.retrieval.fetch import FetchPolicy
from forge.retrieval.pages import PageFetcher, PageOutcome
from forge.retrieval.store import (
    Recording,
    RecordingPages,
    ReplayPages,
    RunRetriever,
    purge_unlinked,
    split_paragraphs,
)
from forge.retrieval.text import sha256_text
from tests.integration.conftest import login
from tests.integration.pipeline_helpers import new_run
from tests.unit.test_pages import ARTICLE, SPA, html, resolve

F = async_sessionmaker[AsyncSession]
pytestmark = pytest.mark.asyncio


def article(n: int) -> str:
    return ARTICLE.replace("Invoice tools", f"Invoice tools {n}").replace("number ", f"number {n}-")


class Site(httpx.AsyncBaseTransport):
    """Public pages on ``*.example``; counts page requests (robots.txt excluded)."""

    def __init__(self) -> None:
        self.requests: list[str] = []
        self.robots = "User-agent: *\nDisallow: /private\n"

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, headers={"content-type": "text/plain"},
                                  content=self.robots.encode())  # fmt: skip
        self.requests.append(request.headers["Host"] + request.url.raw_path.decode())
        if request.url.path.startswith("/spa"):
            return html(SPA)
        if request.url.path.startswith("/gone"):
            return html("<p>no</p>", 404)
        seed = sum(map(ord, request.headers["Host"] + request.url.path))
        return html(article(seed))


def live(site: Site, **kw: Any) -> PageFetcher:
    return PageFetcher(FetchPolicy(timeout_s=5), resolver=resolve, transport=site, **kw)


async def events(factory: F, run_id: uuid.UUID, type_: str) -> list[RunEvent]:
    async with factory() as s:
        return list(
            await s.scalars(
                select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.type == type_)
            )
        )


async def test_same_url_with_noise_is_fetched_once(session_factory: F) -> None:  # AC-P3.1
    run = await new_run(session_factory)
    site = Site()
    urls = [
        "https://news.example/a",
        "https://news.example/a?utm_source=x&utm_campaign=y",
        "https://NEWS.example:443/a#section-2",
        "https://news.example/a?fbclid=123",
    ]
    async with session_factory() as s, s.begin():
        r = RunRetriever(s, run.id, live(site))
        outs = await r.get_many(urls)  # concurrently, too
        again = await r.get(urls[0])
    assert site.requests == ["news.example/a"]  # one HTTP request
    assert len({o.snapshot_id for o in [*outs, again]}) == 1 and outs[0].snapshot_id
    assert sum(o.cached for o in outs) == 3 and again.cached
    async with session_factory() as s:
        assert await s.scalar(select(func.count()).select_from(Snapshot)) == 1
        assert await s.scalar(select(func.count()).select_from(Source)) == 1
        assert await s.scalar(select(func.count()).select_from(RunSource)) == 1
        assert (await s.get(Run, run.id)).fetches_used == 1  # type: ignore[union-attr]
    added = await events(session_factory, run.id, "source_added")
    assert len(added) == 1 and added[0].data["tier"] == "T4"


async def test_recent_public_fetch_is_reused_across_runs(session_factory: F) -> None:  # D10
    a = await new_run(session_factory, email="a@example.com")
    b = await new_run(session_factory, email="b@example.com")
    site = Site()
    async with session_factory() as s, s.begin():
        first = await RunRetriever(s, a.id, live(site)).get("https://docs.example/x")
    async with session_factory() as s, s.begin():
        second = await RunRetriever(s, b.id, live(site)).get("https://docs.example/x?utm_id=1")
    assert len(site.requests) == 1 and second.cached
    assert first.source_id == second.source_id and first.snapshot_id == second.snapshot_id
    async with session_factory() as s:
        assert (await s.get(Run, b.id)).fetches_used == 0  # type: ignore[union-attr]
    # Older than 7 days → fetched again.
    async with session_factory() as s, s.begin():
        await s.execute(update(Source).values(fetched_at=datetime.now(UTC) - timedelta(days=8)))
    c = await new_run(session_factory, email="c@example.com")
    async with session_factory() as s, s.begin():
        third = await RunRetriever(s, c.id, live(site)).get("https://docs.example/x")
    assert len(site.requests) == 2 and not third.cached
    assert third.snapshot_id == first.snapshot_id  # same text → same snapshot row


async def test_every_snapshot_id_is_hash_of_stored_text(session_factory: F) -> None:  # AC-P3.2
    run = await new_run(session_factory)
    rng = random.Random(3)  # noqa: S311 - test data, not secrets

    class Random(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            words = ["invoice", "café", "tax", "表", "free", "export", "bill"]
            paras = "".join(
                "<p>"
                + " ".join(rng.choice(words) for _ in range(rng.randint(30, 80)))
                + f" {i}</p>"
                for i in range(rng.randint(3, 9))
            )
            return html(f"<html><body><article><h1>T</h1>{paras}</article></body></html>")

    async with session_factory() as s, s.begin():
        await s.execute(update(Run).where(Run.id == run.id).values(fetch_budget=60))
        r = RunRetriever(s, run.id, live(Random()))  # type: ignore[arg-type]
        outs = await r.get_many([f"https://r{i}.example/p" for i in range(40)])
    assert sum(o.status == "ok" for o in outs) >= 35
    async with session_factory() as s:
        snaps = list(await s.scalars(select(Snapshot)))
        assert len(snaps) >= 35
        for snap in snaps:
            assert snap.id == sha256_text(snap.text)
            paras = list(
                await s.scalars(
                    select(SnapshotParagraph)
                    .where(SnapshotParagraph.snapshot_id == snap.id)
                    .order_by(SnapshotParagraph.n)
                )
            )
            assert [(p.n, p.char_start, p.char_end, p.text) for p in paras] == [
                (p.n, p.char_start, p.char_end, p.text) for p in split_paragraphs(snap.text)
            ]  # AC-P3.4: stored exactly as split, retrievable by (snapshot_id, n)
            assert paras[0].char_start == 0 and paras[-1].char_end == len(snap.text)


async def test_budget_three_of_five_and_caller_continues(session_factory: F) -> None:  # AC-P3.3
    run = await new_run(session_factory)
    site = Site()
    async with session_factory() as s, s.begin():
        await s.execute(update(Run).where(Run.id == run.id).values(fetch_budget=3))
        r = RunRetriever(s, run.id, live(site))
        outs = [await r.get(f"https://b{i}.example/page") for i in range(5)]
        # a refusal (robots) gives its unit back; cached pages cost nothing
        more = await r.get("https://b0.example/page")
    assert [o.status for o in outs] == ["ok", "ok", "ok", "refused", "refused"]
    assert [o.reason for o in outs[3:]] == ["budget", "budget"]
    assert more.status == "ok" and more.cached
    assert len(site.requests) == 3
    exhausted = await events(session_factory, run.id, "budget_exhausted")
    assert len(exhausted) == 1 and exhausted[0].data == {"fetch_budget": 3}
    async with session_factory() as s:
        assert (await s.get(Run, run.id)).fetches_used == 3  # type: ignore[union-attr]


async def test_refusals_are_events_return_budget_and_store_nothing(session_factory: F) -> None:
    run = await new_run(session_factory)  # AC-P2.1 event half
    site = Site()
    async with session_factory() as s, s.begin():
        r = RunRetriever(s, run.id, live(site))
        outs = await r.get_many(
            ["https://ok.example/private/x", "https://box.internal/", "file:///etc/passwd"]
        )
    assert [(o.status, o.reason) for o in outs] == [
        ("refused", "robots"),
        ("refused", "private_address"),
        ("refused", "bad_url"),
    ]
    refused = await events(session_factory, run.id, "fetch_refused")
    assert sorted(e.data["reason"] for e in refused) == ["bad_url", "private_address", "robots"]
    async with session_factory() as s:
        assert await s.scalar(select(func.count()).select_from(Source)) == 0
        assert (await s.get(Run, run.id)).fetches_used == 0  # type: ignore[union-attr]
    assert site.requests == []


async def test_unavailable_pages_are_recorded_with_reason(session_factory: F) -> None:
    run = await new_run(session_factory)
    site = Site()
    async with session_factory() as s, s.begin():
        r = RunRetriever(s, run.id, live(site))
        spa, gone = await r.get_many(["https://app.example/spa", "https://x.example/gone"])
        spa_again = await r.get("https://app.example/spa")
    assert (spa.status, spa.reason, spa.snapshot_id) == ("unavailable", "js_required", None)
    assert (gone.status, gone.reason) == ("unavailable", "not_found")
    assert spa_again.cached and len(site.requests) == 2  # not refetched inside the run


@pytest.fixture
def no_sockets(db_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Any]]:
    """Block every connection except to the test database; record attempts."""
    db = urlsplit(str(db_settings.database_url).replace("+asyncpg", ""))
    allowed = {(db.hostname, db.port)}
    attempts: list[Any] = []
    real_connect = socket.socket.connect
    real_create = asyncio.BaseEventLoop.create_connection

    def guarded(self: socket.socket, address: Any) -> Any:
        if isinstance(address, tuple) and tuple(address[:2]) not in allowed:
            attempts.append(address)
            raise OSError("network blocked in replay")
        return real_connect(self, address)

    async def guarded_create(self: Any, *args: Any, **kw: Any) -> Any:
        host, port = (*args, kw.get("host"), kw.get("port"))[:2]
        if host is not None and (host, port) not in allowed:
            attempts.append((host, port))
            raise OSError("network blocked in replay")
        return await real_create(self, *args, **kw)

    monkeypatch.setattr(socket.socket, "connect", guarded)
    monkeypatch.setattr(asyncio.BaseEventLoop, "create_connection", guarded_create)
    yield attempts


async def test_replay_with_sockets_blocked_gives_identical_snapshots(
    session_factory: F, owner_engine: Any, no_sockets: list[Any]
) -> None:  # AC-P3.5
    urls = ["https://one.example/a", "https://two.example/b", "https://app.example/spa"]
    recording = Recording()
    run = await new_run(session_factory, email="rec@example.com")
    async with session_factory() as s, s.begin():
        recorded = await RunRetriever(s, run.id, RecordingPages(live(Site()), recording)).get_many(
            urls
        )
    async with session_factory() as s:
        before = {x.id: x.text for x in await s.scalars(select(Snapshot))}
    async with owner_engine.begin() as conn:  # wipe the store: replay must not lean on it
        await conn.exec_driver_sql("TRUNCATE sources, snapshots CASCADE")
    replay_run = await new_run(session_factory, email="replay@example.com")
    async with session_factory() as s, s.begin():
        replayed = await RunRetriever(s, replay_run.id, ReplayPages(recording)).get_many(urls)
        missing = await RunRetriever(s, replay_run.id, ReplayPages(recording)).get(
            "https://not-recorded.example/"
        )
    async with session_factory() as s:
        after = {x.id: x.text for x in await s.scalars(select(Snapshot))}
    assert [(o.status, o.reason, o.snapshot_id) for o in replayed] == [
        (o.status, o.reason, o.snapshot_id) for o in recorded
    ]
    assert after == before and len(after) == 2
    assert missing.reason == "not_recorded"
    assert no_sockets == []  # nothing tried to reach the network


async def test_private_inputs_never_enter_the_shared_store(
    session_factory: F, make_client: Callable[..., Any], db_settings: Settings, make_user: Any
) -> None:  # AC-P3.6
    from forge.main import create_app

    alice_run = await new_run(session_factory, email="alice3@example.com")
    secret_text = "Alice's private plan: undercut Crater by 40% in Pune. " * 10
    async with session_factory() as s, s.begin():
        s.add(RunInput(run_id=alice_run.id, kind="text", name="notes", text=secret_text,
                       sha256=sha256_text(secret_text), size_bytes=len(secret_text)))  # fmt: skip
        out = await RunRetriever(s, alice_run.id, live(Site())).get("https://pub.example/a")
    async with session_factory() as s:
        texts = [t for t in await s.scalars(select(Snapshot.text))]
        assert texts and all("private plan" not in t for t in texts)
        assert not await s.scalar(select(func.count()).select_from(Source).where(
            Source.url.not_like("https://%")))  # fmt: skip
    # Another user: 404 on every snapshot route of Alice's run, even knowing the hash.
    await make_user("mallory@example.com")
    app = create_app(db_settings)
    sid = out.snapshot_id
    base = f"/api/v1/runs/{alice_run.id}"
    routes = ["/sources", f"/snapshots/{sid}", f"/snapshots/{sid}/paragraphs",
              f"/snapshots/{sid}/paragraphs/1"]  # fmt: skip
    async for api in make_client(app):
        assert (await login(api, "mallory@example.com")).status_code == 200
        for route in routes:
            r = await api.get(base + route)
            assert r.status_code == 404, route
            assert sid not in r.text
        # Mallory's own run cannot reach Alice's snapshot by hash either.
        mallory_run = await new_run(session_factory, email="m2@example.com")
        r = await api.get(f"/api/v1/runs/{mallory_run.id}/snapshots/{sid}")
        assert r.status_code == 404


async def test_owner_reads_sources_snapshot_and_paragraphs(
    session_factory: F, make_client: Callable[..., Any], db_settings: Settings, make_user: Any
) -> None:  # AC-P3.4 via the API
    from forge.main import create_app
    from forge.models import Project

    user = await make_user("owner3@example.com")
    async with session_factory() as s, s.begin():
        project = Project(owner_id=user.id, title="T", idea_text="idea")
        s.add(project)
        await s.flush()
        from forge.pipeline import service as pipeline

        run = await pipeline.create_run(s, project, __import__("decimal").Decimal("5"))
        run_id = run.id
        out = await RunRetriever(s, run_id, live(Site())).get("https://pub.example/a")
    sid = out.snapshot_id
    app = create_app(db_settings)
    async for api in make_client(app):
        assert (await login(api, "owner3@example.com")).status_code == 200
        sources = (await api.get(f"/api/v1/runs/{run_id}/sources")).json()
        assert len(sources) == 1 and sources[0]["snapshot_id"] == sid
        assert sources[0]["status"] == "ok" and sources[0]["word_count"] > 50
        snap = (await api.get(f"/api/v1/runs/{run_id}/snapshots/{sid}")).json()
        assert snap["id"] == sha256_text(snap["text"])
        paras = (await api.get(f"/api/v1/runs/{run_id}/snapshots/{sid}/paragraphs")).json()
        assert paras[0]["n"] == 1 and paras[-1]["char_end"] == len(snap["text"])
        p2 = (await api.get(f"/api/v1/runs/{run_id}/snapshots/{sid}/paragraphs/2")).json()
        assert p2 == paras[1]
        assert (
            await api.get(f"/api/v1/runs/{run_id}/snapshots/{sid}/paragraphs/999")
        ).status_code == 404
        assert (await api.get(f"/api/v1/runs/{run_id}/snapshots/{'0' * 64}")).status_code == 404
        assert (await api.get(f"/api/v1/runs/{run_id}/snapshots/NOTAHASH")).status_code == 422


async def test_purge_removes_only_old_unlinked_sources(session_factory: F) -> None:
    run = await new_run(session_factory)
    async with session_factory() as s, s.begin():
        r = RunRetriever(s, run.id, live(Site()))
        kept = await r.get("https://keep.example/a")
    old = datetime.now(UTC) - timedelta(days=8)
    async with session_factory() as s, s.begin():
        s.add(Snapshot(id=sha256_text("orphan text"), text="orphan text", word_count=2,
                       created_at=old))  # fmt: skip
        s.add(Source(url="https://old.example/", normalised_url="https://old.example/",
                     fetched_at=old, status="unavailable", reason="paywall"))  # fmt: skip
        await s.execute(update(Source).values(fetched_at=old))  # the linked one is old too
        await s.execute(update(Snapshot).values(created_at=old))
    async with session_factory() as s, s.begin():
        n_sources, n_snaps = await purge_unlinked(s)
    assert (n_sources, n_snaps) == (1, 1)
    async with session_factory() as s:
        assert {x.url for x in await s.scalars(select(Source))} == {"https://keep.example/a"}
        assert set(await s.scalars(select(Snapshot.id))) == {kept.snapshot_id}
    _ = ClaimSource  # snapshots cited by a claim are kept as well (checked in the query)


async def test_renderer_only_with_opt_in_and_key(
    session_factory: F, db_settings: Settings
) -> None:  # AC-P2.5 / D13 wiring per run
    run = await new_run(session_factory, email="r@example.com")
    async with session_factory() as s:
        fresh = await s.get(Run, run.id)
        assert fresh is not None
        from forge.models import Project

        owner = (await s.get(Project, fresh.project_id)).owner_id  # type: ignore[union-attr]
        assert await retrieval.renderer_for_run(s, db_settings, fresh, owner) is None
    async with session_factory() as s, s.begin():
        await s.execute(update(Run).where(Run.id == run.id).values(js_renderer_opt_in=True))
    async with session_factory() as s:
        fresh = await s.get(Run, run.id)
        assert await retrieval.renderer_for_run(s, db_settings, fresh, owner) is None  # no key
    key = "_".join(("jina", "3" * 12 + "beef"))
    async with session_factory() as s, s.begin():
        s.add(ProviderCredential(
            user_id=owner, provider="jina", kind="extract", label="J", status="valid",
            key_ciphertext=secrets.encrypt(db_settings, key, secret_context(owner, "jina")),
            key_hint="beef"))  # fmt: skip
    seen: list[httpx.Request] = []

    def jina(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text="# Rendered\n\n" + "Rendered text of the app. " * 20)

    async with session_factory() as s:
        fresh = await s.get(Run, run.id)
        fetcher = await retrieval.page_fetcher_for_run(
            s, db_settings, fresh, owner, transport=httpx.MockTransport(jina), resolver=resolve
        )
    assert fetcher._renderer is not None
    page = await fetcher._renderer("https://app.example/spa")
    assert page.extractor == "jina-reader" and seen[0].headers["Authorization"] == f"Bearer {key}"
    _ = PageOutcome


async def test_socket_guard_catches_real_network(no_sockets: list[Any]) -> None:
    """The replay test's ``no_sockets == []`` means something: a real request is caught."""
    with pytest.raises(httpx.HTTPError):
        async with httpx.AsyncClient() as client:
            await client.get("https://93.184.216.34/", timeout=2)
    assert no_sockets, "guard did not see the connection attempt"


async def test_tier_and_rule_are_stored_with_each_source(session_factory: F) -> None:  # AC-P4.1
    run = await new_run(session_factory)
    async with session_factory() as s, s.begin():
        r = RunRetriever(s, run.id, live(Site()))
        await r.get_many(
            [
                "https://docs.python.org/3/",
                "https://github.com/a/b/issues/1",
                "https://docs.python.org.evil.example/",
            ]
        )
    async with session_factory() as s:
        got = {x.url: (x.tier, x.tier_rule) for x in await s.scalars(select(Source))}
    assert got == {
        "https://docs.python.org/3/": ("T1", "exact:docs.python.org"),
        "https://github.com/a/b/issues/1": ("T3", "path:github.com/*/*/issues"),
        "https://docs.python.org.evil.example/": ("T4", "default"),
    }
