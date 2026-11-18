from dataclasses import dataclass, field
from typing import Any

from app.core.audit.service import AuditService
from app.core.catalog.categories import CategoryService
from app.core.catalog.csv_import import (
    MAX_IMPORT_BYTES,
    ImportRow,
    RowError,
    default_step,
    parse,
)
from app.core.catalog.entities import Product, ProductImport
from app.core.catalog.errors import ImportFileTooLarge, ImportFinished, ImportHasErrors
from app.core.catalog.ports import ProductImportRepo
from app.core.catalog.products import ProductService
from app.core.errors import DomainError
from app.core.ids import new_id
from app.core.inventory.entities import MovementDraft, MovementType
from app.core.inventory.service import InventoryService

REF_TYPE = "product_import"
FIELD_COLUMNS = {"category_id": "category", "barcodes": "barcode", "code": "barcode"}
MAX_FILENAME = 255


def error_column(error: DomainError, fallback: str | None = None) -> str | None:
    if not error.fields:
        return fallback
    name = next(iter(error.fields))
    return FIELD_COLUMNS.get(name, name)


@dataclass
class ImportReport:
    commit: bool
    rows: int = 0
    create: int = 0
    update: int = 0
    opening_lines: int = 0
    categories_created: int = 0
    errors: list[RowError] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "commit": self.commit,
            "rows": self.rows,
            "create": self.create,
            "update": self.update,
            "opening_lines": self.opening_lines,
            "categories_created": self.categories_created,
            "errors": [e.as_dict() for e in sorted(self.errors, key=lambda e: e.row)],
        }


@dataclass
class ProductImportService:
    products: ProductService
    categories: CategoryService
    inventory: InventoryService
    imports: ProductImportRepo
    audit: AuditService

    async def run(
        self, store_id: str, user_id: str | None, filename: str, data: bytes, commit: bool
    ) -> ImportReport:
        if len(data) > MAX_IMPORT_BYTES:
            raise ImportFileTooLarge()
        parsed = parse(data)
        report = ImportReport(commit=commit, rows=len(parsed.rows), errors=list(parsed.errors))
        failed = {e.row for e in parsed.errors}
        import_id = new_id()
        paths: dict[tuple[str, ...], str] = {}
        drafts: list[MovementDraft] = []
        if not parsed.too_many_rows:
            for row in parsed.rows:
                if row.line in failed:
                    continue
                try:
                    draft = await self.apply_row(store_id, row, paths, report, import_id)
                except RowFailed as failure:
                    report.errors.append(failure.error)
                    continue
                if draft is not None:
                    drafts.append(draft)
        if drafts and not report.errors:
            try:
                await self.inventory.post(store_id, drafts, actor_id=user_id)
            except DomainError as error:
                report.errors.append(RowError(0, "opening_qty", error.code))
        report.opening_lines = len(drafts)
        if report.errors:
            if commit:
                raise ImportHasErrors(report.as_dict())
            raise ImportFinished(report.as_dict())
        record = ProductImport(
            id=import_id,
            store_id=store_id,
            user_id=user_id,
            filename=(filename or "import.csv")[:MAX_FILENAME],
            rows=report.rows,
            created=report.create,
            updated=report.update,
            opening_lines=report.opening_lines,
        )
        await self.imports.add(record)
        await self.audit.record(
            "product.import",
            "product_import",
            import_id,
            after={
                "filename": record.filename,
                "rows": record.rows,
                "created": record.created,
                "updated": record.updated,
                "opening_lines": record.opening_lines,
            },
            store_id=store_id,
        )
        if not commit:
            raise ImportFinished(report.as_dict())
        return report

    async def apply_row(
        self,
        store_id: str,
        row: ImportRow,
        paths: dict[tuple[str, ...], str],
        report: ImportReport,
        import_id: str,
    ) -> MovementDraft | None:
        existing = await self.match(store_id, row)
        if existing is not None and row.opening_qty is not None:
            raise RowFailed(RowError(row.line, "opening_qty", "import.opening_qty_existing"))
        data = dict(row.fields)
        if row.category_path:
            data["category_id"] = await self.category_for(store_id, row, paths, report)
        try:
            if existing is None:
                if "step" not in data and default_step(str(data.get("unit", ""))):
                    data["step"] = default_step(str(data["unit"]))
                if row.barcodes:
                    data["barcodes"] = row.barcodes
                detail = await self.products.create(store_id, data)
                report.create += 1
            else:
                if row.barcodes:
                    current = await self.products.codes(store_id, existing.id)
                    data["barcodes"] = [*current, *row.barcodes]
                detail = await self.products.update(store_id, existing.id, data)
                report.update += 1
        except DomainError as error:
            raise RowFailed(RowError(row.line, error_column(error), error.code)) from error
        if row.opening_qty is None:
            return None
        return MovementDraft(
            product_id=detail.product.id,
            qty=row.opening_qty,
            type=MovementType.RECEIPT,
            ref_type=REF_TYPE,
            ref_id=import_id,
            unit_cost=row.cost,
        )

    async def match(self, store_id: str, row: ImportRow) -> Product | None:
        owners: set[str] = set()
        for code in row.barcodes:
            found = await self.products.find_barcode(store_id, code)
            if found is not None:
                owners.add(found.product_id)
        if len(owners) > 1:
            raise RowFailed(RowError(row.line, "barcode", "import.barcode_conflict"))
        if owners:
            return await self.products.products.get(store_id, owners.pop())
        name = row.fields.get("name_uz")
        if not name:
            return None
        return await self.products.products.find_by_name(store_id, " ".join(name.split()))

    async def category_for(
        self,
        store_id: str,
        row: ImportRow,
        paths: dict[tuple[str, ...], str],
        report: ImportReport,
    ) -> str:
        parent_id: str | None = None
        key: tuple[str, ...] = ()
        for name in row.category_path:
            key = (*key, " ".join(name.split()).casefold())
            if key in paths:
                parent_id = paths[key]
                continue
            tree = await self.categories.tree(store_id)
            found = next(
                (c for c in tree.children(parent_id) if c.name_uz.casefold() == key[-1]), None
            )
            if found is None:
                try:
                    found = await self.categories.create(store_id, name, name, parent_id)
                except DomainError as error:
                    raise RowFailed(RowError(row.line, "category", error.code)) from error
                report.categories_created += 1
            paths[key] = found.id
            parent_id = found.id
        assert parent_id is not None
        return parent_id


class RowFailed(Exception):
    def __init__(self, error: RowError) -> None:
        super().__init__(error.code)
        self.error = error
