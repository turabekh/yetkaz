from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Categories, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.catalog.categories import CategoryListing
from app.core.catalog.entities import Category

router = APIRouter(prefix="/api/admin/categories", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
Name = Annotated[str, Field(min_length=1, max_length=400)]


class CategoryNamesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name_uz: Name
    name_ru: Name


class CategoryCreateIn(CategoryNamesIn):
    parent_id: UUID | None = None


class CategoryMoveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parent_id: UUID | None = None


class CategoryOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parent_id: UUID | None = None
    ids: list[UUID] = Field(max_length=1000)


class CategoryOut(BaseModel):
    id: str
    parent_id: str | None
    name_uz: str
    name_ru: str
    sort: int
    product_count: int = 0


class CategoryListOut(BaseModel):
    items: list[CategoryOut]


def category_out(category: Category, product_count: int = 0) -> CategoryOut:
    return CategoryOut(
        id=category.id,
        parent_id=category.parent_id,
        name_uz=category.name_uz,
        name_ru=category.name_ru,
        sort=category.sort,
        product_count=product_count,
    )


def listing_out(listing: CategoryListing) -> CategoryOut:
    return category_out(listing.category, listing.product_count)


def optional_id(value: UUID | None) -> str | None:
    return str(value) if value else None


@router.get("", response_model=CategoryListOut)
async def list_categories(claims: AdminClaims, categories: Categories) -> CategoryListOut:
    return CategoryListOut(
        items=[listing_out(x) for x in await categories.list_tree(claims.store_id)]
    )


@router.post("", response_model=CategoryOut, status_code=201)
async def create_category(
    body: CategoryCreateIn, claims: AdminClaims, categories: Categories
) -> CategoryOut:
    created = await categories.create(
        claims.store_id, body.name_uz, body.name_ru, optional_id(body.parent_id)
    )
    return category_out(created)


@router.put("/order", response_model=CategoryListOut)
async def reorder_categories(
    body: CategoryOrderIn, claims: AdminClaims, categories: Categories
) -> CategoryListOut:
    ids = [str(x) for x in body.ids]
    reordered = await categories.reorder(claims.store_id, optional_id(body.parent_id), ids)
    return CategoryListOut(items=[category_out(c) for c in reordered])


@router.patch("/{category_id}", response_model=CategoryOut)
async def rename_category(
    category_id: UUID, body: CategoryNamesIn, claims: AdminClaims, categories: Categories
) -> CategoryOut:
    renamed = await categories.update(claims.store_id, str(category_id), body.name_uz, body.name_ru)
    return category_out(renamed)


@router.post("/{category_id}/move", response_model=CategoryOut)
async def move_category(
    category_id: UUID, body: CategoryMoveIn, claims: AdminClaims, categories: Categories
) -> CategoryOut:
    moved = await categories.move(claims.store_id, str(category_id), optional_id(body.parent_id))
    return category_out(moved)


@router.delete("/{category_id}", status_code=204)
async def delete_category(
    category_id: UUID, claims: AdminClaims, categories: Categories
) -> Response:
    await categories.delete(claims.store_id, str(category_id))
    return Response(status_code=204)
