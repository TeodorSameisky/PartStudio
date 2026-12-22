from django import forms

from parts.models import Category, NumberReservation, Parameter, PartRevision


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["code", "name", "description", "active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance._state.adding:
            del self.fields["code"]


class ReservationForm(forms.ModelForm):
    first = forms.IntegerField(min_value=1, label="First number")
    last = forms.IntegerField(min_value=1, label="Last number")

    class Meta:
        model = NumberReservation
        fields = ["first", "last", "reason"]


class ContentForm(forms.ModelForm):
    """The content of a revision, with a field for each parameter of the category.

    With an approved revision, each field knows the approved value.
    """

    class Meta:
        model = PartRevision
        fields = ["description", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, *args, category=None, approved=None, ask_reason=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.parameters = list(category.parameters.filter(active=True)) if category else []
        saved = {}
        if not self.instance._state.adding:
            saved = dict(self.instance.values.values_list("parameter", "text"))
        for parameter in self.parameters:
            field = self._field(parameter)
            field.initial = saved.get(parameter.pk, "")
            self.fields[parameter.field_name] = field
        self.order_fields(["description", *(p.field_name for p in self.parameters), "notes"])
        if approved:
            values = dict(approved.values.values_list("parameter", "text"))
            self.fields["description"].was = approved.description
            self.fields["notes"].was = approved.notes
            for parameter in self.parameters:
                self.fields[parameter.field_name].was = values.get(parameter.pk, "")
        if ask_reason:
            self.fields["change_reason"] = forms.CharField(
                label="Reason for the change", max_length=300
            )

    @property
    def parameter_fields(self):
        return [self[parameter.field_name] for parameter in self.parameters]

    @staticmethod
    def _field(parameter):
        options = {
            "label": f"{parameter.name} ({parameter.unit})" if parameter.unit else parameter.name,
            "required": False,
            "help_text": "Needed before approval." if parameter.required else "",
        }
        if parameter.kind == Parameter.Kind.CHOICE:
            choices = [("", "Not set"), *((choice, choice) for choice in parameter.choices)]
            return forms.ChoiceField(choices=choices, **options)
        return forms.CharField(max_length=200, **options)

    def clean(self):
        data = super().clean()
        # A field with an error is absent, and the form is not saved then.
        data["values"] = {
            p.pk: data.pop(p.field_name) for p in self.parameters if p.field_name in data
        }
        return data


class NewPartForm(ContentForm):
    """The content of a new part. With reserved ranges it can keep an existing number."""

    def __init__(self, *args, category, ranges=(), ask_number=False, **kwargs):
        super().__init__(*args, category=category, **kwargs)
        self.category = category
        if ask_number:
            reserved = f"Reserved: {', '.join(str(item) for item in ranges)}. " if ranges else ""
            rest = (
                "Leave it empty to get the next free number."
                if category.active
                else "This category only accepts parts that already have a number."
            )
            self.fields["kpn"] = forms.CharField(
                label="Existing number",
                max_length=20,
                required=not category.active,  # it only accepts parts that have a number
                help_text=reserved + rest,
            )

    def clean_kpn(self):
        kpn = self.cleaned_data["kpn"]
        if kpn and not kpn.startswith(f"{self.category.code}-"):
            raise forms.ValidationError(
                f"Numbers in this category start with {self.category.code}-."
            )
        return kpn


class ParameterForm(forms.Form):
    name = forms.CharField(max_length=60)
    kind = forms.ChoiceField(choices=Parameter.Kind.choices)
    unit = forms.CharField(
        max_length=10,
        required=False,
        help_text="For example Ω, F, V, W, % or mm. Values can be entered as 4k7 or 100n.",
        widget=forms.TextInput(attrs={"list": "units"}),
    )
    choices = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 6}), help_text="One per line."
    )
    position = forms.IntegerField(
        min_value=1, max_value=999, required=False, help_text="Lower numbers come first."
    )
    required = forms.BooleanField(required=False)
    active = forms.BooleanField(required=False, initial=True)

    def clean_choices(self):
        return self.cleaned_data["choices"].splitlines()
