from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, OuterRef, Q, Subquery
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.privileges import Privilege
from accounts.views import needs
from parts import services
from parts.forms import CategoryForm, ContentForm, ExistingPartForm, NewPartForm, ReservationForm
from parts.models import Category, NumberReservation, Part, PartRevision
from sources.history import LATEST, part_history
from sources.models import ApprovedSource
from sources.services import may_decide as may_decide_source

State = PartRevision.State


@needs(Privilege.PART_VIEW)
def part_list(request):
    query = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    status = request.GET.get("status", "")
    revisions = PartRevision.objects.filter(part=OuterRef("pk"))
    parts = Part.objects.select_related("category", "current").annotate(
        open_state=Subquery(revisions.filter(state__in=PartRevision.OPEN).values("state")[:1]),
        latest_description=Subquery(revisions.values("description")[:1]),
    )
    if query:
        parts = parts.filter(
            Q(kpn__icontains=query)
            | Q(current__description__icontains=query)
            | Q(latest_description__icontains=query)
        )
    if category:
        parts = parts.filter(category__code=category)
    if status == "approved":
        parts = parts.filter(current__isnull=False)
    elif status in PartRevision.OPEN:
        parts = parts.filter(open_state=status)
    context = {
        "page": Paginator(parts, 50).get_page(request.GET.get("page")),
        "query": query,
        "category": category,
        "status": status,
        "categories": Category.objects.all(),
        "states": State,
    }
    return render(request, "parts/part_list.html", context)


def fill(request, form, action):
    """Run a service call for a valid form. Errors return to the form."""
    if request.method != "POST" or not form.is_valid():
        return None
    try:
        return action(form.cleaned_data)
    except ValidationError as error:
        if hasattr(error, "error_dict"):
            for name, errors in error.error_dict.items():
                form.add_error(name if name in form.fields else None, errors)
        else:
            form.add_error(None, error)
        return None


@needs(Privilege.PART_DRAFT)
def part_new(request):
    form = NewPartForm(request.POST or None, initial={"category": request.GET.get("category")})
    part = fill(
        request, form, lambda data: services.create_part(request.user, data.pop("category"), **data)
    )
    if part:
        messages.success(request, f"{part.kpn} was created as a draft.")
        return redirect("part_detail", kpn=part.kpn)
    return render(request, "parts/part_new.html", {"form": form})


@needs(Privilege.IMPORT_RUN)
def part_existing(request):
    form = ExistingPartForm(request.POST or None)
    part = fill(
        request,
        form,
        lambda data: services.create_existing_part(request.user, data.pop("kpn"), **data),
    )
    if part:
        messages.success(request, f"{part.kpn} was entered as a draft.")
        return redirect("part_detail", kpn=part.kpn)
    ranges = NumberReservation.objects.filter(closed_at=None).select_related("category")
    return render(request, "parts/part_existing.html", {"form": form, "ranges": ranges})


@needs(Privilege.PART_VIEW)
def part_detail(request, kpn):
    part = get_object_or_404(Part.objects.select_related("category", "current"), kpn=kpn)
    revisions = list(part.revisions.select_related("decided_by").prefetch_related("editors"))
    open_revision = next((r for r in revisions if r.is_open), None)
    sources = part.sources.filter(state__in=ApprovedSource.OPEN).select_related(
        "manufacturer_part__manufacturer"
    )
    context = {
        "part": part,
        "revisions": revisions,
        "open": open_revision,
        "may_decide": bool(open_revision) and services.may_decide(request.user, open_revision),
        "State": State,
        "history": part_history(part)[:LATEST],
        "sources": [(link, may_decide_source(request.user, link)) for link in sources],
    }
    return render(request, "parts/part_detail.html", context)


@needs(Privilege.PART_DRAFT)
def draft_edit(request, pk):
    revision = get_object_or_404(PartRevision.objects.select_related("part"), pk=pk)
    if revision.state != State.DRAFT:
        messages.error(request, "Only a draft can be edited.")
        return redirect("part_detail", kpn=revision.part.kpn)
    version = read_version(request) if request.method == "POST" else revision.version
    form = ContentForm(request.POST or None, instance=revision)
    saved = fill(
        request,
        form,
        lambda data: services.edit_draft(request.user, revision, version, **data),
    )
    if saved:
        messages.success(request, "The draft was saved.")
        return redirect("part_detail", kpn=revision.part.kpn)
    context = {"form": form, "part": revision.part, "version": version}
    return render(request, "parts/draft_edit.html", context)


def read_version(request):
    try:
        return int(request.POST["version"])
    except (KeyError, ValueError) as error:
        raise Http404 from error


@require_POST
@needs(Privilege.PART_VIEW)
def revision_action(request, pk, action):
    """Submit, withdraw, approve or return. The service checks who may do it."""
    revision = get_object_or_404(PartRevision.objects.select_related("part"), pk=pk)
    version, note = read_version(request), request.POST.get("note", "")
    user = request.user
    actions = {
        "submit": (lambda: services.submit(user, revision, version), "sent for approval"),
        "withdraw": (lambda: services.withdraw(user, revision, version, note=note), "withdrawn"),
        "approve": (
            lambda: services.approve(user, revision, version, note=note),
            "approved",
        ),
        "return": (
            lambda: services.return_for_changes(user, revision, version, note=note),
            "returned for changes",
        ),
    }
    if action not in actions:
        raise Http404
    run, result = actions[action]
    try:
        run()
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, f"Revision {revision.revision} was {result}.")
    return redirect("part_detail", kpn=revision.part.kpn)


@require_POST
@needs(Privilege.PART_DRAFT)
def revision_start(request, kpn):
    part = get_object_or_404(Part, kpn=kpn)
    try:
        reason = request.POST.get("change_reason", "")
        revision = services.start_revision(request.user, part, change_reason=reason)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("part_detail", kpn=kpn)
    return redirect("draft_edit", pk=revision.pk)


@needs(Privilege.PART_VIEW)
def category_list(request):
    categories = Category.objects.annotate(size=Count("parts")).order_by("code")
    categories = categories.prefetch_related("reservations")
    rows = [
        (item, services.format_kpn(item.code, services.next_free_number(item)))
        for item in categories
    ]
    return render(request, "parts/category_list.html", {"rows": rows})


@needs(Privilege.CATEGORY_MANAGE)
def category_new(request):
    form = CategoryForm(request.POST or None)
    saved = fill(request, form, lambda data: services.create_category(request.user, **data))
    if saved:
        messages.success(request, f"Category {saved} was created.")
        return redirect("category_detail", code=saved.code)
    return render(request, "parts/category_new.html", {"form": form})


@needs(Privilege.PART_VIEW)
def category_detail(request, code):
    category = get_object_or_404(Category, code=code)
    editing = request.method == "POST" and "reserve" not in request.POST
    reserving = request.method == "POST" and not editing
    form = CategoryForm(request.POST if editing else None, instance=category)
    reservation_form = ReservationForm(request.POST if reserving else None)
    user = request.user
    if editing and fill(
        request, form, lambda data: services.update_category(user, category, **data)
    ):
        messages.success(request, "The category was saved.")
        return redirect("category_detail", code=code)
    if reserving and fill(
        request, reservation_form, lambda data: services.reserve_numbers(user, category, **data)
    ):
        messages.success(request, "The numbers were reserved.")
        return redirect("category_detail", code=code)
    if editing:
        category = Category.objects.get(pk=category.pk)  # the form changed the instance
    reservations = [
        (item, category.parts.filter(number__range=(item.first, item.last)).count())
        for item in category.reservations.select_related("category")
    ]
    context = {
        "category": category,
        "form": form,
        "reservation_form": reservation_form,
        "reservations": reservations,
        "next": services.format_kpn(category.code, services.next_free_number(category)),
    }
    return render(request, "parts/category_detail.html", context)


@require_POST
@needs(Privilege.KPN_MANAGE)
def reservation_action(request, pk, action):
    reservation = get_object_or_404(NumberReservation.objects.select_related("category"), pk=pk)
    code = reservation.category.code
    if action not in ("close", "delete"):
        raise Http404
    try:
        if action == "close":
            services.close_reservation(request.user, reservation)
            messages.success(request, "The range is closed. Its unused numbers stay blocked.")
        else:
            services.delete_reservation(request.user, reservation)
            messages.success(request, "The reservation was removed.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("category_detail", code=code)
