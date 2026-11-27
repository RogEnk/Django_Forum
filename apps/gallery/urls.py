from django.urls import path

from . import views

app_name = "gallery"

# Same paths as IPB Gallery, and imported ids are kept, so old links work.
urlpatterns = [
    path("", views.index, name="index"),
    path("category/<int:pk>-<str:slug>/", views.category_detail, name="category"),
    path("category/<int:pk>/", views.category_detail),
    path("category/<int:pk>/upload/", views.upload, name="upload"),
    path("category/<int:pk>/new-album/", views.new_album, name="new_album"),
    path("album/<int:pk>-<str:slug>/", views.album_detail, name="album"),
    path("album/<int:pk>/", views.album_detail),
    path("image/<int:pk>-<str:slug>/", views.image_detail, name="image"),
    path("image/<int:pk>/", views.image_detail),
    path("image/<int:pk>/delete/", views.delete_image, name="delete_image"),
    path("comment/<int:pk>/moderate/", views.moderate_comment, name="moderate_comment"),
]
