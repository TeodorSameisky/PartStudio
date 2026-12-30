"""Parts as they would be after a review, so that people can try them before somebody decides.

An EDA tool otherwise gets only what is approved, see `catalogue`.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from uuid import UUID

from django.db.models import Q

from partstudio.core.errors import Missing
from partstudio.domain.cad.catalogue import Entry, entries_with
from partstudio.domain.cad.fitting import newest
from partstudio.domain.cad.models import Assignment, CadRevision, ItemVersion, PartCad
from partstudio.domain.cad.queries import versions_shown
from partstudio.domain.parts.models import Part, PartRevision
from partstudio.platform.reviews.models import OPEN, Reviewable


@dataclass(frozen=True)
class Trial:
    """A part that shows what is reviewed."""

    subject: PartRevision | CadRevision
    cad: Assignment  # approved, or a part of the review

    @property
    def part(self) -> Part:
        return self.cad.part

    @property
    def revision(self) -> PartRevision:
        """What it says about the part."""
        return self.subject if isinstance(self.subject, PartRevision) else self.part.shown


def trials(subjects: Iterable[Reviewable]) -> dict[UUID, list[Trial]]:
    """By the ID of the review. An MPN or a PCB is nothing that could be placed."""
    subjects = list(subjects)
    parts = {one.part_id: one for one in subjects if isinstance(one, PartRevision)}
    changes = {one.pk: one for one in subjects if isinstance(one, CadRevision)}
    chosen = Assignment.objects.filter(symbol__isnull=False).select_related(
        "part__category", "part__shown", "part__replaced_by", "revision"
    )
    # The CAD data of a new part is approved together with it.
    along = Q(part__current=None, revision__state__in=OPEN)
    found = [
        *(
            Trial(parts[cad.part_id], cad)
            for cad in chosen.filter(along | Q(valid_for__isnull=False), part__in=parts)
        ),
        *(Trial(changes[cad.revision_id], cad) for cad in chosen.filter(revision__in=changes)),
        *_examples({pk: one for pk, one in changes.items() if not one.part_id}),
    ]
    by_review = defaultdict(list)
    for trial in sorted(found, key=lambda trial: trial.part.kpn_order):
        by_review[trial.subject.pk].append(trial)
    return dict(by_review)


def _examples(changes: Mapping[UUID, CadRevision]) -> Iterator[Trial]:
    """Every new symbol and footprint in a part that uses it, with as few parts as possible."""
    new = dict(ItemVersion.objects.filter(revision__in=changes).values_list("item", "revision"))
    using = PartCad.objects.filter(
        Q(current__symbol__in=new) | Q(current__footprint__in=new), part__do_not_use=False
    )
    pair = ("current__symbol_id", "current__footprint_id")
    one_of_each = using.order_by(*pair, "part__kpn_order").distinct(*pair)
    shows = {
        row.current: new.keys() & {row.current.symbol_id, row.current.footprint_id}
        for row in one_of_each.select_related("current__part__category", "current__part__shown")
    }
    seen: set[UUID] = set()
    for cad in sorted(shows, key=lambda cad: (-len(shows[cad]), cad.part.kpn_order)):
        for change in {new[item] for item in shows[cad] - seen}:
            yield Trial(changes[change], cad)
        seen |= shows[cad]


def entry_of(trial: Trial) -> Entry:
    """What a tool gets of it."""
    cad, subject = trial.cad, trial.subject
    change = subject if isinstance(subject, CadRevision) else cad.revision
    items = [pk for pk in (cad.symbol_id, cad.footprint_id) if pk]
    versions = versions_shown(change, items) if change.is_open else newest(items)
    for item in (cad.symbol, cad.footprint):
        if item and item.pk not in versions:
            raise Missing(f"{item} is not in the library.")
    return entries_with([(trial.part, trial.revision, cad)], versions)[0]
