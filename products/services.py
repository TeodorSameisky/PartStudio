"""Rules for products, PCBs, their revisions and BOMs."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.privileges import Privilege
from accounts.services import require
from audit.models import record
from files.pictures import as_webp, key_of, opened
from files.services import store
from parts.services import Outdated
from products.bom_file import BomProblems, read_bom
from products.models import (
    BomLine,
    Family,
    Pcb,
    PcbFile,
    PcbRevision,
    Product,
    ProductPcb,
    ProductPicture,
    Tag,
)

PICTURE_SIDE, THUMBNAIL_SIDE = 1200, 160  # pixels
LARGEST_BOM = 5 * 1024 * 1024
LARGEST_FILE = 200 * 1024 * 1024


def _need_reason(reason):
    if not reason.strip():
        raise ValidationError("Say why you change this.")


def _lock(item, version):
    item = type(item).objects.select_for_update().get(pk=item.pk)
    if item.version != version:
        raise Outdated()
    return item


# --- Families and products -------------------------------------------------


@transaction.atomic
def save_family(actor, family=None, *, name, description=""):
    require(actor, Privilege.PRODUCT_EDIT)
    before = None
    if family:
        family = Family.objects.select_for_update().get(pk=family.pk)
        before = {"name": family.name, "description": family.description}
    else:
        family = Family()
    family.name, family.description = name.strip(), description
    family.full_clean()
    family.save()
    after = {"name": family.name, "description": family.description}
    if before != after:
        action = "family.changed" if before else "family.created"
        record(actor, action, family, before=before, after=after)
    return family


def _tags(names):
    found = {}
    for name in names:
        name = " ".join(name.split())
        if len(name) > 40:
            raise ValidationError({"tags": "A tag can have at most 40 characters."})
        if name:
            tag, _ = Tag.objects.get_or_create(name__iexact=name, defaults={"name": name})
            found[tag.pk] = tag
    return list(found.values())


def _product_state(product):
    return {
        "name": product.name,
        "family": product.family.name,
        "tags": sorted(tag.name for tag in product.tags.all()),
        "description": product.description,
    }


def _read_picture(upload):
    """The whole picture and a small one for lists."""
    try:
        with opened(upload, PICTURE_SIDE) as image:
            sizes = []
            for side in (PICTURE_SIDE, THUMBNAIL_SIDE):
                image.thumbnail((side, side))
                sizes.append(as_webp(image))
            return sizes
    except ValidationError as error:
        raise ValidationError({"picture": error.messages}) from error


def _set_picture(actor, product, sizes, reason=""):
    content, thumbnail = sizes
    key = key_of(content)
    if key != product.picture_key:
        ProductPicture.objects.update_or_create(
            product=product, defaults={"content": content, "thumbnail": thumbnail}
        )
        product.picture_key = key
        product.save(update_fields=["picture_key"])
        record(actor, "product.picture_set", product, reason=reason)


def _remove_picture(actor, product, reason):
    if product.picture_key:
        ProductPicture.objects.filter(product=product).delete()
        product.picture_key = ""
        product.save(update_fields=["picture_key"])
        record(actor, "product.picture_removed", product, reason=reason)


@transaction.atomic
def create_product(actor, *, name, family, tags=(), description="", picture=None):
    require(actor, Privilege.PRODUCT_EDIT)
    sizes = _read_picture(picture) if picture else None
    product = Product(name=name.strip(), family=family, description=description)
    product.full_clean()
    product.save()
    product.tags.set(_tags(tags))
    record(actor, "product.created", product, after=_product_state(product))
    if sizes:
        _set_picture(actor, product, sizes)
    return product


@transaction.atomic
def update_product(
    actor,
    product,
    version,
    *,
    name,
    family,
    tags,
    description,
    reason,
    picture=None,
    remove_picture=False,
):
    """A new picture replaces the old one, which is deleted for good."""
    require(actor, Privilege.PRODUCT_EDIT)
    _need_reason(reason)
    sizes = _read_picture(picture) if picture else None
    product = _lock(product, version)
    before = _product_state(product)
    product.name, product.family, product.description = name.strip(), family, description
    product.version += 1
    product.full_clean()
    product.save()
    product.tags.set(_tags(tags))
    after = _product_state(product)
    if before != after:
        record(actor, "product.changed", product, before=before, after=after, reason=reason)
    if sizes:
        _set_picture(actor, product, sizes, reason)
    elif remove_picture:
        _remove_picture(actor, product, reason)
    return product


# --- PCBs of a product -----------------------------------------------------


def _use_state(use):
    return {"pcb": use.pcb.name, "revision": use.revision.name, "quantity": use.quantity}


@transaction.atomic
def add_pcb(actor, product, revision, *, quantity=1, reason=""):
    require(actor, Privilege.PRODUCT_EDIT)
    product = Product.objects.select_for_update().get(pk=product.pk)
    if product.pcbs.filter(pcb=revision.pcb).exists():
        raise ValidationError(f"{product} already uses {revision.pcb}. Change its revision there.")
    use = ProductPcb(product=product, pcb=revision.pcb, revision=revision, quantity=quantity)
    use.full_clean()
    use.save()
    record(actor, "product.pcb_added", product, after=_use_state(use), reason=reason)
    return use


@transaction.atomic
def change_pcb(actor, use, revision, *, quantity, reason):
    """Use another revision or number of the same PCB."""
    require(actor, Privilege.PRODUCT_EDIT)
    _need_reason(reason)
    product = Product.objects.select_for_update().get(pk=use.product_id)
    use = ProductPcb.objects.select_related("pcb", "revision").get(pk=use.pk)
    if revision.pcb_id != use.pcb_id:
        raise ValidationError("This revision belongs to another PCB.")
    before = _use_state(use)
    use.revision, use.quantity = revision, quantity
    use.full_clean()
    use.save()
    after = _use_state(use)
    if before != after:
        # The PCB is named on both sides so the entry says which one changed.
        label = f"{use.pcb.name}: {reason}"
        record(actor, "product.pcb_changed", product, before=before, after=after, reason=label)
    return use


@transaction.atomic
def remove_pcb(actor, use, *, reason):
    require(actor, Privilege.PRODUCT_EDIT)
    _need_reason(reason)
    product = Product.objects.select_for_update().get(pk=use.product_id)
    use = ProductPcb.objects.select_related("pcb", "revision").get(pk=use.pk)
    record(actor, "product.pcb_removed", product, before=_use_state(use), reason=reason)
    use.delete()


# --- PCBs and their revisions ----------------------------------------------


def _pcb_state(pcb):
    return {
        "name": pcb.name,
        "description": pcb.description,
        "repository": pcb.repository_url,
    }


@transaction.atomic
def create_pcb(actor, *, name, description="", repository_url=""):
    require(actor, Privilege.PRODUCT_EDIT)
    pcb = Pcb(name=name.strip(), description=description, repository_url=repository_url)
    pcb.full_clean()
    pcb.save()
    record(actor, "pcb.created", pcb, after=_pcb_state(pcb))
    return pcb


@transaction.atomic
def update_pcb(actor, pcb, version, *, name, description, repository_url, reason):
    require(actor, Privilege.PRODUCT_EDIT)
    _need_reason(reason)
    pcb = _lock(pcb, version)
    before = _pcb_state(pcb)
    pcb.name, pcb.description, pcb.repository_url = name.strip(), description, repository_url
    pcb.version += 1
    pcb.full_clean()
    pcb.save()
    after = _pcb_state(pcb)
    if before != after:
        record(actor, "pcb.changed", pcb, before=before, after=after, reason=reason)
    return pcb


def _revision_state(revision):
    return {
        "revision": revision.name,
        "what_is_new": revision.notes,
        "tag_or_commit": revision.repository_ref,
    }


@transaction.atomic
def start_pcb_revision(actor, pcb, *, name, notes="", repository_ref=""):
    require(actor, Privilege.PRODUCT_EDIT)
    revision = PcbRevision(
        pcb=pcb, name=name.strip(), notes=notes, repository_ref=repository_ref.strip()
    )
    revision.full_clean()
    revision.save()
    record(actor, "pcb.revision_started", revision, after=_revision_state(revision))
    return revision


def _lock_revision(revision, version, *states):
    revision = PcbRevision.objects.select_for_update().get(pk=revision.pk)
    if revision.state not in states or version not in (None, revision.version):
        raise Outdated()
    revision.version += 1
    return revision


def _lock_draft(revision, version=None):
    now = PcbRevision.objects.select_for_update().get(pk=revision.pk)
    if now.is_released:
        raise ValidationError("A released revision cannot be changed. Start a new one.")
    if not now.is_draft:
        raise ValidationError("This revision is waiting for approval. Take it back to change it.")
    return _lock_revision(revision, version, PcbRevision.State.DRAFT)


@transaction.atomic
def update_pcb_revision(actor, revision, version, *, name, notes, repository_ref):
    require(actor, Privilege.PRODUCT_EDIT)
    revision = _lock_draft(revision, version)
    before = _revision_state(revision)
    revision.name, revision.notes = name.strip(), notes
    revision.repository_ref = repository_ref.strip()
    revision.full_clean()
    revision.save()
    after = _revision_state(revision)
    if before != after:
        record(actor, "pcb.revision_changed", revision, before=before, after=after)
    return revision


def upload_bom(actor, revision, upload):
    """Replace the BOM of a draft. A file with problems changes nothing."""
    require(actor, Privilege.PRODUCT_EDIT)
    if upload.size > LARGEST_BOM:
        raise ValidationError("A BOM file can have at most 5 MB.")
    upload.seek(0)
    try:
        result = read_bom(upload.read())
    except BomProblems as error:
        raise ValidationError(error.problems) from error
    stored = store(upload)
    with transaction.atomic():
        revision = _lock_draft(revision)
        before = _bom_state(revision) if revision.bom_file_id else None
        revision.lines.all().delete()
        BomLine.objects.bulk_create(
            BomLine(
                revision=revision,
                kpn=row.kpn,
                quantity=row.quantity,
                designators=", ".join(row.designators),
                description=row.description,
            )
            for row in result.rows
        )
        revision.bom_file, revision.bom_name = stored, upload.name
        revision.not_fitted = result.not_fitted
        revision.full_clean()
        revision.save()
        record(actor, "pcb.bom_uploaded", revision, before=before, after=_bom_state(revision))
    return revision


def _bom_state(revision):
    return {
        "file": revision.bom_name,
        "checksum": revision.bom_file_id[:12],
        "lines": revision.lines.count(),
        "not_fitted": revision.not_fitted,
    }


def add_file(actor, revision, *, kind, upload):
    require(actor, Privilege.PRODUCT_EDIT)
    if upload.size > LARGEST_FILE:
        raise ValidationError("A file can have at most 200 MB.")
    stored = store(upload)
    with transaction.atomic():
        revision = _lock_draft(revision)
        if revision.files.filter(name__iexact=upload.name).exists():
            raise ValidationError(f"{upload.name} exists already. Remove it first.")
        item = PcbFile(revision=revision, kind=kind, name=upload.name, file=stored)
        item.full_clean()
        item.save()
        revision.save()
        record(actor, "pcb.file_added", revision, after=_file_state(item))
    return item


@transaction.atomic
def remove_file(actor, item):
    require(actor, Privilege.PRODUCT_EDIT)
    revision = _lock_draft(item.revision)
    item = PcbFile.objects.get(pk=item.pk)
    record(actor, "pcb.file_removed", revision, before=_file_state(item))
    item.delete()
    revision.save()


def _file_state(item):
    return {"file": item.name, "kind": item.get_kind_display(), "checksum": item.file_id[:12]}


def _move(actor, revision, version, before, after, action, reason=""):
    revision = _lock_revision(revision, version, before)
    if after == PcbRevision.State.WAITING:
        _need_bom(revision)
    revision.state = after
    revision.save()
    record(actor, action, revision, reason=reason)
    return revision


def _need_bom(revision):
    if not revision.bom_file_id:
        raise ValidationError("Upload the BOM first.")


@transaction.atomic
def submit_revision(actor, revision, version):
    require(actor, Privilege.PRODUCT_EDIT)
    State = PcbRevision.State
    return _move(actor, revision, version, State.DRAFT, State.WAITING, "pcb.submitted")


@transaction.atomic
def take_back_revision(actor, revision, version):
    require(actor, Privilege.PRODUCT_EDIT)
    State = PcbRevision.State
    return _move(actor, revision, version, State.WAITING, State.DRAFT, "pcb.taken_back")


@transaction.atomic
def return_revision(actor, revision, version, *, note):
    require(actor, Privilege.PRODUCT_RELEASE)
    if not note.strip():
        raise ValidationError("Say what needs to change.")
    State = PcbRevision.State
    return _move(actor, revision, version, State.WAITING, State.DRAFT, "pcb.returned", note)


@transaction.atomic
def release(actor, revision, version, *, note=""):
    """Fix a revision for good. It needs a BOM, or where used would miss it."""
    require(actor, Privilege.PRODUCT_RELEASE)
    if PcbRevision.objects.get(pk=revision.pk).is_released:
        raise ValidationError("This revision is already released.")
    State = PcbRevision.State
    revision = _lock_revision(revision, version, State.DRAFT, State.WAITING)
    _need_bom(revision)
    revision.state = PcbRevision.State.RELEASED
    revision.released_at, revision.released_by = timezone.now(), actor
    revision.save()
    record(actor, "pcb.released", revision, after={"revision": revision.name}, reason=note)
    return revision
