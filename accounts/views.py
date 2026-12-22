import logging
from functools import wraps

import requests
from allauth.socialaccount.providers.openid_connect import views as provider_views
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from accounts import avatars, services
from accounts.forms import AvatarForm, GroupMappingForm, RoleForm, UserForm
from accounts.models import GroupMapping, Role, User, UserAvatar, UserRole
from accounts.privileges import Privilege, by_area
from audit.present import present
from audit.search import AREAS, find_events, people
from files.pictures import respond

logger = logging.getLogger(__name__)


def needs(privilege):
    def decorate(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            services.require(request.user, privilege)
            return view(request, *args, **kwargs)

        return wrapper

    return decorate


@login_not_required
def oidc_login(request, provider_id):
    """Start the provider sign-in, with a readable page when the provider is down."""
    try:
        return provider_views.login(request, provider_id=provider_id)
    except requests.RequestException:
        logger.exception("The sign-in provider cannot be reached")
        return render(request, "socialaccount/authentication_error.html", status=503)


def home(request):
    """What waits for the user, or their account if they may see nothing yet."""
    may_work = {Privilege.PART_VIEW, Privilege.PRODUCT_VIEW} & set(request.user.privileges)
    return redirect("review_list" if may_work else "account")


def account(request):
    mine = [Privilege(code).label for code in Privilege.values if code in request.user.privileges]
    roles = Role.objects.filter(assignments__user=request.user).distinct()
    return render(request, "accounts/account.html", {"mine": mine, "roles": roles})


def avatar(request, pk, key):
    """Everyone who is signed in may see the pictures."""
    picture = get_object_or_404(UserAvatar, user=pk, user__avatar_key=key)
    return respond(picture.content)


@require_POST
def avatar_set(request):
    form = AvatarForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, " ".join(sum(form.errors.values(), [])))
        return redirect("account")
    try:
        avatars.set_avatar(request.user, form.cleaned_data["picture"], **form.position())
        messages.success(request, "Your picture was saved.")
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    return redirect("account")


@require_POST
def avatar_remove(request, pk):
    person = get_object_or_404(User, pk=pk)
    avatars.remove_avatar(request.user, person)
    messages.success(request, "The picture was removed.")
    return redirect("account") if person == request.user else redirect("user_edit", pk)


@needs(Privilege.USER_MANAGE)
def user_list(request):
    users = User.objects.prefetch_related("assignments__role").order_by("username")
    query = request.GET.get("q", "").strip()
    if query:
        users = users.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
        )
    page = Paginator(users, 50).get_page(request.GET.get("page"))
    return render(request, "accounts/user_list.html", {"page": page, "query": query})


@needs(Privilege.USER_MANAGE)
def user_edit(request, pk):
    person = get_object_or_404(User, pk=pk)
    manual = person.assignments.filter(source=UserRole.Source.MANUAL)
    form = UserForm(
        request.POST or None,
        initial={
            "active": person.is_active,
            "roles": list(manual.values_list("role_id", flat=True)),
        },
    )
    if request.method == "POST" and form.is_valid():
        try:
            services.update_user(request.user, person, **form.cleaned_data)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, f"{person} was updated.")
            return redirect("user_list")
    group_roles = Role.objects.filter(
        assignments__user=person, assignments__source=UserRole.Source.GROUP
    )
    context = {"person": person, "form": form, "group_roles": group_roles}
    return render(request, "accounts/user_edit.html", context)


@needs(Privilege.USER_MANAGE)
def role_list(request):
    roles = Role.objects.annotate(
        members=Count("assignments__user", distinct=True),
        size=Count("granted", distinct=True),
    ).order_by("name")
    return render(request, "accounts/role_list.html", {"roles": roles, "total": len(Privilege)})


@needs(Privilege.USER_MANAGE)
def role_edit(request, pk=None):
    role = get_object_or_404(Role, pk=pk) if pk else None
    chosen = list(role.granted.values_list("privilege", flat=True)) if role else []
    form = RoleForm(request.POST or None, instance=role, initial={"privileges": chosen})
    if request.method == "POST":
        chosen = request.POST.getlist("privileges")
        if form.is_valid():
            saved = services.save_role(request.user, role=role, **form.cleaned_data)
            messages.success(request, f"Role {saved} was saved.")
            return redirect("role_list")
    context = {"role": role, "form": form, "areas": by_area(), "chosen": chosen}
    return render(request, "accounts/role_edit.html", context)


@require_POST
@needs(Privilege.USER_MANAGE)
def role_delete(request, pk):
    role = get_object_or_404(Role, pk=pk)
    try:
        services.delete_role(request.user, role)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("role_edit", pk=pk)
    messages.success(request, f"Role {role} was deleted.")
    return redirect("role_list")


@needs(Privilege.USER_MANAGE)
def group_mappings(request):
    form = GroupMappingForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        services.add_group_mapping(request.user, **form.cleaned_data)
        messages.success(request, "The group mapping was added. It applies at the next sign-in.")
        return redirect("group_mappings")
    mappings = GroupMapping.objects.select_related("role")
    return render(request, "accounts/group_mappings.html", {"form": form, "mappings": mappings})


@require_POST
@needs(Privilege.USER_MANAGE)
def group_mapping_delete(request, pk):
    services.delete_group_mapping(request.user, get_object_or_404(GroupMapping, pk=pk))
    messages.success(
        request, "The mapping was removed. Members lose the role at their next sign-in."
    )
    return redirect("group_mappings")


@needs(Privilege.AUDIT_VIEW)
def audit_log(request):
    names = people()
    chosen = {
        "query": request.GET.get("q", "").strip(),
        "user": request.GET.get("user", ""),
        "area": request.GET.get("area", ""),
        "first": _day(request.GET.get("from", "")),
        "last": _day(request.GET.get("to", "")),
    }
    if chosen["user"] not in dict(names):
        chosen["user"] = ""
    if chosen["area"] not in AREAS:
        chosen["area"] = ""
    page = Paginator(find_events(**chosen), 50).get_page(request.GET.get("page"))
    context = {
        "page": page,
        "events": present(page, request.user),
        "chosen": chosen,
        "filtered": any(chosen.values()),
        "people": names,
        "areas": [(code, name) for code, (name, _) in AREAS.items()],
    }
    return render(request, "accounts/audit_log.html", context)


def _day(text):
    try:
        return parse_date(text)
    except ValueError:  # such as 2026-02-31
        return None
