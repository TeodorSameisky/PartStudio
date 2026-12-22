from django.conf import settings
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
from costs import services
from costs.calculate import SOURCES, calculate, lines_of
from costs.forms import OfferForm, PriceListForm, PurchaseForm, RateForm
from costs.models import Currency, ExchangeRate, Purchase, Quote
from costs.paid import compare_purchases, last_purchases
from parts.models import Part
from parts.views import fill
from products.models import PcbRevision, Product
from products.usage import built_with
from products.views import send_file
from sources.models import ManufacturerPart

USUAL_UNITS = (10, 100, 1000, 10_000)
MOST_UNITS = 1_000_000


def _suppliers():
    offers = Quote.objects.order_by().values_list("supplier")
    names = offers.union(Purchase.objects.order_by().values_list("supplier"))
    return sorted(name for (name,) in names)


@needs(Privilege.COST_VIEW)
def quote_list(request):
    query = request.GET.get("q", "").strip()
    quotes = Quote.objects.filter(removed_at=None).select_related("created_by")
    if query:
        quotes = quotes.filter(Q(supplier__icontains=query) | Q(reference__icontains=query))
    quotes = quotes.annotate(
        mpns=Count("prices__manufacturer_part", distinct=True),
        kpns=Count("prices__part", distinct=True),
    ).order_by("-quoted_on", "-created_at")
    page = Paginator(quotes, 50).get_page(request.GET.get("page"))
    return render(request, "costs/quote_list.html", {"page": page, "query": query})


@needs(Privilege.COST_VIEW)
def quote_detail(request, pk):
    quote = get_object_or_404(Quote.objects.select_related("created_by"), pk=pk, removed_at=None)
    prices = quote.prices.select_related("part", "manufacturer_part__manufacturer")
    prices = prices.order_by("part__kpn", "manufacturer_part__mpn", "quantity")
    page = Paginator(prices, 100).get_page(request.GET.get("page"))
    return render(request, "costs/quote_detail.html", {"quote": quote, "page": page})


@needs(Privilege.COST_VIEW)
def quote_file(request, pk):
    quotes = Quote.objects.select_related("file").filter(removed_at=None, file__isnull=False)
    quote = get_object_or_404(quotes, pk=pk)
    return send_file(quote.file, quote.file_name)


@require_POST
@needs(Privilege.COST_EDIT)
def quote_remove(request, pk):
    quote = get_object_or_404(Quote, pk=pk)
    try:
        services.remove_quote(request.user, quote, reason=request.POST.get("reason", ""))
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("quote_detail", pk=pk)
    messages.success(request, f"{quote} was removed.")
    return redirect("quote_list")


@needs(Privilege.COST_EDIT)
def price_list_new(request):
    form = PriceListForm(
        request.POST or None, request.FILES or None, initial={"kind": Quote.Kind.EMS}
    )
    quote = fill(request, form, lambda data: services.import_price_list(request.user, **data))
    if quote:
        messages.success(request, "The price list was imported.")
        return redirect("quote_detail", pk=quote.pk)
    context = {
        "form": form,
        "title": "Import a price list",
        "button": "Import",
        "back": reverse("quote_list"),
        "suppliers": _suppliers(),
    }
    return render(request, "costs/quote_form.html", context)


def _offer_new(request, target, back, kind):
    form = OfferForm(request.POST or None, initial={"kind": kind})
    if fill(request, form, lambda data: services.add_offer(request.user, target, **data)):
        messages.success(request, "The offer was saved.")
        return redirect(back)
    context = {
        "form": form,
        "title": f"Add an offer for {target}",
        "button": "Save offer",
        "back": back,
        "suppliers": _suppliers(),
    }
    return render(request, "costs/quote_form.html", context)


@needs(Privilege.COST_EDIT)
def mpn_offer_new(request, pk):
    item = get_object_or_404(ManufacturerPart.objects.select_related("manufacturer"), pk=pk)
    return _offer_new(request, item, reverse("mpn_detail", args=[pk]), Quote.Kind.OFFER)


@needs(Privilege.COST_EDIT)
def part_offer_new(request, kpn):
    part = get_object_or_404(Part, kpn=kpn)
    return _offer_new(request, part, reverse("part_detail", args=[kpn]), Quote.Kind.EMS)


def _cost_page(request, subject, revisions, back, more, parts=()):
    text = request.GET.get("units", "100")
    units = int(text) if text.isdecimal() and len(text) <= 7 else 0
    wrong = not 1 <= units <= MOST_UNITS
    asked = [code for code in SOURCES if code in request.GET.getlist("source")]
    sources = asked or list(SOURCES)
    context = {
        "subject": subject,
        "revisions": revisions,
        "back": back,
        "units": text if wrong else units,
        "wrong": wrong,
        "most": MOST_UNITS,
        "sources": [(code, name, code in sources) for code, name in SOURCES.items()],
        "cost": calculate(
            lines_of(revisions, parts),
            100 if wrong else units,
            sources=sources,
            other_units=USUAL_UNITS,
        ),
    }
    context |= more(context["cost"])
    return render(request, "costs/cost.html", context)


@needs(Privilege.PRODUCT_VIEW)
@needs(Privilege.COST_VIEW)
def pcb_cost(request, pk):
    revision = get_object_or_404(PcbRevision.objects.select_related("pcb"), pk=pk)
    back = reverse("pcb_revision", args=[pk])

    def paid(cost):
        url = reverse("purchase_new", args=[pk]) if revision.is_released else ""
        return {"paid": compare_purchases(revision, cost), "purchase_url": url}

    return _cost_page(request, revision, [(revision, 1)], back, paid)


@needs(Privilege.PRODUCT_VIEW)
@needs(Privilege.COST_EDIT)
def purchase_new(request, pk):
    revision = get_object_or_404(PcbRevision.objects.select_related("pcb"), pk=pk)
    back = reverse("pcb_cost", args=[pk])
    form = PurchaseForm(request.POST or None)
    if fill(request, form, lambda data: services.add_purchase(request.user, revision, **data)):
        messages.success(request, "The purchase was saved.")
        return redirect(back)
    context = {
        "form": form,
        "title": f"Add a purchase of {revision}",
        "button": "Save purchase",
        "back": back,
        "suppliers": _suppliers(),
    }
    return render(request, "costs/quote_form.html", context)


@require_POST
@needs(Privilege.COST_EDIT)
def purchase_remove(request, pk):
    purchase = get_object_or_404(Purchase, pk=pk)
    try:
        reason = request.POST.get("reason", "")
        services.remove_purchase(request.user, purchase, reason=reason)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, "The purchase was removed.")
    return redirect("pcb_cost", pk=purchase.revision_id)


@needs(Privilege.PRODUCT_VIEW)
@needs(Privilege.COST_VIEW)
def product_cost(request, pk):
    product = get_object_or_404(Product, pk=pk)
    revisions = [(use.revision, use.quantity) for use in built_with(product.pcbs.all())]

    def paid(cost):
        boards, total = last_purchases(revisions)
        return {"boards": boards, "boards_total": total}

    back = reverse("product_detail", args=[pk])
    parts = product.parts.select_related("part")
    return _cost_page(request, product, revisions, back, paid, parts)


@needs(Privilege.PRICE_MANAGE)
def rates(request):
    base = settings.COST_CURRENCY
    others = [code for code in Currency.values if code != base]
    changed = request.POST.get("currency") if request.method == "POST" else None
    if request.method == "POST" and changed not in others:
        raise Http404
    known = ExchangeRate.objects.in_bulk()
    rows = []
    for code in others:
        rate = known.get(code)
        initial = {"rate": rate.rate.normalize() if rate else None}
        data = request.POST if code == changed else None
        form = RateForm(data, initial=initial, auto_id=f"{code}_%s")
        if data and fill(
            request, form, lambda data, code=code: services.set_rate(request.user, code, **data)
        ):
            messages.success(request, f"The rate for {code} was saved.")
            return redirect("rates")
        rows.append((code, rate, form))
    return render(request, "costs/rates.html", {"rows": rows, "base": base})
