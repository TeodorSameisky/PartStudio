import re

from django import forms

from sources.models import Manufacturer, ManufacturerPart, StatusRecord


class MpnForm(forms.ModelForm):
    manufacturer = forms.CharField(
        max_length=150, widget=forms.TextInput(attrs={"list": "manufacturers"})
    )
    datasheet_url = forms.URLField(
        label="Datasheet link", max_length=500, required=False, assume_scheme="https"
    )
    field_order = ["manufacturer", "mpn", "description", "datasheet_url", "rohs", "notes"]

    class Meta:
        model = ManufacturerPart
        fields = ["mpn", "description", "datasheet_url", "rohs", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance._state.adding:
            self.fields["reason"] = forms.CharField(label="Reason for the change", max_length=300)

    def validate_unique(self):
        pass  # the service checks this, with a clearer message


class StatusForm(forms.ModelForm):
    class Meta:
        model = StatusRecord
        fields = ["status", "last_buy_date", "source"]
        labels = {"last_buy_date": "Last order date"}
        help_texts = {"last_buy_date": "Only for last time buy."}
        widgets = {"last_buy_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}


class UseForm(forms.Form):
    kpns = forms.CharField(
        label="Part numbers", help_text="One or more, for example 1102-001, 1102-002."
    )
    restriction = forms.CharField(
        max_length=300, required=False, help_text="Optional, for example: not for medical devices."
    )

    reason = forms.CharField(
        max_length=300, required=False, help_text="Optional. Why this MPN fits, for the approver."
    )

    def clean_kpns(self):
        return [kpn for kpn in re.split(r"[\s,;]+", self.cleaned_data["kpns"]) if kpn]


class ManufacturerForm(forms.Form):
    name = forms.CharField(max_length=150)
    other_name = forms.CharField(
        label="Add another spelling",
        max_length=150,
        required=False,
        help_text="For example an old company name. It then finds this manufacturer.",
    )
    reason = forms.CharField(label="Reason for the change", max_length=300)


class MergeForm(forms.Form):
    other = forms.ModelChoiceField(Manufacturer.objects.none(), label="Duplicate")
    reason = forms.CharField(max_length=300)

    def __init__(self, *args, manufacturer, similar, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["other"]
        field.queryset = Manufacturer.objects.exclude(pk=manufacturer.pk)
        alike = [(maker.pk, maker.name) for maker in similar]
        rest = [(m.pk, m.name) for m in field.queryset if m not in similar]
        groups = [("Similar names", alike), ("All others", rest)]
        field.choices = [("", "Choose"), *[group for group in groups if group[1]]]
