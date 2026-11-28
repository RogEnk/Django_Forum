from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import MemberGroup, User


@admin.register(MemberGroup)
class MemberGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "is_default", "is_guest_group", "is_moderator", "is_admin", "can_use_messages", "can_use_chat")
    list_editable = ("is_moderator", "is_admin", "can_use_messages", "can_use_chat")
    search_fields = ("name",)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "primary_group", "post_count", "date_joined", "last_activity")
    list_filter = ("primary_group", "is_staff", "is_superuser", "is_active")
    filter_horizontal = ("secondary_groups", "groups", "user_permissions")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Forum profile", {"fields": ("primary_group", "secondary_groups", "title", "signature", "avatar", "post_count", "last_activity", "ipb_id")}),
        ("Notifications", {"fields": ("message_emails",)}),
    )
    readonly_fields = ("ipb_id",)
