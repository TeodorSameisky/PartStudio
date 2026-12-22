from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from accounts.privileges import Privilege
from accounts.views import needs
from parts.views import fill
from prices.models import Provider
from prices.providers import CONNECTIONS, INFO
from prices.services import check, configure


class ProviderForm(forms.ModelForm):
    class Meta:
        model = Provider
        fields = ["cache_hours", "enabled"]


@needs(Privilege.PRICE_MANAGE)
def provider_list(request):
    rows = []
    for provider in Provider.objects.all():
        info = INFO.get(provider.code)
        too_long = (
            info is not None and info.longest is not None and provider.cache_hours > info.longest
        )
        rows.append((provider, provider.code in CONNECTIONS, too_long))
    return render(request, "prices/provider_list.html", {"rows": rows})


@needs(Privilege.PRICE_MANAGE)
def provider_edit(request, code):
    provider = get_object_or_404(Provider, code=code)
    if request.POST.get("task") == "check" and code in CONNECTIONS:
        if error := check(request.user, provider):
            messages.error(request, error)
        else:
            off = "" if provider.enabled else " It is still turned off."
            messages.success(request, f"{provider} answers.{off}")
        return redirect("provider_edit", code)
    form = ProviderForm(request.POST or None, instance=provider)
    if fill(request, form, lambda data: configure(request.user, provider, **data)):
        messages.success(request, f"{provider} was saved.")
        return redirect("provider_list")
    context = {
        "form": form,
        "provider": provider,
        "connected": code in CONNECTIONS,
        "info": INFO.get(code),
    }
    return render(request, "prices/provider_edit.html", context)
