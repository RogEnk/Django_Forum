from django.contrib import admin

from .models import ChatMessage, Emoticon


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("username", "content", "created_at", "is_deleted")
    list_editable = ("is_deleted",)
    search_fields = ("username", "content")


@admin.register(Emoticon)
class EmoticonAdmin(admin.ModelAdmin):
    list_display = ("code", "image", "position", "in_picker")
    list_editable = ("position", "in_picker")
    search_fields = ("code",)
    readonly_fields = ("ipb_id",)
