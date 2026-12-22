from django.urls import path

from sources import views

urlpatterns = [
    path("mpns/", views.mpn_list, name="mpn_list"),
    path("mpns/new/", views.mpn_new, name="mpn_new"),
    path("mpns/<uuid:pk>/", views.mpn_detail, name="mpn_detail"),
    path("mpns/<uuid:pk>/edit/", views.mpn_edit, name="mpn_edit"),
    path("mpns/<uuid:pk>/restore/", views.mpn_restore, name="mpn_restore"),
    path("mpns/<uuid:pk>/same-manufacturer/", views.manufacturer_same, name="manufacturer_same"),
    path("mpns/<uuid:pk>/prices/", views.mpn_prices, name="mpn_prices"),
    path("mpns/<uuid:pk>/history/", views.mpn_history_page, name="mpn_history"),
    path("parts/<str:kpn>/history/", views.part_history_page, name="part_history"),
    path("sustaining/", views.sustaining, name="sustaining"),
    path("mpn-uses/<uuid:pk>/remove/", views.source_remove, name="source_remove"),
    path("parts/<str:kpn>/mpns/", views.part_add_source, name="part_add_source"),
    path("parts/<str:kpn>/mpn-suggestions/", views.mpn_suggestions, name="mpn_suggestions"),
    path("manufacturers/", views.manufacturer_list, name="manufacturer_list"),
    path("manufacturers/<uuid:pk>/", views.manufacturer_edit, name="manufacturer_edit"),
]
