from django.contrib import admin

from .models import Report, ReportEntry


class ReportEntryInline(admin.TabularInline):
    model = ReportEntry
    extra = 0
    fields = ("created_at", "kind", "user_name", "reason", "text")
    readonly_fields = fields
    can_delete = False


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("__str__", "kind", "status", "updated_at")
    list_filter = ("status", "kind")
    search_fields = ("where", "content_author_name", "snapshot")
    readonly_fields = ("kind", "post", "message", "chat_message", "content_author", "created_at", "closed_at")
    raw_id_fields = ("closed_by",)
    inlines = [ReportEntryInline]
