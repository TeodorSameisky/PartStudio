from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.privileges import Privilege
from accounts.views import needs
from connections import services
from connections.models import Connection


def _with_labels(connections):
    names = {privilege.value: privilege.label for privilege in services.POSSIBLE}
    for connection in connections:
        granted = connection.granted.all()
        connection.may = [names[p.privilege] for p in granted if p.privilege in names]
    return connections


def mine(request):
    connections = request.user.connections.prefetch_related("granted")
    context = {
        "connections": _with_labels(connections),
        "address": settings.MCP_URL,
        "possible": services.grantable(request.user),
        "days": settings.MCP_SIGN_IN_DAYS,
    }
    return render(request, "connections/mine.html", context)


def edit(request, pk):
    connection = get_object_or_404(Connection, pk=pk, user=request.user)
    chosen = list(connection.granted.values_list("privilege", flat=True))
    if request.method == "POST":
        chosen = request.POST.getlist("privileges")
        try:
            services.connect(request.user, connection.application, connection.name, chosen)
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, "The connection was changed. This applies immediately.")
            return redirect("connections")
    context = {
        "connection": connection,
        "choices": services.grantable(request.user),
        "chosen": chosen,
    }
    return render(request, "connections/edit.html", context)


@require_POST
def disconnect(request, pk):
    connection = get_object_or_404(Connection, pk=pk)
    own = connection.user_id == request.user.pk
    if not own and Privilege.USER_MANAGE not in request.user.privileges:
        raise Http404
    services.disconnect(request.user, connection)
    messages.success(request, f"{connection.name} was disconnected.")
    return redirect("connections" if own and "all" not in request.POST else "connection_admin")


@needs(Privilege.USER_MANAGE)
def administration(request):
    if request.method == "POST":
        services.set_allowed(request.user, request.POST.getlist("privileges"))
        messages.success(request, "Saved. This applies to every connection immediately.")
        return redirect("connection_admin")
    connections = Connection.objects.select_related("user").prefetch_related("granted")
    context = {
        "connections": _with_labels(connections.order_by("user__username", "name")),
        "choices": services.POSSIBLE,
        "chosen": services.allowed(),
    }
    return render(request, "connections/administration.html", context)
