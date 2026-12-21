from django import forms

from parts.models import Category, NumberReservation, PartRevision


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
    class Meta:
        model = PartRevision
        fields = ["description", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 5})}


class NewPartForm(ContentForm):
    category = forms.ModelChoiceField(queryset=Category.objects.filter(active=True))
    field_order = ["category", "description", "notes"]


class ExistingPartForm(ContentForm):
    kpn = forms.CharField(label="Part number", max_length=20, help_text="For example 1102-001.")
    field_order = ["kpn", "description", "notes"]
