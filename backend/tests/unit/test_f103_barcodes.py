import pytest

from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.catalog.barcodes import clean_barcodes, normalise_barcode
from app.core.catalog.errors import (
    BarcodeNotFound,
    ProductBarcodeInvalid,
    ProductBarcodeTaken,
    ProductNotFound,
)
from app.core.catalog.fakes import (
    InMemoryCategoryRepo,
    InMemoryProductAliasRepo,
    InMemoryProductBarcodeRepo,
    InMemoryProductRepo,
)
from app.core.catalog.products import ProductService
from app.core.clock import FixedClock
from app.core.ids import new_id

STORE = new_id()
OTHER_STORE = new_id()


class World:
    def __init__(self) -> None:
        self.products = InMemoryProductRepo()
        self.barcodes = InMemoryProductBarcodeRepo()
        self.products.barcodes = self.barcodes
        self.audit_repo = InMemoryAuditRepo()
        self.service = ProductService(
            self.products,
            InMemoryProductAliasRepo(),
            InMemoryCategoryRepo(),
            AuditService(self.audit_repo, FixedClock()),
            self.barcodes,
        )

    async def add(self, name: str = "Non", store: str = STORE, **extra):
        data = {"name_uz": name, "name_ru": f"{name}-ru", "unit": "piece", "price": 4000, **extra}
        return await self.service.create(store, data)

    def entries(self, action: str):
        return [e for e in self.audit_repo.rows if e.action == action]


@pytest.fixture
def world() -> World:
    return World()


VALID_CODES = [
    ("  0012345678905 ", "0012345678905"),
    ("4780000000017", "4780000000017"),
    ("ABC-123/x", "ABC-123/x"),
    ("7", "7"),
    ("x" * 64, "x" * 64),
]
INVALID_CODES = ["", "   ", "12 34", "x" * 65, "kodé", "tab\tcode", 4780000000017, None]


@pytest.mark.parametrize(("raw", "expected"), VALID_CODES)
def test_normalise_barcode_strips_and_keeps_leading_zeros(raw, expected):
    assert normalise_barcode(raw) == expected


@pytest.mark.parametrize("raw", INVALID_CODES)
def test_normalise_barcode_rejects_empty_long_spaced_non_ascii_and_non_strings(raw):
    with pytest.raises(ProductBarcodeInvalid) as error:
        normalise_barcode(raw)
    assert error.value.fields == {"code": "invalid"}


def test_clean_barcodes_dedupes_exact_codes_and_caps_the_count():
    assert clean_barcodes(["123", " 123", "0123"]) == ["123", "0123"]
    with pytest.raises(ProductBarcodeInvalid) as error:
        clean_barcodes([str(n) for n in range(51)])
    assert error.value.fields == {"barcodes": "invalid"}
    with pytest.raises(ProductBarcodeInvalid):
        clean_barcodes("123")


async def test_product_holds_several_barcodes_returned_sorted(world):
    created = await world.add(barcodes=["900", "100", "500"])
    assert created.barcodes == ["100", "500", "900"]
    assert (await world.service.get(STORE, created.product.id)).barcodes == ["100", "500", "900"]
    assert world.entries("product.create")[0].after["barcodes"] == ["100", "500", "900"]


async def test_barcode_on_another_product_in_the_store_is_taken(world):
    await world.add("Non", barcodes=["111"])
    with pytest.raises(ProductBarcodeTaken):
        await world.add("Sut", barcodes=["111"])
    other = await world.add("Sut")
    with pytest.raises(ProductBarcodeTaken) as error:
        await world.service.attach_barcode(STORE, other.product.id, "111")
    assert error.value.fields == {"code": "taken"}
    with pytest.raises(ProductBarcodeTaken):
        await world.service.update(STORE, other.product.id, {"barcodes": ["111"]})


async def test_another_store_may_reuse_the_same_code(world):
    await world.add("Non", barcodes=["111"])
    foreign = await world.add("Non", store=OTHER_STORE, barcodes=["111"])
    assert foreign.barcodes == ["111"]


async def test_patch_replaces_barcodes_as_a_set_and_audits_the_change(world):
    created = await world.add(barcodes=["111", "222"])
    updated = await world.service.update(STORE, created.product.id, {"barcodes": ["333", "222"]})
    assert updated.barcodes == ["222", "333"]
    entry = world.entries("product.update")[0]
    assert (entry.before, entry.after) == (
        {"barcodes": ["111", "222"]},
        {"barcodes": ["222", "333"]},
    )
    assert sorted(b.code for b in world.barcodes.rows.values()) == ["222", "333"]


async def test_patch_with_the_same_barcodes_writes_nothing(world):
    created = await world.add(barcodes=["111", "222"])
    await world.service.update(STORE, created.product.id, {"barcodes": [" 222", "111"]})
    assert world.entries("product.update") == []


async def test_attach_adds_the_code_and_records_barcode_add(world):
    created = await world.add()
    detail = await world.service.attach_barcode(STORE, created.product.id, " 0042 ")
    assert detail.barcodes == ["0042"]
    assert [e.after for e in world.entries("product.barcode_add")] == [{"code": "0042"}]


async def test_attaching_a_code_already_on_the_product_is_a_no_op(world):
    created = await world.add(barcodes=["0042"])
    detail = await world.service.attach_barcode(STORE, created.product.id, "0042")
    assert detail.barcodes == ["0042"]
    assert world.entries("product.barcode_add") == []


async def test_remove_deletes_the_code_and_records_barcode_remove(world):
    created = await world.add(barcodes=["0042", "0043"])
    detail = await world.service.remove_barcode(STORE, created.product.id, "0042")
    assert detail.barcodes == ["0043"]
    assert [e.before for e in world.entries("product.barcode_remove")] == [{"code": "0042"}]


async def test_removing_a_code_of_another_product_is_not_found(world):
    await world.add("Non", barcodes=["0042"])
    other = await world.add("Sut")
    with pytest.raises(BarcodeNotFound):
        await world.service.remove_barcode(STORE, other.product.id, "0042")
    with pytest.raises(BarcodeNotFound):
        await world.service.remove_barcode(STORE, other.product.id, "bad code")


async def test_attach_to_a_missing_product_is_product_not_found(world):
    with pytest.raises(ProductNotFound):
        await world.service.attach_barcode(STORE, new_id(), "0042")


async def test_lookup_finds_the_owner_and_misses_unknown_or_invalid_codes(world):
    created = await world.add(barcodes=["0042"])
    found = await world.service.lookup_barcode(STORE, " 0042")
    assert (found.product.id, found.barcodes) == (created.product.id, ["0042"])
    for code in ("42", "bad code", ""):
        with pytest.raises(BarcodeNotFound):
            await world.service.lookup_barcode(STORE, code)
    with pytest.raises(BarcodeNotFound):
        await world.service.lookup_barcode(OTHER_STORE, "0042")


async def test_list_query_matches_an_exact_barcode(world):
    created = await world.add("Non", barcodes=["4780000000017"])
    await world.add("Sut")
    page = await world.service.list(STORE, query="4780000000017")
    assert [p.id for p in page.items] == [created.product.id]
    assert (await world.service.list(STORE, query="478000")).items == []
