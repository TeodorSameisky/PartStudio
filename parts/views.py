import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.privileges import Privilege
from accounts.views import needs
from costs.services import offers_for
from parts import parameters, services
from parts.forms import (
    CategoryForm,
    ContentForm,
    NewPartForm,
    ParameterForm,
    ReservationForm,
)
from parts.models import Category, NumberReservation, Parameter, Part, PartRevision
from parts.search import find_parts, search, with_values
from parts.units import COMMON
from products.usage import usage
from reviews import services as reviews
from reviews.services import KINDS, pending, with_comments
from sources.models import ApprovedSource
from sources.services import decided_with

State = PartRevision.State


@needs(Privilege.PART_VIEW)
def part_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    category = Category.objects.filter(code=request.GET.get("category", "")).first()
    filters, order = [], ""
    if category:
        parts, filters, order = search(category, request.GET)
    else:
        parts = find_parts(query=query, status=status)
    page = Paginator(parts, 50).get_page(request.GET.get("page"))
    with_values(page, filters)
    context = {
        "page": page,
        "query": query,
        "category": category,
        "status": status,
        "filters": filters,
        "order": order,
        "searching": query or category or status,
        "categories": Category.objects.all(),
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
    """One form for new parts and for parts that already have a number.

    The category decides which parameters there are, so choosing one shows the form again
    with everything entered so far.
    """
    may_enter = Privilege.IMPORT_RUN in request.user.privileges
    offered = Q(active=True)
    if may_enter:
        offered |= Q(reservations__in=NumberReservation.objects.filter(closed_at=None))
    categories = Category.objects.filter(offered).distinct()
    code = request.POST.get("category") or request.GET.get("category", "")
    category = categories.filter(code=code).first()
    if category is None and len(categories) == 1:
        category = categories[0]
    choosing = "choose" in request.POST
    context = {"categories": categories, "category": category, "choosing": choosing}
    if category is None:
        return render(request, "parts/part_new.html", context)
    ranges = list(category.reservations.filter(closed_at=None)) if may_enter else []
    sent = None if choosing else request.POST or None
    form = NewPartForm(
        sent,
        category=category,
        ranges=ranges,
        # A number that was sent is never ignored, because the part would get another one.
        ask_number=bool(ranges or (sent and sent.get("kpn", "").strip())),
        initial=request.POST.dict() if choosing else None,
    )

    def create(data):
        if kpn := data.pop("kpn", ""):
            return services.create_existing_part(request.user, kpn, **data)
        return services.create_part(request.user, category, **data)

    part = fill(request, form, create) if sent else None
    if part:
        messages.success(request, f"{part.kpn} was created as a draft.")
        return redirect("part_detail", kpn=part.kpn)
    context |= {"form": form, "may_reserve": may_enter and not ranges}
    return render(request, "parts/part_new.html", context)


@needs(Privilege.PART_VIEW)
def part_detail(request, kpn):
    part = get_object_or_404(
        Part.objects.select_related("category", "current", "replaced_by"), kpn=kpn
    )
    revisions = list(part.revisions.select_related("decided_by"))
    open_revision = next((r for r in revisions if r.is_open), None)
    shown = part.current or open_revision or revisions[0]
    sources = with_comments(part.sources.filter(state__in=ApprovedSource.OPEN))
    sources = sources.select_related("part", "manufacturer_part__manufacturer")
    may_see_products = Privilege.PRODUCT_VIEW in request.user.privileges
    found = {}
    if may_see_products:
        found = usage(part.kpn, hide_discontinued=request.GET.get("discontinued") == "hide")
    used = found.get("used", [])
    context = {
        **found,
        "used": [line for line in used if line.current],
        "used_before": sum(not line.current for line in used),
        "shown": shown,
        "values": parameters.rows(shown),
        "part": part,
        "replaces": part.replaces.all(),
        "open": open_revision,
        "pending": pending(open_revision) if open_revision else [],
        "open_name": f"Revision {open_revision.revision}" if open_revision else "",
        "may_send": Privilege.PART_SUBMIT in request.user.privileges,
        "offers": offers_for(request.user, part),
        "add_url": reverse("part_offer_new", args=[part.kpn]),
        "State": State,
        "sources": [(link, decided_with(link)) for link in sources],
    }
    return render(request, "parts/part_detail.html", context)


@needs(Privilege.PART_DRAFT)
def part_edit(request, kpn):
    """Edits the open draft. Without one, saving starts a new revision."""
    part = get_object_or_404(Part.objects.select_related("category", "current"), kpn=kpn)
    source = services.editable(part)
    if source.state == State.IN_REVIEW:
        messages.error(request, "This part is waiting for approval. Take it back to change it.")
        return redirect("part_detail", kpn=kpn)
    is_draft = source.state == State.DRAFT
    source_id, version, send = source.pk, source.version, False
    if request.method == "POST":
        source_id, version = request.POST.get("source", ""), read_version(request)
        send = "send" in request.POST
    reason = source.change_reason if is_draft else ""
    form = ContentForm(
        request.POST or None,
        instance=source,
        category=part.category,
        approved=part.current,
        ask_reason=not is_draft or bool(reason),
        initial={"change_reason": reason},
    )

    @transaction.atomic
    def save(data):
        revision = services.change_part(request.user, part, _uuid(source_id), version, **data)
        if not send:
            return revision
        return reviews.send(request.user, revision, revision.version, to=_to(request))

    saved = fill(request, form, save)
    if saved:
        result = "sent for approval" if send else "saved as a draft"
        messages.success(request, f"Revision {saved.revision} was {result}.")
        return redirect("part_detail", kpn=kpn)
    context = {
        "form": form,
        "part": part,
        "source": source_id,
        "version": version,
        "draft": source if is_draft else None,
        "returned": reviews.returned(source),
        **send_choices(request.user, KINDS["part"], source if is_draft else None),
    }
    return render(request, "parts/part_edit.html", context)


def send_choices(user, kind, subject=None):
    """People for the "Send to" field of an edit page."""
    approvers, others = reviews.candidates(kind, subject)
    return {
        "approvers": [person for person in approvers if person != user],
        "others": [person for person in others if person != user],
    }


def _to(request):
    from reviews.views import chosen_person  # it imports this module

    return chosen_person(request)


def _uuid(text):
    try:
        return uuid.UUID(str(text))
    except ValueError as error:
        raise Http404 from error


def read_version(request):
    try:
        return int(request.POST["version"])
    except (KeyError, ValueError) as error:
        raise Http404 from error


@require_POST
@needs(Privilege.PART_DRAFT)
def part_use(request, kpn):
    """Warn against a part, or allow it again."""
    part = get_object_or_404(Part, kpn=kpn)
    reason = request.POST.get("reason", "")
    try:
        if "again" in request.POST:
            services.use_again(request.user, part, reason=reason)
            messages.success(request, f"{part} can be used again.")
        else:
            other = request.POST.get("replaced_by", "")
            services.stop_using(request.user, part, reason=reason, replaced_by=other)
            messages.success(request, f"{part} is marked as do not use.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("part_detail", kpn=kpn)


@needs(Privilege.PART_DRAFT)
def replacement_suggestions(request, kpn):
    """List items for the "Replaced by" field."""
    query = request.GET.get("q", "").strip()
    parts = find_parts(query=query, status="approved") if query else Part.objects.none()
    parts = parts.filter(do_not_use=False).exclude(kpn=kpn)
    return render(request, "products/_part_suggestions.html", {"parts": parts[:8]})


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
        "parameters": category.parameters.all(),
        "next": services.format_kpn(category.code, services.next_free_number(category)),
    }
    return render(request, "parts/category_detail.html", context)


def _parameter_page(request, category, parameter=None):
    initial = {}
    if parameter:
        initial = {name: getattr(parameter, name) for name in ParameterForm.base_fields}
        initial["choices"] = "\n".join(parameter.choices)
    form = ParameterForm(request.POST or None, initial=initial)
    saved = fill(
        request,
        form,
        lambda data: parameters.save_parameter(request.user, category, parameter, **data),
    )
    if saved:
        messages.success(request, f"{saved.name} was saved.")
        return redirect("category_detail", code=category.code)
    context = {
        "form": form,
        "category": category,
        "parameter": parameter,
        "used": bool(parameter) and parameter.values.exists(),
        "units": COMMON,
    }
    return render(request, "parts/parameter_form.html", context)


@needs(Privilege.CATEGORY_MANAGE)
def parameter_new(request, code):
    return _parameter_page(request, get_object_or_404(Category, code=code))


@needs(Privilege.CATEGORY_MANAGE)
def parameter_edit(request, pk):
    parameter = get_object_or_404(Parameter.objects.select_related("category"), pk=pk)
    return _parameter_page(request, parameter.category, parameter)


@require_POST
@needs(Privilege.CATEGORY_MANAGE)
def parameter_delete(request, pk):
    parameter = get_object_or_404(Parameter.objects.select_related("category"), pk=pk)
    try:
        parameters.delete_parameter(request.user, parameter)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, f"{parameter.name} was deleted.")
    return redirect("category_detail", code=parameter.category.code)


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
