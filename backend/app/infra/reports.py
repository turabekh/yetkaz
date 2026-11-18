from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.reports.service import ReportService
from app.infra.db.repos.reports import SqlReportsRepo


def report_service_factory(clock: Clock) -> Callable[..., ReportService]:
    def build(session: Any, context: AuditContext | None = None) -> ReportService:
        repo = SqlReportsRepo(session)
        return ReportService(repo, repo, clock)

    return build
