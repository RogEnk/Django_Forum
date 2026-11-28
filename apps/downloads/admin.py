from django.contrib import admin

from apps.addons.admin_mixins import SectionAdminMixin

from .models import Category, CategoryPermission, Comment, File, Item


class CategoryPermissionInline(admin.TabularInline):
    model = CategoryPermission
    extra = 0


@admin.register(Category)
class CategoryAdmin(SectionAdminMixin, admin.ModelAdmin):
    list_display = ("name", "parent", "sort_order")
    list_editable = ("sort_order",)
    inlines = [CategoryPermissionInline]
    readonly_fields = ("ipb_id",)


class ItemInline(admin.TabularInline):
    model = Item
    extra = 0
    readonly_fields = ("ipb_id",)


@admin.register(File)
class FileAdmin(SectionAdminMixin, admin.ModelAdmin):
    list_display = ("title", "category", "submitter_name", "version", "updated_at", "download_count", "is_hidden")
    list_filter = ("category", "is_hidden")
    search_fields = ("title", "submitter_name")
    raw_id_fields = ("submitter",)
    readonly_fields = ("ipb_id",)
    inlines = [ItemInline]


@admin.register(Comment)
class CommentAdmin(SectionAdminMixin, admin.ModelAdmin):
    list_display = ("file", "author_name", "created_at", "is_hidden")
    raw_id_fields = ("file", "author")
