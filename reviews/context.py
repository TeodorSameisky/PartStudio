from django.utils.functional import SimpleLazyObject

from reviews.services import assigned_to


def reviews(request):
    """The number beside "Reviews" in the navigation."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {"reviews_due": SimpleLazyObject(lambda: assigned_to(user).count())}
