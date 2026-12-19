from apps.farmers.api.views import (
    FarmerDetailView,
    FarmerFieldsView,
    FarmerListCreateView,
    FarmerLookupView,
    FarmerStatementView,
    GroupListCreateView,
    GroupMembersView,
    GroupRatesView,
    UnitsConvertView,
    VillageDetailView,
    VillageListView,
)
from django.urls import path

urlpatterns = [
    path("farmers", FarmerListCreateView.as_view(), name="farmers"),
    path("farmers/lookup", FarmerLookupView.as_view(), name="farmer-lookup"),
    path("farmers/<int:pk>", FarmerDetailView.as_view(), name="farmer-detail"),
    path("farmers/<int:pk>/fields", FarmerFieldsView.as_view(), name="farmer-fields"),
    path("farmers/<int:pk>/statement", FarmerStatementView.as_view(), name="farmer-statement"),
    path("villages", VillageListView.as_view(), name="villages"),
    path("villages/<int:pk>", VillageDetailView.as_view(), name="village-detail"),
    path("units/convert", UnitsConvertView.as_view(), name="units-convert"),
    path("groups", GroupListCreateView.as_view(), name="groups"),
    path("groups/<int:pk>/members", GroupMembersView.as_view(), name="group-members"),
    path("groups/<int:pk>/rates", GroupRatesView.as_view(), name="group-rates"),
]
