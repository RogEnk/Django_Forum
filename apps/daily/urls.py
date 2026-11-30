from django.urls import path

from . import views

app_name = "daily"

urlpatterns = [
    path("<str:kind>/another/", views.another, name="another"),
]
