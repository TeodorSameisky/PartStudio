from typing import ClassVar

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex, OpClass
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower, Upper

from partstudio.core.models import Record
from partstudio.core.text import NaturalOrder
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.patterns import write
from partstudio.domain.parts.units import show
from partstudio.platform.reviews.models import Reviewable, State


class Organisation(Record):
    """A company or site that numbers its parts in its own way. Everything else is common."""

    AUDIT_TYPE: ClassVar[str] = "organisation"

    name = models.CharField(max_length=100)
    # How PartStudio writes new numbers, see `patterns`. Empty if it issues none.
    pattern = models.CharField(max_length=40, blank=True)
    # Parts can be entered with the number that they already have, whatever it looks like.
    takes_existing = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="organisation_once",
                violation_error_message="There is already an organisation with this name.",
            ),
            models.UniqueConstraint(
                Upper("pattern"),
                condition=~Q(pattern=""),
                name="organisation_pattern_once",
                violation_error_message="Another organisation already numbers its parts like this.",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Category(Record):
    """A kind of part, for example 1102 for resistors. All organisations use the same ones."""

    AUDIT_TYPE: ClassVar[str] = "category"

    code = models.CharField(
        max_length=4,
        unique=True,
        validators=[RegexValidator(r"^[0-9]{4}\Z", "Use exactly four digits.")],
    )
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=300, blank=True)
    active = models.BooleanField(default=True)  # new parts can be created

    class Meta:
        ordering = ["code"]
        verbose_name_plural = "categories"
        constraints = [
            models.CheckConstraint(condition=Q(code__regex=r"^[0-9]{4}$"), name="category_code")
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"


class NumberReservation(Record):
    """Numbers kept for parts that already have one. Automatic numbering skips them."""

    AUDIT_TYPE: ClassVar[str] = "reservation"

    organisation = models.ForeignKey(
        Organisation, on_delete=models.PROTECT, related_name="reservations"
    )
    # Empty if the numbers of the organisation do not contain the category.
    category = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.PROTECT, related_name="reservations"
    )
    # Of the organisation at that time. If it changes, this range keeps its meaning.
    pattern = models.CharField(max_length=40)
    first = models.PositiveIntegerField()
    last = models.PositiveIntegerField()
    reason = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    # A closed range accepts no more numbers but stays blocked.
    closed_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        ordering = ["category__code", "first"]
        verbose_name = "reserved range"
        constraints = [
            models.CheckConstraint(
                condition=Q(first__gte=1) & Q(last__gte=F("first")), name="reservation_range"
            )
        ]

    def __str__(self) -> str:
        code = self.category.code if self.category else ""
        first, last = (write(self.pattern, code, number) for number in (self.first, self.last))
        return f"{first} to {last}"


class PartOrigin(models.TextChoices):
    AUTOMATIC = "automatic", "Issued by PartStudio"
    EXISTING = "existing", "Entered by hand"


class Part(Record):
    """An internal part. It is never deleted, and its number never changes once it is approved.

    The number alone names the part: BOMs, price lists, EDA tools and links know nothing else.
    So it exists only once, whichever organisation it comes from.
    """

    AUDIT_TYPE: ClassVar[str] = "part"

    kpn = models.CharField("KPN", max_length=60, unique=True)
    # Puts R2 before R10 in lists.
    kpn_order = models.GeneratedField(
        expression=NaturalOrder("kpn"),
        output_field=models.TextField(db_collation="C"),
        db_persist=True,
    )
    organisation = models.ForeignKey(Organisation, on_delete=models.PROTECT, related_name="parts")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="parts")
    origin = models.CharField(max_length=10, choices=PartOrigin.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    # The approved revision in use.
    current = models.ForeignKey(
        "PartRevision", null=True, on_delete=models.PROTECT, related_name="+"
    )
    # What lists and BOMs show: the approved revision, or the latest if none is approved.
    shown = models.ForeignKey("PartRevision", on_delete=models.PROTECT, related_name="+")
    # A warning in every BOM. It changes neither the approval nor what is already built.
    do_not_use = models.BooleanField(default=False)
    replaced_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="replaces"
    )
    do_not_use_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["kpn_order", "kpn"]
        constraints = [
            models.UniqueConstraint(
                Upper("kpn"),
                name="part_kpn_once",
                violation_error_message="This number differs only in capital letters from another.",
            ),
            models.CheckConstraint(
                condition=Q(current=None) | Q(shown=F("current")), name="part_shows_approved"
            ),
            models.CheckConstraint(
                condition=Q(do_not_use=True) | Q(replaced_by=None), name="part_replaced_not_used"
            ),
            models.CheckConstraint(
                condition=Q(replaced_by=None) | ~Q(replaced_by=F("id")),
                name="part_replaced_by_other",
            ),
        ]
        indexes = [
            GinIndex(OpClass(Upper("kpn"), name="gin_trgm_ops"), name="part_kpn_words"),
            models.Index(fields=["kpn_order"], name="part_kpn_order"),
        ]

    def __str__(self) -> str:
        return self.kpn

    @property
    def is_discarded(self) -> bool:
        """It was given up before its first approval. A new draft brings it back."""
        return self.current_id is None and self.shown.state == State.DISCARDED

    @property
    def can_be_corrected(self) -> bool:
        """A number that was typed in can be wrong. From the first approval on it is fixed."""
        return self.origin == PartOrigin.EXISTING and self.current_id is None

    @property
    def warning(self) -> str:
        """Why new designs should not use it, or nothing."""
        if not self.do_not_use:
            return ""
        return f"Do not use, replaced by {self.replaced_by}" if self.replaced_by else "Do not use"


class PartRevision(Reviewable):
    """One version of a part's definition. Unchangeable once it is decided."""

    AUDIT_TYPE: ClassVar[str] = "part_revision"

    part = models.ForeignKey(Part, on_delete=models.PROTECT, related_name="revisions")
    number = models.PositiveIntegerField()
    description = models.CharField(max_length=200)
    notes = models.TextField(blank=True)
    change_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        verbose_name = "part revision"
        ordering = ["-number"]
        constraints = [
            *Reviewable.Meta.constraints,
            models.UniqueConstraint(fields=["part", "number"], name="part_revision_once"),
            models.UniqueConstraint(
                fields=["part"],
                condition=Q(state__in=["draft", "in_review"]),
                name="part_one_open_revision",
            ),
        ]
        indexes = [
            models.Index(fields=["state"], name="part_revision_state"),
            GinIndex(
                OpClass(Upper("description"), name="gin_trgm_ops"), name="part_revision_words"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.part.kpn} revision {self.number}"


class ParameterKind(models.TextChoices):
    NUMBER = "number", "Number"
    CHOICE = "choice", "Choice from a list"
    TEXT = "text", "Text"


class Parameter(Record):
    """A value every part of a category can have, such as the resistance."""

    AUDIT_TYPE: ClassVar[str] = "parameter"

    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="parameters")
    name = models.CharField(max_length=60)
    kind = models.CharField(
        max_length=10, choices=ParameterKind.choices, default=ParameterKind.NUMBER
    )
    unit = models.CharField(max_length=10, blank=True)  # without a prefix such as k or µ
    choices = models.JSONField(default=list, blank=True)
    required = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    position = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["position", "name"]
        constraints = [
            models.UniqueConstraint(
                "category",
                Lower("name"),
                name="parameter_name_once",
                violation_error_message="This category already has a parameter with this name.",
            )
        ]

    def __str__(self) -> str:
        return f"{self.category.code} {self.name}"


class ParameterValue(Record):
    """A value in one revision. The database protects it like the revision itself."""

    revision = models.ForeignKey(PartRevision, on_delete=models.PROTECT, related_name="values")
    parameter = models.ForeignKey(Parameter, on_delete=models.PROTECT, related_name="values")
    text = models.CharField(max_length=200)  # as entered
    # In the base unit, so 4k7 and 4700 are the same value.
    number = models.DecimalField(max_digits=36, decimal_places=18, null=True)

    class Meta:
        ordering = ["parameter__position", "parameter__name"]
        constraints = [models.UniqueConstraint(fields=["revision", "parameter"], name="value_once")]
        indexes = [models.Index(fields=["parameter", "number"], name="value_number")]

    def __str__(self) -> str:
        return f"{self.parameter.name}: {self.shown}"

    @property
    def shown(self) -> str:
        if self.number is None:
            return self.text
        return show(self.number, self.parameter.unit)


class MpnUse(Reviewable):
    """An MPN that a part may use. Only its use is approved here, not the MPN itself."""

    AUDIT_TYPE: ClassVar[str] = "mpn_use"

    part = models.ForeignKey(Part, on_delete=models.PROTECT, related_name="uses")
    manufacturer_part = models.ForeignKey(
        ManufacturerPart, on_delete=models.PROTECT, related_name="uses", verbose_name="MPN"
    )
    restriction = models.CharField(max_length=300, blank=True)  # for example: only for prototypes
    # The revision that was decided at the same time.
    decided_with = models.ForeignKey(
        PartRevision, null=True, blank=True, on_delete=models.PROTECT, related_name="uses"
    )

    class Meta:
        verbose_name = "use of an MPN"
        ordering = ["manufacturer_part__manufacturer__name", "manufacturer_part__mpn"]
        constraints = [
            *Reviewable.Meta.constraints,
            models.UniqueConstraint(
                fields=["part", "manufacturer_part"],
                condition=Q(state__in=["draft", "in_review", "approved"]),
                name="mpn_once_per_part",
            ),
        ]
        indexes = [models.Index(fields=["state"], name="mpn_use_state")]

    def __str__(self) -> str:
        return f"{self.manufacturer_part} for {self.part.kpn}"
