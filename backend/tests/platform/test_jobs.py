import pytest
from django.core.management import CommandError, call_command
from django.db import connection
from procrastinate.contrib.django import app
from procrastinate.contrib.django.models import ProcrastinateJob

from partstudio.core.errors import Missing
from partstudio.platform.jobs.models import JobResult
from partstudio.platform.jobs.schedule import (
    Job,
    jobs,
    request,
    restart_abandoned,
    run,
    worker_is_running,
)


@pytest.fixture
def work(monkeypatch):
    """A job whose work each test decides."""

    def set_work(function):
        monkeypatch.setitem(jobs, "test.job", Job("test.job", "Test", "0 0 * * *", function))

    return set_work


@pytest.mark.django_db
def test_the_last_result_is_remembered(work):
    work(lambda: "3 things done")
    result = run("test.job")
    assert (result.message, result.failed) == ("3 things done", False)

    def fail():
        raise RuntimeError("The disk is full")

    work(fail)
    with pytest.raises(RuntimeError):
        run("test.job")
    result = JobResult.objects.get()
    assert result.failed and result.message == "RuntimeError: The disk is full"
    assert result.finished_at >= result.started_at


def test_every_job_is_scheduled_for_the_worker():
    assert set(jobs) == {
        *("files.check", "connections.tidy", "pricing.rates", "pricing.expire"),
        *("cad.views", "cad.package", "cad.git"),
    }
    scheduled = app.periodic_registry.periodic_tasks.values()
    own = ("jobs.restart", "*/5 * * * *")  # keeps the others going, so nobody has to see it
    assert {(task.task.name, task.cron) for task in scheduled} - {own} == {
        (job.name, job.cron) for job in jobs.values()
    }


def worker(silent_for: str) -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO procrastinate_workers (last_heartbeat) "
            "VALUES (now() - %s::interval) RETURNING id",
            [silent_for],
        )
        return cursor.fetchone()[0]


@pytest.mark.django_db
def test_a_worker_that_stopped_is_noticed():
    worker("1 hour")
    assert not worker_is_running()
    with pytest.raises(CommandError, match="not running"):
        call_command("check_worker")
    worker("5 seconds")
    assert worker_is_running()
    call_command("check_worker")


@pytest.mark.django_db
def test_a_job_starts_again_if_its_worker_stopped():
    """Its lock would otherwise keep every later run waiting."""

    def start(name, by):
        request(name)
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM procrastinate_fetch_job_v2(NULL, %s)", [by])

    start("files.check", by=worker("1 hour"))
    start("pricing.rates", by=worker("1 hour"))
    request("pricing.rates")  # already waits again
    start("pricing.expire", by=worker("5 seconds"))  # still works on it
    assert restart_abandoned() == 2
    found = ProcrastinateJob.objects.values_list("task_name", "status").order_by("task_name")
    assert list(found) == [
        ("files.check", "todo"),
        ("pricing.expire", "doing"),
        ("pricing.rates", "todo"),
    ]
    assert restart_abandoned() == 0


@pytest.mark.django_db
def test_a_job_waits_only_once():
    assert request("pricing.expire")
    assert not request("pricing.expire")
    waiting = ProcrastinateJob.objects.get()
    assert (waiting.task_name, waiting.queueing_lock) == ("pricing.expire", "pricing.expire")
    with pytest.raises(Missing):
        request("unknown")
