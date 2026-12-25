"""Declare a job and when it runs.

    @scheduled("files.check", "Check that all files exist", cron="0 2 * * *")
    def check() -> str:
        return "120 files checked"

Declarations belong into a module named `tasks`, which the worker finds by itself.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import connection, transaction
from django.utils import timezone
from procrastinate.contrib.django import app
from procrastinate.contrib.django.models import ProcrastinateJob, ProcrastinateWorker
from procrastinate.exceptions import AlreadyEnqueued

from partstudio.core.errors import Missing
from partstudio.platform.jobs.models import JobResult

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Job:
    name: str
    title: str
    cron: str  # in UTC
    work: Callable[[], str]  # returns one line about what it did


jobs: dict[str, Job] = {}


def scheduled(
    name: str, title: str, *, cron: str
) -> Callable[[Callable[[], str]], Callable[[], str]]:
    def declare(work: Callable[[], str]) -> Callable[[], str]:
        jobs[name] = Job(name, title, cron, work)

        # The locks: never twice at the same time, and never twice in the queue.
        @app.periodic(cron=cron)
        @app.task(name=name, lock=name, queueing_lock=name)
        def task(timestamp: int) -> None:
            run(name)

        return work

    return declare


def run(name: str) -> JobResult:
    """Do the work now and remember how it went. An error is logged and raised again."""
    job, started = jobs[name], timezone.now()
    try:
        message, error = job.work(), None
    except Exception as problem:
        logger.exception("Job %s failed", name)
        message, error = f"{type(problem).__name__}: {problem}", problem
    result, _ = JobResult.objects.update_or_create(
        name=name,
        defaults={
            "started_at": started,
            "finished_at": timezone.now(),
            "message": message,
            "failed": error is not None,
        },
    )
    if error:
        raise error
    logger.info("Job %s: %s", name, message)
    return result


def _lately() -> datetime:
    """A worker gives a sign of life every ten seconds. Without one since then it is gone."""
    return timezone.now() - timedelta(minutes=1)


def worker_is_running() -> bool:
    return ProcrastinateWorker.objects.filter(last_heartbeat__gt=_lately()).exists()


def restart_abandoned() -> int:
    """Start the jobs again whose worker is gone, for example because the server was updated.

    Such a job would keep its lock for good, and no other run of it could ever start.
    """
    abandoned = ProcrastinateJob.objects.filter(status="doing").exclude(
        worker__last_heartbeat__gt=_lately()
    )
    count = 0
    for job in abandoned:
        logger.warning("The worker stopped during the job %s", job.task_name)
        with connection.cursor() as cursor:
            cursor.execute("SELECT procrastinate_finish_job_v1(%s, 'failed', true)", [job.pk])
        if job.task_name in jobs:
            request(job.task_name)
            count += 1
    return count


def request(name: str) -> bool:
    """Let the worker run a job soon. False if it already waits in the queue."""
    if name not in jobs:
        raise Missing("This job does not exist.")
    try:
        with transaction.atomic():  # so that the refusal does not spoil the caller's transaction
            app.configure_task(name, lock=name, queueing_lock=name).defer(timestamp=0)
    except AlreadyEnqueued:
        return False
    return True
