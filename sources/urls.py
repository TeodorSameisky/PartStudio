from django.urls import path

from sources import views

urlpatterns = [
    path("mpns/", views.mpn_list, name="mpn_list"),
    path("mpns/new/", views.mpn_new, name="mpn_new"),
    path("mpns/<uuid:pk>/", views.mpn_detail, name="mpn_detail"),
    path("mpns/<uuid:pk>/edit/", views.mpn_edit, name="mpn_edit"),
    path("sourcing/", views.sourcing, name="sourcing"),
    path("sourcing/<uuid:pk>/<str:action>/", views.source_action, name="source_action"),
    path("parts/<str:kpn>/mpns/", views.part_add_source, name="part_add_source"),
    path("manufacturers/", views.manufacturer_list, name="manufacturer_list"),
    path("manufacturers/<uuid:pk>/", views.manufacturer_edit, name="manufacturer_edit"),
]
