from django.conf import settings

from partstudio.domain.pricing.distributors import delete_expired
from partstudio.domain.pricing.rates import update_rates
from partstudio.platform.jobs.schedule import scheduled


@scheduled("pricing.rates", "Update the exchange rates", cron="15 */6 * * *")
def rates() -> str:
    if not settings.EXCHANGE_RATES_URL:
        return "Turned off in the settings of this server"
    return f"{update_rates()} rates updated"


@scheduled("pricing.expire", "Delete expired distributor prices", cron="5 * * * *")
def expire() -> str:
    return f"{delete_expired()} prices deleted"
