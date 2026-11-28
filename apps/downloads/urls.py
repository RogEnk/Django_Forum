from django.urls import path

from . import views

app_name = "downloads"

# Same paths as IPB Downloads (/files/...), and imported ids are kept, so old links work.
urlpatterns = [
    path("", views.index, name="index"),
    path("category/<int:pk>-<str:slug>/", views.category_detail, name="category"),
    path("category/<int:pk>/", views.category_detail),
    path("category/<int:pk>/submit/", views.submit, name="submit"),
    path("file/<int:pk>-<str:slug>/", views.file_detail, name="file"),
    path("file/<int:pk>/", views.file_detail),
    path("file/<int:pk>/download/<int:item>/", views.download, name="download"),
    path("file/<int:pk>/delete/", views.delete_file, name="delete"),
    path("file/<int:pk>/moderate/", views.moderate_file, name="moderate"),
    path("approval-queue/", views.approval_queue, name="queue"),
    path("delivery-check/", views.delivery_check, name="delivery_check"),
    path("comment/<int:pk>/moderate/", views.moderate_comment, name="moderate_comment"),
]
