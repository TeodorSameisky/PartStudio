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
from audit.history import history_page
from costs.services import offers_for
from parts.models import Part
from parts.views import fill, read_version, send_choices
from prices.services import get_prices, turned_off
from reviews import services as reviews
from reviews.services import KINDS, pending, with_comments
from reviews.views import chosen_person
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
    elif status == "open":
        items = items.exclude(state=ManufacturerPart.State.APPROVED)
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

    @transaction.atomic
    def save(data):
        item = action({**data, "confirmed": "confirm" in request.POST})
        if "send" in request.POST:
            item = reviews.send(request.user, item, item.version, to=chosen_person(request))
        return item

    def run(data):
        try:
            return save(data)
        except services.NeedsConfirmation as error:
            doubts.extend(error.messages)
            return None

    return fill(request, form, run), doubts


@needs(Privilege.SOURCE_DRAFT)
def mpn_new(request):
    form = MpnForm(request.POST or None)
    item, doubts = _save_mpn(request, form, lambda data: services.create_mpn(request.user, **data))
    if item:
        result = "sent for approval" if "send" in request.POST else "saved as a draft"
        messages.success(request, f"{item} was {result}. Record its status next.")
        return redirect("mpn_detail", pk=item.pk)
    context = {
        "form": form,
        "doubts": doubts,
        "manufacturers": Manufacturer.objects.all(),
        "is_draft": True,
        **send_choices(request.user, KINDS["mpn"]),
    }
    return render(request, "sources/mpn_form.html", context)


@needs(Privilege.SOURCE_DRAFT)
def mpn_edit(request, pk):
    item = get_object_or_404(ManufacturerPart.objects.select_related("manufacturer"), pk=pk)
    if item.state == ManufacturerPart.State.WAITING:
        messages.error(request, "This MPN is waiting for approval. Take it back to change it.")
        return redirect("mpn_detail", pk=pk)
    is_draft = item.state == ManufacturerPart.State.DRAFT
    label = str(item)
    version = read_version(request) if request.method == "POST" else item.version
    form = MpnForm(
        request.POST or None, instance=item, initial={"manufacturer": item.manufacturer.name}
    )
    saved, doubts = _save_mpn(
        request, form, lambda data: services.update_mpn(request.user, item, version, **data)
    )
    if saved:
        sent = "send" in request.POST
        messages.success(request, "Sent for approval." if sent else "The details were saved.")
        return redirect("mpn_detail", pk=pk)
    context = {
        "form": form,
        "doubts": doubts,
        "label": label,
        "pk": pk,
        "version": version,
        "manufacturers": Manufacturer.objects.all(),
        "is_draft": is_draft,
        "returned": reviews.returned(item),
        **(send_choices(request.user, KINDS["mpn"], item) if is_draft else {}),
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
        "uses": [(link, services.decided_with(link)) for link in uses],
        "pending": pending(item),
        "may_send": Privilege.SOURCE_DRAFT in user.privileges,
        "approved": item.state == ManufacturerPart.State.APPROVED,
        "offers": offers_for(user, item),
        "add_url": reverse("mpn_offer_new", args=[pk]),
        **_prices(user, item, "all" if task == "prices" else ""),
        "State": State,
    }
    return render(request, "sources/mpn_detail.html", context)


def _prices(user, item, ask):
    prices = get_prices(user, item, ask=ask)
    # The page shows at once and gets the prices it does not have afterwards.
    missing = not ask and any(answer.fetched_at is None for answer in prices)
    return {"item": item, "prices": prices, "missing": missing, "turned_off": turned_off(user)}


@needs(Privilege.PART_VIEW)
def mpn_prices(request, pk):
    """The price section of the MPN page. Asks the providers whose prices are not kept."""
    item = get_object_or_404(ManufacturerPart.objects.select_related("manufacturer"), pk=pk)
    return render(request, "sources/_prices.html", _prices(request.user, item, "missing"))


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
            else "This MPN does not exist yet. Create it on the MPNs page first."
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
        revision = services.decided_with(link)
        how = (
            f"is approved together with revision {revision.revision}"
            if revision
            else "waits for approval"
        )
        messages.success(request, f"{link.manufacturer_part} was added and {how}.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("part_detail", kpn=kpn)


@require_POST
@needs(Privilege.PART_VIEW)
def source_remove(request, pk):
    """Withdraw a proposal or stop using an MPN. The service checks who may do it."""
    link = get_object_or_404(ApprovedSource.objects.select_related("part"), pk=pk)
    proposed = link.state == State.PROPOSED
    run = services.withdraw_source if proposed else services.remove_source
    try:
        run(request.user, link, note=request.POST.get("note", ""))
        messages.success(request, f"{link} was {'withdrawn' if proposed else 'removed'}.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    if request.POST.get("back") == "mpn":
        return redirect("mpn_detail", pk=link.manufacturer_part_id)
    return redirect("part_detail", kpn=link.part.kpn)


@needs(Privilege.PART_VIEW)
def sourcing(request):
    context = {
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
