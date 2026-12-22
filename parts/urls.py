from django.urls import path

from parts import views

urlpatterns = [
    path("parts/", views.part_list, name="part_list"),
    path("parts/new/", views.part_new, name="part_new"),
    path("parts/<str:kpn>/", views.part_detail, name="part_detail"),
    path("parts/<str:kpn>/edit/", views.part_edit, name="part_edit"),
    path("parts/<str:kpn>/use/", views.part_use, name="part_use"),
    path(
        "parts/<str:kpn>/replacements/",
        views.replacement_suggestions,
        name="replacement_suggestions",
    ),
    path("categories/", views.category_list, name="category_list"),
    path("categories/new/", views.category_new, name="category_new"),
    path("categories/<str:code>/", views.category_detail, name="category_detail"),
    path("categories/<str:code>/parameters/new/", views.parameter_new, name="parameter_new"),
    path("parameters/<uuid:pk>/", views.parameter_edit, name="parameter_edit"),
    path("parameters/<uuid:pk>/delete/", views.parameter_delete, name="parameter_delete"),
    path(
        "reservations/<uuid:pk>/<str:action>/",
        views.reservation_action,
        name="reservation_action",
    ),
]
