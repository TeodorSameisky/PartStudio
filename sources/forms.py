from django import forms

from sources.models import Manufacturer, ManufacturerPart, Status


class MpnForm(forms.ModelForm):
    manufacturer = forms.CharField(
        max_length=150, widget=forms.TextInput(attrs={"list": "manufacturers"})
    )
    datasheet_url = forms.URLField(
        label="Datasheet link", max_length=500, required=False, assume_scheme="https"
    )
    status = forms.ChoiceField(choices=Status.choices, required=False)
    last_buy_date = forms.DateField(
        label="Last order date",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    source = forms.CharField(
        label="Source of the status",
        max_length=300,
        required=False,
        help_text="Where you checked it, for example the manufacturer's website.",
    )
    field_order = [
        *("manufacturer", "mpn", "description", "datasheet_url", "rohs", "custom_made"),
        *("status", "last_buy_date", "source", "notes"),
    ]

    class Meta:
        model = ManufacturerPart
        fields = ["mpn", "description", "custom_made", "datasheet_url", "rohs", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("status", self.instance.status)
        self.initial.setdefault("last_buy_date", self.instance.last_buy_date)
        if not self.instance._state.adding:
            self.fields["source"].help_text += " Also fill it in if the status is still the same."
            self.fields["reason"] = forms.CharField(
                label="Reason for the change",
                max_length=300,
                required=False,
                help_text="Not needed for the status.",
            )

    def clean(self):
        """A change of the status needs its source, any other change a reason."""
        data = super().clean()
        data["status"] = data.get("status") or self.initial["status"]
        if data["status"] != Status.LAST_BUY:
            data["last_buy_date"] = None
        elif not data.get("last_buy_date") and "last_buy_date" not in self.errors:
            self.add_error("last_buy_date", "Enter the last order date.")
        before = self.initial["status"], self.initial["last_buy_date"]
        changed = before != (data["status"], data.get("last_buy_date"))
        if changed and not data.get("source") and "source" not in self.errors:
            self.add_error("source", "Say where you checked the status.")
        details = set(self.changed_data) - {"status", "last_buy_date", "source", "reason"}
        if "reason" in self.fields and details and not data.get("reason"):
            self.add_error("reason", "Say why you change this.")
        return data

    def validate_unique(self):
        pass  # the service checks this, with a clearer message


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
