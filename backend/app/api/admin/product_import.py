from typing import Annotated

from fastapi import APIRouter, FastAPI, File, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from app.api.deps import ProductImports, require_roles
from app.api.errors import error_body
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.catalog.csv_import import MAX_IMPORT_BYTES, template_csv
from app.core.catalog.errors import ImportFinished

router = APIRouter(prefix="/api/admin/products/import", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
TEMPLATE_NAME = "products-template.csv"


class ImportErrorOut(BaseModel):
    row: int
    column: str | None
    code: str


class ImportReportOut(BaseModel):
    commit: bool
    rows: int
    create: int
    update: int
    opening_lines: int
    categories_created: int
    errors: list[ImportErrorOut]


@router.get("/template")
async def download_template(claims: AdminClaims) -> Response:
    return Response(
        template_csv(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{TEMPLATE_NAME}"'},
    )


@router.post("", response_model=ImportReportOut)
async def import_products(
    claims: AdminClaims,
    imports: ProductImports,
    file: Annotated[UploadFile, File()],
    commit: Annotated[bool, Query()] = False,
) -> ImportReportOut:
    data = await file.read(MAX_IMPORT_BYTES + 1)
    report = await imports.run(
        claims.store_id, claims.user_id, file.filename or "", data, commit=commit
    )
    return ImportReportOut.model_validate(report.as_dict())


async def handle_import_finished(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ImportFinished)
    if exc.status == 200:
        return JSONResponse(exc.report, status_code=200)
    return JSONResponse({**error_body(exc.code, exc.message), **exc.report}, status_code=exc.status)


def install_import_handlers(application: FastAPI) -> None:
    application.add_exception_handler(ImportFinished, handle_import_finished)
