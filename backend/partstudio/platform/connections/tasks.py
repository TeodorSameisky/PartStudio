from partstudio.platform.connections.rules import tidy
from partstudio.platform.jobs.schedule import scheduled


@scheduled("connections.tidy", "Delete expired tokens and unused clients", cron="30 3 * * *")
def remove_unused() -> str:
    return f"{tidy()} unused clients deleted"
