"""Shows people with their picture, or with their initials on a colour of their own."""

from django import template
from django.urls import reverse
from django.utils.html import format_html

register = template.Library()
TONES = 8  # .tone-0 to .tone-7 in the style sheet


def initials(name):
    words = name.split()
    letters = words[0][0] + words[-1][0] if len(words) > 1 else name.strip()[:2]
    return letters.upper()


@register.simple_tag
def avatar(user):
    """The picture alone. Screen readers skip it, so the name must be given beside it."""
    if user is None:
        return format_html('<span class="avatar" aria-hidden="true">{}</span>', "S")  # the system
    if user.avatar_key:
        return format_html(
            '<img class="avatar" src="{}" alt="" width="22" height="22">',
            reverse("avatar", args=[user.pk, user.avatar_key]),
        )
    return format_html(
        '<span class="avatar tone-{}" aria-hidden="true">{}</span>',
        user.pk.int % TONES,
        initials(str(user)),
    )


@register.simple_tag
def person(user, name=""):
    """The picture instead of the name, which appears on hover or tap and is read aloud."""
    return format_html(
        '<span class="person" role="img" aria-label="{0}" data-name="{0}" tabindex="-1">{1}</span>',
        name or user,
        avatar(user),
    )
