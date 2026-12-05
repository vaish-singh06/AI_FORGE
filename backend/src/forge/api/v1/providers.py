"""Model providers and the user's own keys (bring-your-own-key, ADR-012).

Keys are validated by listing models with them, encrypted before they touch the database and
never returned. Every credential lookup is ownership-checked (404 for others').
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import Field, SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.api.deps import DB, AppSettings
from forge.api.schemas import RequestModel, ResponseModel
from forge.auth.deps import NOT_FOUND, CSRFProtected, CurrentUser
from forge.core import secrets
from forge.core.config import Settings
from forge.core.logging import get_logger
from forge.gateway.errors import GatewayError
from forge.gateway.providers import adapter_for
from forge.gateway.providers.base import Adapter, Connection, ModelInfo, ProviderAuthError
from forge.gateway.providers.catalog import PRESETS, known_price
from forge.gateway.providers.urls import check_base_url
from forge.models import ProviderCredential, User
from forge.models.providers import secret_context

router = APIRouter(tags=["providers"])
log = get_logger("forge.providers")
MAX_MODELS = 500


# ---- schemas ---------------------------------------------------------------------------
class ProviderOut(ResponseModel):
    id: str
    name: str
    needs_key: bool
    custom_url: bool
    default_base_url: str | None
    local: bool


class ModelOut(ResponseModel):
    id: str
    name: str
    price_input_per_mtok: Decimal | None
    price_output_per_mtok: Decimal | None


class CredentialOut(ResponseModel):
    id: uuid.UUID
    provider: str
    provider_name: str
    label: str
    base_url: str | None
    key_hint: str
    status: str
    validated_at: datetime | None
    models: list[ModelOut]


class CredentialCreate(RequestModel):
    provider: Annotated[str, Field(min_length=1, max_length=30)]
    label: Annotated[str, Field(min_length=1, max_length=80)]
    api_key: Annotated[SecretStr, Field(max_length=500)] | None = None
    base_url: Annotated[str, Field(max_length=300)] | None = None


def _out(cred: ProviderCredential) -> CredentialOut:
    preset = PRESETS[cred.provider]
    models = []
    for m in cred.models:
        price = known_price(cred.provider, m["id"])
        models.append(
            ModelOut(
                id=m["id"],
                name=m.get("name") or m["id"],
                price_input_per_mtok=price.input if price else None,
                price_output_per_mtok=price.output if price else None,
            )
        )
    return CredentialOut(
        id=cred.id,
        provider=cred.provider,
        provider_name=preset.name,
        label=cred.label,
        base_url=cred.base_url,
        key_hint=cred.key_hint,
        status=cred.status,
        validated_at=cred.validated_at,
        models=models,
    )


async def owned_credential(
    db: AsyncSession, credential_id: uuid.UUID, user: User
) -> ProviderCredential:
    cred = await db.get(ProviderCredential, credential_id)
    # Search and renderer keys (M3) live under /search/credentials; never treat them as models.
    if cred is None or cred.user_id != user.id or cred.kind != "model":
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return cred


def _adapters(request: Request) -> dict[str, Adapter]:
    adapters: dict[str, Adapter] = request.app.state.llm_adapters
    return adapters


async def _validate(
    adapters: dict[str, Adapter], settings: Settings, conn: Connection
) -> list[ModelInfo]:
    """List models with the key. Any failure → 422 with a message safe to show."""
    try:
        if PRESETS[conn.preset].custom_url:
            check_base_url(conn.base_url, settings.custom_provider_hosts)
        models = await adapter_for(adapters, conn.preset).list_models(conn)
    except ProviderAuthError as exc:
        raise HTTPException(422, "The provider rejected this API key.") from exc
    except GatewayError as exc:
        raise HTTPException(422, f"Could not validate the key: {exc}") from exc
    if not models:
        raise HTTPException(422, "The key works but no models are available to it.")
    return sorted(models, key=lambda m: m.id)[:MAX_MODELS]


# ---- endpoints -------------------------------------------------------------------------
@router.get("/providers", response_model=list[ProviderOut], operation_id="listProviders")
async def list_providers(user: CurrentUser) -> list[ProviderOut]:
    return [
        ProviderOut(
            id=p.id,
            name=p.name,
            needs_key=p.needs_key,
            custom_url=p.custom_url,
            default_base_url=p.base_url,
            local=p.local,
        )
        for p in PRESETS.values()
    ]


@router.get("/credentials", response_model=list[CredentialOut], operation_id="listCredentials")
async def list_credentials(db: DB, user: CurrentUser) -> list[CredentialOut]:
    rows = await db.scalars(
        select(ProviderCredential)
        .where(ProviderCredential.user_id == user.id, ProviderCredential.kind == "model")
        .order_by(ProviderCredential.created_at)
    )
    return [_out(c) for c in rows]


@router.post(
    "/credentials",
    response_model=CredentialOut,
    status_code=201,
    dependencies=[CSRFProtected],
    responses={409: {}, 422: {}, 503: {}},
    operation_id="createCredential",
)
async def create_credential(
    body: CredentialCreate, request: Request, db: DB, user: CurrentUser, settings: AppSettings
) -> CredentialOut:
    preset = PRESETS.get(body.provider)
    if preset is None:
        raise HTTPException(422, f"Unknown provider {body.provider!r}.")
    key = body.api_key.get_secret_value().strip() if body.api_key else ""
    if preset.needs_key and not key:
        raise HTTPException(422, f"{preset.name} needs an API key.")
    if body.base_url and not preset.custom_url:
        raise HTTPException(422, f"{preset.name} uses a fixed address; leave the base URL empty.")
    base_url = body.base_url or preset.base_url
    if not base_url:
        raise HTTPException(422, "This provider needs a base URL.")
    exists = await db.scalar(
        select(ProviderCredential.id).where(
            ProviderCredential.user_id == user.id, ProviderCredential.label == body.label
        )
    )
    if exists:
        raise HTTPException(409, "You already have a key with this label.")

    models = await _validate(
        _adapters(request), settings, Connection(preset.id, base_url, key or None)
    )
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
        label=body.label,
        base_url=body.base_url.rstrip("/") if body.base_url else None,
        key_ciphertext=ciphertext,
        key_hint=secrets.key_hint(key),
        status="valid",
        validated_at=datetime.now(UTC),
        models=[{"id": m.id, "name": m.name} for m in models],
    )
    db.add(cred)
    await db.flush()
    log.info("credential_created", provider=preset.id, models=len(models))
    return _out(cred)


@router.post(
    "/credentials/{credential_id}/refresh",
    response_model=CredentialOut,
    dependencies=[CSRFProtected],
    responses={404: {}, 422: {}},
    operation_id="refreshCredential",
)
async def refresh_credential(
    credential_id: uuid.UUID, request: Request, db: DB, user: CurrentUser, settings: AppSettings
) -> CredentialOut:
    cred = await owned_credential(db, credential_id, user)
    preset = PRESETS[cred.provider]
    key: str | None = None
    if cred.key_ciphertext is not None:
        try:
            key = secrets.decrypt(
                settings, cred.key_ciphertext, secret_context(user.id, cred.provider)
            )
        except secrets.SecretsError as exc:
            raise HTTPException(422, "The stored key cannot be read; add it again.") from exc
    conn = Connection(preset.id, cred.base_url or preset.base_url or "", key)
    try:
        models = await _validate(_adapters(request), settings, conn)
    except HTTPException:
        cred.status = "invalid"
        await db.commit()
        raise
    cred.status = "valid"
    cred.validated_at = datetime.now(UTC)
    cred.models = [{"id": m.id, "name": m.name} for m in models]
    await db.flush()
    return _out(cred)


@router.delete(
    "/credentials/{credential_id}",
    status_code=204,
    dependencies=[CSRFProtected],
    responses={404: {}},
    operation_id="deleteCredential",
)
async def delete_credential(credential_id: uuid.UUID, db: DB, user: CurrentUser) -> Response:
    cred = await owned_credential(db, credential_id, user)
    await db.delete(cred)
    log.info("credential_deleted", provider=cred.provider)
    return Response(status_code=204)
