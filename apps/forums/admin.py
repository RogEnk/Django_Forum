from django.contrib import admin

from .models import Attachment, Forum, ForumPermission, Post, Reaction, Topic, TopicSubscription


class ForumPermissionInline(admin.TabularInline):
    model = ForumPermission
    extra = 0


@admin.register(Forum)
class ForumAdmin(admin.ModelAdmin):
    list_display = ("name", "parent", "is_category", "sort_order", "allow_negative_reactions",
                    "separate_reputation", "topic_count", "post_count")
    list_editable = ("sort_order", "allow_negative_reactions", "separate_reputation")
    list_filter = ("is_category",)
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ForumPermissionInline]
    readonly_fields = ("ipb_id", "last_post")


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    list_display = ("title", "forum", "author_name", "created_at", "reply_count", "is_pinned", "is_locked", "is_hidden")
    list_filter = ("forum", "is_pinned", "is_locked", "is_hidden")
    search_fields = ("title", "author_name")
    raw_id_fields = ("author",)
    readonly_fields = ("ipb_id",)


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("pk", "topic", "author_name", "created_at", "is_hidden")
    list_filter = ("is_hidden",)
    search_fields = ("author_name", "content")
    raw_id_fields = ("topic", "author")
    readonly_fields = ("ipb_id",)


@admin.register(Attachment)
class AttachmentAdmin(admin.ModelAdmin):
    list_display = ("original_name", "post", "size", "uploaded_at")
    raw_id_fields = ("post", "uploader")


@admin.register(Reaction)
class ReactionAdmin(admin.ModelAdmin):
    list_display = ("name", "picture", "emoji", "value", "position", "is_active", "is_laugh")
    list_editable = ("value", "position", "is_active", "is_laugh")
    readonly_fields = ("ipb_id",)

    @admin.display(description="Picture")
    def picture(self, obj):
        from django.utils.html import format_html

        return format_html('<img src="{}" alt="" width="24" height="24">', obj.image_url)


@admin.register(TopicSubscription)
class TopicSubscriptionAdmin(admin.ModelAdmin):
    list_display = ("user", "topic", "frequency", "created_at", "last_sent_at")
    list_filter = ("frequency",)
    search_fields = ("user__username", "topic__title")
    raw_id_fields = ("user", "topic")
