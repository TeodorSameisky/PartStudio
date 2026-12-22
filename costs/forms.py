from django import forms

from costs.models import Purchase, Quote

DATE = {"attrs": {"type": "date"}, "format": "%Y-%m-%d"}


class QuoteForm(forms.ModelForm):
    per = forms.IntegerField(
        label="Prices are for (pieces)",
        min_value=1,
        max_value=1_000_000,
        initial=1,
        help_text="For example 1000 if the offer states prices per thousand.",
    )

    class Meta:
        model = Quote
        fields = ["kind", "supplier", "reference", "quoted_on", "valid_until", "currency"]
        widgets = {
            "supplier": forms.TextInput(attrs={"list": "suppliers"}),
            "quoted_on": forms.DateInput(**DATE),
            "valid_until": forms.DateInput(**DATE),
        }
        help_texts = {
            "supplier": "A newer offer from the same supplier replaces the earlier one.",
            "valid_until": "Optional.",
        }


class OfferForm(QuoteForm):
    prices = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4, "placeholder": "1: 0.09\n100: 0.012"}),
        help_text="One line per quantity: at least this many pieces, a colon, and the price.",
    )
    field_order = [*QuoteForm.Meta.fields, "per", "prices"]


class PriceListForm(QuoteForm):
    comma = forms.TypedChoiceField(
        label="Decimal separator in the file",
        choices=[("comma", "Comma, for example 0,012"), ("point", "Point, for example 0.012")],
        coerce=lambda value: value == "comma",
        initial="point",
    )
    upload = forms.FileField(
        label="CSV file",
        help_text="Needs a Price column and an MPN or KPN column. Manufacturer, Quantity, "
        "Per and Currency are optional.",
    )
    field_order = [*QuoteForm.Meta.fields, "per", "comma", "upload"]


class PurchaseForm(forms.ModelForm):
    class Meta:
        model = Purchase
        fields = ["supplier", "reference", "ordered_on", "quantity", "price", "currency"]
        widgets = {
            "supplier": forms.TextInput(attrs={"list": "suppliers"}),
            "ordered_on": forms.DateInput(**DATE),
        }


class RateForm(forms.Form):
    rate = forms.DecimalField(min_value=0.000001, max_digits=14, decimal_places=6)
