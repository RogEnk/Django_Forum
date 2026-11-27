from django.urls import path

from . import views

app_name = "events"

# IPB's calendar used /calendar/event/<id>-<slug>/, so old event links keep working.
urlpatterns = [
    path("", views.month, name="index"),
    path("<int:year>/<int:month>/", views.month, name="month"),
    path("event/<int:pk>-<str:slug>/", views.event_detail, name="event"),
    path("event/<int:pk>/", views.event_detail),
    path("event/new/", views.new_event, name="new"),
    path("event/<int:pk>/edit/", views.edit_event, name="edit"),
    path("event/<int:pk>/delete/", views.delete_event, name="delete"),
]
