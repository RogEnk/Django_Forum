from django import forms
from django.contrib import admin
from django.utils.html import format_html

from apps.forums.templatetags.forum_tags import sanitize

from .models import Banner, Favicon, MotdQuote, Page, SidebarBlock


class PageForm(forms.ModelForm):
    class Meta:
        model = Page
        fields = "__all__"
        widgets = {"content": forms.Textarea(attrs={"class": "rich-text", "rows": 20})}

    def clean_content(self):
        return sanitize(self.cleaned_data["content"])


@admin.register(Page)
class PageAdmin(admin.ModelAdmin):
    form = PageForm
    list_display = ("title", "slug", "is_home", "show_in_nav", "sort_order", "updated_at")
    list_editable = ("show_in_nav", "sort_order")
    prepopulated_fields = {"slug": ("title",)}
    readonly_fields = ("ipb_id",)

    class Media:
        css = {"all": ["vendor/quill-2.0.3/quill.snow.css", "css/admin-editor.css"]}
        js = ["vendor/quill-2.0.3/quill.js", "js/editor.js"]


@admin.register(Banner)
class BannerAdmin(admin.ModelAdmin):
    list_display = ("__str__", "is_active", "updated_at")
    list_editable = ("is_active",)


@admin.register(Favicon)
class FaviconAdmin(admin.ModelAdmin):
    list_display = ("__str__", "preview", "is_active", "updated_at")
    list_editable = ("is_active",)
    readonly_fields = ("preview",)

    @admin.display(description="Icon")
    def preview(self, obj):
        if not obj.pk or not obj.icon:
            return "-"
        return format_html('<img src="{}" alt="" width="32" height="32">', obj.url)


@admin.register(MotdQuote)
class MotdQuoteAdmin(admin.ModelAdmin):
    list_display = ("__str__", "author_name", "laughs", "is_active", "created_at")
    list_editable = ("is_active",)
    list_filter = ("is_active",)
    search_fields = ("text", "author_name")
    raw_id_fields = ("post",)
    readonly_fields = ("laughs", "created_at")


@admin.register(SidebarBlock)
class SidebarBlockAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "position", "is_active", "height", "shown_to")
    list_editable = ("position", "is_active")
    filter_horizontal = ("groups",)

    @admin.display(description="Shown to")
    def shown_to(self, obj):
        return ", ".join(g.name for g in obj.groups.all()) or "Everyone"
    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.base_fields["html"].widget.attrs.update({"rows": 8, "style": "font-family: monospace; width: 90%"})
        return form

    # The HTML is not sanitised, so only superusers may change it.
    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
