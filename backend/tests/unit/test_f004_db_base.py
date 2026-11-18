import time
import uuid
from pathlib import Path

from sqlalchemy import DateTime, Integer
from sqlalchemy.orm import DeclarativeBase, mapped_column

from app.core.ids import new_id
from app.infra.db.base import StoreScopedMixin, TimestampMixin
from app.infra.db.models import StoreRow

BACKEND = Path(__file__).resolve().parents[2]


class LocalBase(DeclarativeBase):
    pass


class ScopedThing(StoreScopedMixin, LocalBase):
    __tablename__ = "scoped_things"
    id = mapped_column(Integer, primary_key=True)


def test_store_scoped_mixin_adds_required_indexed_store_fk():
    column = ScopedThing.__table__.c.store_id
    assert not column.nullable
    assert column.index
    assert [fk.target_fullname for fk in column.foreign_keys] == ["stores.id"]


def test_store_scoped_mixin_adds_timezone_aware_timestamps():
    for name in ("created_at", "updated_at"):
        column = ScopedThing.__table__.c[name]
        assert isinstance(column.type, DateTime)
        assert column.type.timezone
        assert not column.nullable
        assert column.server_default is not None
    assert ScopedThing.__table__.c.updated_at.onupdate is not None


def test_stores_table_has_timestamps_and_unique_slug():
    assert issubclass(StoreRow, TimestampMixin)
    assert StoreRow.__table__.c.slug.unique


def test_new_id_is_uuid7_and_sorts_by_time():
    first = new_id()
    time.sleep(0.002)
    second = new_id()
    assert uuid.UUID(first).version == 7
    assert uuid.UUID(first).variant == uuid.RFC_4122
    assert first < second


def test_alembic_template_has_no_comments_or_docstrings():
    template = (BACKEND / "migrations" / "script.py.mako").read_text()
    assert '"""' not in template
    assert not [line for line in template.splitlines() if line.lstrip().startswith("#")]
    assert "${upgrades" in template
