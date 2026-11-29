from django.contrib import admin

from .models import Choice, Poll, Question


class QuestionInline(admin.TabularInline):
    model = Question
    extra = 0
    show_change_link = True


class ChoiceInline(admin.TabularInline):
    model = Choice
    extra = 0
    readonly_fields = ("extra_votes",)


@admin.register(Poll)
class PollAdmin(admin.ModelAdmin):
    list_display = ("title", "topic", "created_at", "close_at", "is_closed", "public_votes")
    list_filter = ("is_closed", "public_votes")
    search_fields = ("title", "topic__title")
    raw_id_fields = ("topic",)
    readonly_fields = ("extra_voters", "ipb_id")
    inlines = [QuestionInline]


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("text", "poll", "multiple")
    raw_id_fields = ("poll",)
    inlines = [ChoiceInline]

    def has_module_permission(self, request):
        return False  # reached from a poll's page
