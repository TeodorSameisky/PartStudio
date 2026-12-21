from django.urls import path

from parts import views

urlpatterns = [
    path("parts/", views.part_list, name="part_list"),
    path("parts/new/", views.part_new, name="part_new"),
    path("parts/existing/", views.part_existing, name="part_existing"),
    path("parts/<str:kpn>/", views.part_detail, name="part_detail"),
    path("parts/<str:kpn>/revise/", views.revision_start, name="revision_start"),
    path("revisions/<uuid:pk>/edit/", views.draft_edit, name="draft_edit"),
    path("revisions/<uuid:pk>/<str:action>/", views.revision_action, name="revision_action"),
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
