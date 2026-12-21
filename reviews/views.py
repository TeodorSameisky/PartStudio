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
from products.models import PcbRevision
from reviews import services
from reviews.compare import compare_part
from reviews.models import Reviewer
from sources.models import ApprovedSource
from sources.services import may_decide


def _find(request, kind, pk):
    if kind not in services.KINDS:
        raise Http404
    found = services.KINDS[kind]
    if found.view not in request.user.privileges:
        raise PermissionDenied
    return get_object_or_404(found.model, pk=pk)


def place(subject):
    """Where the conversation about this is shown."""
    if isinstance(subject, PcbRevision):
        return reverse("pcb_revision", args=[subject.pk]) + "#review"
    if isinstance(subject, PartRevision) and subject.is_open:
        return reverse("part_detail", args=[subject.part.kpn]) + "#review"
    return reverse("review", args=[services.kind_of(subject).slug, subject.pk])


def _row(subject, reviewer=None):
    return {"subject": subject, "url": place(subject), "reviewer": reviewer}


def review_list(request):
    user = request.user
    due = services.assigned_to(user).select_related(
        "assigned_by",
        "part_revision__part",
        "source__part",
        "source__manufacturer_part__manufacturer",
        "pcb_revision__pcb",
    )
    context = {
        "due": [_row(item.subject, item) for item in due],
        "unassigned": [_row(item) for item in services.unassigned(user)],
        "started": [_row(item) for item in services.started_by(user)],
    }
    return render(request, "reviews/review_list.html", context)


def review(request, kind, pk):
    subject = _find(request, kind, pk)
    url = place(subject)
    if url != request.path:
        return redirect(url)
    context = {"subject": subject, "review": services.panel(request.user, subject)}
    if isinstance(subject, ApprovedSource):
        others = subject.part.sources.filter(state=ApprovedSource.State.APPROVED)
        others = others.select_related("manufacturer_part__manufacturer")
        context |= {
            "link": subject,
            "may_decide": may_decide(request.user, subject),
            "approved": [subject, *others] if others else [],
        }
    else:
        context["comparison"] = compare_part(subject)
        context["values"] = [("Description", subject.description, ""), *rows(subject)]
    return render(request, "reviews/review.html", context)


def _run(request, subject, action, result):
    try:
        action()
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        if result:
            messages.success(request, result)
    return redirect(place(subject))


@require_POST
def review_assign(request, kind, pk):
    subject = _find(request, kind, pk)
    try:
        person = User.objects.filter(pk=request.POST.get("user") or None).first()
    except ValidationError as error:
        raise Http404 from error
    if person is None:
        messages.error(request, "Choose a person.")
        return redirect(place(subject))
    return _run(
        request,
        subject,
        lambda: services.assign(request.user, subject, person),
        f"{person} was asked to review this.",
    )


@require_POST
def reviewer_remove(request, pk):
    reviewer = get_object_or_404(Reviewer, pk=pk)
    return _run(
        request,
        reviewer.subject,
        lambda: services.unassign(request.user, reviewer),
        f"{reviewer.user} is no longer asked to review this.",
    )


@require_POST
def review_comment(request, kind, pk):
    """Add a comment, or report the review as done with an optional comment."""
    subject, text = _find(request, kind, pk), request.POST.get("text", "")
    if "done" in request.POST:
        version = read_version(request)
        return _run(
            request,
            subject,
            lambda: services.finish(request.user, subject, version, text=text),
            "Your review is done.",
        )
    return _run(request, subject, lambda: services.comment(request.user, subject, text), "")
