from django.urls import path

from reviews import views

urlpatterns = [
    path("reviews/", views.review_list, name="review_list"),
    path("reviews/remove/<uuid:pk>/", views.reviewer_remove, name="reviewer_remove"),
    path("reviews/<str:kind>/<uuid:pk>/", views.review, name="review"),
    path("reviews/<str:kind>/<uuid:pk>/ask/", views.review_ask, name="review_ask"),
    path("reviews/<str:kind>/<uuid:pk>/discard/", views.review_discard, name="review_discard"),
    path(
        "reviews/<str:kind>/<uuid:pk>/take-back/", views.review_take_back, name="review_take_back"
    ),
]
