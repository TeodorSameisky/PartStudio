from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from accounts.privileges import Privilege
from accounts.views import needs
from parts.views import fill
from prices.models import Provider
from prices.providers import CONNECTIONS
from prices.services import configure


class ProviderForm(forms.ModelForm):
    class Meta:
        model = Provider
        fields = ["cache_hours", "enabled"]


@needs(Privilege.PRICE_MANAGE)
def provider_list(request):
    rows = [(provider, provider.code in CONNECTIONS) for provider in Provider.objects.all()]
    return render(request, "prices/provider_list.html", {"rows": rows})


@needs(Privilege.PRICE_MANAGE)
def provider_edit(request, code):
    provider = get_object_or_404(Provider, code=code)
    form = ProviderForm(request.POST or None, instance=provider)
    if fill(request, form, lambda data: configure(request.user, provider, **data)):
        messages.success(request, f"{provider} was saved.")
        return redirect("provider_list")
    context = {"form": form, "provider": provider, "connected": code in CONNECTIONS}
    return render(request, "prices/provider_edit.html", context)
