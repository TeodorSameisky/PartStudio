"""What waits for a person. A review can only be answered in PartStudio itself."""

from collections.abc import Callable, Iterable

from partstudio.domain.cad.models import CadRevision
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.avl import listed_uses, uses_decided_with
from partstudio.domain.parts.comparison import compare_part
from partstudio.domain.parts.models import MpnUse, PartRevision
from partstudio.domain.products.bom import count_problems, known_lines
from partstudio.domain.products.comparison import compare_pcb
from partstudio.domain.products.models import PcbRevision
from partstudio.interfaces import links
from partstudio.interfaces.mcp.facts import address, mpn_facts
from partstudio.interfaces.mcp.library import new_versions
from partstudio.interfaces.mcp.registry import Arguments, Facts, tool
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.inbox import Item, inbox
from partstudio.platform.reviews.models import Reviewable, State, Step
from partstudio.platform.reviews.workflow import followers

VIEWS = (Privilege.PART_VIEW, Privilege.PRODUCT_VIEW)


@tool("My reviews", either=VIEWS)
def my_reviews(user: User, wanted: Arguments) -> Facts:
    """What waits for the user's review and what it would change, and their own open work:
    drafts, what waits for others, and what a reviewer returned. At most 100 of each kind.

    Reviews can only be answered on their page in PartStudio, never through this connection.
    """
    # What waits depends on the right to approve, which no connection ever has. It is only read
    # here to choose the rows, and only for the areas that this connection may see.
    person = User.objects.get(pk=user.pk)
    hidden = {view.value for view in VIEWS if not user.may(view)}
    found = inbox(person.limited_to(person.privileges - hidden))
    return {
        "waiting_for_me": _rows(found.waiting, _changes),
        "asked_someone_else": _rows(found.others),
        "my_open_work": [
            {**row, "returned": bool(item.move and item.move.step == Step.RETURNED)}
            for item, row in zip(found.own, _rows(found.own), strict=True)
        ],
    }


def _rows(
    items: Iterable[Item], more: Callable[[Reviewable], Facts] = lambda subject: {}
) -> list[Facts]:
    return [
        {
            "what": str(item.subject),
            "state": State(item.subject.state).label,
            "review": address(links.review(item.workflow.kind, item.subject.pk)),
            "page": address(links.of_subject(item.subject)),
            **more(item.subject),
        }
        for item in items
    ]


def _changes(subject: Reviewable) -> Facts:
    """What the review decides about, shortly."""
    match subject:
        case MpnUse():
            return {
                "changes": f"{subject.part.kpn} may then use {subject.manufacturer_part}.",
                "restriction": subject.restriction,
            }
        case ManufacturerPart():
            return {"changes": "The MPN may then be used.", "mpn": mpn_facts(subject)}
        case CadRevision():
            return _of_cad(subject)
        case PcbRevision():
            return _of_pcb(subject)
        case PartRevision():
            return _of_part(subject)
    raise NotImplementedError(type(subject))


def _of_pcb(revision: PcbRevision) -> Facts:
    found = compare_pcb(revision)
    problems = {
        "bom_problems": {
            problem.label: number for problem, number in count_problems(known_lines(revision))
        }
    }
    if found is None:
        first = "The first release of this PCB. Call get_bom for its parts."
        return {"changes": first, **problems}
    return {
        "changes": f"Compared with revision {found.base.name}. Call compare_pcb_revisions.",
        "bom_lines": {
            "added": len(found.bom.added),
            "changed": len(found.bom.changed),
            "deleted": len(found.bom.deleted),
        },
        **problems,
    }


def _of_cad(revision: CadRevision) -> Facts:
    given = revision.assignments.select_related("symbol", "footprint").first()
    return {
        "changes": new_versions(revision),
        "symbol_of_the_part": str(given.symbol) if given and given.symbol else None,
        "footprint_of_the_part": str(given.footprint) if given and given.footprint else None,
        "reason": revision.change_reason,
    }


def _of_part(revision: PartRevision) -> Facts:
    found = compare_part(revision)
    in_use = listed_uses(revision.part).filter(state=State.APPROVED)
    return {
        "new_part": found.base is None,
        "changes": [
            {"what": field.name, "before": field.before, "after": field.after}
            for field in found.fields
            if field.changed
        ],
        "reason": revision.change_reason,
        "new_mpns": [
            {
                "mpn": str(use.manufacturer_part),
                "description": use.manufacturer_part.description,
                "mpn_approval": State(use.manufacturer_part.state).label,
                "restriction": use.restriction,
            }
            for use in uses_decided_with(revision)
        ],
        "mpns_already_in_use": [str(use.manufacturer_part) for use in in_use],
        "cad_data": [_of_cad(one) for one in followers(revision) if isinstance(one, CadRevision)],
    }
