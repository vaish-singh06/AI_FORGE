"""A user's own provider credentials (bring-your-own-key, ADR-012)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, LargeBinary, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from forge.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from forge.models._types import fk, one_of

#: What a credential is for: a model provider (ADR-012), a search API or a page renderer (M3).
CREDENTIAL_KINDS = ["model", "search", "extract"]


class ProviderCredential(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "provider_credentials"
    __table_args__ = (
        UniqueConstraint("user_id", "label", name="uq_provider_credentials_user_label"),
        one_of("status", ["valid", "invalid"], name="status_valid"),
        one_of("kind", CREDENTIAL_KINDS, name="kind_valid"),
    )

    user_id: Mapped[uuid.UUID] = fk("users.id")
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False, server_default="model")
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(300))
    #: AES-256-GCM ciphertext bound to (user_id, provider). NULL for keyless local providers.
    key_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    key_hint: Mapped[str] = mapped_column(String(8), nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="valid")
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: [{"id": ..., "name": ...}] as returned by the provider at the last validation.
    models: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default="[]")


def secret_context(user_id: uuid.UUID, provider: str) -> str:
    """Associated data for the key's ciphertext: a copied ciphertext will not decrypt."""
    return f"provider-credential:{user_id}:{provider}"
