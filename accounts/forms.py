from django import forms

from accounts.models import GroupMapping, Role
from accounts.privileges import Privilege


class RoleForm(forms.ModelForm):
    privileges = forms.MultipleChoiceField(choices=Privilege.choices, required=False)

    class Meta:
        model = Role
        fields = ["name", "description"]


class UserForm(forms.Form):
    active = forms.BooleanField(required=False)
    roles = forms.ModelMultipleChoiceField(
        queryset=Role.objects.all(), required=False, widget=forms.CheckboxSelectMultiple
    )


class GroupMappingForm(forms.ModelForm):
    class Meta:
        model = GroupMapping
        fields = ["group", "role"]


class AvatarForm(forms.Form):
    """Without a script the position is missing, and the middle is used."""

    picture = forms.FileField(error_messages={"required": "Choose a picture first."})
    x = forms.FloatField(min_value=0, max_value=1, required=False)
    y = forms.FloatField(min_value=0, max_value=1, required=False)
    zoom = forms.FloatField(min_value=1, max_value=4, required=False)

    def position(self):
        x, y, zoom = (self.cleaned_data[name] for name in ("x", "y", "zoom"))
        return {"center": (0.5 if x is None else x, 0.5 if y is None else y), "zoom": zoom or 1}
