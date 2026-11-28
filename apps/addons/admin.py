import posixpath
import re

from django.conf import settings
from django.contrib import admin, messages
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from . import runner
from apps.downloads.models import FILES_FOLDER

from .models import Addon, ImportRun


@admin.register(Addon)
class AddonAdmin(admin.ModelAdmin):
    list_display = ("__str__", "installed", "migrate", "files", "served_from", "imported")
    fields = ("is_enabled", "migrate", "file_mode", "folder", "ipb_folder", "next_steps")
    download_fields = ("send_mode", "server_media_root", "delivery_check")
    readonly_fields = ("next_steps", "delivery_check")
    actions = ["import_now"]

    class Media:
        js = ["js/delivery-check.js"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_fields(self, request, obj=None):
        if obj and not obj.is_section:
            return ("migrate", "next_steps")
        if obj and obj.key == Addon.DOWNLOADS:
            return self.fields[:-1] + self.download_fields + self.fields[-1:]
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
        steps = steps_for(obj)
        if obj.key == Addon.DOWNLOADS:
            steps += download_steps(obj)
        return format_html("<div style='max-width: 60em'>{}</div>", format_html_join("", "<p>{}</p>", (
            (step,) for step in steps
        )))

    @admin.display(description="Check delivery")
    def delivery_check(self, obj):
        return delivery_check_widget()

    def save_model(self, request, obj, form, change):
        old = Addon.objects.get(pk=obj.pk).effective_folder if obj.pk else None
        super().save_model(request, obj, form, change)
        if old and old != obj.effective_folder and obj.imported_count():
            self.message_user(request, (
                f"Imported {obj} files now point at {settings.MEDIA_URL}{obj.effective_folder}/. "
                "The files themselves weren't moved; see Next steps."
            ), messages.WARNING)
        if "send_mode" in form.changed_data and obj.send_mode in (Addon.SEND_X_SENDFILE, Addon.SEND_X_ACCEL):
            self.message_user(request, (
                "Downloads are now handed to the web server. Press \"Check now\" below to make sure it's "
                "set up: until it is, downloads come back empty."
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


def download_steps(addon):
    """How Downloads files get past the download permission check, per Download delivery."""
    how = addon.send_mode
    url = f"{settings.MEDIA_URL}{addon.effective_folder}/"
    ipb = addon.ipb_folder.strip().rstrip("/") if addon.in_place else ""
    if how == Addon.SEND_REDIRECT:
        return [mark_safe(
            "<b>Download permissions are not enforced</b>: download links go straight to the file's "
            "address, so anyone with it can download. Pick another Download delivery to have the forum "
            "check permissions."
        )]
    nginx = how == Addon.SEND_X_ACCEL
    steps = [format_html(
        "<b>Download delivery.</b> The forum checks who may download each file, so the web server must "
        "not hand the files out itself (screenshots are fine). Add these lines to the {} configuration "
        "and reload it:<pre>{}</pre>",
        "site's nginx" if nginx else "site's Apache", nginx_protect_lines(url) if nginx else protect_lines(url),
    )]
    if how == Addon.SEND_X_SENDFILE:
        steps.append(format_html(
            "Apache sends the files, so downloads are fast and can resume. Apache needs the mod_xsendfile "
            "module (Debian/Ubuntu: <code>apt install libapache2-mod-xsendfile</code>, then "
            "<code>a2enmod xsendfile</code>; Rocky/Alma: <code>dnf install mod_xsendfile</code> from "
            "EPEL) and these lines in the site's configuration:<pre>{}</pre>"
            "Then press <b>Check now</b> above.",
            xsendfile_lines(addon, ipb),
        ))
    elif nginx:
        steps.append(format_html(
            "nginx sends the files, so downloads are fast and can resume. Add these lines to the site's "
            "nginx configuration:<pre>{}</pre>Then press <b>Check now</b> above.",
            accel_lines(addon, ipb),
        ))
    else:
        steps.append(mark_safe(
            "The forum sends the files itself. Nothing to install, but the forum is busy for the whole of "
            "each download, and a resumed download makes it read the file again from the start. For "
            "large files, have Apache (mod_xsendfile) or nginx send them instead: pick it above once "
            "<b>Check now</b> says it works."
        ))
        if ipb:
            steps.append(format_html(
                "The forum must be able to read IPB's folder: on the server, in the forum's folder, replace "
                "the empty <code>ipb-downloads</code> folder with a link to it and restart the forum:"
                "<pre>rmdir ipb-downloads\nln -s {} ipb-downloads\n./scripts/update.sh</pre>",
                ipb,
            ))
    return steps


def delivery_check_widget():
    return format_html(
        '<div id="delivery-check" data-url="{}" style="max-width: 60em">'
        '<button type="button" class="button" id="delivery-check-run">Check now</button> '
        '<span class="help">Asks the web server to send a small test file (and one imported IPB file, if '
        'any) using the Download delivery picked above, and to resume it part-way.</span>'
        '<div id="delivery-check-result" style="margin-top: .6em"></div></div>',
        reverse("downloads:delivery_check"),
    )




def _rx(text):
    return re.sub(r"([.+*?()\[\]{}|^$\\])", r"\\\1", text)


def protect_lines(url):
    """Apache lines refusing direct access to Downloads files (but not screenshots)."""
    new = f"{settings.MEDIA_URL}{FILES_FOLDER}/"
    return (
        "# Downloads: only screenshots are served directly. Files go through the\n"
        "# forum, which checks who may download them.\n"
        f'<LocationMatch "^({_rx(new)}|{_rx(url)}(?!.*\\.(?i:jpe?g|png|gif|webp)$))">\n'
        "    Require all denied\n"
        "</LocationMatch>"
    )


def nginx_protect_lines(url):
    new = f"{settings.MEDIA_URL}{FILES_FOLDER}/"
    return (
        "# Downloads: only screenshots are served directly. Files go through the\n"
        "# forum, which checks who may download them.\n"
        f"location ^~ {new} {{ deny all; }}\n"
        f'location ~ "^{_rx(url)}(?!.*\\.(?i:jpe?g|png|gif|webp)$)" {{ deny all; }}'
    )


def _media_root(addon):
    from apps.downloads.sending import server_media_root

    return server_media_root(addon) if addon.server_media_root.strip() else "/path/to/forum/data/media"


def xsendfile_lines(addon, ipb_folder=""):
    lines = ["XSendFile On", f"XSendFilePath {_media_root(addon)}/{FILES_FOLDER}/"]
    if ipb_folder:
        lines.append(f"XSendFilePath {ipb_folder}/")
    return "\n".join(lines)


def accel_lines(addon, ipb_folder=""):
    from apps.downloads.sending import X_ACCEL_PREFIX

    base = f"/{settings.URL_PREFIX}{X_ACCEL_PREFIX}"
    lines = [f"location {base}/media/ {{ internal; alias {_media_root(addon)}/; }}"]
    if ipb_folder:
        lines.append(f"location {base}/ipb/ {{ internal; alias {ipb_folder}/; }}")
    return "\n".join(lines)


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
