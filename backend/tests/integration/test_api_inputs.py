"""M2 P1: idea inputs through the API (AC-P1.1, AC-P1.2, AC-P1.3, AC-P1.5)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.core.config import Settings
from forge.intake.inputs import FILE_MAX_BYTES, TOKEN_CAP
from forge.main import create_app
from forge.models import RunEvent, RunInput
from tests.integration.conftest import csrf_headers, login
from tests.pdfs import IDEA_LINES, blank_pdf, encrypted_pdf, text_pdf

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]
F = async_sessionmaker[AsyncSession]
PUBLIC = "93.184.216.34"
IDEA = {"title": "Hostel bills", "idea_text": "Split mess bills between hostel roommates."}
PAGE = (
    b"<html><head><title>Splitwise for hostels</title></head><body><article><p>"
    + b"Hostel roommates split groceries and the mess bill every month. " * 6
    + b"</p></article></body></html>"
)


async def fake_dns(host: str, port: int) -> Sequence[str]:
    table = {"ideas.example": [PUBLIC], "private.example": ["10.0.0.5"]}
    if host not in table:
        raise OSError("NXDOMAIN")
    return table[host]


def site(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/redirect-private":
        return httpx.Response(302, headers={"location": "http://169.254.169.254/"})
    if path == "/binary":
        return httpx.Response(200, headers={"content-type": "application/zip"}, content=b"PK")
    if path.startswith("/page"):
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=PAGE + path.encode()
        )
    return httpx.Response(404)


@pytest_asyncio.fixture
async def client(
    db_settings: Settings, make_client: Callable[..., Any], clean_db: None
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(db_settings)
    app.state.fetch_resolver = fake_dns
    app.state.fetch_transport = httpx.MockTransport(site)
    async for c in make_client(app):
        yield c


async def _user(client: httpx.AsyncClient, make_user: Callable[..., Any], email: str) -> None:
    await make_user(email)
    assert (await login(client, email)).status_code == 200


async def _draft(client: httpx.AsyncClient) -> str:
    p = await client.post("/api/v1/projects", json=IDEA, headers=csrf_headers(client))
    r = await client.post(
        f"/api/v1/projects/{p.json()['id']}/runs",
        json={"start": False},
        headers=csrf_headers(client),
    )
    assert r.status_code == 201, r.text
    assert r.json()["state"] == "Draft"
    return str(r.json()["id"])


async def _link(client: httpx.AsyncClient, run_id: str, url: str) -> httpx.Response:
    return await client.post(
        f"/api/v1/runs/{run_id}/inputs/links", json={"url": url}, headers=csrf_headers(client)
    )


async def _file(
    client: httpx.AsyncClient, run_id: str, name: str, data: bytes, mime: str = "application/pdf"
) -> httpx.Response:
    return await client.post(
        f"/api/v1/runs/{run_id}/inputs/files",
        files={"file": (name, data, mime)},
        headers=csrf_headers(client),
    )


# ---- AC-P1.1 --------------------------------------------------------------------------------
async def test_text_link_and_pdf_each_become_an_input(
    client: httpx.AsyncClient, make_user: Callable[..., Any], session_factory: F
) -> None:
    await _user(client, make_user, "a@example.com")
    run_id = await _draft(client)
    r = await _link(client, run_id, "https://ideas.example/page")
    assert r.status_code == 201, r.text
    r = await _file(client, run_id, "brief.pdf", text_pdf(IDEA_LINES))
    assert r.status_code == 201, r.text
    r = await _file(
        client, run_id, "notes.md", b"# Notes\n\nRoommates pay by UPI.", "text/markdown"
    )
    assert r.status_code == 201, r.text
    body = (await client.get(f"/api/v1/runs/{run_id}/inputs")).json()
    kinds = [(i["kind"], i["name"]) for i in body["inputs"]]
    assert kinds == [
        ("text", "Idea description"),
        ("link", "Splitwise for hostels"),
        ("file", "brief.pdf"),
        ("file", "notes.md"),
    ]
    by_kind = {i["name"]: i for i in body["inputs"]}
    assert "split groceries" in by_kind["Splitwise for hostels"]["preview"]
    assert by_kind["Splitwise for hostels"]["url"] == "https://ideas.example/page"
    assert "Roommates in a college hostel" in by_kind["brief.pdf"]["preview"]
    assert all(i["status"] == "ready" and not i["truncated"] for i in body["inputs"])
    assert body["budget"]["cut"] == [] and body["budget"]["limit_tokens"] == TOKEN_CAP
    async with session_factory() as s:
        rows = (await s.scalars(select(RunInput))).all()
        events = (await s.scalars(select(RunEvent.type))).all()
    assert all(len(r.sha256 or "") == 64 for r in rows)
    assert events.count("input_added") == 4
    # Start: Draft -> Clarifying.
    started = await client.post(f"/api/v1/runs/{run_id}/start", headers=csrf_headers(client))
    assert started.status_code == 200, started.text
    assert started.json()["state"] == "Clarifying"
    # After start, inputs are frozen.
    assert (await _link(client, run_id, "https://ideas.example/page2")).status_code == 409
    assert (
        await client.post(f"/api/v1/runs/{run_id}/start", headers=csrf_headers(client))
    ).status_code == 409


async def test_default_run_creation_still_starts_with_the_text_input(
    client: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await _user(client, make_user, "a@example.com")
    p = await client.post("/api/v1/projects", json=IDEA, headers=csrf_headers(client))
    r = await client.post(f"/api/v1/projects/{p.json()['id']}/runs", headers=csrf_headers(client))
    assert r.json()["state"] == "Clarifying"
    inputs = (await client.get(f"/api/v1/runs/{r.json()['id']}/inputs")).json()["inputs"]
    assert [i["kind"] for i in inputs] == ["text"]


# ---- AC-P1.2 --------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("scan.pdf", blank_pdf(2), "no text layer (it looks scanned)"),
        ("locked.pdf", encrypted_pdf(), "password-protected"),
        ("fake.pdf", b"MZ\x90\x00 windows exe", "not a PDF"),
        ("long.pdf", text_pdf(IDEA_LINES, pages=51), "more than 50 pages"),
        ("big.pdf", b"%PDF-1.7\n" + b"0" * FILE_MAX_BYTES, "at most 10 MB"),
        ("tool.exe", b"MZ", "Only .pdf, .md and .txt"),
        ("page.html", b"<html>", "Only .pdf, .md and .txt"),
        ("binary.txt", b"\x00\x01\x02", "not a text file"),
        ("empty.md", b"", "empty"),
    ],
)
async def test_bad_files_are_refused_with_a_reason(
    client: httpx.AsyncClient, make_user: Callable[..., Any], name: str, data: bytes, message: str
) -> None:
    await _user(client, make_user, "a@example.com")
    run_id = await _draft(client)
    r = await _file(client, run_id, name, data)
    assert r.status_code == 422, r.text
    assert message in r.json()["detail"]
    inputs = (await client.get(f"/api/v1/runs/{run_id}/inputs")).json()["inputs"]
    assert [i["kind"] for i in inputs] == ["text"]  # nothing stored


async def test_fourth_file_and_sixth_link_refused(
    client: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await _user(client, make_user, "a@example.com")
    run_id = await _draft(client)
    for i in range(3):
        assert (
            await _file(client, run_id, f"n{i}.txt", f"note {i} text".encode())
        ).status_code == 201
    r = await _file(client, run_id, "n4.txt", b"note 4 text")
    assert r.status_code == 422 and "up to 3 files" in r.json()["detail"]
    for i in range(5):
        assert (await _link(client, run_id, f"https://ideas.example/page{i}")).status_code == 201
    r = await _link(client, run_id, "https://ideas.example/page9")
    assert r.status_code == 422 and "up to 5 links" in r.json()["detail"]


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("http://127.0.0.1/", "private or local"),
        ("https://private.example/", "private or local"),
        ("https://ideas.example/redirect-private", "private or local"),
        ("https://ideas.example:22/", "standard web ports"),
        ("file:///etc/passwd", "Only http"),
        ("https://ideas.example/binary", "Only web pages"),
        ("https://ideas.example/missing", "error (404)"),
        ("https://nowhere.example/", "Could not find"),
    ],
)
async def test_bad_links_are_refused_with_a_reason(
    client: httpx.AsyncClient, make_user: Callable[..., Any], url: str, message: str
) -> None:  # AC-P1.4 through the API
    await _user(client, make_user, "a@example.com")
    run_id = await _draft(client)
    r = await _link(client, run_id, url)
    assert r.status_code == 422, r.text
    assert message in r.json()["detail"]


async def test_duplicates_and_removal(
    client: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await _user(client, make_user, "a@example.com")
    run_id = await _draft(client)
    assert (await _link(client, run_id, "https://ideas.example/page")).status_code == 201
    assert (await _link(client, run_id, "https://ideas.example/page")).status_code == 409
    assert (await _file(client, run_id, "a.txt", b"same bytes here")).status_code == 201
    assert (await _file(client, run_id, "b.txt", b"same bytes here")).status_code == 409
    inputs = (await client.get(f"/api/v1/runs/{run_id}/inputs")).json()["inputs"]
    text_id = inputs[0]["id"]
    link_id = inputs[1]["id"]
    h = csrf_headers(client)
    gone = await client.delete(f"/api/v1/runs/{run_id}/inputs/{link_id}", headers=h)
    assert gone.status_code == 200
    assert [i["kind"] for i in gone.json()["inputs"]] == ["text", "file"]
    assert (
        await client.delete(f"/api/v1/runs/{run_id}/inputs/{text_id}", headers=h)
    ).status_code == 422
    assert (
        await client.delete(f"/api/v1/runs/{run_id}/inputs/{uuid.uuid4()}", headers=h)
    ).status_code == 404


# ---- AC-P1.3 --------------------------------------------------------------------------------
async def test_over_the_token_cap_is_truncated_and_reported(
    client: httpx.AsyncClient, make_user: Callable[..., Any], session_factory: F
) -> None:
    await _user(client, make_user, "a@example.com")
    run_id = await _draft(client)
    chunk = ("Roommates track shared costs. " * 2000).encode()  # ~60k chars = ~15k tokens
    for i in range(3):
        r = await _file(client, run_id, f"part{i}.md", chunk + str(i).encode(), "text/markdown")
        assert r.status_code == 201, r.text
    body = r.json()
    budget = body["budget"]
    assert budget["used_tokens"] == TOKEN_CAP
    cut = {c["name"]: c["dropped_tokens"] for c in budget["cut"]}
    assert set(cut) == {"part1.md", "part2.md"}  # the text and the first file fit
    assert cut["part2.md"] == next(i["tokens"] for i in body["inputs"] if i["name"] == "part2.md")
    flags = {i["name"]: i["truncated"] for i in body["inputs"]}
    assert flags == {
        "Idea description": False,
        "part0.md": False,
        "part1.md": True,
        "part2.md": True,
    }
    async with session_factory() as s:
        stored = {r.name: r.truncated for r in (await s.scalars(select(RunInput))).all()}
    assert stored == flags
    # Removing a file frees budget; the flags follow.
    part0 = next(i["id"] for i in body["inputs"] if i["name"] == "part0.md")
    after = await client.delete(
        f"/api/v1/runs/{run_id}/inputs/{part0}", headers=csrf_headers(client)
    )
    assert {c["name"] for c in after.json()["budget"]["cut"]} == {"part2.md"}


# ---- AC-P1.5 (security) -------------------------------------------------------------------
async def test_upload_over_32_mb_rejected_before_parsing(
    client: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await _user(client, make_user, "a@example.com")
    run_id = await _draft(client)
    h = {**csrf_headers(client), "content-type": "multipart/form-data; boundary=x"}
    r = await client.post(
        f"/api/v1/runs/{run_id}/inputs/files",
        content=b"",
        headers={**h, "content-length": str(33 * 1024 * 1024)},
    )
    assert r.status_code == 413
    # Other routes keep the 1 MB limit.
    big = await client.post(
        f"/api/v1/runs/{run_id}/inputs/links",
        content=b"{}",
        headers={
            **csrf_headers(client),
            "content-type": "application/json",
            "content-length": str(2 * 1024 * 1024),
        },
    )
    assert big.status_code == 413


async def test_multipart_shape_is_enforced(
    client: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await _user(client, make_user, "a@example.com")
    run_id = await _draft(client)
    url = f"/api/v1/runs/{run_id}/inputs/files"
    h = csrf_headers(client)
    two = await client.post(
        url,
        files=[
            ("file", ("a.txt", b"one file", "text/plain")),
            ("file", ("b.txt", b"two", "text/plain")),
        ],
        headers=h,
    )
    assert two.status_code == 422
    wrong_field = await client.post(
        url, files={"upload": ("a.txt", b"text", "text/plain")}, headers=h
    )
    assert wrong_field.status_code == 422
    as_json = await client.post(url, json={"file": "x"}, headers=h)
    assert as_json.status_code == 415


async def test_inputs_are_owner_only_and_csrf_protected(
    client: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await _user(client, make_user, "a@example.com")
    run_id = await _draft(client)
    assert (await _link(client, run_id, "https://ideas.example/page")).status_code == 201
    input_id = (await client.get(f"/api/v1/runs/{run_id}/inputs")).json()["inputs"][1]["id"]
    # No CSRF header.
    assert (
        await client.post(
            f"/api/v1/runs/{run_id}/inputs/links", json={"url": "https://ideas.example/page2"}
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/runs/{run_id}/inputs/files", files={"file": ("a.txt", b"text", "text/plain")}
        )
    ).status_code == 403
    # Another user sees nothing.
    await _user(client, make_user, "b@example.com")
    h = csrf_headers(client)
    attempts = [
        client.get(f"/api/v1/runs/{run_id}/inputs"),
        client.post(
            f"/api/v1/runs/{run_id}/inputs/links",
            json={"url": "https://ideas.example/x"},
            headers=h,
        ),
        client.post(
            f"/api/v1/runs/{run_id}/inputs/files",
            files={"file": ("a.txt", b"text", "text/plain")},
            headers=h,
        ),
        client.delete(f"/api/v1/runs/{run_id}/inputs/{input_id}", headers=h),
        client.post(f"/api/v1/runs/{run_id}/start", headers=h),
    ]
    for attempt in attempts:
        r = await attempt
        assert r.status_code == 404, r.text
    # Signed out.
    await client.post("/api/v1/auth/logout", headers=h)
    assert (await client.get(f"/api/v1/runs/{run_id}/inputs")).status_code == 401


async def test_concurrent_uploads_cannot_exceed_the_limit(
    client: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    import asyncio

    await _user(client, make_user, "a@example.com")
    run_id = await _draft(client)
    for i in range(2):
        assert (
            await _file(client, run_id, f"n{i}.txt", f"note {i} body".encode())
        ).status_code == 201
    results = await asyncio.gather(
        *(_file(client, run_id, f"race{i}.txt", f"race {i} body".encode()) for i in range(4))
    )
    codes = sorted(r.status_code for r in results)
    assert codes == [201, 422, 422, 422]
    inputs = (await client.get(f"/api/v1/runs/{run_id}/inputs")).json()["inputs"]
    assert sum(i["kind"] == "file" for i in inputs) == 3
