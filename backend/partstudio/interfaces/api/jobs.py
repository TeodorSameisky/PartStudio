"""Work that runs on a schedule."""

from collections.abc import Collection
from datetime import datetime

from ninja import Router
from pydantic import BaseModel

from partstudio.interfaces.api.auth import Request
from partstudio.platform.identity.access import require
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.jobs import schedule
from partstudio.platform.jobs.models import JobResult

router = Router(tags=["Jobs"])


class JobRun(BaseModel):
    started_at: datetime
    finished_at: datetime
    message: str
    failed: bool


class JobInfo(BaseModel):
    name: str
    title: str
    cron: str  # in UTC
    last: JobRun | None


class Jobs(BaseModel):
    worker_running: bool  # without a worker nothing on the schedule happens
    jobs: list[JobInfo]


def describe_jobs(names: Collection[str]) -> list[JobInfo]:
    results = JobResult.objects.in_bulk(names)
    rows = []
    for name in names:
        job, last = schedule.jobs[name], results.get(name)
        run = JobRun.model_validate(last, from_attributes=True) if last else None
        rows.append(JobInfo(name=name, title=job.title, cron=job.cron, last=run))
    return rows


@router.get("/jobs", response=Jobs)
def list_jobs(request: Request) -> Jobs:
    require(request.user, Privilege.USER_MANAGE)
    return Jobs(
        worker_running=schedule.worker_is_running(), jobs=describe_jobs(list(schedule.jobs))
    )


class JobRequest(BaseModel):
    requested: bool  # false: it waits in the queue already


@router.post("/jobs/{name}/run", response=JobRequest)
def run_job(request: Request, name: str) -> JobRequest:
    """The worker starts it within seconds."""
    require(request.user, Privilege.USER_MANAGE)
    return JobRequest(requested=schedule.request(name))
