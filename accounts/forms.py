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
