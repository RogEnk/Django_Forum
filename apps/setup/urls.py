from django.urls import path

from . import views

app_name = "setup"

urlpatterns = [
    path("", views.start, name="start"),
    path("settings/", views.settings_step, name="settings"),
    path("status/", views.status, name="status"),
    path("admin/", views.admin_step, name="admin"),
    path("done/", views.done, name="done"),
]
