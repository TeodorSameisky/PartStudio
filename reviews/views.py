from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import User
from parts.models import PartRevision
from parts.parameters import rows
from parts.views import read_version
from products.avl import count_problems, with_approved_mpns
from products.models import PcbRevision
from reviews import services
from reviews.compare import compare_part, compare_pcb
from reviews.models import Reviewer
from sources.models import ApprovedSource, ManufacturerPart
from sources.services import decided_with, mpns_of


def _find(request, kind, pk):
    if kind not in services.KINDS:
        raise Http404
    found = services.KINDS[kind]
    if found.view not in request.user.privileges:
        raise PermissionDenied
    return get_object_or_404(found.model, pk=pk)


def place(subject):
    """The review page. An MPN that is new in a part is reviewed with that part."""
    if isinstance(subject, ApprovedSource):
        subject = decided_with(subject) or subject
    return reverse("review", args=[services.kind_of(subject).slug, subject.pk])


def home(subject):
    """The page of the item itself."""
    if isinstance(subject, PcbRevision):
        return reverse("pcb_revision", args=[subject.pk])
    if isinstance(subject, ManufacturerPart):
        return reverse("mpn_detail", args=[subject.pk])
    return reverse("part_detail", args=[subject.part.kpn])


def chosen_person(request):
    """The person from the "Send to" field, or None for everyone who can approve."""
    try:
        return User.objects.filter(pk=request.POST.get("to") or None).first()
    except ValidationError as error:
        raise Http404 from error


def review_list(request):
    user = request.user
    waiting, others = services.waiting_for(user), services.waiting_for_others(user)
    own = services.own_work(user)
    moves = services.last_moves([*waiting, *others, *own])

    def listed(items):
        return [
            {"subject": item, "url": place(item), "move": moves.get(str(item.pk))} for item in items
        ]

    context = {"waiting": listed(waiting), "others": listed(others), "own": listed(own)}
    return render(request, "reviews/review_list.html", context)


def review(request, kind, pk):
    """The changes, the conversation, and one text box to answer."""
    subject = _find(request, kind, pk)
    url = place(subject)
    if url != request.path:
        return redirect(url)
    text = ""
    if request.method == "POST":
        text = request.POST.get("text", "")
        try:
            result = _answer(request, subject, text)
        except ValidationError as error:
            messages.error(request, error.messages[0])
            subject = _find(request, kind, pk)
        else:
            if result:
                messages.success(request, result)
            return redirect(url)
    panel = services.panel(request.user, subject)
    context = {"subject": subject, "review": panel, "home": home(subject), "text": text}
    return render(request, "reviews/review.html", context | _changes(subject))


def _answer(request, subject, text):
    user, version = request.user, read_version(request)
    answer = request.POST.get("answer", "")
    if answer == "send":
        services.send(user, subject, version, to=chosen_person(request), text=text)
        return f"{subject} was sent for approval."
    if answer == "approve":
        services.approve(user, subject, version, text=text)
        return f"{subject} was {'released' if isinstance(subject, PcbRevision) else 'approved'}."
    if answer == "return":
        services.send_back(user, subject, version, text=text)
        return f"{subject} was {'rejected' if isinstance(subject, ApprovedSource) else 'returned'}."
    if answer == "comment":
        services.comment(user, subject, text)
        return ""
    raise Http404


def _changes(subject):
    """What the reviewer has to look at."""
    if isinstance(subject, PcbRevision):
        # Afterwards it would show the problems of today, not those of the decision.
        lines = with_approved_mpns(subject.lines.all()) if services.is_open(subject) else []
        problems = count_problems(lines)
        return {"comparison": compare_pcb(subject), "pcb": subject, "problems": problems}
    if isinstance(subject, ManufacturerPart):
        return {"mpn": subject}
    if isinstance(subject, ApprovedSource):
        return {"link": subject, "mpns": _beside_approved(subject.part, [subject])}
    mpns = _beside_approved(subject.part, mpns_of(subject), others=subject.is_open)
    context = {
        "comparison": compare_part(subject),
        "revision": subject,
        "mpns": mpns,
        "kept": sum(not hasattr(link, "is_new") for link in mpns),
    }
    if not context["comparison"]:
        context["values"] = [(name, value) for name, value, _ in rows(subject)]
    return context


def _beside_approved(part, new, *, others=True):
    for link in new:
        link.is_new = True
    if not others:
        return new
    approved = part.sources.filter(state=ApprovedSource.State.APPROVED)
    approved = approved.exclude(pk__in=[link.pk for link in new])
    return [*new, *approved.select_related("manufacturer_part__manufacturer")]


@require_POST
def review_discard(request, kind, pk):
    subject, version = _find(request, kind, pk), read_version(request)
    kind = services.kind_of(subject)
    if kind.discard is None:
        raise Http404
    try:
        kind.discard(request.user, subject, version, note=request.POST.get("note", ""))
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect(place(subject))
    done = "withdrawn" if isinstance(subject, PartRevision) else "discarded"
    messages.success(request, f"{subject} was {done}.")
    if isinstance(subject, PcbRevision):
        return redirect("pcb_detail", pk=subject.pcb_id)
    return redirect(home(subject))


def _run(request, target, action, result):
    try:
        action()
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, result)
    return redirect(target)


@require_POST
def review_ask(request, kind, pk):
    subject, person = _find(request, kind, pk), chosen_person(request)
    if person is None:
        messages.error(request, "Choose a person.")
        return redirect(place(subject))
    return _run(
        request,
        place(subject),
        lambda: services.ask(request.user, subject, person),
        f"{person} was asked to look at this.",
    )


@require_POST
def reviewer_remove(request, pk):
    reviewer = get_object_or_404(Reviewer, pk=pk)
    return _run(
        request,
        place(reviewer.subject),
        lambda: services.unask(request.user, reviewer),
        f"{reviewer.user} is no longer asked.",
    )


@require_POST
def review_take_back(request, kind, pk):
    subject, version = _find(request, kind, pk), read_version(request)
    take_back = services.kind_of(subject).take_back
    is_use = isinstance(subject, ApprovedSource)
    return _run(
        request,
        home(subject) if is_use else place(subject),
        lambda: take_back(request.user, subject, version),
        "The proposal was withdrawn." if is_use else f"{subject} is a draft again.",
    )
