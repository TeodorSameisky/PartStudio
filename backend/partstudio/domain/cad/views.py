"""Pictures of symbols and footprints.

The drawings are made when somebody looks at them. The 3D views take a while, so the worker makes
them after an upload, one after the other.
"""

import io
import logging
from collections.abc import Iterable

from django.db.models import Exists, OuterRef, Q, QuerySet

from partstudio.domain.cad.contents import text_of
from partstudio.domain.cad.kicad.drawing import DRAWING, Drawing, draw_footprint, draw_symbol
from partstudio.domain.cad.kicad.scene import SCENE, NoView, build_view
from partstudio.domain.cad.models import ItemKind, ItemVersion, ModelView
from partstudio.platform.files.models import StoredFile
from partstudio.platform.files.store import open_file, store

logger = logging.getLogger(__name__)

NOT_MADE = "The 3D view could not be made."
UNFINISHED = Q(file=None, problem="")  # the worker is making it, or was stopped by it


# --- Drawings --------------------------------------------------------------


def draw(version: ItemVersion) -> Drawing:
    item = version.item
    drawn = draw_symbol if item.kind == ItemKind.SYMBOL else draw_footprint
    return drawn(item.name, text_of(version))


def drawing_id(version: ItemVersion) -> str:
    """Another drawing has another ID, so browsers can keep each of them."""
    return f"{DRAWING}-{version.file_id[:16]}"


# --- 3D views --------------------------------------------------------------


def views_of(versions: Iterable[ItemVersion]) -> dict[str, ModelView]:
    """The views that are there, by the file of the footprint."""
    files = {version.file_id for version in versions}
    found = ModelView.objects.filter(pk__in=files).select_related("file")
    return {view.source_id: view for view in found}


def with_model() -> QuerySet[ItemVersion]:
    """Footprints that have a 3D model in their file."""
    inside = {"models": [{"inside": True}]}
    return ItemVersion.objects.filter(item__kind=ItemKind.FOOTPRINT, facts__contains=inside)


def missing_views() -> list[StoredFile]:
    made = ModelView.objects.filter(source=OuterRef("file"), drawing=SCENE).exclude(UNFINISHED)
    waiting = with_model().exclude(Exists(made)).order_by("-revision__created_at")
    return list(StoredFile.objects.filter(pk__in=waiting.values("file")))


def make_view(source: StoredFile) -> ModelView:
    with open_file(source) as stream:
        text = stream.read().decode()
    # Written first. A model that stops the worker is tried once more, because an update of the
    # server stops it too, and then never again.
    again = ModelView.objects.filter(UNFINISHED, source=source, drawing=SCENE).exists()
    view, _ = ModelView.objects.update_or_create(
        source=source,
        defaults={
            "drawing": SCENE,
            "file": None,
            "size": None,
            "problem": NOT_MADE if again else "",
        },
    )
    try:
        made = build_view(text)
    except NoView as reason:
        view.problem = str(reason)
    except Exception:  # nobody thought of such a footprint, but the next ones get their view
        logger.exception("No 3D view of %s", source.checksum)
        view.problem = NOT_MADE
    else:
        view.file, view.size, view.problem = _store(view, made.content), made.size, ""
    view.save()
    return view


def _store(view: ModelView, content: bytes) -> StoredFile:
    try:
        return store(io.BytesIO(content))
    except Exception:
        view.delete()  # the storage does not answer, so the next run tries it again
        raise
