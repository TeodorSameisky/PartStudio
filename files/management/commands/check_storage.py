import io
import uuid

from django.core.management.base import BaseCommand, CommandError

from files import blobs


class Command(BaseCommand):
    help = "Write, read and delete a small test object to prove that storage works."

    def handle(self, *args, **options):
        key, content = f"checks/{uuid.uuid4()}", uuid.uuid4().bytes
        try:
            blobs.save(key, io.BytesIO(content))
            with blobs.open_read(key) as stream:
                if stream.read() != content:
                    raise CommandError("Storage returned different content.")
            blobs.delete(key)
            if blobs.exists(key):
                raise CommandError("Storage did not delete the test object.")
        except CommandError:
            raise
        except Exception as error:
            raise CommandError(f"Storage failed: {type(error).__name__}: {error}") from error
        self.stdout.write(self.style.SUCCESS("Storage works."))
