"""Base classes for API request and response models.

Every request body model must inherit from ``RequestModel`` so that unknown fields are
rejected (no mass assignment) and strings are stripped. See SECURITY-BASELINE.md §2.
"""

from pydantic import BaseModel, ConfigDict


class RequestModel(BaseModel):
    """Strict base for request bodies: unknown fields are an error."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)


class ResponseModel(BaseModel):
    """Base for response bodies."""

    model_config = ConfigDict(from_attributes=True)
