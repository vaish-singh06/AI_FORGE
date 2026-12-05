"""M1 P10: bring-your-own-key API and per-run model choice (ADR-012). Fake providers only."""

import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.core.config import Settings
from forge.gateway.providers import make_adapters
from forge.main import create_app
from forge.models import ProviderCredential, Run
from tests.integration.conftest import csrf_headers, login

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]
F = async_sessionmaker[AsyncSession]
IDEA = {"title": "Hostel bill split", "idea_text": "Split mess bills between hostel roommates."}
GOOD_KEY = "xai-good-key-abcdefgh1234"


class FakeProviders:
    """Answers GET /models like OpenAI-compatible providers do; only GOOD_KEY is accepted."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.revoked = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.revoked:
            return httpx.Response(401)
        auth = request.headers.get("authorization", "")
        if request.url.host != "localhost" and auth != f"Bearer {GOOD_KEY}":
            return httpx.Response(401, json={"error": {"message": "invalid key"}})
        return httpx.Response(200, json={"data": [{"id": "grok-b"}, {"id": "grok-a"}]})


@pytest.fixture
def fake() -> FakeProviders:
    return FakeProviders()


def _app(settings: Settings, fake: FakeProviders) -> Any:
    app = create_app(settings)
    app.state.llm_adapters = make_adapters(settings, transport=httpx.MockTransport(fake))
    return app


@pytest_asyncio.fixture
async def papi(
    db_settings: Settings, make_client: Callable[..., Any], clean_db: None, fake: FakeProviders
) -> AsyncIterator[httpx.AsyncClient]:
    async for c in make_client(_app(db_settings, fake)):
        yield c


async def _signed_in(c: httpx.AsyncClient, make_user: Callable[..., Any], email: str) -> None:
    await make_user(email)
    assert (await login(c, email)).status_code == 200


async def _add_key(c: httpx.AsyncClient, **body: Any) -> httpx.Response:
    payload = {"provider": "xai", "label": "my grok", "api_key": GOOD_KEY, **body}
    return await c.post("/api/v1/credentials", json=payload, headers=csrf_headers(c))


async def test_providers_catalogue(papi: httpx.AsyncClient, make_user: Callable[..., Any]) -> None:
    assert (await papi.get("/api/v1/providers")).status_code == 401
    await _signed_in(papi, make_user, "a@example.com")
    ids = {p["id"] for p in (await papi.get("/api/v1/providers")).json()}
    assert {"anthropic", "openai", "xai", "gemini", "ollama", "custom"} <= ids


async def test_add_key_validates_lists_models_and_hides_key(
    papi: httpx.AsyncClient, make_user: Callable[..., Any], session_factory: F, fake: FakeProviders
) -> None:  # AC-P10.1, AC-P10.2
    await _signed_in(papi, make_user, "a@example.com")
    r = await _add_key(papi)
    assert r.status_code == 201, r.text
    body = r.json()
    assert [m["id"] for m in body["models"]] == ["grok-a", "grok-b"]
    assert body["models"][0]["price_input_per_mtok"] is None  # unknown price: user enters it
    assert body["key_hint"] == "1234" and body["status"] == "valid"
    assert GOOD_KEY not in r.text
    assert str(fake.requests[0].url) == "https://api.x.ai/v1/models"
    listed = (await papi.get("/api/v1/credentials")).text
    assert GOOD_KEY not in listed
    async with session_factory() as s:
        raw = await s.scalar(text("SELECT key_ciphertext FROM provider_credentials"))
        assert raw is not None and GOOD_KEY.encode() not in bytes(raw)


@pytest.mark.parametrize(
    ("body", "status", "message"),
    [
        ({"api_key": "xai-wrong-key-000000000"}, 422, "rejected this API key"),
        ({"api_key": ""}, 422, "needs an API key"),
        ({"provider": "nope"}, 422, "Unknown provider"),
        ({"base_url": "https://evil.example/v1"}, 422, "fixed address"),
        ({"provider": "custom", "base_url": "http://10.0.0.5/v1"}, 422, "use https"),
        ({"provider": "custom", "base_url": "http://169.254.169.254/v1"}, 422, "use https"),
        ({"provider": "custom"}, 422, "needs a base URL"),
    ],
)
async def test_bad_keys_and_urls_store_nothing(
    papi: httpx.AsyncClient,
    make_user: Callable[..., Any],
    session_factory: F,
    body: dict[str, Any],
    status: int,
    message: str,
) -> None:  # AC-P10.1, AC-P10.5
    await _signed_in(papi, make_user, "a@example.com")
    r = await _add_key(papi, **body)
    assert r.status_code == status, r.text
    assert message in r.json()["detail"]
    async with session_factory() as s:
        assert (await s.scalars(select(ProviderCredential))).all() == []


async def test_local_provider_needs_no_key(
    papi: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await _signed_in(papi, make_user, "a@example.com")
    r = await _add_key(
        papi, provider="ollama", label="laptop", api_key=None, base_url="http://localhost:11434/v1"
    )
    assert r.status_code == 201, r.text
    assert r.json()["key_hint"] == ""
    assert r.json()["models"][0]["price_input_per_mtok"] == "0"  # local: free


async def test_duplicate_label_conflicts(
    papi: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await _signed_in(papi, make_user, "a@example.com")
    assert (await _add_key(papi)).status_code == 201
    assert (await _add_key(papi)).status_code == 409


async def test_no_encryption_key_means_503_not_plaintext(
    make_settings: Callable[..., Settings],
    app_db_url: str,
    make_client: Callable[..., Any],
    clean_db: None,
    fake: FakeProviders,
    make_user: Callable[..., Any],
) -> None:
    settings = make_settings(database_url=app_db_url, credential_encryption_key=None)
    async for c in make_client(_app(settings, fake)):
        await _signed_in(c, make_user, "a@example.com")
        r = await _add_key(c)
        assert r.status_code == 503
        assert "not configured" in r.json()["detail"]


async def test_refresh_marks_invalid_then_delete(
    papi: httpx.AsyncClient, make_user: Callable[..., Any], fake: FakeProviders
) -> None:
    await _signed_in(papi, make_user, "a@example.com")
    cid = (await _add_key(papi)).json()["id"]
    ok = await papi.post(f"/api/v1/credentials/{cid}/refresh", headers=csrf_headers(papi))
    assert ok.status_code == 200 and ok.json()["status"] == "valid"
    assert fake.requests[-1].headers["authorization"] == f"Bearer {GOOD_KEY}"  # decrypted again
    fake.revoked = True  # the provider revokes the key
    bad = await papi.post(f"/api/v1/credentials/{cid}/refresh", headers=csrf_headers(papi))
    assert bad.status_code == 422
    listed = (await papi.get("/api/v1/credentials")).json()
    assert listed[0]["status"] == "invalid"
    assert (
        await papi.delete(f"/api/v1/credentials/{cid}", headers=csrf_headers(papi))
    ).status_code == 204
    assert (await papi.get("/api/v1/credentials")).json() == []


async def test_other_users_credentials_are_404(
    papi: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:  # AC-P10.5
    await _signed_in(papi, make_user, "a@example.com")
    cid = (await _add_key(papi)).json()["id"]
    p = (await papi.post("/api/v1/projects", json=IDEA, headers=csrf_headers(papi))).json()
    await papi.post("/api/v1/auth/logout", headers=csrf_headers(papi))
    await _signed_in(papi, make_user, "b@example.com")
    assert (await papi.get("/api/v1/credentials")).json() == []
    h = csrf_headers(papi)
    assert (await papi.post(f"/api/v1/credentials/{cid}/refresh", headers=h)).status_code == 404
    assert (await papi.delete(f"/api/v1/credentials/{cid}", headers=h)).status_code == 404
    own = (await papi.post("/api/v1/projects", json=IDEA, headers=h)).json()
    r = await papi.post(
        f"/api/v1/projects/{own['id']}/runs",
        json={
            "credential_id": cid,
            "model": "grok-a",
            "price_input_per_mtok": "1",
            "price_output_per_mtok": "1",
        },
        headers=h,
    )
    assert r.status_code == 404  # cannot spend someone else's key
    assert p["id"] != own["id"]


async def test_run_snapshots_model_and_price(
    papi: httpx.AsyncClient, make_user: Callable[..., Any], session_factory: F
) -> None:  # AC-P10.4
    await _signed_in(papi, make_user, "a@example.com")
    cid = (await _add_key(papi)).json()["id"]
    p = (await papi.post("/api/v1/projects", json=IDEA, headers=csrf_headers(papi))).json()
    url = f"/api/v1/projects/{p['id']}/runs"
    no_price = await papi.post(
        url, json={"credential_id": cid, "model": "grok-a"}, headers=csrf_headers(papi)
    )
    assert no_price.status_code == 422 and "price" in no_price.json()["detail"]
    wrong_model = await papi.post(
        url,
        json={
            "credential_id": cid,
            "model": "gpt-9",
            "price_input_per_mtok": "1",
            "price_output_per_mtok": "1",
        },
        headers=csrf_headers(papi),
    )
    assert wrong_model.status_code == 422
    r = await papi.post(
        url,
        json={
            "credential_id": cid,
            "model": "grok-a",
            "price_input_per_mtok": "2",
            "price_output_per_mtok": "10",
        },
        headers=csrf_headers(papi),
    )
    assert r.status_code == 201, r.text
    assert (r.json()["provider"], r.json()["model"]) == ("xai", "grok-a")
    async with session_factory() as s:
        run = await s.get(Run, r.json()["id"])
        assert run is not None
        assert (str(run.price_input_per_mtok), str(run.price_output_per_mtok)) == (
            "2.000000", "10.000000",
        )  # fmt: skip


async def test_live_mode_requires_a_model(
    make_settings: Callable[..., Settings],
    app_db_url: str,
    make_client: Callable[..., Any],
    clean_db: None,
    fake: FakeProviders,
    make_user: Callable[..., Any],
) -> None:  # AC-P10.4
    settings = make_settings(database_url=app_db_url, llm_mode="live")
    async for c in make_client(_app(settings, fake)):
        await _signed_in(c, make_user, "a@example.com")
        p = (await c.post("/api/v1/projects", json=IDEA, headers=csrf_headers(c))).json()
        r = await c.post(f"/api/v1/projects/{p['id']}/runs", headers=csrf_headers(c))
        assert r.status_code == 422
        assert "Choose a model provider" in json.loads(r.text)["detail"]
