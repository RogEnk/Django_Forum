from django.urls import path

from . import views

app_name = "messaging"

urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("new/", views.new_conversation, name="new"),
    path("lookup/", views.member_lookup, name="lookup"),
    path("<int:pk>/", views.conversation, name="conversation"),
    path("<int:pk>/leave/", views.leave, name="leave"),
    path("email/", views.email_settings, name="email_settings"),
    path("unsubscribe/<str:token>/", views.unsubscribe, name="unsubscribe"),
]
