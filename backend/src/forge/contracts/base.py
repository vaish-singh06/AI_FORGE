"""Base class for artifact contracts.

Each contract pins ``schema_version`` with a ``Literal``: content written under an older
version fails validation loudly instead of being misread. Bump it on any change.
"""

from __future__ import annotations

from typing import Annotated, ClassVar

from pydantic import BaseModel, ConfigDict, Field

ShortText = Annotated[str, Field(min_length=1, max_length=300)]
LongText = Annotated[str, Field(min_length=1, max_length=20_000)]
Identifier = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9]*-\d{1,4}$", max_length=20)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    #: Stable artifact kind stored in ``artifacts.kind``.
    KIND: ClassVar[str]
