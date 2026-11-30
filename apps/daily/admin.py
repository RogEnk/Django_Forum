from urllib.error import URLError

from django import forms
from django.contrib import admin, messages
from django.shortcuts import redirect, render
from django.urls import path, reverse

from . import services
from .models import KINDS, DailyItem, DailyPost


class ImportForm(forms.Form):
    kind = forms.ChoiceField(choices=KINDS)
    lines = forms.CharField(
        label="One per line", widget=forms.Textarea(attrs={"rows": 14, "style": "width: 90%"}),
        help_text="Jokes: <code>setup | punchline</code> (or just the joke). "
                  "Quotes: <code>quote | who said it</code>. Lines already in the list are skipped.",
    )
    file = forms.FileField(required=False, help_text="Or a plain text file in the same layout.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lines"].required = False

    def clean(self):
        cleaned = super().clean()
        upload = cleaned.get("file")
        if upload:
            cleaned["lines"] = (cleaned.get("lines") or "") + "\n" + upload.read().decode("utf-8", "replace")
        if not (cleaned.get("lines") or "").strip():
            raise forms.ValidationError("Paste some lines or pick a file.")
        return cleaned


@admin.register(DailyItem)
class DailyItemAdmin(admin.ModelAdmin):
    list_display = ("__str__", "kind", "author", "source", "is_active", "last_shown_on", "times_shown")
    list_editable = ("is_active",)
    list_filter = ("kind", "source", "is_active")
    search_fields = ("text", "punchline", "author")
    readonly_fields = ("source", "last_shown_on", "times_shown", "created_at")
    change_list_template = "admin/daily/dailyitem/change_list.html"

    def get_urls(self):
        own = [
            path("import/", self.admin_site.admin_view(self.import_view), name="daily_dailyitem_import"),
            path("fill/", self.admin_site.admin_view(self.fill_view), name="daily_dailyitem_fill"),
        ]
        return own + super().get_urls()

    def changelist_view(self, request, extra_context=None):
        extra_context = {**(extra_context or {}), "today": [
            (name, services.pick_for(kind)) for kind, name in KINDS
        ]}
        return super().changelist_view(request, extra_context)

    def import_view(self, request):
        if not self.has_add_permission(request):
            return redirect("admin:daily_dailyitem_changelist")
        form = ImportForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            added, skipped = services.import_lines(form.cleaned_data["kind"], form.cleaned_data["lines"])
            messages.success(request, f"Added {added}. Skipped {skipped} (empty or already in the list).")
            return redirect("admin:daily_dailyitem_changelist")
        context = {**self.admin_site.each_context(request), "form": form, "opts": self.model._meta,
                   "title": "Import quotes or jokes"}
        return render(request, "admin/daily/dailyitem/import.html", context)

    def fill_view(self, request):
        if request.method != "POST" or not self.has_add_permission(request):
            return redirect("admin:daily_dailyitem_changelist")
        if request.POST.get("what") == "icanhazdadjoke":
            try:
                added = services.fetch_dad_jokes()
            except (URLError, OSError, ValueError) as error:
                messages.error(request, f"Couldn't reach icanhazdadjoke.com: {error}")
            else:
                messages.success(request, f"Added {added} jokes from icanhazdadjoke.com.")
        else:
            messages.success(request, f"Added {services.load_bundled()} from the Djangora collection.")
        return redirect("admin:daily_dailyitem_changelist")


class DailyPostForm(forms.ModelForm):
    class Meta:
        model = DailyPost
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "forum" in self.fields:
            self.fields["forum"].queryset = self.fields["forum"].queryset.filter(is_category=False)
        if "poster" in self.fields:
            self.fields["poster"].required = True


@admin.register(DailyPost)
class DailyPostAdmin(admin.ModelAdmin):
    form = DailyPostForm
    list_display = ("__str__", "where", "poster", "hour", "is_active", "last_posted_on", "last_post_link")
    list_editable = ("is_active",)
    raw_id_fields = ("topic", "poster")
    readonly_fields = ("last_posted_on", "last_post_link")
    actions = ["post_now"]
    fieldsets = [
        (None, {"fields": ("kind", "where", "forum", "topic", "title", "poster", "hour", "is_active")}),
        ("Last posted", {"fields": ("last_posted_on", "last_post_link")}),
    ]

    @admin.display(description="Last post")
    def last_post_link(self, obj):
        from django.utils.html import format_html

        if not obj.last_post_id:
            return "-"
        return format_html('<a href="{}">{}</a>', obj.last_post.get_absolute_url(), obj.last_post.topic.title)

    @admin.action(description="Post today's now (even if already posted today)")
    def post_now(self, request, queryset):
        done = [p for p in (services.post(rule) for rule in queryset.select_related("forum", "topic", "poster")) if p]
        if done:
            messages.success(request, f"Posted {len(done)}.")
        else:
            messages.warning(request, "Nothing posted: the list is empty or the rule has no poster.")
