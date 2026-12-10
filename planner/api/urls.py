from django.urls import path

from . import views

urlpatterns = [
    path("health/", views.HealthView.as_view(), name="health"),
    path("route-plan/", views.RoutePlanView.as_view(), name="route-plan"),
]
