from django.urls import path

from .views import ShuttleView

urlpatterns = [path("shuttle", ShuttleView.as_view(), name="shuttle")]
