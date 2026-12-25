#!/usr/bin/env python
"""Command line of PartStudio. `python manage.py help` lists the commands."""

import asyncio
import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "partstudio.config.settings")
    if sys.platform == "win32":
        # The worker talks to PostgreSQL asynchronously, which needs this loop on Windows.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
