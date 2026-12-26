"""Turns the rows of the first version into records of this one.

Numbers, IDs, dates, approvals, files and the audit log stay the same. Three things were
stored differently and are worked out here: who decided about a record and when, the
conversation about it (both were partly only in the audit log), and which revision is shown.
"""

import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from datetime import timedelta
from io import BytesIO
from typing import Any
from uuid import UUID

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from django.conf import settings
from django.db.models import Model

from partstudio.core.text import match_key
from partstudio.domain.manufacturers.models import (
    Manufacturer,
    ManufacturerName,
    ManufacturerPart,
    StatusRecord,
)
from partstudio.domain.manufacturers.names import maker_key
from partstudio.domain.parts.models import (
    Category,
    MpnUse,
    NumberReservation,
    Organisation,
    Parameter,
    ParameterValue,
    Part,
    PartRevision,
)
from partstudio.domain.pricing.models import (
    ExchangeRate,
    Offer,
    OfferPrice,
    Provider,
    Purchase,
)
from partstudio.domain.products.models import (
    BomDownload,
    BomLine,
    Pcb,
    PcbFile,
    PcbRevision,
    Product,
    ProductPart,
    ProductPcb,
    Tag,
)
from partstudio.interfaces.first_version import words
from partstudio.interfaces.first_version.old import OldDatabase, Row
from partstudio.interfaces.first_version.write import insert
from partstudio.platform.audit.log import differing
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.connections.models import AllowedPrivilege
from partstudio.platform.files.models import Picture, StoredFile
from partstudio.platform.files.pictures import read_avatar
from partstudio.platform.identity.models import (
    GroupMapping,
    Role,
    RoleAssignment,
    RolePrivilege,
    User,
)
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import (
    OPEN,
    Contributor,
    Entry,
    Reviewable,
    ReviewRequest,
    State,
    Step,
)

FINAL = {Step.APPROVED, Step.REJECTED, Step.DISCARDED, Step.REVOKED}
TOGETHER = re.compile(r"Together with revision (\d+)")

# The column that said what a comment or a review request was about.
SUBJECTS: dict[str, type[Reviewable]] = {
    "part_revision_id": PartRevision,
    "manufacturer_part_id": ManufacturerPart,
    "source_id": MpnUse,
    "pcb_revision_id": PcbRevision,
}


def _pick(row: Row, names: str) -> Row:
    return {name: row[name] for name in names.split()}


def _without(row: Row, names: str) -> Row:
    return {name: value for name, value in row.items() if name not in names.split()}


class Import:
    """One run. Counts what was copied, under the name that people know."""

    def __init__(self, old: OldDatabase) -> None:
        self.old = old
        self.counts: dict[str, int] = {}
        self.not_administrators: list[str] = []  # roles that managed categories
        self._events: dict[UUID, list[Row]] = defaultdict(list)
        self._uses_with: dict[UUID, UUID] = {}
        self._kpns: dict[UUID, str] = {}

    def run(self) -> None:
        self._read_events()
        for copy in (
            *(self._people, self._files, self._mpns, self._parts, self._products, self._prices),
            *(self._conversations, self._audit_log),
        ):
            copy()

    def _copy(self, name: str, records: Iterable[Model]) -> None:
        self.counts[name] = insert(records)

    def _rows(self, table: str, make: Callable[..., Model], order: str = "id") -> Iterator[Model]:
        """For tables that did not change."""
        return (make(**row) for row in self.old.rows(table, order=order))

    # --- What only the audit log knows

    def _read_events(self) -> None:
        wanted = {*words.STEPS, "revision.started", "pcb.revision_started", "review.done"}
        for event in self.old.rows("audit_auditevent", order="at id"):
            if event["action"] in wanted:
                self._events[UUID(event["entity_id"])].append(event)

    def _author(self, item: UUID, *others: UUID | None) -> UUID:
        """Who started a revision."""
        for event in self._events[item]:
            if event["action"].endswith("started") and event["actor_id"]:
                return UUID(str(event["actor_id"]))
        return next(person for person in others if person)

    def _decision(self, row: Row, state: State) -> Row:
        """The final decision. In an open record the first version kept the last return."""
        if state in OPEN:
            return {"decided_at": None, "decided_by_id": None, "decision_note": ""}
        events = [
            event
            for event in self._events[row["id"]]
            if words.STEPS.get(event["action"]) in FINAL or event["action"] == "source.withdrawn"
        ]
        if events:
            last = events[-1]
            return {
                "decided_at": last["at"],
                "decided_by_id": last["actor_id"],
                "decision_note": last["reason"],
            }
        return {  # decided before the log knew this step
            "decided_at": row.get("decided_at") or row.get("released_at") or row["created_at"],
            "decided_by_id": row.get("decided_by_id") or row.get("released_by_id"),
            "decision_note": row.get("decision_note") or "",
        }

    # --- People

    def _people(self) -> None:
        # The first version had the same starting roles, which people may have changed. It also
        # knew privileges for plans that turned out differently. Those are left out.
        Role.objects.all().delete()
        AllowedPrivilege.objects.all().delete()
        self._copy("roles", self._rows("accounts_role", Role))
        insert(self._role_privileges())
        pictures = {
            row["user_id"]: read_avatar(BytesIO(row["content"]))
            for row in self.old.rows("accounts_useravatar", order="user_id")
        }
        insert(pictures.values())
        self._copy(
            "people",
            (
                User(**_without(row, "avatar_key"), picture=pictures.get(row["id"]))
                for row in self.old.rows("accounts_user")
            ),
        )
        insert(RoleAssignment(**_without(row, "id")) for row in self.old.rows("accounts_userrole"))
        insert(self._rows("accounts_groupmapping", GroupMapping))
        # How the sign-in provider knows them. Passwords are part of the user.
        insert(EmailAddress(**_without(row, "id")) for row in self.old.rows("account_emailaddress"))
        insert(
            SocialAccount(**_without(row, "id"))
            for row in self.old.rows("socialaccount_socialaccount")
        )
        insert(
            AllowedPrivilege(privilege=row["privilege"])
            for row in self.old.rows("connections_allowedprivilege")
            if row["privilege"] in Privilege
        )

    def _role_privileges(self) -> list[RolePrivilege]:
        """Only administrators manage categories now. That is a right that others had too."""
        rows = [
            {**row, "privilege": words.PRIVILEGES.get(row["privilege"], row["privilege"])}
            for row in self.old.rows("accounts_roleprivilege")
        ]
        administrators = {
            row["role_id"] for row in rows if row["privilege"] == Privilege.USER_MANAGE
        }
        others = {
            row["role_id"]
            for row in rows
            if row["privilege"] == Privilege.CATEGORY_MANAGE
            and row["role_id"] not in administrators
        }
        names = Role.objects.filter(pk__in=others).order_by("name").values_list("name", flat=True)
        self.not_administrators = list(names)
        return [
            RolePrivilege(**_without(row, "id"))
            for row in rows
            if row["privilege"] in Privilege
            and not (row["privilege"] == Privilege.CATEGORY_MANAGE and row["role_id"] in others)
        ]

    def _files(self) -> None:
        self._copy("files", self._rows("files_storedfile", StoredFile, order="sha256"))

    # --- Manufacturers and MPNs

    def _mpns(self) -> None:
        self._copy("manufacturers", self._rows("sources_manufacturer", Manufacturer))
        insert(
            ManufacturerName(**{**row, "key": maker_key(row["name"])})
            for row in self.old.rows("sources_manufacturername")
        )
        self._copy("MPNs", map(self._mpn, self.old.rows("sources_manufacturerpart")))
        self._copy("status checks", self._rows("sources_statusrecord", StatusRecord))

    def _mpn(self, row: Row) -> ManufacturerPart:
        state = words.STATES[row["state"]]
        changed = {"state": state, "key": match_key(row["mpn"]), **self._decision(row, state)}
        return ManufacturerPart(**{**row, **changed})

    # --- Parts

    def _parts(self) -> None:
        # The first version knew one organisation with one way to number parts.
        organisation, _ = Organisation.objects.get_or_create(
            pattern="{category}-###", defaults={"name": "Main"}
        )
        self._copy(
            "categories",
            (Category(**_without(row, "next_number")) for row in self.old.rows("parts_category")),
        )
        insert(
            NumberReservation(**row, organisation=organisation, pattern=organisation.pattern)
            for row in self.old.rows("parts_numberreservation")
        )
        insert(self._rows("parts_parameter", Parameter))
        revisions = list(self.old.rows("parts_partrevision", order="part_id revision"))
        latest = {row["part_id"]: row["id"] for row in revisions}
        parts = list(self.old.rows("parts_part"))
        self._kpns = {row["id"]: row["kpn"] for row in parts}
        self._copy(
            "parts",
            (
                Part(
                    **_without(row, "number"),
                    organisation=organisation,
                    shown_id=row["current_id"] or latest[row["id"]],
                )
                for row in parts
            ),
        )
        creators = {row["id"]: row["created_by_id"] for row in parts}
        self._copy(
            "part revisions",
            (self._part_revision(row, creators[row["part_id"]]) for row in revisions),
        )
        insert(self._rows("parts_parametervalue", ParameterValue))
        numbers = {(row["part_id"], row["revision"]): row["id"] for row in revisions}
        self._copy(
            "MPNs of parts",
            (self._use(row, numbers) for row in self.old.rows("sources_approvedsource")),
        )

    def _part_revision(self, row: Row, creator: UUID) -> PartRevision:
        state = words.STATES[row["state"]]
        first = creator if row["revision"] == 1 else None
        return PartRevision(
            **_pick(row, "id part_id description notes change_reason version"),
            **_pick(row, "created_at submitted_at"),
            number=row["revision"],
            state=state,
            created_by_id=first or self._author(row["id"], creator),
            **self._decision(row, state),
        )

    def _use(self, row: Row, revisions: dict[tuple[UUID, int], UUID]) -> MpnUse:
        """The first version remembered in a text with which revision an MPN was approved."""
        state = words.STATES[row["state"]]
        decision = self._decision({**row, "created_at": row["proposed_at"]}, state)
        decided_with = None
        for event in self._events[row["id"]]:
            together = TOGETHER.fullmatch(event["reason"])
            if event["action"] == "source.approved" and together:
                decided_with = revisions.get((row["part_id"], int(together[1])))
        return MpnUse(
            **_pick(row, "id part_id manufacturer_part_id restriction"),
            state=state,
            version=1 if state in OPEN else 2,
            created_at=row["proposed_at"],
            created_by_id=row["proposed_by_id"],
            submitted_at=row["proposed_at"],
            decided_with_id=decided_with,
            **{**decision, "decision_note": self._full(decision["decision_note"], row["part_id"])},
        )

    def _full(self, text: str, part: UUID) -> str:
        """“Together with revision 2” also names the part now."""
        return TOGETHER.sub(rf"Together with {self._kpns[part]} revision \1", text)

    # --- Products and PCBs

    def _products(self) -> None:
        pictures: dict[UUID, Picture] = {}
        for kind in ("product", "pcb"):
            for row in self.old.rows(f"products_{kind}picture", order=f"{kind}_id"):
                pictures[row[f"{kind}_id"]] = Picture(**_pick(row, "content thumbnail"))
        insert(pictures.values())
        insert(self._rows("products_tag", Tag))
        self._copy(
            "products",
            (
                Product(**_without(row, "picture_key"), picture=pictures.get(row["id"]))
                for row in self.old.rows("products_product")
            ),
        )
        insert(
            Product.tags.through(**_without(row, "id"))
            for row in self.old.rows("products_product_tags")
        )
        revisions = list(self.old.rows("products_pcbrevision", order="created_at"))
        self._copy(
            "PCBs",
            (
                Pcb(
                    **_without(row, "picture_key"),
                    picture=pictures.get(row["id"]),
                    current_id=_built_now([one for one in revisions if one["pcb_id"] == row["id"]]),
                )
                for row in self.old.rows("products_pcb")
            ),
        )
        editors = {
            row["pcbrevision_id"]: row["user_id"]
            for row in self.old.rows("products_pcbrevision_editors")
        }
        self._copy(
            "PCB revisions",
            (self._pcb_revision(row, editors.get(row["id"])) for row in revisions),
        )
        self._copy(
            "BOM lines",
            (BomLine(**_without(row, "id")) for row in self.old.rows("products_bomline")),
        )
        insert(self._rows("products_pcbfile", PcbFile))
        insert(self._rows("products_bomdownload", BomDownload))
        insert(self._rows("products_productpcb", ProductPcb))
        insert(self._rows("products_productpart", ProductPart))

    def _pcb_revision(self, row: Row, editor: UUID | None) -> PcbRevision:
        state = words.STATES[row["state"]]
        sent = [one["at"] for one in self._events[row["id"]] if one["action"] == "pcb.submitted"]
        return PcbRevision(
            **_pick(row, "id pcb_id name notes repository_ref bom_file_id bom_name not_fitted"),
            **_pick(row, "version created_at"),
            state=state,
            created_by_id=self._author(row["id"], editor, row["released_by_id"]),
            submitted_at=sent[-1] if sent else None,
            **self._decision(row, state),
        )

    # --- Prices

    def _prices(self) -> None:
        # They say what one unit of COST_CURRENCY buys, and here they are always for one euro.
        # The worker may have loaded newer ones already.
        if settings.COST_CURRENCY == "EUR" and not ExchangeRate.objects.exists():
            insert(self._rows("costs_exchangerate", ExchangeRate, order="currency"))
        self._copy(
            "offers",
            (
                Offer(
                    **{
                        **_without(row, "quoted_on"),
                        "offered_on": row["quoted_on"],
                        "supplier_key": match_key(row["supplier"]),
                    }
                )
                for row in self.old.rows("costs_quote")
            ),
        )
        insert(
            OfferPrice(**_without(row, "id quote_id"), offer_id=row["quote_id"])
            for row in self.old.rows("costs_quoteprice")
        )
        self._copy("purchases", self._rows("costs_purchase", Purchase))
        for row in self.old.rows("prices_provider", order="code"):
            Provider.objects.filter(code=row["code"]).update(**_pick(row, "enabled cache_hours"))

    # --- Approvals

    def _conversations(self) -> None:
        for table, column, kind in (
            ("parts_partrevision_editors", "partrevision_id", PartRevision),
            ("sources_manufacturerpart_editors", "manufacturerpart_id", ManufacturerPart),
            ("products_pcbrevision_editors", "pcbrevision_id", PcbRevision),
            ("sources_approvedsource", "id", MpnUse),
        ):
            insert(
                Contributor(
                    subject_type=kind.AUDIT_TYPE,
                    subject_id=row[column],
                    user_id=row.get("user_id") or row["proposed_by_id"],
                )
                for row in self.old.rows(table)
            )
        requests = list(self.old.rows("reviews_reviewer"))
        self._copy(
            "review requests",
            (
                ReviewRequest(
                    id=row["id"],
                    **_subject(row),
                    user_id=row["user_id"],
                    asked_by_id=row["assigned_by_id"],
                    asked_at=row["assigned_at"],
                    answered_version=row["done_version"],
                    answered_at=row["done_at"],
                )
                for row in requests
            ),
        )
        self._copy("comments", map(_comment, self.old.rows("reviews_comment")))
        asked = defaultdict[UUID, list[Row]](list)
        for row in requests:
            asked[_subject(row)["subject_id"]].append(row)
        parts = {row["id"]: row["part_id"] for row in self.old.rows("sources_approvedsource")}
        people = defaultdict[str, list[UUID]](list)
        for user in User.objects.all():
            people[str(user)].append(user.pk)
        self._copy(
            "steps of approvals",
            (
                self._step(event, parts.get(item), asked[item], people)
                for item, events in self._events.items()
                for event in events
                if event["actor_id"] and not event["action"].endswith("started")
            ),
        )

    def _step(
        self, event: Row, part: UUID | None, requests: list[Row], people: dict[str, list[UUID]]
    ) -> Entry:
        item = UUID(event["entity_id"])
        step = words.STEPS.get(event["action"], Step.COMMENT)
        text = event["reason"] or ("Reviewed." if step == Step.COMMENT else "")
        about_someone = step in (Step.ASKED, Step.UNASKED)
        return Entry(
            subject_type=words.TYPES[event["entity_type"]],
            subject_id=item,
            step=step,
            at=event["at"],
            author_id=event["actor_id"],
            text=self._full(text, part) if part else text,
            person_id=_asked(event, requests, people) if about_someone else None,
        )

    # --- Audit log

    def _audit_log(self) -> None:
        self._copy(
            "audit events", map(_audit_event, self.old.rows("audit_auditevent", order="at id"))
        )


def _built_now(revisions: list[Row]) -> UUID | None:
    """The newest release, or the latest draft of a PCB that was never released."""
    released = [row for row in revisions if row["state"] == "released"]
    if released:
        newest: UUID = max(released, key=lambda row: row["released_at"])["id"]
        return newest
    kept = [row["id"] for row in revisions if row["state"] != "discarded"]
    return kept[-1] if kept else None


def _subject(row: Row) -> Row:
    """What a comment or a review request is about."""
    column = next(column for column in SUBJECTS if row[column])
    return {"subject_type": SUBJECTS[column].AUDIT_TYPE, "subject_id": row[column]}


def _comment(row: Row) -> Entry:
    return Entry(**_subject(row), step=Step.COMMENT, **_pick(row, "id author_id at text"))


def _asked(event: Row, requests: Iterable[Row], people: dict[str, list[UUID]]) -> UUID | None:
    """Who was asked. The log has only the name, which two people can share."""
    named = people.get((event["after"] or event["before"] or {}).get("reviewer", ""), [])
    if len(named) == 1:
        return named[0]
    then = [
        row["user_id"]
        for row in requests
        if abs(row["assigned_at"] - event["at"]) < timedelta(seconds=2)
    ]
    return next((user for user in then if user in named), then[0] if then else None)


def _audit_event(row: Row) -> AuditEvent:
    kind: str = row["entity_type"]
    before, after = row["before"], row["after"]
    snapshot = after if row["action"] in words.COPIES else None
    if before is not None and after is not None:
        before, after = differing(before, after)
    elif snapshot is not None:
        after = None  # a copy, not a change
    return AuditEvent(
        **_pick(row, "id at actor_id actor_label entity_id entity_label reason"),
        action=words.action(row["action"], kind),
        entity_type=words.TYPES.get(kind, kind)[:40],
        before=_renamed(before),
        after=_renamed(after),
        snapshot=snapshot,
    )


def _renamed(state: Any) -> Any:
    if isinstance(state, dict) and "reviewer" in state:
        return {"person": state["reviewer"], **_without(state, "reviewer")}
    return state
