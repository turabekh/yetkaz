from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Aliases, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.catalog.aliases import AliasListing, AliasQuery
from app.core.catalog.entities import ProductAlias

router = APIRouter(prefix="/api/admin/aliases", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]


class AliasOut(BaseModel):
    id: str
    text: str
    product_id: str
    product_name_uz: str
    product_name_ru: str
    source: str
    hits: int
    last_used_at: datetime | None
    created_at: datetime | None


class AliasPageOut(BaseModel):
    items: list[AliasOut]
    total: int
    page: int
    limit: int


class AliasPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = Field(default=None, max_length=200)
    product_id: UUID | None = None
    promote: bool = False


class AliasEditedOut(BaseModel):
    id: str
    text: str
    product_id: str
    source: str
    hits: int


def listing_out(listing: AliasListing) -> AliasOut:
    alias = listing.alias
    return AliasOut(
        id=alias.id,
        text=alias.text,
        product_id=alias.product_id,
        product_name_uz=listing.product_name_uz,
        product_name_ru=listing.product_name_ru,
        source=alias.source.value,
        hits=alias.hits,
        last_used_at=alias.last_used_at,
        created_at=alias.created_at,
    )


def edited_out(alias: ProductAlias) -> AliasEditedOut:
    return AliasEditedOut(
        id=alias.id,
        text=alias.text,
        product_id=alias.product_id,
        source=alias.source.value,
        hits=alias.hits,
    )


@router.get("", response_model=AliasPageOut)
async def list_aliases(
    claims: AdminClaims,
    aliases: Aliases,
    q: Annotated[str | None, Query(max_length=200)] = None,
    source: Literal["manual", "learned"] | None = None,
    product_id: UUID | None = None,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AliasPageOut:
    query = AliasQuery(
        q=q.strip() or None if q else None,
        source=source,
        product_id=str(product_id) if product_id else None,
        limit=limit,
        offset=(page - 1) * limit,
    )
    items, total = await aliases.list(claims.store_id, query)
    return AliasPageOut(items=[listing_out(x) for x in items], total=total, page=page, limit=limit)


@router.patch("/{alias_id}", response_model=AliasEditedOut)
async def edit_alias(
    alias_id: UUID, body: AliasPatchIn, claims: AdminClaims, aliases: Aliases
) -> AliasEditedOut:
    alias = await aliases.edit(
        claims.store_id,
        str(alias_id),
        text=body.text,
        product_id=str(body.product_id) if body.product_id else None,
        promote=body.promote,
    )
    return edited_out(alias)


@router.delete("/{alias_id}", status_code=204)
async def delete_alias(alias_id: UUID, claims: AdminClaims, aliases: Aliases) -> Response:
    await aliases.delete(claims.store_id, str(alias_id))
    return Response(status_code=204)
