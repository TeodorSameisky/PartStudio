from typing import ClassVar

from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower, Upper

from partstudio.core.models import Record
from partstudio.domain.parts.models import Part
from partstudio.platform.files.models import StoredFile
from partstudio.platform.reviews.models import Reviewable


class Tool(models.TextChoices):
    """A part can have CAD data for each of them."""

    KICAD = "kicad", "KiCad"


class ItemKind(models.TextChoices):
    SYMBOL = "symbol", "Symbol"
    FOOTPRINT = "footprint", "Footprint"


# --- The library -----------------------------------------------------------


class LibraryItem(Record):
    """A symbol or a footprint. Any number of parts can use it.

    Schematics and boards refer to it by its name, so the name is fixed from the first approval on.
    """

    AUDIT_TYPE: ClassVar[str] = "library_item"

    tool = models.CharField(max_length=10, choices=Tool.choices, default=Tool.KICAD)
    kind = models.CharField(max_length=10, choices=ItemKind.choices)
    name = models.CharField(max_length=100)
    # The approved version in use.
    current = models.ForeignKey(
        "ItemVersion", null=True, blank=True, on_delete=models.RESTRICT, related_name="+"
    )
    # What lists show: the approved version, or the latest if none is approved.
    shown = models.ForeignKey("ItemVersion", on_delete=models.RESTRICT, related_name="+")

    class Meta:
        verbose_name = "symbol or footprint"
        ordering = [Lower("name")]
        constraints = [
            # Footprints are files, and on Windows R_0603 and r_0603 are the same file.
            models.UniqueConstraint(
                "tool",
                "kind",
                Lower("name"),
                name="library_item_once",
                violation_error_message="The library already has one with this name.",
            ),
            models.CheckConstraint(
                condition=Q(current=None) | Q(shown=F("current")),
                name="library_item_shows_approved",
            ),
        ]
        indexes = [GinIndex(OpClass(Upper("name"), name="gin_trgm_ops"), name="library_item_words")]

    def __str__(self) -> str:
        return self.name


class CadRevision(Reviewable):
    """New CAD data that is approved together.

    With a part, it says how this part looks in the EDA tool, and brings what is missing in the
    library. Without one, it only changes the library.
    """

    AUDIT_TYPE: ClassVar[str] = "cad_revision"

    tool = models.CharField(max_length=10, choices=Tool.choices, default=Tool.KICAD)
    part = models.ForeignKey(
        Part, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    change_reason = models.CharField(max_length=300, blank=True)  # what is new, and why

    class Meta:
        verbose_name = "change of CAD data"
        ordering = ["-created_at"]
        constraints = [
            *Reviewable.Meta.constraints,
            models.UniqueConstraint(
                fields=["part", "tool"],
                condition=Q(state__in=["draft", "in_review"]),
                name="cad_one_open_revision",
            ),
            models.CheckConstraint(
                condition=Q(part__isnull=False) | ~Q(change_reason=""),
                name="cad_revision_named",
                violation_error_message="Say what is new.",
            ),
        ]
        indexes = [models.Index(fields=["state"], name="cad_revision_state")]

    def __str__(self) -> str:
        return f"CAD data of {self.part.kpn}" if self.part else self.change_reason


class ItemVersion(Record):
    """One state of a symbol or footprint. It is valid once its revision is approved."""

    # An item that never was more than a draft can be deleted together with it.
    item = models.ForeignKey(LibraryItem, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    revision = models.ForeignKey(CadRevision, on_delete=models.PROTECT, related_name="versions")
    # A library with only this symbol, or the footprint with the 3D models inside.
    file = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name="+")
    file_name = models.CharField(max_length=255)  # as uploaded
    # The same for files that say the same, whichever version of the tool saved them.
    fingerprint = models.CharField(max_length=64)
    # Pins or pads, sizes and so on, so that nobody has to read the file again.
    facts = models.JSONField()

    class Meta:
        verbose_name = "version"
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["item", "number"], name="item_version_once"),
            models.UniqueConstraint(fields=["revision", "item"], name="item_once_per_revision"),
        ]
        indexes = [models.Index(fields=["fingerprint"], name="item_version_fingerprint")]

    def __str__(self) -> str:
        return f"{self.item.name} version {self.number}"


# --- The CAD data of parts -------------------------------------------------


class Assignment(Record):
    """What a part gets with this revision.

    It names the symbol and not its version, so a new version is valid for all parts at once.
    """

    revision = models.ForeignKey(CadRevision, on_delete=models.PROTECT, related_name="assignments")
    part = models.ForeignKey(Part, on_delete=models.PROTECT, related_name="+")
    symbol = models.ForeignKey(
        LibraryItem, null=True, blank=True, on_delete=models.PROTECT, related_name="as_symbol"
    )
    # A part that is not on the board, such as a heatsink, has none.
    footprint = models.ForeignKey(
        LibraryItem, null=True, blank=True, on_delete=models.PROTECT, related_name="as_footprint"
    )
    # What the schematic shows beside the symbol. If empty, it comes from the data of the part.
    value = models.CharField(max_length=100, blank=True)

    class Meta:
        verbose_name = "assignment"
        ordering = ["part__kpn_order"]
        constraints = [
            models.UniqueConstraint(fields=["revision", "part"], name="part_once_per_cad_revision")
        ]

    def __str__(self) -> str:
        return f"{self.symbol} for {self.part.kpn}"


class PartCad(Record):
    """The approved CAD data of a part, one for each tool."""

    part = models.ForeignKey(Part, on_delete=models.PROTECT, related_name="+")
    tool = models.CharField(max_length=10, choices=Tool.choices, default=Tool.KICAD)
    current = models.ForeignKey(Assignment, on_delete=models.PROTECT, related_name="valid_for")

    class Meta:
        verbose_name = "CAD data"
        constraints = [models.UniqueConstraint(fields=["part", "tool"], name="part_cad_once")]

    def __str__(self) -> str:
        return str(self.current)


# --- Made from them --------------------------------------------------------


class ModelView(models.Model):
    """The 3D view of a footprint. The worker makes it, because that can take a while."""

    source = models.OneToOneField(
        StoredFile, primary_key=True, on_delete=models.PROTECT, related_name="+"
    )
    drawing = models.PositiveSmallIntegerField()  # which version of our code made it
    file = models.ForeignKey(StoredFile, null=True, on_delete=models.PROTECT, related_name="+")
    size = models.JSONField(null=True)  # of the 3D model, in mm
    problem = models.CharField(max_length=300, blank=True)  # why there is no view
    made_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return self.problem or str(self.file)


class Package(models.Model):
    """The approved library at one time, as the tool installs it."""

    tool = models.CharField(max_length=10, choices=Tool.choices, default=Tool.KICAD)
    version = models.CharField(max_length=20)
    made_at = models.DateTimeField()  # everything approved before is in it
    contents = models.CharField(max_length=64)  # changes with every symbol and footprint in it
    symbols = models.PositiveIntegerField()
    footprints = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    size = models.PositiveBigIntegerField()
    installed_size = models.PositiveBigIntegerField()

    class Meta:
        ordering = ["-pk"]
        constraints = [models.UniqueConstraint(fields=["tool", "version"], name="package_once")]

    def __str__(self) -> str:
        return self.version
