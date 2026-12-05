from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.reports.dashboard import DashboardService
from app.core.reports.service import ReportService
from app.infra.db.repos.dashboard import SqlDashboardRepo
from app.infra.db.repos.reports import SqlReportsRepo
from app.infra.inventory import stock_overview_service_factory


def report_service_factory(clock: Clock) -> Callable[..., ReportService]:
    def build(session: Any, context: AuditContext | None = None) -> ReportService:
        repo = SqlReportsRepo(session)
        return ReportService(repo, repo, clock)

    return build


def dashboard_service_factory(clock: Clock) -> Callable[..., DashboardService]:
    stock = stock_overview_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> DashboardService:
        return DashboardService(SqlDashboardRepo(session), stock(session, context), clock)

    return build
