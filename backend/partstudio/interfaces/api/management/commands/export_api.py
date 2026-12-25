import json
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from partstudio.interfaces.api.app import schema


class Command(BaseCommand):
    help = "Write the OpenAPI description of the API, from which the app gets its types."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("file", type=Path)

    def handle(self, *args: Any, file: Path, **options: Any) -> None:
        text = json.dumps(schema(), indent=2, ensure_ascii=False, default=str) + "\n"
        file.write_text(text, encoding="utf-8", newline="\n")
        self.stdout.write(f"Wrote {file}")
