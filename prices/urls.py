from django.urls import path

from prices import views

urlpatterns = [
    path("price-providers/", views.provider_list, name="provider_list"),
    path("price-providers/<slug:code>/", views.provider_edit, name="provider_edit"),
]
