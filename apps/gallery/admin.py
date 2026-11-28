from django.contrib import admin

from apps.addons.admin_mixins import SectionAdminMixin

from .models import Album, Category, CategoryPermission, Comment, Image


class CategoryPermissionInline(admin.TabularInline):
    model = CategoryPermission
    extra = 0


@admin.register(Category)
class CategoryAdmin(SectionAdminMixin, admin.ModelAdmin):
    list_display = ("name", "parent", "sort_order")
    list_editable = ("sort_order",)
    inlines = [CategoryPermissionInline]
    readonly_fields = ("ipb_id",)


@admin.register(Album)
class AlbumAdmin(SectionAdminMixin, admin.ModelAdmin):
    list_display = ("name", "category", "owner", "visibility", "created_at")
    list_filter = ("category", "visibility")
    search_fields = ("name",)
    raw_id_fields = ("owner",)
    readonly_fields = ("ipb_id",)


@admin.register(Image)
class ImageAdmin(SectionAdminMixin, admin.ModelAdmin):
    list_display = ("title", "category", "album", "uploader_name", "created_at", "is_hidden")
    list_filter = ("category", "is_hidden")
    search_fields = ("title", "uploader_name")
    raw_id_fields = ("album", "uploader")
    readonly_fields = ("ipb_id",)


@admin.register(Comment)
class CommentAdmin(SectionAdminMixin, admin.ModelAdmin):
    list_display = ("image", "author_name", "created_at", "is_hidden")
    raw_id_fields = ("image", "author")
