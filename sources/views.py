from urllib.parse import urlencode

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
from costs.services import offers_for, price_lists
from parts.models import Part, PartRevision
from parts.views import fill, read_version, send_choices
from prices.services import forget, get_prices, turned_off
from products.models import Product
from products.parts_list import add_details, used_parts, without_mpn
from reviews import services as reviews
from reviews.services import KINDS, pending, with_comments
from reviews.views import chosen_person
from sources import services
from sources.forms import ManufacturerForm, MergeForm, MpnForm
from sources.history import mpn_history, part_history
from sources.models import ApprovedSource, Manufacturer, ManufacturerPart, Rohs, Status, match_key
from sources.names import looks_alike
from sources.search import find_mpns, waiting_mpns

State = ApprovedSource.State


@needs(Privilege.PART_VIEW)
def mpn_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    rohs = request.GET.get("rohs", "")
    made = request.GET.get("made", "")
    items = find_mpns(
        query=query,
        status=status if status in Status.values else "",
        rohs=rohs if rohs in Rohs.values else "",
        custom_made={"custom": True, "standard": False}.get(made),
        discarded=status == "discarded",
    ).annotate(used=Count("uses", filter=Q(uses__state=State.APPROVED)))
    if status == "due":
        items = services.check_due(items)
    elif status == "open":
        items = items.exclude(state=ManufacturerPart.State.APPROVED)
    context = {
        "rohs": rohs,
        "made": made,
        "rohs_choices": Rohs.choices,
        "page": Paginator(items, 50).get_page(request.GET.get("page")),
        "query": query,
        "status": status,
        "statuses": Status.choices,
    }
    return render(request, "sources/mpn_list.html", context)


def _mpn_data(request):
    """What was sent. The user can take a known manufacturer instead of the typed name."""
    if request.method != "POST":
        return None
    chosen = request.POST.get("confirm", "")
    if not chosen.startswith("use:"):
        return request.POST
    data = request.POST.copy()
    data["manufacturer"] = chosen.removeprefix("use:")
    return data


def _save_mpn(request, form, action):
    """Save, or return the doubts the user has to confirm."""
    doubts = []

    @transaction.atomic
    def save(data):
        check = {name: data.pop(name) for name in ("status", "last_buy_date", "source")}
        item = action({**data, "confirmed": request.POST.get("confirm") == "on"})
        if check["source"]:
            item = services.set_status(request.user, item, **check)
        if "send" in request.POST:
            item = reviews.send(request.user, item, item.version, to=chosen_person(request))
        return item

    def run(data):
        try:
            return save(dict(data))
        except services.NeedsConfirmation as error:
            doubts.append({"texts": error.messages, "similar": error.similar})
            return None

    return fill(request, form, run), doubts


@needs(Privilege.SOURCE_DRAFT)
def mpn_new(request):
    form = MpnForm(_mpn_data(request), initial={"mpn": request.GET.get("mpn", "")[:100]})
    item, doubts = _save_mpn(request, form, lambda data: services.create_mpn(request.user, **data))
    if item:
        result = "sent for approval" if "send" in request.POST else "saved as a draft"
        messages.success(request, f"{item} was {result}.")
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
    if item.state == ManufacturerPart.State.DISCARDED:
        messages.error(request, "This MPN was discarded. Restore it to change it.")
        return redirect("mpn_detail", pk=pk)
    is_draft = item.state == ManufacturerPart.State.DRAFT
    label = str(item)
    version = read_version(request) if request.method == "POST" else item.version
    form = MpnForm(
        _mpn_data(request), instance=item, initial={"manufacturer": item.manufacturer.name}
    )
    saved, doubts = _save_mpn(
        request, form, lambda data: services.update_mpn(request.user, item, version, **data)
    )
    if saved:
        sent = "send" in request.POST
        messages.success(request, "Sent for approval." if sent else "The MPN was saved.")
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
    uses = with_comments(item.uses.all())
    uses = uses.select_related(
        "part__current", "manufacturer_part__manufacturer", "proposed_by", "decided_by"
    )
    context = {
        "item": item,
        "uses": [(link, services.decided_with(link)) for link in uses],
        "pending": pending(item),
        "may_send": Privilege.SOURCE_DRAFT in user.privileges,
        "approved": item.state == ManufacturerPart.State.APPROVED,
        "offers": offers_for(user, item),
        "add_url": reverse("mpn_offer_new", args=[pk]),
        **_prices(user, item, "all" if request.POST.get("task") == "prices" else ""),
        "State": State,
    }
    return render(request, "sources/mpn_detail.html", context)


@require_POST
@needs(Privilege.SOURCE_DRAFT)
def mpn_restore(request, pk):
    item = get_object_or_404(ManufacturerPart, pk=pk)
    try:
        services.restore_mpn(request.user, item, read_version(request))
        messages.success(request, f"{item} is a draft again.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("mpn_detail", pk=pk)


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
    revisions = with_comments(part.revisions.select_related("decided_by"))
    return history_page(
        request,
        part_history(part),
        part,
        reverse("part_detail", args=[kpn]),
        template="parts/part_history.html",
        part=part,
        revisions=revisions,
        State=PartRevision.State,
    )


@needs(Privilege.SOURCE_DRAFT)
def mpn_suggestions(request, kpn):
    """List items for the MPN field on the page of a KPN."""
    part = get_object_or_404(Part, kpn=kpn)
    query = request.GET.get("q", "").strip()
    items = services.suggest_mpns(part, query)
    known = None
    if key := match_key(query):
        known = ManufacturerPart.objects.filter(key=key).select_related("manufacturer").first()
    context = {"items": items, "query": query, "known": known, "may_create": bool(key)}
    return render(request, "sources/_suggestions.html", context)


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
    if not found:
        mpn = request.POST.get("mpn", "").strip()
        messages.error(request, f"{mpn} does not exist yet. Create it here, then add it to {kpn}.")
        return redirect(f"{reverse('mpn_new')}?{urlencode({'mpn': mpn})}")
    if found.count() != 1:
        messages.error(request, "Several MPNs match. Choose the right one from the suggestions.")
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
def sustaining(request):
    """What needs attention to keep the parts available and their prices up to date."""
    lists = price_lists(request.user)
    risks = Paginator(services.parts_at_risk(), 50).get_page(request.GET.get("page"))
    missing = None
    if Privilege.PRODUCT_VIEW in request.user.privileges:
        found = used_parts(Product.objects.all())
        used = {row.pk: row for row in found.rows}
        for part in risks:
            part.used = used.get(part.pk)
        missing = Paginator(without_mpn(found), 50).get_page(request.GET.get("missing"))
        add_details(missing)
        waiting = waiting_mpns([row.pk for row in missing])
        for row in missing:
            row.waiting = waiting[row.pk]
    context = {
        "missing": missing,
        "lists": None if lists is None else Paginator(lists, 20).get_page(request.GET.get("lists")),
        "risks": risks,
        "due": services.check_due(ManufacturerPart.objects.all()).count(),
    }
    return render(request, "sources/sustaining.html", context)


@needs(Privilege.PART_VIEW)
def manufacturer_list(request):
    items = (
        Manufacturer.objects.prefetch_related("names")
        .annotate(size=Count("parts"))
        .order_by("name")
    )
    page = Paginator(items, 50).get_page(request.GET.get("page"))
    names = [(maker, name.name) for maker in items for name in maker.names.all()]
    for item in page:
        item.similar = sorted(
            {
                maker.name
                for maker, name in names
                if maker != item and any(looks_alike(name, own.name) for own in item.names.all())
            }
        )
    return render(request, "sources/manufacturer_list.html", {"page": page})


@needs(Privilege.SOURCE_DRAFT)
def manufacturer_edit(request, pk):
    item = get_object_or_404(Manufacturer, pk=pk)
    similar = services.similar_manufacturers(item.name, besides=item)
    merging = request.method == "POST" and request.POST.get("task") == "merge"
    form = ManufacturerForm(
        request.POST if request.method == "POST" and not merging else None,
        initial={"name": item.name},
    )
    merge_form = MergeForm(
        request.POST if merging else None, manufacturer=item, similar=similar, prefix="merge"
    )

    def save(data):
        remove = item.names.filter(name=request.POST.get("remove", "")).first()
        return services.update_manufacturer(request.user, item, remove=remove and remove.pk, **data)

    def merge(data):
        return services.merge_manufacturers(
            request.user, item, data["other"], reason=data["reason"]
        )

    if fill(request, *((merge_form, merge) if merging else (form, save))):
        forget(item)
        text = "The manufacturers were merged." if merging else "The manufacturer was saved."
        messages.success(request, text)
        if merging or "remove" in request.POST:
            return redirect("manufacturer_edit", pk=pk)
        return redirect("manufacturer_list")
    context = {
        "form": form,
        "merge_form": merge_form,
        "item": item,
        "similar": similar,
        "others": Manufacturer.objects.exclude(pk=pk).exists(),
    }
    return render(request, "sources/manufacturer_edit.html", context)


@require_POST
@needs(Privilege.SOURCE_DRAFT)
def manufacturer_same(request, pk):
    """A distributor's name for the manufacturer of this MPN becomes a known spelling."""
    item = get_object_or_404(ManufacturerPart.objects.select_related("manufacturer"), pk=pk)
    maker, name = item.manufacturer, request.POST.get("name", "")
    try:
        services.update_manufacturer(
            request.user,
            maker,
            name=maker.name,
            other_name=name,
            reason=f"Name used by a distributor for {item.mpn}",
        )
        forget(maker)
        messages.success(request, f"“{name}” now means {maker}.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("mpn_detail", pk=pk)
