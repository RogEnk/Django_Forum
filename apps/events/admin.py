from django.contrib import admin

from .models import Event


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "start", "end", "all_day", "repeats_yearly", "author")
    list_filter = ("repeats_yearly", "all_day")
    search_fields = ("title",)
    date_hierarchy = "start"
    raw_id_fields = ("author",)
    readonly_fields = ("ipb_id",)
