from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("", views.queue, name="queue"),
    path("<int:pk>/", views.detail, name="detail"),
    path("new/<str:kind>/<int:pk>/", views.report_item, name="new"),
]
