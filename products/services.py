"""Rules for products, PCBs, their revisions and BOMs."""

import io

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.privileges import Privilege
from accounts.services import require
from audit.models import record
from files.pictures import as_webp, key_of, opened
from files.services import store
from parts.models import Part
from parts.services import Outdated
from products.bom_file import BomProblems, read_bom
from products.bom_sheet import bom_sheet
from products.models import (
    BomDownload,
    BomLine,
    Lifecycle,
    Pcb,
    PcbFile,
    PcbPicture,
    PcbRevision,
    Product,
    ProductPart,
    ProductPcb,
    ProductPicture,
    Tag,
)

PICTURE_SIDE, THUMBNAIL_SIDE = 1200, 160  # pixels
PICTURES = {Product: ProductPicture, Pcb: PcbPicture}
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


# --- Pictures of products and PCBs -----------------------------------------


def _read_picture(upload):
    """The whole picture and a small one for lists. None without an upload."""
    if not upload:
        return None
    try:
        with opened(upload, PICTURE_SIDE) as image:
            sizes = []
            for side in (PICTURE_SIDE, THUMBNAIL_SIDE):
                image.thumbnail((side, side))
                sizes.append(as_webp(image))
            return sizes
    except ValidationError as error:
        raise ValidationError({"picture": error.messages}) from error


def _save_picture(actor, item, sizes, *, remove=False, reason=""):
    """A new picture replaces the old one, which is deleted for good."""
    kind, pictures = item._meta.model_name, PICTURES[type(item)]
    if sizes:
        content, thumbnail = sizes
        key, action = key_of(content), f"{kind}.picture_set"
    elif remove:
        key, action = "", f"{kind}.picture_removed"
    else:
        return
    if key == item.picture_key:
        return
    if key:
        pictures.objects.update_or_create(
            pk=item.pk, defaults={"content": content, "thumbnail": thumbnail}
        )
    else:
        pictures.objects.filter(pk=item.pk).delete()
    item.picture_key = key
    item.save(update_fields=["picture_key"])
    record(actor, action, item, reason=reason)


# --- Products --------------------------------------------------------------


def _tags(names):
    found = {}
    for name in names:
        name = " ".join(name.split())
        if len(name) > 80:
            raise ValidationError({"tags": "A tag can have at most 80 characters."})
        if name:
            tag, _ = Tag.objects.get_or_create(name__iexact=name, defaults={"name": name})
            found[tag.pk] = tag
    return list(found.values())


def _product_state(product):
    return {
        "name": product.name,
        "lifecycle": product.get_lifecycle_display(),
        "tags": sorted(tag.name for tag in product.tags.all()),
        "description": product.description,
    }


@transaction.atomic
def create_product(
    actor, *, name, lifecycle=Lifecycle.DEVELOPMENT, tags=(), description="", picture=None
):
    require(actor, Privilege.PRODUCT_EDIT)
    sizes = _read_picture(picture)
    product = Product(name=name.strip(), lifecycle=lifecycle, description=description)
    product.full_clean()
    product.save()
    product.tags.set(_tags(tags))
    record(actor, "product.created", product, after=_product_state(product))
    _save_picture(actor, product, sizes)
    return product


@transaction.atomic
def update_product(
    actor,
    product,
    version,
    *,
    name,
    tags,
    description,
    reason,
    lifecycle=None,
    picture=None,
    remove_picture=False,
):
    require(actor, Privilege.PRODUCT_EDIT)
    _need_reason(reason)
    sizes = _read_picture(picture)
    product = _lock(product, version)
    before = _product_state(product)
    product.name, product.description = name.strip(), description
    product.lifecycle = lifecycle or product.lifecycle
    product.version += 1
    product.full_clean()
    product.save()
    product.tags.set(_tags(tags))
    after = _product_state(product)
    if before != after:
        record(actor, "product.changed", product, before=before, after=after, reason=reason)
    _save_picture(actor, product, sizes, remove=remove_picture, reason=reason)
    return product


# --- What a product contains: PCBs, and parts that are not on a PCB ---------


def _use_state(use):
    if isinstance(use, ProductPcb):
        return {"pcb": use.pcb.name, "quantity": use.quantity}
    return {"part": use.part.kpn, "quantity": use.amount}


def _add_use(actor, use, reason):
    use.full_clean()
    use.save()
    use.refresh_from_db()
    kind = "pcb" if isinstance(use, ProductPcb) else "part"
    record(actor, f"product.{kind}_added", use.product, after=_use_state(use), reason=reason)
    return use


@transaction.atomic
def add_pcb(actor, product, pcb, *, quantity=1, reason=""):
    require(actor, Privilege.PRODUCT_EDIT)
    product = Product.objects.select_for_update().get(pk=product.pk)
    if product.pcbs.filter(pcb=pcb).exists():
        raise ValidationError(f"{product} already uses {pcb}. Change its quantity there.")
    pcb = Pcb.objects.select_for_update().get(pk=pcb.pk)  # its last draft may be discarded now
    if not pcb.revisions.filter(state__in=PcbRevision.KEPT).exists():
        raise ValidationError(f"{pcb} has no revision yet.")
    return _add_use(actor, ProductPcb(product=product, pcb=pcb, quantity=quantity), reason)


@transaction.atomic
def add_part(actor, product, kpn, *, quantity=1, reason=""):
    """Put a part into the product itself, such as a heatsink or an enclosure."""
    require(actor, Privilege.PRODUCT_EDIT)
    product = Product.objects.select_for_update().get(pk=product.pk)
    part = Part.objects.filter(kpn=kpn.strip()).first()
    if part is None:
        raise ValidationError(f"There is no part {kpn.strip()}. Create it on the Parts page first.")
    if part.do_not_use:
        raise ValidationError(f"{part}: {part.warning}.")
    if product.parts.filter(part=part).exists():
        raise ValidationError(f"{product} already contains {part}. Change its quantity there.")
    return _add_use(actor, ProductPart(product=product, part=part, quantity=quantity), reason)


def _lock_use(use):
    product = Product.objects.select_for_update().get(pk=use.product_id)
    return product, type(use).objects.get(pk=use.pk)


@transaction.atomic
def change_use(actor, use, *, quantity, reason):
    """Use another number of the same PCB or part."""
    require(actor, Privilege.PRODUCT_EDIT)
    _need_reason(reason)
    product, use = _lock_use(use)
    before = _use_state(use)
    use.quantity = quantity
    use.full_clean()
    use.save()
    after = _use_state(use)
    if before != after:
        # The PCB or part is the same on both sides, so the entry says here which one changed.
        kind = "pcb" if isinstance(use, ProductPcb) else "part"
        label = f"{after[kind]}: {reason}"
        action = f"product.{kind}_changed"
        record(actor, action, product, before=before, after=after, reason=label)
    return use


@transaction.atomic
def remove_use(actor, use, *, reason):
    require(actor, Privilege.PRODUCT_EDIT)
    _need_reason(reason)
    product, use = _lock_use(use)
    kind = "pcb" if isinstance(use, ProductPcb) else "part"
    record(actor, f"product.{kind}_removed", product, before=_use_state(use), reason=reason)
    use.delete()


# --- PCBs and their revisions ----------------------------------------------


def _pcb_state(pcb):
    return {
        "name": pcb.name,
        "description": pcb.description,
        "repository": pcb.repository_url,
    }


@transaction.atomic
def create_pcb(actor, *, name, description="", repository_url="", picture=None):
    require(actor, Privilege.PRODUCT_EDIT)
    sizes = _read_picture(picture)
    pcb = Pcb(name=name.strip(), description=description, repository_url=repository_url)
    pcb.full_clean()
    pcb.save()
    record(actor, "pcb.created", pcb, after=_pcb_state(pcb))
    _save_picture(actor, pcb, sizes)
    return pcb


@transaction.atomic
def update_pcb(
    actor,
    pcb,
    version,
    *,
    name,
    description,
    repository_url,
    reason,
    picture=None,
    remove_picture=False,
):
    require(actor, Privilege.PRODUCT_EDIT)
    _need_reason(reason)
    sizes = _read_picture(picture)
    pcb = _lock(pcb, version)
    before = _pcb_state(pcb)
    pcb.name, pcb.description, pcb.repository_url = name.strip(), description, repository_url
    pcb.version += 1
    pcb.full_clean()
    pcb.save()
    after = _pcb_state(pcb)
    if before != after:
        record(actor, "pcb.changed", pcb, before=before, after=after, reason=reason)
    _save_picture(actor, pcb, sizes, remove=remove_picture, reason=reason)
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
    revision.editors.add(actor)
    record(actor, "pcb.revision_started", revision, after=_revision_state(revision))
    return revision


def _lock_revision(revision, version, *states):
    revision = PcbRevision.objects.select_for_update().get(pk=revision.pk)
    if revision.state not in states or version not in (None, revision.version):
        raise Outdated()
    revision.version += 1
    return revision


def _lock_draft(actor, revision, version=None):
    """For every change. Who makes one may not release this revision."""
    now = PcbRevision.objects.select_for_update().get(pk=revision.pk)
    if now.is_released:
        raise ValidationError("A released revision cannot be changed. Start a new one.")
    if now.is_discarded:
        raise ValidationError("This revision was discarded. Start a new one.")
    if not now.is_draft:
        raise ValidationError("This revision is waiting for approval. Take it back to change it.")
    revision = _lock_revision(revision, version, PcbRevision.State.DRAFT)
    revision.editors.add(actor)
    return revision


@transaction.atomic
def update_pcb_revision(actor, revision, version, *, name, notes, repository_ref):
    require(actor, Privilege.PRODUCT_EDIT)
    revision = _lock_draft(actor, revision, version)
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
        revision = _lock_draft(actor, revision)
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
        revision = _lock_draft(actor, revision)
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
    revision = _lock_draft(actor, item.revision)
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
def discard_revision(actor, revision, version, *, note):
    """Give up a revision that was never released. Its name can be used again."""
    require(actor, Privilege.PRODUCT_EDIT)
    _need_reason(note)
    State = PcbRevision.State
    pcb = Pcb.objects.select_for_update().get(pk=revision.pcb_id)
    revision = _lock_revision(revision, version, State.DRAFT, State.WAITING)
    others = pcb.revisions.filter(state__in=PcbRevision.KEPT).exclude(pk=revision.pk)
    if pcb.uses.exists() and not others.exists():
        raise ValidationError("A product uses this PCB. Remove it there first.")
    revision.state = State.DISCARDED
    revision.save()
    record(actor, "pcb.discarded", revision, reason=note)
    return revision


def download_bom(actor, revision):
    """The BOM with the MPNs approved now. PartStudio keeps exactly what was handed out."""
    require(actor, Privilege.PRODUCT_DOWNLOAD)
    require(actor, Privilege.PART_VIEW)
    if revision.is_discarded or not revision.bom_file_id:
        raise ValidationError("There is no BOM to download.")
    name, content = bom_sheet(revision)
    stored = store(io.BytesIO(content))
    with transaction.atomic():
        kept = BomDownload.objects.create(revision=revision, name=name, file=stored, by=actor)
        after = {"file": name, "checksum": stored.pk[:12]}
        record(actor, "pcb.bom_downloaded", revision, after=after)
    return kept


def may_decide(actor, revision):
    if Privilege.PRODUCT_RELEASE not in actor.privileges:
        return False
    return settings.ALLOW_SELF_APPROVAL or not revision.editors.filter(pk=actor.pk).exists()


def _need_other(actor, revision):
    require(actor, Privilege.PRODUCT_RELEASE)
    if not may_decide(actor, revision):
        raise PermissionDenied("You worked on this revision. Someone else must decide.")


@transaction.atomic
def return_revision(actor, revision, version, *, note):
    _need_other(actor, revision)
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
    _need_other(actor, revision)
    _need_bom(revision)
    revision.state = PcbRevision.State.RELEASED
    revision.released_at, revision.released_by = timezone.now(), actor
    revision.save()
    record(actor, "pcb.released", revision, after={"revision": revision.name}, reason=note)
    return revision
