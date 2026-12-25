# Copyright (c) 2026 Lakshay Jain. Evaluation use only. See LICENSE.
from django.urls import path
from api import views
urlpatterns = [
    path("api/health", views.health),
    path("api/geocode", views.geocode_view),
    path("api/plan", views.plan_view),
    path("api/heatmap", views.heatmap_view),
]
