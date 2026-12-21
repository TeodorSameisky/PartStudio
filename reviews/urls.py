from django.urls import path

from reviews import views

urlpatterns = [
    path("reviews/", views.review_list, name="review_list"),
    path("reviews/remove/<uuid:pk>/", views.reviewer_remove, name="reviewer_remove"),
    path("reviews/<str:kind>/<uuid:pk>/", views.review, name="review"),
    path("reviews/<str:kind>/<uuid:pk>/assign/", views.review_assign, name="review_assign"),
    path("reviews/<str:kind>/<uuid:pk>/comment/", views.review_comment, name="review_comment"),
]
