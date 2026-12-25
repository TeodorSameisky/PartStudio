from procrastinate.contrib.django import app

from partstudio.platform.jobs.schedule import restart_abandoned


# Without a lock, because a worker that stops during this job would keep that lock as well.
@app.periodic(cron="*/5 * * * *")
@app.task(name="jobs.restart", queueing_lock="jobs.restart")
def restart(timestamp: int) -> None:
    restart_abandoned()
