"""Shared API schema building blocks."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

MAX_PAGE_SIZE = 100


class ApiModel(BaseModel):
    """Base for request/response bodies: strict about unknown fields, trims strings."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, from_attributes=True)


class PageParams(BaseModel):
    limit: int = Field(default=25, ge=1, le=MAX_PAGE_SIZE)
    offset: int = Field(default=0, ge=0, le=100_000)


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
