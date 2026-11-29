from django.urls import path

from . import views

urlpatterns = [
    path("warehouse", views.WarehouseView.as_view(), name="warehouse"),
    path("warehouse/load", views.LoadView.as_view(), name="warehouse-load"),
    path("warehouse/locations/<str:code>/unload", views.UnloadView.as_view(), name="warehouse-unload"),
    path("warehouse/movements", views.MovementListView.as_view(), name="warehouse-movements"),
]
