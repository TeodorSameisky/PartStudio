from decimal import Decimal

from django import forms

from files.pictures import ACCEPT
from products.models import Pcb, PcbFile, PcbRevision, Product


class _WithReason(forms.ModelForm):
    """Changing something that exists needs a reason."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance._state.adding:
            self.fields["reason"] = forms.CharField(label="Reason for the change", max_length=300)


class _WithPicture(_WithReason):
    picture = forms.FileField(
        required=False,
        help_text="JPEG, PNG or WebP, up to 10 MB.",
        widget=forms.FileInput(attrs={"accept": ACCEPT}),
    )
    remove_picture = forms.BooleanField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.picture_key:
            del self.fields["remove_picture"]


class ProductForm(_WithPicture):
    tags = forms.CharField(
        required=False,
        help_text="Separate them with commas, for example Servo X, HV, 20 A.",
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )

    class Meta:
        model = Product
        fields = ["name", "lifecycle", "description"]

    field_order = ["name", "lifecycle", "tags", "description", "picture", "remove_picture"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance._state.adding:
            self.fields["tags"].initial = ", ".join(tag.name for tag in self.instance.tags.all())

    def clean_tags(self):
        return self.cleaned_data["tags"].split(",")


class PcbForm(_WithPicture):
    class Meta:
        model = Pcb
        fields = ["name", "description", "repository_url"]
        field_classes = {"repository_url": forms.CharField}

    field_order = ["name", "description", "repository_url", "picture", "remove_picture"]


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
    """Choose a PCB for a product, or only change how many it has."""

    pcb = forms.ModelChoiceField(queryset=Pcb.objects.none(), label="PCB")
    quantity = forms.IntegerField(min_value=1, max_value=1000, initial=1)
    reason = forms.CharField(max_length=300, required=False)

    def __init__(self, *args, pcbs=None, **kwargs):
        super().__init__(*args, **kwargs)
        if pcbs is None:
            del self.fields["pcb"]
        else:
            self.fields["pcb"].queryset = pcbs


class PartUseForm(forms.Form):
    """How many of a part a product contains. Glue or tape can be a fraction."""

    quantity = forms.DecimalField(
        min_value=Decimal("0.0001"), max_digits=10, decimal_places=4, initial=1
    )
    reason = forms.CharField(max_length=300, required=False)
