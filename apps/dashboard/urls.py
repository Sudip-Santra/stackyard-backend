from django.urls import path

from . import views

urlpatterns = [
    path("dashboard", views.DashboardSummaryView.as_view(), name="dashboard"),
    path("dashboard/history", views.OccupancyHistoryView.as_view(), name="dashboard-history"),
]
