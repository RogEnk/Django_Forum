from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    path("", views.notification_list, name="list"),
    path("menu/", views.menu, name="menu"),
    path("mark-read/", views.mark_read, name="mark_read"),
    path("<int:pk>/", views.go, name="go"),
]
