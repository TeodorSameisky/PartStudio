from partstudio.platform.files.store import verify
from partstudio.platform.jobs.schedule import scheduled


@scheduled("files.check", "Check that all files exist", cron="0 2 * * *")
def check() -> str:
    """Only the existence. Reading every file is left to the command verify_files."""
    report = verify(read_content=False)
    if not report.healthy:
        raise RuntimeError(f"Files are missing in the storage: {report}")
    return str(report)
