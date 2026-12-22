from django import forms

from files.pictures import ACCEPT
from products.models import Family, Pcb, PcbFile, PcbRevision, Product


class _WithReason(forms.ModelForm):
    """Changing something that exists needs a reason."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance._state.adding:
            self.fields["reason"] = forms.CharField(label="Reason for the change", max_length=300)


class FamilyForm(forms.ModelForm):
    class Meta:
        model = Family
        fields = ["name", "description"]


class ProductForm(_WithReason):
    tags = forms.CharField(
        required=False,
        help_text="Separate them with commas, for example HV, 20 A.",
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )

    picture = forms.FileField(
        required=False,
        help_text="JPEG, PNG or WebP, up to 10 MB.",
        widget=forms.FileInput(attrs={"accept": ACCEPT}),
    )
    remove_picture = forms.BooleanField(required=False)

    class Meta:
        model = Product
        fields = ["name", "family", "description"]

    field_order = ["name", "family", "tags", "description", "picture", "remove_picture"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.picture_key:
            del self.fields["remove_picture"]
        if not self.instance._state.adding:
            self.fields["tags"].initial = ", ".join(tag.name for tag in self.instance.tags.all())

    def clean_tags(self):
        return self.cleaned_data["tags"].split(",")


class PcbForm(_WithReason):
    class Meta:
        model = Pcb
        fields = ["name", "description", "repository_url"]
        field_classes = {"repository_url": forms.CharField}


class PcbRevisionForm(forms.ModelForm):
    class Meta:
        model = PcbRevision
        fields = ["name", "repository_ref", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 4})}


class BomForm(forms.Form):
    file = forms.FileField(
        label="CSV file",
        help_text="With a heading row: KPN, Quantity, References, and optionally Value and DNP.",
        widget=forms.FileInput(attrs={"accept": ".csv,.txt,.tsv"}),
    )


class FileForm(forms.Form):
    kind = forms.ChoiceField(choices=PcbFile.Kind.choices)
    upload = forms.FileField(label="File")


class UseForm(forms.Form):
    """Choose a PCB revision for a product."""

    revision = forms.ModelChoiceField(queryset=PcbRevision.objects.none(), label="PCB revision")
    quantity = forms.IntegerField(min_value=1, max_value=1000, initial=1)
    reason = forms.CharField(max_length=300, required=False)

    def __init__(self, *args, revisions, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["revision"].queryset = revisions
        self.fields["revision"].label_from_instance = lambda revision: (
            f"{revision}{' (draft)' if not revision.is_released else ''}"
        )
