"""Search providers, the user's search keys and the search console (M3, ADR-014).

Keys follow the bring-your-own-key rules of ADR-012: validated with one real query, encrypted
before they reach the database, never returned or logged. Provider addresses are fixed per preset.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated

import httpx
from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import Field, SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.api.deps import DB, AppSettings
from forge.api.schemas import RequestModel, ResponseModel
from forge.auth.deps import NOT_FOUND, CSRFProtected, CurrentUser, owned_run
from forge.core import secrets
from forge.core.config import Settings
from forge.core.logging import get_logger
from forge.models import ProviderCredential, SearchCall, User
from forge.models.providers import secret_context
from forge.retrieval import service as retrieval
from forge.retrieval.renderer import RenderError, jina_renderer
from forge.retrieval.search.base import SearchAuthError, SearchConnection, SearchError
from forge.retrieval.search.catalog import ADAPTERS, SEARCH_PRESETS
from forge.retrieval.search.chain import NoSearchProviderError, SearchUnavailableError

router = APIRouter(prefix="/search", tags=["search"])
log = get_logger("forge.search.api")
CONSOLE_LIMIT_PER_MINUTE = 10
RENDER_CHECK_URL = "https://example.com/"
RETRIEVAL_KINDS = ("search", "extract")


# ---- schemas ---------------------------------------------------------------------------
class SearchProviderOut(ResponseModel):
    id: str
    name: str
    kind: str
    needs_key: bool
    price_per_call_usd: Decimal


class SearchCredentialOut(ResponseModel):
    id: uuid.UUID
    provider: str
    provider_name: str
    kind: str
    label: str
    key_hint: str
    status: str
    validated_at: datetime | None
    #: Order in the fallback chain (1 = tried first). Search keys only.
    position: int | None


class SearchCredentialCreate(RequestModel):
    provider: Annotated[str, Field(min_length=1, max_length=30)]
    label: Annotated[str, Field(min_length=1, max_length=80)]
    api_key: Annotated[SecretStr, Field(max_length=500)] | None = None


class SearchIn(RequestModel):
    query: Annotated[str, Field(min_length=2, max_length=400)]
    n: Annotated[int, Field(ge=1, le=20)] = 10
    recency_days: Annotated[int, Field(ge=1, le=3650)] | None = None
    #: Count the search against this run's cost cap (owner only). Without it, the console's
    #: own rate limit applies.
    run_id: uuid.UUID | None = None


class SearchResultOut(ResponseModel):
    url: str
    title: str
    snippet: str
    provider: str
    rank: int
    published_at: date | None


class AttemptOut(ResponseModel):
    provider: str
    ok: bool
    result_count: int
    latency_ms: int
    fallback_reason: str | None


class SearchOut(ResponseModel):
    provider: str | None
    results: list[SearchResultOut]
    warnings: list[str]
    attempts: list[AttemptOut]


# ---- helpers ---------------------------------------------------------------------------
def _sf(request: Request) -> async_sessionmaker[AsyncSession]:
    sf: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    return sf


def _transport(request: Request) -> httpx.AsyncBaseTransport | None:
    """Tests may install a fake transport on the app; otherwise the service's pinned one."""
    return getattr(request.app.state, "search_transport", None)


async def _out_all(db: AsyncSession, user: User) -> list[SearchCredentialOut]:
    rows = list(
        await db.scalars(
            select(ProviderCredential)
            .where(
                ProviderCredential.user_id == user.id,
                ProviderCredential.kind.in_(RETRIEVAL_KINDS),
            )
            .order_by(ProviderCredential.created_at, ProviderCredential.id)
        )
    )
    out, position = [], 0
    for c in rows:
        preset = SEARCH_PRESETS.get(c.provider)
        pos = None
        if c.kind == "search":
            position += 1
            pos = position
        out.append(
            SearchCredentialOut(
                id=c.id,
                provider=c.provider,
                provider_name=preset.name if preset else c.provider,
                kind=c.kind,
                label=c.label,
                key_hint=c.key_hint,
                status=c.status,
                validated_at=c.validated_at,
                position=pos,
            )
        )
    return out


async def _validate_search_key(
    settings: Settings, provider: str, key: str, transport: httpx.AsyncBaseTransport | None
) -> None:
    """One real 1-result query. A rejected key → 422; an empty answer is fine."""
    conn = SearchConnection(provider, retrieval.preset_base_url(settings, provider), key or None)
    async with httpx.AsyncClient(
        transport=transport or retrieval.search_transport(settings),
        trust_env=False,
        timeout=settings.search_timeout_s,
    ) as client:
        try:
            await ADAPTERS[provider].search(conn, "FORGE key check", 1, None, client)
        except SearchAuthError as exc:
            raise HTTPException(422, "The search provider rejected this API key.") from exc
        except (SearchError, httpx.HTTPError) as exc:
            raise HTTPException(
                422, "Could not reach the search provider to check the key."
            ) from exc


async def _validate_renderer_key(
    settings: Settings, provider: str, key: str, transport: httpx.AsyncBaseTransport | None
) -> None:
    """Render one public page with the key. A rejected key → 422."""
    render = jina_renderer(
        key,
        transport or retrieval.search_transport(settings),
        base=SEARCH_PRESETS[provider].base_url.rstrip("/") + "/",
    )
    try:
        await render(RENDER_CHECK_URL)
    except RenderError as exc:
        if exc.reason == "renderer_auth":
            raise HTTPException(422, "The renderer rejected this API key.") from exc
        if exc.reason != "too_short":  # a short page still proves the key works
            message = "Could not reach the renderer to check the key."
            raise HTTPException(422, message) from exc


async def _console_rate_limited(db: AsyncSession, user: User) -> bool:
    """Console searches in the last minute. The rows of one search are written in one
    transaction, so they share ``created_at`` (Postgres ``now()``): count distinct values."""
    since = datetime.now(UTC) - timedelta(minutes=1)
    count = await db.scalar(
        select(func.count(func.distinct(SearchCall.created_at))).where(
            SearchCall.user_id == user.id,
            SearchCall.run_id.is_(None),
            SearchCall.created_at >= since,
        )
    )
    return (count or 0) >= CONSOLE_LIMIT_PER_MINUTE


# ---- endpoints -------------------------------------------------------------------------
@router.get(
    "/providers", response_model=list[SearchProviderOut], operation_id="listSearchProviders"
)
async def list_search_providers(
    user: CurrentUser, settings: AppSettings
) -> list[SearchProviderOut]:
    return [
        SearchProviderOut(
            id=p.id,
            name=p.name,
            kind=p.kind,
            needs_key=not p.dev_only,
            price_per_call_usd=p.price_per_call,
        )
        for p in SEARCH_PRESETS.values()
        if retrieval.preset_available(settings, p.id)
    ]


@router.get(
    "/credentials", response_model=list[SearchCredentialOut], operation_id="listSearchCredentials"
)
async def list_search_credentials(db: DB, user: CurrentUser) -> list[SearchCredentialOut]:
    return await _out_all(db, user)


@router.post(
    "/credentials",
    response_model=SearchCredentialOut,
    status_code=201,
    dependencies=[CSRFProtected],
    responses={409: {}, 422: {}, 503: {}},
    operation_id="createSearchCredential",
)
async def create_search_credential(
    body: SearchCredentialCreate,
    request: Request,
    db: DB,
    user: CurrentUser,
    settings: AppSettings,
) -> SearchCredentialOut:
    preset = SEARCH_PRESETS.get(body.provider)
    if (
        preset is None
        or preset.kind not in RETRIEVAL_KINDS
        or not retrieval.preset_available(settings, body.provider)
    ):
        raise HTTPException(422, f"Unknown search provider {body.provider!r}.")
    key = body.api_key.get_secret_value().strip() if body.api_key else ""
    if not key and not preset.dev_only:
        raise HTTPException(422, f"{preset.name} needs an API key.")
    exists = await db.scalar(
        select(ProviderCredential.id).where(
            ProviderCredential.user_id == user.id, ProviderCredential.label == body.label
        )
    )
    if exists:
        raise HTTPException(409, "You already have a key with this label.")
    if preset.kind == "search":
        await _validate_search_key(settings, preset.id, key, _transport(request))
    else:
        await _validate_renderer_key(settings, preset.id, key, _transport(request))
    ciphertext: bytes | None = None
    if key:
        try:
            ciphertext = secrets.encrypt(settings, key, secret_context(user.id, preset.id))
        except secrets.SecretsError as exc:
            log.error("credential_encryption_unavailable")
            raise HTTPException(503, "Saving keys is not configured on this server.") from exc
    cred = ProviderCredential(
        user_id=user.id,
        provider=preset.id,
        kind=preset.kind,
        label=body.label,
        key_ciphertext=ciphertext,
        key_hint=secrets.key_hint(key),
        status="valid",
        validated_at=datetime.now(UTC),
    )
    db.add(cred)
    await db.flush()
    log.info("search_credential_created", provider=preset.id)
    return next(c for c in await _out_all(db, user) if c.id == cred.id)


@router.delete(
    "/credentials/{credential_id}",
    status_code=204,
    dependencies=[CSRFProtected],
    responses={404: {}},
    operation_id="deleteSearchCredential",
)
async def delete_search_credential(credential_id: uuid.UUID, db: DB, user: CurrentUser) -> Response:
    cred = await db.get(ProviderCredential, credential_id)
    if cred is None or cred.user_id != user.id or cred.kind not in RETRIEVAL_KINDS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    await db.delete(cred)
    log.info("search_credential_deleted", provider=cred.provider)
    return Response(status_code=204)


@router.post(
    "",
    response_model=SearchOut,
    dependencies=[CSRFProtected],
    responses={402: {}, 404: {}, 409: {}, 429: {}, 502: {}},
    operation_id="search",
)
async def search(
    body: SearchIn, request: Request, db: DB, user: CurrentUser, settings: AppSettings
) -> SearchOut:
    """The search console (TC-M3.1, TC-M3.2): one search with fallback, every attempt shown."""
    if body.run_id is not None:
        await owned_run(db, body.run_id, user)
    elif await _console_rate_limited(db, user):
        raise HTTPException(429, f"At most {CONSOLE_LIMIT_PER_MINUTE} test searches a minute.")
    await db.commit()  # the service uses its own transactions
    try:
        outcome = await retrieval.run_search(
            _sf(request),
            settings,
            user_id=user.id,
            query=body.query,
            run_id=body.run_id,
            n=body.n,
            recency_days=body.recency_days,
            transport=_transport(request),
        )
    except NoSearchProviderError as exc:
        raise HTTPException(409, str(exc)) from exc
    except retrieval.SearchCostCapError as exc:
        raise HTTPException(402, str(exc)) from exc
    except SearchUnavailableError as exc:
        raise HTTPException(
            502, "No search provider could answer: " + "; ".join(exc.warnings)
        ) from exc
    return SearchOut(
        provider=outcome.provider,
        results=[
            SearchResultOut(**r.model_dump(exclude={"schema_version"})) for r in outcome.results
        ],
        warnings=outcome.warnings,
        attempts=[
            AttemptOut(
                provider=a.provider,
                ok=a.ok,
                result_count=a.result_count,
                latency_ms=a.latency_ms,
                fallback_reason=a.fallback_reason,
            )
            for a in outcome.attempts
        ],
    )
