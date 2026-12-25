"""/healthz: the process answers. /readyz: the database is reachable and up to date."""

import logging
from collections.abc import Callable

from django.db import DatabaseError, connection
from django.db.migrations.executor import MigrationExecutor
from django.http import HttpRequest, HttpResponse, JsonResponse

logger = logging.getLogger(__name__)


class HealthMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response
        self.schema_checked = False

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path == "/healthz":
            return JsonResponse({"status": "ok"})
        if request.path == "/readyz":
            if problem := self._find_problem():
                return JsonResponse({"status": "not ready", "problem": problem}, status=503)
            return JsonResponse({"status": "ok"})
        return self.get_response(request)

    def _find_problem(self) -> str:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            if not self.schema_checked:
                executor = MigrationExecutor(connection)
                if executor.migration_plan(executor.loader.graph.leaf_nodes()):
                    return "database migrations are pending"
                self.schema_checked = True
        except DatabaseError:
            logger.exception("The readiness check could not use the database")
            return "database is unavailable"
        finally:
            connection.close_if_unusable_or_obsolete()
        return ""
