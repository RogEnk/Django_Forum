from django.urls import path

from . import views

app_name = "polls"

urlpatterns = [
    path("topic/<int:pk>/poll/", views.edit_poll, name="edit"),
    path("topic/<int:pk>/poll/vote/", views.vote, name="vote"),
    path("topic/<int:pk>/poll/manage/", views.manage, name="manage"),
]
