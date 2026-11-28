import posixpath

from django.conf import settings
from django.contrib import admin, messages
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from . import runner
from .models import Addon, ImportRun


@admin.register(Addon)
class AddonAdmin(admin.ModelAdmin):
    list_display = ("__str__", "installed", "migrate", "files", "served_from", "imported")
    fields = ("is_enabled", "migrate", "file_mode", "folder", "ipb_folder", "next_steps")
    readonly_fields = ("next_steps",)
    actions = ["import_now"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_fields(self, request, obj=None):
        if obj and not obj.is_section:
            return ("migrate", "next_steps")
        return self.fields

    @admin.display(description="Installed", boolean=True)
    def installed(self, obj):
        return Addon.enabled(obj.key)

    @admin.display(description="IPB files")
    def files(self, obj):
        return obj.get_file_mode_display() if obj.is_section else "With the forum's own files"

    @admin.display(description="Files served at")
    def served_from(self, obj):
        return f"{settings.MEDIA_URL}{obj.effective_folder}/"

    @admin.display(description="Imported items")
    def imported(self, obj):
        return obj.imported_count()

    @admin.display(description="Next steps")
    def next_steps(self, obj):
        if not obj.pk:
            return "-"
        return format_html("<div style='max-width: 60em'>{}</div>", format_html_join("", "<p>{}</p>", (
            (step,) for step in steps_for(obj)
        )))

    def save_model(self, request, obj, form, change):
        old = Addon.objects.get(pk=obj.pk).effective_folder if obj.pk else None
        super().save_model(request, obj, form, change)
        if old and old != obj.effective_folder and obj.imported_count():
            self.message_user(request, (
                f"Imported {obj} files now point at {settings.MEDIA_URL}{obj.effective_folder}/. "
                "The files themselves weren't moved; see Next steps."
            ), messages.WARNING)

    @admin.action(description="Import the selected sections from IPB now")
    def import_now(self, request, queryset):
        try:
            run = runner.start(list(queryset), request.user)
        except runner.CannotStart as exc:
            self.message_user(request, str(exc), messages.ERROR)
            return
        self.message_user(request, format_html(
            'Import started: {}. <a href="{}">Follow its progress</a>.',
            run.steps, reverse("admin:addons_importrun_change", args=[run.pk]),
        ), messages.SUCCESS)

    def changelist_view(self, request, extra_context=None):
        current = runner.running()
        if current:
            self.message_user(request, format_html(
                'An import is running: {}. <a href="{}">Follow its progress</a>.',
                current.steps, reverse("admin:addons_importrun_change", args=[current.pk]),
            ), messages.INFO)
        return super().changelist_view(request, extra_context)


def steps_for(addon):
    """Plain-language instructions for what the current settings need."""
    steps = []
    name = str(addon)
    url = f"{settings.MEDIA_URL}{addon.effective_folder}/"
    if not addon.is_section:
        if not addon.migrate:
            return ["IPB's Pages (such as the welcome page) won't be imported. Make pages in the admin under "
                    "Site pages instead."]
        return [mark_safe(
            "Pages is always installed: it runs the welcome page. To import IPB's pages, tick it in the list "
            "of optional sections and choose <b>Import the selected sections from IPB now</b>, or on the "
            "server run <code>./scripts/import.sh pages files</code>. Their images are copied with the "
            "forum's own files."
        )]
    if not addon.is_enabled:
        steps.append(f"{name} is not installed: visitors don't see it. Tick Installed to turn it on.")
    if not addon.migrate:
        steps.append(f"{name} won't be imported from IPB. Add categories in the admin to start it fresh.")
        return steps
    command = f"./scripts/import.sh {addon.key}" + ("" if addon.in_place else " files")
    steps.append(format_html(
        "To import it, tick it in the list of optional sections and choose <b>Import the selected sections "
        "from IPB now</b> (the import database must be running), or on the server run <code>{}</code>.",
        command,
    ))
    if addon.in_place:
        folder = addon.ipb_folder.strip().rstrip("/") or f"/path/to/ipb/{Addon.IPB_SUBFOLDERS[addon.key]}"
        steps.append(format_html(
            "Files stay in IPB's folder. Tell the web server to serve {} from it. For Apache, add these "
            "lines to the site's configuration <i>above</i> the forum's other media Alias, then reload "
            "Apache:<pre>{}</pre>Keep IPB's folder where it is for as long as the forum uses it.",
            url, apache_lines(url, folder),
        ))
    else:
        steps.append(format_html(
            "Files are copied to the <code>{}</code> folder in the forum's media folder, served at {}. "
            "The copy only takes the files the forum uses, and skips files already copied.",
            addon.effective_folder, url,
        ))
    return steps


def apache_lines(url, folder):
    # Apache also reads .htaccess files in the folders above, and IPB's own
    # (in the forum root) uses options this site may not allow, which gives
    # a 500 error. Ignore them from the folder above IPB's root down.
    above = posixpath.dirname(posixpath.dirname(folder)) or "/"
    return (
        "# Ignore IPB's .htaccess files for this site (they cause 500 errors here).\n"
        f"<Directory {above.rstrip('/')}/>\n"
        "    AllowOverride None\n"
        "</Directory>\n"
        f"Alias {url} {folder}/\n"
        f"<Directory {folder}/>\n"
        "    Options -Indexes -ExecCGI\n"
        "    AllowOverride None\n"
        "    Require all granted\n"
        "    Header set X-Content-Type-Options nosniff\n"
        "    # Never run scripts that were uploaded to IPB.\n"
        '    <FilesMatch "\\.(php|phtml|phar|pl|py|cgi)$">\n'
        "        Require all denied\n"
        "    </FilesMatch>\n"
        "</Directory>"
    )


@admin.register(ImportRun)
class ImportRunAdmin(admin.ModelAdmin):
    list_display = ("__str__", "status", "started_by", "started_at", "finished_at")
    fields = ("steps", "status", "started_by", "started_at", "finished_at", "output")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Output")
    def output(self, obj):
        note = "Still running: reload this page to see more." if obj.status == ImportRun.RUNNING else ""
        return format_html(
            "<p>{}</p><pre style='max-height: 40em; overflow: auto; white-space: pre-wrap'>{}</pre>",
            note, obj.current_log() or "(nothing yet)",
        )

    def changelist_view(self, request, extra_context=None):
        runner.running()  # marks imports whose process has gone
        return super().changelist_view(request, extra_context)
