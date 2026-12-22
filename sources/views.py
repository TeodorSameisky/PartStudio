from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.privileges import Privilege
from accounts.views import needs
from audit.history import history_page
from costs.services import offers_for
from parts.models import Part
from parts.views import fill, read_version
from prices.services import get_prices
from reviews.services import with_comments
from sources import services
from sources.forms import ManufacturerForm, MpnForm, StatusForm, UseForm
from sources.history import mpn_history, part_history
from sources.models import ApprovedSource, Manufacturer, ManufacturerPart, Rohs, Status, match_key

State = ApprovedSource.State


@needs(Privilege.PART_VIEW)
def mpn_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    items = ManufacturerPart.objects.select_related("manufacturer").annotate(
        used=Count("uses", filter=Q(uses__state=State.APPROVED))
    )
    if query:
        found = Q(description__icontains=query) | Q(manufacturer__names__name__icontains=query)
        if key := match_key(query):
            found |= Q(key__contains=key)
        items = items.filter(pk__in=ManufacturerPart.objects.filter(found).values("pk"))
    if status == "due":
        items = services.check_due(items)
    elif status in Status.values:
        items = items.filter(status=status)
    rohs = request.GET.get("rohs", "")
    if rohs in Rohs.values:
        items = items.filter(rohs=rohs)
    context = {
        "rohs": rohs,
        "rohs_choices": Rohs.choices,
        "page": Paginator(items.order_by("mpn", "manufacturer__name"), 50).get_page(
            request.GET.get("page")
        ),
        "query": query,
        "status": status,
        "statuses": Status.choices,
    }
    return render(request, "sources/mpn_list.html", context)


def _save_mpn(request, form, action):
    """Save, or return the doubts the user has to confirm."""
    doubts = []

    def run(data):
        try:
            return action({**data, "confirmed": "confirm" in request.POST})
        except services.NeedsConfirmation as error:
            doubts.extend(error.messages)
            return None

    return fill(request, form, run), doubts


@needs(Privilege.SOURCE_DRAFT)
def mpn_new(request):
    form = MpnForm(request.POST or None)
    item, doubts = _save_mpn(request, form, lambda data: services.create_mpn(request.user, **data))
    if item:
        messages.success(request, f"{item} was created. Set its status next.")
        return redirect("mpn_detail", pk=item.pk)
    context = {"form": form, "doubts": doubts, "manufacturers": Manufacturer.objects.all()}
    return render(request, "sources/mpn_form.html", context)


@needs(Privilege.SOURCE_DRAFT)
def mpn_edit(request, pk):
    item = get_object_or_404(ManufacturerPart.objects.select_related("manufacturer"), pk=pk)
    label = str(item)
    version = read_version(request) if request.method == "POST" else item.version
    form = MpnForm(
        request.POST or None, instance=item, initial={"manufacturer": item.manufacturer.name}
    )
    saved, doubts = _save_mpn(
        request, form, lambda data: services.update_mpn(request.user, item, version, **data)
    )
    if saved:
        messages.success(request, "The details were saved.")
        return redirect("mpn_detail", pk=pk)
    context = {
        "form": form,
        "doubts": doubts,
        "label": label,
        "pk": pk,
        "version": version,
        "manufacturers": Manufacturer.objects.all(),
    }
    return render(request, "sources/mpn_form.html", context)


@needs(Privilege.PART_VIEW)
def mpn_detail(request, pk):
    item = get_object_or_404(ManufacturerPart.objects.select_related("manufacturer"), pk=pk)
    user = request.user
    task = request.POST.get("task") if request.method == "POST" else None
    status_form = StatusForm(
        request.POST if task == "status" else None,
        initial={"status": item.status, "last_buy_date": item.last_buy_date},
    )
    use_form = UseForm(request.POST if task == "use" else None)
    if task == "status" and fill(
        request, status_form, lambda data: services.set_status(user, item, **data)
    ):
        messages.success(request, "The status was saved.")
        return redirect("mpn_detail", pk=pk)
    if task == "use" and (
        links := fill(
            request,
            use_form,
            lambda data: services.propose_for_parts(user, item, data.pop("kpns"), **data),
        )
    ):
        messages.success(request, f"Proposed for {', '.join(x.part.kpn for x in links)}.")
        return redirect("mpn_detail", pk=pk)
    uses = with_comments(item.uses.all())
    uses = uses.select_related(
        "part__current", "manufacturer_part__manufacturer", "proposed_by", "decided_by"
    )
    context = {
        "item": item,
        "status_form": status_form,
        "use_form": use_form,
        "uses": [(link, services.may_decide(user, link)) for link in uses],
        "offers": offers_for(user, item),
        "add_url": reverse("mpn_offer_new", args=[pk]),
        "prices": get_prices(user, item, fetch=task == "prices"),
        "State": State,
    }
    return render(request, "sources/mpn_detail.html", context)


@needs(Privilege.PART_VIEW)
def mpn_history_page(request, pk):
    item = get_object_or_404(ManufacturerPart.objects.select_related("manufacturer"), pk=pk)
    return history_page(request, mpn_history(item), item, reverse("mpn_detail", args=[pk]))


@needs(Privilege.PART_VIEW)
def part_history_page(request, kpn):
    part = get_object_or_404(Part, kpn=kpn)
    return history_page(request, part_history(part), part, reverse("part_detail", args=[kpn]))


@needs(Privilege.SOURCE_DRAFT)
def mpn_suggestions(request, kpn):
    """List items for the MPN field on the page of a KPN."""
    part = get_object_or_404(Part, kpn=kpn)
    items = services.suggest_mpns(part, request.GET.get("q", ""))
    return render(request, "sources/_suggestions.html", {"items": items})


@require_POST
@needs(Privilege.SOURCE_DRAFT)
def part_add_source(request, kpn):
    """Propose an MPN from the page of a KPN."""
    part = get_object_or_404(Part, kpn=kpn)
    if request.POST.get("item"):  # chosen from the suggestions
        try:
            found = ManufacturerPart.objects.filter(pk=request.POST["item"])
        except ValidationError as error:
            raise Http404 from error
    else:
        found = ManufacturerPart.objects.filter(key=match_key(request.POST.get("mpn", "")))
        exact = found.filter(mpn=request.POST.get("mpn", "").strip())
        found = exact if exact.count() == 1 else found
    if found.count() != 1:
        text = (
            "Several MPNs match. Open the right one and add the part number there."
            if found
            else "This MPN does not exist yet. Create it on the MPN page first."
        )
        messages.error(request, text)
        return redirect("part_detail", kpn=kpn)
    try:
        link = services.propose_source(
            request.user,
            part,
            found[0],
            restriction=request.POST.get("restriction", ""),
            reason=request.POST.get("reason", ""),
        )
        messages.success(request, f"{link.manufacturer_part} was proposed.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("part_detail", kpn=kpn)


@require_POST
@needs(Privilege.SOURCE_APPROVE)
def source_action(request, pk, action):
    link = get_object_or_404(ApprovedSource.objects.select_related("part"), pk=pk)
    actions = {
        "approve": (services.approve_source, "approved"),
        "reject": (services.reject_source, "rejected"),
        "remove": (services.remove_source, "removed"),
    }
    if action not in actions:
        raise Http404
    run, result = actions[action]
    try:
        link = run(request.user, link, note=request.POST.get("note", ""))
        messages.success(request, f"{link} was {result}.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    back = {
        "review": ("review", ["mpn", link.pk]),
        "part": ("part_detail", [link.part.kpn]),
        "mpn": ("mpn_detail", [link.manufacturer_part_id]),
    }
    name, target = back.get(request.POST.get("back"), ("sourcing", []))
    return redirect(name, *target)


@needs(Privilege.PART_VIEW)
def sourcing(request):
    waiting = with_comments(ApprovedSource.objects.filter(state=State.PROPOSED))
    waiting = waiting.select_related(
        "part__current", "manufacturer_part__manufacturer", "proposed_by"
    )
    context = {
        "waiting": [(link, services.may_decide(request.user, link)) for link in waiting],
        "risks": Paginator(services.parts_at_risk(), 50).get_page(request.GET.get("page")),
        "due": services.check_due(ManufacturerPart.objects.all()).count(),
    }
    return render(request, "sources/sourcing.html", context)


@needs(Privilege.PART_VIEW)
def manufacturer_list(request):
    items = (
        Manufacturer.objects.prefetch_related("names")
        .annotate(size=Count("parts"))
        .order_by("name")
    )
    page = Paginator(items, 50).get_page(request.GET.get("page"))
    return render(request, "sources/manufacturer_list.html", {"page": page})


@needs(Privilege.SOURCE_DRAFT)
def manufacturer_edit(request, pk):
    item = get_object_or_404(Manufacturer, pk=pk)
    form = ManufacturerForm(request.POST or None, initial={"name": item.name})
    if fill(request, form, lambda data: services.update_manufacturer(request.user, item, **data)):
        messages.success(request, "The manufacturer was saved.")
        return redirect("manufacturer_list")
    return render(request, "sources/manufacturer_edit.html", {"form": form, "item": item})
