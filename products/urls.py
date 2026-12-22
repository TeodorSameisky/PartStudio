from django.urls import path, re_path

from products import views

urlpatterns = [
    path("search/", views.search, name="search"),
    path("search/suggestions/", views.search_suggestions, name="search_suggestions"),
    path("products/", views.product_list, name="product_list"),
    path("products/new/", views.product_new, name="product_new"),
    path("products/<uuid:pk>/", views.product_detail, name="product_detail"),
    path("products/<uuid:pk>/edit/", views.product_edit, name="product_edit"),
    path("products/<uuid:pk>/picture/<slug:key>/", views.product_picture, name="product_picture"),
    path(
        "products/<uuid:pk>/picture/<slug:key>/small/",
        views.product_picture,
        {"small": True},
        name="product_thumbnail",
    ),
    path("products/<uuid:pk>/history/", views.product_history_page, name="product_history"),
    path("products/<uuid:pk>/parts/", views.product_part_new, name="product_part_new"),
    path("products/<uuid:pk>/part-suggestions/", views.part_suggestions, name="part_suggestions"),
    re_path(
        r"^product-(?P<kind>pcbs|parts)/(?P<pk>[0-9a-f-]{36})/(?P<action>change|remove)/$",
        views.use_action,
        name="use_action",
    ),
    path("pcbs/", views.pcb_list, name="pcb_list"),
    path("pcbs/new/", views.pcb_new, name="pcb_new"),
    path("pcbs/<uuid:pk>/", views.pcb_detail, name="pcb_detail"),
    path("pcbs/<uuid:pk>/edit/", views.pcb_edit, name="pcb_edit"),
    path("pcbs/<uuid:pk>/picture/<slug:key>/", views.pcb_picture, name="pcb_picture"),
    path(
        "pcbs/<uuid:pk>/picture/<slug:key>/small/",
        views.pcb_picture,
        {"small": True},
        name="pcb_thumbnail",
    ),
    path("pcbs/<uuid:pk>/history/", views.pcb_history_page, name="pcb_history"),
    path("pcbs/<uuid:pk>/revisions/new/", views.pcb_revision_new, name="pcb_revision_new"),
    path("pcb-revisions/<uuid:pk>/", views.pcb_revision, name="pcb_revision"),
    path("pcb-revisions/<uuid:pk>/edit/", views.pcb_revision_edit, name="pcb_revision_edit"),
    path("pcb-revisions/<uuid:pk>/bom/", views.bom_download, name="bom_download"),
    path("pcb-revisions/<uuid:pk>/bom-with-mpns/", views.bom_with_mpns, name="bom_with_mpns"),
    path("pcb-revisions/<uuid:pk>/health/", views.pcb_health, name="pcb_health"),
    path("products/<uuid:pk>/health/", views.product_health, name="product_health"),
    path("pcb-files/<uuid:pk>/", views.file_download, name="file_download"),
    path("pcb-files/<uuid:pk>/remove/", views.file_remove, name="file_remove"),
    path("parts/<str:kpn>/where-used/", views.where_used_page, name="where_used"),
]
