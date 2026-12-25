"""Work that runs on a schedule."""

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


@router.get("/jobs", response=Jobs)
def list_jobs(request: Request) -> Jobs:
    require(request.user, Privilege.USER_MANAGE)
    results = JobResult.objects.in_bulk()
    rows = []
    for job in schedule.jobs.values():
        last = results.get(job.name)
        rows.append(
            JobInfo(
                name=job.name,
                title=job.title,
                cron=job.cron,
                last=JobRun(
                    started_at=last.started_at,
                    finished_at=last.finished_at,
                    message=last.message,
                    failed=last.failed,
                )
                if last
                else None,
            )
        )
    return Jobs(worker_running=schedule.worker_is_running(), jobs=rows)


class JobRequest(BaseModel):
    requested: bool  # false: it waits in the queue already


@router.post("/jobs/{name}/run", response=JobRequest)
def run_job(request: Request, name: str) -> JobRequest:
    """The worker starts it within seconds."""
    require(request.user, Privilege.USER_MANAGE)
    return JobRequest(requested=schedule.request(name))
