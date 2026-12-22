from django.urls import path

from costs import views

urlpatterns = [
    path("offers/", views.quote_list, name="quote_list"),
    path("offers/import/", views.price_list_new, name="price_list_new"),
    path("offers/<uuid:pk>/", views.quote_detail, name="quote_detail"),
    path("offers/<uuid:pk>/file/", views.quote_file, name="quote_file"),
    path("offers/<uuid:pk>/remove/", views.quote_remove, name="quote_remove"),
    path("mpns/<uuid:pk>/offers/new/", views.mpn_offer_new, name="mpn_offer_new"),
    path("parts/<str:kpn>/offers/new/", views.part_offer_new, name="part_offer_new"),
    path("pcb-revisions/<uuid:pk>/cost/", views.pcb_cost, name="pcb_cost"),
    path("pcb-revisions/<uuid:pk>/purchases/new/", views.purchase_new, name="purchase_new"),
    path("purchases/<uuid:pk>/remove/", views.purchase_remove, name="purchase_remove"),
    path("products/<uuid:pk>/cost/", views.product_cost, name="product_cost"),
    path("exchange-rates/", views.rates, name="rates"),
]
