from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from django.utils.html import format_html, format_html_join

from . import privacy
from .models import MemberGroup, Rank, RankSet, ReputationLevel, User


@admin.register(MemberGroup)
class MemberGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "is_default", "is_guest_group", "is_moderator", "is_admin", "can_use_messages", "can_use_chat",
                    "can_view_members")
    list_editable = ("is_moderator", "is_admin", "can_use_messages", "can_use_chat", "can_view_members")
    search_fields = ("name",)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "primary_group", "post_count", "date_joined", "last_activity")
    list_filter = ("primary_group", "is_staff", "is_superuser", "is_active")
    filter_horizontal = ("secondary_groups", "groups", "user_permissions")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Forum profile", {"fields": ("primary_group", "secondary_groups", "title", "gender", "rank_override", "signature", "avatar", "post_count", "last_activity", "ipb_id")}),
        ("Notifications", {"fields": ("message_emails",)}),
    )
    readonly_fields = ("ipb_id",)

    # Deleting a member here also clears the copies of their name and IP address
    # kept with their posts and comments, as for a member deleting their own account.
    def delete_model(self, request, obj):
        privacy.erase_member(obj)

    def delete_queryset(self, request, queryset):
        for user in queryset:
            privacy.erase_member(user)


def rank_icon(obj):
    url = obj.icon_url
    return format_html('<img src="{}" alt="" height="22">', url) if url else "-"


class RankInline(admin.TabularInline):
    model = Rank
    extra = 1
    fields = ("title", "title_female", "title_male", "posts", "insignia", "emoji", "image", "icon")
    readonly_fields = ("icon",)

    @admin.display(description="Icon")
    def icon(self, obj):
        return rank_icon(obj) if obj.pk else "-"


@admin.register(RankSet)
class RankSetAdmin(admin.ModelAdmin):
    """Rank themes. Tick *In use* on the one members should see."""

    list_display = ("name", "is_active", "rank_count", "preview")
    list_editable = ("is_active",)
    inlines = [RankInline]

    @admin.display(description="Ranks")
    def rank_count(self, obj):
        return obj.ranks.count()

    @admin.display(description="Icons")
    def preview(self, obj):
        icons = [rank_icon(r) for r in obj.ranks.all() if r.icon_url]
        return format_html_join("", "{} ", ((i,) for i in icons))


@admin.register(Rank)
class RankAdmin(admin.ModelAdmin):
    """Ranks members earn by post count. A member's account can pin one instead."""

    list_display = ("title", "title_female", "title_male", "icon", "posts", "rank_set", "insignia", "emoji")
    list_editable = ("title_female", "title_male", "posts", "insignia", "emoji")
    list_filter = ("rank_set",)
    list_display_links = ("title",)

    @admin.display(description="Icon")
    def icon(self, obj):
        return rank_icon(obj)


@admin.register(ReputationLevel)
class ReputationLevelAdmin(admin.ModelAdmin):
    """Steps on the reputation bar. The highest is the gold crown, the lowest the blood-red bar."""

    list_display = ("name", "points")
    list_editable = ("points",)
