from django import forms
from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.template.response import TemplateResponse

from apps.accounts.models import MemberGroup
from apps.addons.admin_mixins import SectionAdminMixin

from .models import Category, CategoryPermission, Comment, File, Item

PERMISSION_FIELDS = ("can_view", "can_download", "can_submit", "can_comment")


class CategoryPermissionInline(admin.TabularInline):
    model = CategoryPermission
    extra = 0


class GroupPermissionsForm(forms.Form):
    group = forms.ModelChoiceField(MemberGroup.objects.all())
    can_view = forms.BooleanField(label="Can view", required=False, initial=True)
    can_download = forms.BooleanField(label="Can download", required=False, initial=True)
    can_submit = forms.BooleanField(label="Can upload", required=False)
    can_comment = forms.BooleanField(label="Can comment", required=False)
    subcategories = forms.BooleanField(
        label="Also their subcategories", required=False, initial=True,
    )


def _with_descendants(categories):
    seen = {c.pk: c for c in categories}
    frontier = list(seen)
    while frontier:
        children = list(Category.objects.filter(parent_id__in=frontier).exclude(pk__in=seen))
        seen.update((c.pk, c) for c in children)
        frontier = [c.pk for c in children]
    return list(seen.values())


@admin.register(Category)
class CategoryAdmin(SectionAdminMixin, admin.ModelAdmin):
    list_display = ("name", "parent", "approve_submissions", "sort_order")
    list_editable = ("sort_order",)
    inlines = [CategoryPermissionInline]
    readonly_fields = ("ipb_id",)
    actions = ["set_group_permissions", "require_approval", "skip_approval"]

    @admin.action(description="Set a group's permissions on the selected categories")
    def set_group_permissions(self, request, queryset):
        form = GroupPermissionsForm(request.POST if "apply" in request.POST else None)
        if form.is_valid():
            data = form.cleaned_data
            categories = list(queryset)
            if data["subcategories"]:
                categories = _with_descendants(categories)
            values = {f: data[f] for f in PERMISSION_FIELDS}
            for category in categories:
                CategoryPermission.objects.update_or_create(category=category, group=data["group"],
                                                            defaults=values)
            self.message_user(request, f"Set {data['group']}'s permissions on {len(categories)} "
                                       f"categor{'y' if len(categories) == 1 else 'ies'}.", messages.SUCCESS)
            return None
        return TemplateResponse(request, "admin/downloads/set_group_permissions.html", {
            **self.admin_site.each_context(request),
            "title": "Set a group's permissions",
            "opts": self.model._meta,
            "form": form,
            "categories": queryset,
            "action_checkbox_name": ACTION_CHECKBOX_NAME,
        })

    @admin.action(description="New files need a moderator's approval")
    def require_approval(self, request, queryset):
        queryset.update(approve_submissions=True)

    @admin.action(description="New files are shown straight away")
    def skip_approval(self, request, queryset):
        queryset.update(approve_submissions=False)


class ItemInline(admin.TabularInline):
    model = Item
    extra = 0
    readonly_fields = ("ipb_id",)


@admin.register(File)
class FileAdmin(SectionAdminMixin, admin.ModelAdmin):
    list_display = ("title", "category", "submitter_name", "version", "updated_at", "download_count",
                    "is_approved", "is_hidden")
    list_filter = ("is_approved", "category", "is_hidden")
    search_fields = ("title", "submitter_name")
    raw_id_fields = ("submitter",)
    readonly_fields = ("ipb_id",)
    inlines = [ItemInline]
    actions = ["approve"]

    @admin.action(description="Approve the selected files")
    def approve(self, request, queryset):
        count = queryset.filter(is_approved=False).update(is_approved=True)
        self.message_user(request, f"Approved {count} file{'' if count == 1 else 's'}.", messages.SUCCESS)


@admin.register(Comment)
class CommentAdmin(SectionAdminMixin, admin.ModelAdmin):
    list_display = ("file", "author_name", "created_at", "is_hidden")
    raw_id_fields = ("file", "author")
