from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import OuterRef, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.privileges import Privilege
from accounts.views import needs
from audit.history import history_page
from files.pictures import respond
from files.services import open_file
from parts.models import Part
from parts.search import find_parts
from parts.views import fill, read_version
from products import services
from products.avl import count_problems, with_approved_mpns
from products.find import find, only_match
from products.forms import (
    BomForm,
    FileForm,
    PartUseForm,
    PcbForm,
    PcbRevisionForm,
    ProductForm,
    UseForm,
)
from products.health import CHECKS, bom_health
from products.models import (
    BomDownload,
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
from products.search import name_has
from products.usage import (
    built_with,
    newest_released,
    pcb_history,
    product_history,
    usage,
    with_parts,
)
from reviews.services import pending


def _page(request, items):
    return Paginator(items, 50).get_page(request.GET.get("page"))


def _form_page(request, title, form, button, back, version=None, known_tags=()):
    context = {
        "title": title,
        "form": form,
        "button": button,
        "back": back,
        "version": version,
        "known_tags": known_tags,
    }
    return render(request, "products/form.html", context)


# --- Search ----------------------------------------------------------------


def search(request):
    """One search for everything the user may see. A clear match opens at once."""
    query = request.GET.get("q", "").strip()
    groups = find(request.user, query, most=20)
    if url := only_match(groups):
        return redirect(url)
    return render(request, "products/find.html", {"query": query, "groups": groups})


def search_suggestions(request):
    groups = find(request.user, request.GET.get("q", ""), most=4)
    return render(request, "products/_find_suggestions.html", {"groups": groups})


# --- Products --------------------------------------------------------------


@needs(Privilege.PRODUCT_VIEW)
def product_list(request):
    query = request.GET.get("q", "").strip()
    products = Product.objects.prefetch_related("tags", "pcbs__pcb")
    if query:
        products = products.filter(name_has(query))
    lifecycle = request.GET.get("lifecycle", "")
    if lifecycle in Lifecycle.values:
        products = products.filter(lifecycle=lifecycle)
    elif lifecycle == "current":
        products = products.exclude(lifecycle=Lifecycle.DISCONTINUED)
    else:
        lifecycle = ""
    tags = list(_known_tags())
    picked = [tag for tag in tags if tag.name in request.GET.getlist("tag")]
    for tag in picked:  # a product needs all of them
        products = products.filter(tags=tag)
    for tag in tags:  # a click adds the tag to the filter or takes it out
        others = [other.name for other in picked if other != tag]
        chosen = others if tag in picked else [*others, tag.name]
        address = {"q": query, "tag": chosen}
        if lifecycle:
            address["lifecycle"] = lifecycle
        tag.address = "?" + urlencode(address, doseq=True)
    context = {
        "page": _page(request, products),
        "query": query,
        "lifecycle": lifecycle,
        "lifecycles": Lifecycle.choices,
        "tags": tags,
        "picked": picked,
    }
    return render(request, "products/product_list.html", context)


def _known_tags():
    return Tag.objects.filter(products__isnull=False).distinct()


@needs(Privilege.PRODUCT_EDIT)
def product_new(request):
    form = ProductForm(request.POST or None, request.FILES or None)
    product = fill(request, form, lambda data: services.create_product(request.user, **data))
    if product:
        messages.success(request, f"{product} was created.")
        return redirect("product_detail", pk=product.pk)
    back = reverse("product_list")
    return _form_page(
        request, "Create product", form, "Create product", back, known_tags=_known_tags()
    )


@needs(Privilege.PRODUCT_EDIT)
def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)
    title = f"Edit {product}"  # the form changes the instance
    version = read_version(request) if request.method == "POST" else product.version
    form = ProductForm(request.POST or None, request.FILES or None, instance=product)
    if fill(
        request, form, lambda data: services.update_product(request.user, product, version, **data)
    ):
        messages.success(request, "The product was saved.")
        return redirect("product_detail", pk=pk)
    back = reverse("product_detail", args=[pk])
    return _form_page(request, title, form, "Save product", back, version, _known_tags())


@needs(Privilege.PRODUCT_VIEW)
def product_detail(request, pk):
    product = get_object_or_404(Product, pk=pk)
    free = (
        Pcb.objects.filter(revisions__state__in=PcbRevision.KEPT)
        .exclude(uses__product=product)
        .distinct()
    )
    may_edit = Privilege.PRODUCT_EDIT in request.user.privileges
    form = UseForm(request.POST or None, pcbs=free)
    if request.method == "POST":
        if fill(
            request,
            form,
            lambda data: services.add_pcb(request.user, product, data.pop("pcb"), **data),
        ):
            messages.success(request, "The PCB was added.")
            return redirect("product_detail", pk=pk)
    rows = []
    for use in built_with(product.pcbs.all()):
        change = None
        if may_edit:
            change = UseForm(initial={"quantity": use.quantity}, auto_id=f"{use.pk}_%s")
        rows.append((use, change))
    parts = []
    for use in with_parts(product.parts.all()):
        change = None
        if may_edit:
            change = PartUseForm(initial={"quantity": use.amount}, auto_id=f"{use.pk}_%s")
        parts.append((use, change))
    context = {
        "product": product,
        "rows": rows,
        "parts": parts,
        "may_add_part": may_edit and Privilege.PART_VIEW in request.user.privileges,
        "form": form if may_edit and free.exists() else None,
    }
    return render(request, "products/product_detail.html", context)


@needs(Privilege.PRODUCT_VIEW)
def product_picture(request, pk, key, small=False):
    picture = get_object_or_404(ProductPicture, product=pk, product__picture_key=key)
    return respond(picture.thumbnail if small else picture.content)


@needs(Privilege.PRODUCT_EDIT)
@needs(Privilege.PART_VIEW)
def part_suggestions(request, pk):
    """List items for the part field on the page of a product."""
    query = request.GET.get("q", "").strip()
    parts = Part.objects.none()
    if query:
        parts = find_parts(query=query).filter(do_not_use=False).exclude(in_products__product=pk)
    return render(request, "products/_part_suggestions.html", {"parts": parts[:8]})


@require_POST
@needs(Privilege.PRODUCT_EDIT)
@needs(Privilege.PART_VIEW)
def product_part_new(request, pk):
    product = get_object_or_404(Product, pk=pk)
    form = PartUseForm(request.POST)
    try:
        if not form.is_valid():
            raise ValidationError("Enter a quantity above 0.")
        services.add_part(request.user, product, request.POST.get("kpn", ""), **form.cleaned_data)
        messages.success(request, "The part was added.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("product_detail", pk=pk)


@require_POST
@needs(Privilege.PRODUCT_EDIT)
def use_action(request, kind, pk, action):
    model, form_class, name = {
        "pcbs": (ProductPcb, UseForm, "PCB"),
        "parts": (ProductPart, PartUseForm, "part"),
    }[kind]
    use = get_object_or_404(model, pk=pk)
    if action not in ("change", "remove"):
        raise Http404
    try:
        if action == "remove":
            services.remove_use(request.user, use, reason=request.POST.get("reason", ""))
            messages.success(request, f"The {name} was removed from this product.")
        else:
            form = form_class(request.POST)
            if not form.is_valid():
                raise ValidationError("Enter a valid quantity.")
            services.change_use(request.user, use, **form.cleaned_data)
            messages.success(request, f"The {name} was changed.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("product_detail", pk=use.product_id)


@needs(Privilege.PRODUCT_VIEW)
def product_history_page(request, pk):
    product = get_object_or_404(Product, pk=pk)
    back = reverse("product_detail", args=[pk])
    return history_page(request, product_history(product), product, back)


# --- PCBs ------------------------------------------------------------------


@needs(Privilege.PRODUCT_VIEW)
def pcb_list(request):
    query = request.GET.get("q", "").strip()
    pcbs = Pcb.objects.annotate(newest=newest_released(OuterRef("pk"))).prefetch_related(
        "revisions", "uses__product"
    )
    if query:
        pcbs = pcbs.filter(Q(name__icontains=query) | Q(description__icontains=query))
    page = _page(request, pcbs)
    for pcb in page:
        revisions = pcb.revisions.all()
        pcb.released = next((r for r in revisions if r.pk == pcb.newest), None)
        pcb.drafts = [r for r in revisions if r.state in PcbRevision.KEPT and not r.is_released]
    return render(request, "products/pcb_list.html", {"page": page, "query": query})


@needs(Privilege.PRODUCT_EDIT)
def pcb_new(request):
    form = PcbForm(request.POST or None, request.FILES or None)
    pcb = fill(request, form, lambda data: services.create_pcb(request.user, **data))
    if pcb:
        messages.success(request, f"{pcb} was created. Now add its first revision.")
        return redirect("pcb_revision_new", pk=pcb.pk)
    return _form_page(request, "Create PCB", form, "Create PCB", reverse("pcb_list"))


@needs(Privilege.PRODUCT_EDIT)
def pcb_edit(request, pk):
    pcb = get_object_or_404(Pcb, pk=pk)
    title = f"Edit {pcb}"
    version = read_version(request) if request.method == "POST" else pcb.version
    form = PcbForm(request.POST or None, request.FILES or None, instance=pcb)
    if fill(request, form, lambda data: services.update_pcb(request.user, pcb, version, **data)):
        messages.success(request, "The PCB was saved.")
        return redirect("pcb_detail", pk=pk)
    return _form_page(request, title, form, "Save PCB", reverse("pcb_detail", args=[pk]), version)


@needs(Privilege.PRODUCT_VIEW)
def pcb_detail(request, pk):
    pcb = get_object_or_404(Pcb.objects.annotate(newest=newest_released(OuterRef("pk"))), pk=pk)
    context = {
        "pcb": pcb,
        "revisions": pcb.revisions.filter(state__in=PcbRevision.KEPT).select_related("released_by"),
        "uses": pcb.uses.select_related("product").order_by("product__name"),
    }
    return render(request, "products/pcb_detail.html", context)


@needs(Privilege.PRODUCT_VIEW)
def pcb_picture(request, pk, key, small=False):
    picture = get_object_or_404(PcbPicture, pcb=pk, pcb__picture_key=key)
    return respond(picture.thumbnail if small else picture.content)


@needs(Privilege.PRODUCT_VIEW)
def pcb_history_page(request, pk):
    pcb = get_object_or_404(Pcb, pk=pk)
    return history_page(request, pcb_history(pcb), pcb, reverse("pcb_detail", args=[pk]))


@needs(Privilege.PRODUCT_EDIT)
def pcb_revision_new(request, pk):
    pcb = get_object_or_404(Pcb, pk=pk)
    form = PcbRevisionForm(request.POST or None)
    revision = fill(
        request, form, lambda data: services.start_pcb_revision(request.user, pcb, **data)
    )
    if revision:
        messages.success(request, "The draft was created. Add its BOM and files.")
        return redirect("pcb_revision", pk=revision.pk)
    back = reverse("pcb_detail", args=[pk])
    return _form_page(request, f"New revision of {pcb}", form, "Create draft", back)


@needs(Privilege.PRODUCT_EDIT)
def pcb_revision_edit(request, pk):
    revision = get_object_or_404(PcbRevision.objects.select_related("pcb"), pk=pk)
    if not revision.is_draft:
        messages.error(request, "Only a draft can be changed.")
        return redirect("pcb_revision", pk=pk)
    title = f"Edit {revision}"
    version = read_version(request) if request.method == "POST" else revision.version
    form = PcbRevisionForm(request.POST or None, instance=revision)
    if fill(
        request,
        form,
        lambda data: services.update_pcb_revision(request.user, revision, version, **data),
    ):
        messages.success(request, "The draft was saved.")
        return redirect("pcb_revision", pk=pk)
    back = reverse("pcb_revision", args=[pk])
    return _form_page(request, title, form, "Save draft", back, version)


@needs(Privilege.PRODUCT_VIEW)
def pcb_revision(request, pk):
    """Shows the BOM and files. A draft also takes uploads here."""
    revision = get_object_or_404(PcbRevision.objects.select_related("pcb", "released_by"), pk=pk)
    sent = request.POST.get("form") if request.method == "POST" else None
    bom_form = BomForm(*((request.POST, request.FILES) if sent == "bom" else ()))
    file_form = FileForm(*((request.POST, request.FILES) if sent == "file" else ()))
    user = request.user
    if sent == "bom" and fill(
        request, bom_form, lambda data: services.upload_bom(user, revision, data["file"])
    ):
        messages.success(request, "The BOM was saved.")
        return redirect("pcb_revision", pk=pk)
    if sent == "file" and fill(
        request, file_form, lambda data: services.add_file(user, revision, **data)
    ):
        messages.success(request, "The file was added.")
        return redirect("pcb_revision", pk=pk)
    lines = with_approved_mpns(revision.lines.all())
    problems = count_problems(lines)
    chosen = request.GET.get("problem", "")
    if chosen not in dict(problems):
        chosen = ""
    context = {
        "revision": revision,
        "lines": [line for line in lines if line.problem == chosen] if chosen else lines,
        "total": len(lines),
        "problems": problems,
        "chosen": chosen,
        "files": revision.files.select_related("file"),
        "uses": revision.pcb.uses.select_related("product").order_by("product__name"),
        "bom_form": bom_form,
        "file_form": file_form,
        "downloads": revision.downloads.select_related("by"),
        "pending": pending(revision),
        "may_send": Privilege.PRODUCT_EDIT in user.privileges,
    }
    return render(request, "products/pcb_revision.html", context)


EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def send_file(stored, name, content_type="application/octet-stream"):
    # Always a download with a neutral type, so the browser never runs an uploaded file.
    return FileResponse(
        open_file(stored), as_attachment=True, filename=name, content_type=content_type
    )


@needs(Privilege.PRODUCT_DOWNLOAD)
def bom_download(request, pk):
    revision = get_object_or_404(
        PcbRevision.objects.select_related("bom_file"), pk=pk, bom_file__isnull=False
    )
    return send_file(revision.bom_file, revision.bom_name)


@require_POST
@needs(Privilege.PRODUCT_DOWNLOAD)
@needs(Privilege.PART_VIEW)
def bom_with_mpns(request, pk):
    revision = get_object_or_404(PcbRevision.objects.select_related("pcb"), pk=pk)
    try:
        kept = services.download_bom(request.user, revision)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("pcb_revision", pk=pk)
    return send_file(kept.file, kept.name, EXCEL)


@needs(Privilege.PRODUCT_DOWNLOAD)
@needs(Privilege.PART_VIEW)
def kept_bom(request, pk):
    """The same file as it was downloaded then."""
    kept = get_object_or_404(BomDownload.objects.select_related("file"), pk=pk)
    return send_file(kept.file, kept.name, EXCEL)


@needs(Privilege.PRODUCT_DOWNLOAD)
def file_download(request, pk):
    item = get_object_or_404(PcbFile.objects.select_related("file"), pk=pk)
    return send_file(item.file, item.name)


@require_POST
@needs(Privilege.PRODUCT_EDIT)
def file_remove(request, pk):
    item = get_object_or_404(PcbFile.objects.select_related("revision"), pk=pk)
    try:
        services.remove_file(request.user, item)
        messages.success(request, f"{item.name} was removed.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("pcb_revision", pk=item.revision_id)


# --- Where used ------------------------------------------------------------


@needs(Privilege.PRODUCT_VIEW)
def where_used_page(request, kpn):
    part = get_object_or_404(Part, kpn=kpn)
    found = usage(kpn, hide_discontinued=request.GET.get("discontinued") == "hide")
    context = {**found, "part": part, "page": _page(request, found["used"])}
    return render(request, "products/where_used.html", context)


def _health_page(request, subject, revisions, back, parts=()):
    health = bom_health(revisions, parts)
    chosen = request.GET.get("check", "")
    chosen = chosen if chosen in CHECKS else ""
    lines = []
    for line in health.problem_lines:
        problems = [item for item in line.problems if not chosen or item.check == chosen]
        if problems:
            lines.append((line, problems))
    context = {
        "subject": subject,
        "health": health,
        "lines": lines,
        "chosen": chosen,
        "chosen_name": CHECKS.get(chosen),
        "back": back,
    }
    return render(request, "products/health.html", context)


@needs(Privilege.PRODUCT_VIEW)
@needs(Privilege.PART_VIEW)
def pcb_health(request, pk):
    revision = get_object_or_404(PcbRevision.objects.select_related("pcb"), pk=pk)
    return _health_page(request, revision, [(revision, 1)], reverse("pcb_revision", args=[pk]))


@needs(Privilege.PRODUCT_VIEW)
@needs(Privilege.PART_VIEW)
def product_health(request, pk):
    product = get_object_or_404(Product, pk=pk)
    revisions = [(use.revision, use.quantity) for use in built_with(product.pcbs.all())]
    return _health_page(
        request,
        product,
        revisions,
        reverse("product_detail", args=[pk]),
        product.parts.select_related("part"),
    )
