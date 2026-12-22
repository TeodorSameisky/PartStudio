from django.db.models import Q

from products.models import Tag


def name_has(text):
    """Products with this text in the name, the description or a tag."""
    tagged = Tag.objects.filter(name__icontains=text).values("products")
    return Q(name__icontains=text) | Q(description__icontains=text) | Q(pk__in=tagged)
