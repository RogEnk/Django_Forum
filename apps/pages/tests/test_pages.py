from django.test import TestCase, override_settings

from apps.accounts.models import User
from apps.chat.routing import websocket_urlpatterns  # noqa: F401  (import check)
from apps.pages.models import Page


class PageTests(TestCase):
    def test_home_without_page_goes_to_forum(self):
        self.assertRedirects(self.client.get("/pages/"), "/")

    def test_home_page_and_only_one_home(self):
        first = Page.objects.create(title="Old", slug="old", is_home=True)
        Page.objects.create(title="Welcome to the Home", slug="welcome", is_home=True,
                            content="<p>Hello <script>x()</script>pilots</p>")
        first.refresh_from_db()
        self.assertFalse(first.is_home)
        response = self.client.get("/pages/")
        self.assertContains(response, "Welcome to the Home")
        self.assertContains(response, "Hello pilots")
        self.assertNotContains(response, "<script>")

    def test_other_pages_and_nav(self):
        Page.objects.create(title="Guidelines", slug="guidelines", show_in_nav=True)
        self.assertContains(self.client.get("/pages/pages/guidelines/"), "Guidelines")
        self.assertContains(self.client.get("/"), 'href="/pages/pages/guidelines/"')

    def test_admin_edit_sanitises(self):
        admin = User.objects.create_superuser("boss", "b@x.com", "pw")
        self.client.force_login(admin)
        self.client.post("/admin/pages/page/add/", {
            "title": "Welcome", "slug": "welcome", "content": "<h2>Hi</h2><script>x()</script>",
            "is_home": "on", "sort_order": 0,
        })
        page = Page.objects.get()
        self.assertEqual(page.content, "<h2>Hi</h2>")
        self.assertContains(self.client.get("/pages/"), "Edit this page")


@override_settings(
    ROOT_URLCONF="apps.pages.tests.prefix_urls", URL_PREFIX="forums/",
    STATIC_URL="/forums/static/", MEDIA_URL="/forums/media/",
)
class ProductionLayoutTests(TestCase):
    def test_welcome_at_root_forum_under_prefix(self):
        Page.objects.create(title="Welcome", slug="welcome", is_home=True)
        self.assertContains(self.client.get("/"), "Welcome")
        self.assertContains(self.client.get("/"), 'href="/forums/"')
        self.assertEqual(self.client.get("/forums/").status_code, 200)
        self.assertEqual(self.client.get("/forums/login/").status_code, 200)

    def test_old_ipb_homepage_redirects_to_root(self):
        self.assertRedirects(self.client.get("/forums/index.html/"), "/", status_code=301,
                             fetch_redirect_response=False)

    def test_chatbox_uses_prefixed_websocket_path(self):
        self.assertContains(self.client.get("/forums/"), 'data-ws-path="/forums/ws/chat/"')


class BannerTests(TestCase):
    def test_active_banner_replaces_site_name(self):
        import tempfile

        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.urls import reverse

        from apps.pages.models import Banner

        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            first = Banner.objects.create(
                image=SimpleUploadedFile("a.jpg", b"x", content_type="image/jpeg"), alt_text="Old"
            )
            second = Banner.objects.create(
                image=SimpleUploadedFile("b.jpg", b"x", content_type="image/jpeg"),
                alt_text="Example Community",
            )
            first.refresh_from_db()
            self.assertFalse(first.is_active)
            self.assertTrue(second.is_active)
            html = self.client.get(reverse("forums:index")).content.decode()
            self.assertIn('class="brand banner"', html)
            self.assertIn('alt="Example Community"', html)

            Banner.objects.update(is_active=False)
            html = self.client.get(reverse("forums:index")).content.decode()
            self.assertNotIn('class="brand banner"', html)


class SidebarBlockTests(TestCase):
    def test_active_blocks_show_on_front_page_in_order(self):
        from apps.pages.models import SidebarBlock

        SidebarBlock.objects.create(title="Private TS", position=2, height=300,
                                    html='<iframe src="https://old-forum.example.com/widget.php"></iframe>')
        SidebarBlock.objects.create(title="Clock", position=1, html="<p>clock</p>")
        SidebarBlock.objects.create(title="Hidden", html="<p>nope</p>", is_active=False)
        html = self.client.get("/").content.decode()
        self.assertIn('<iframe src="https://old-forum.example.com/widget.php"></iframe>', html)
        self.assertIn('style="height: 300px"', html)
        self.assertLess(html.index("Clock"), html.index("Private TS"))
        self.assertNotIn("Hidden", html)

    def test_blocks_limited_to_groups(self):
        from apps.accounts.models import MemberGroup
        from apps.pages.models import SidebarBlock

        members = MemberGroup.objects.create(name="Members")
        vips = MemberGroup.objects.create(name="VIP")
        SidebarBlock.objects.create(title="Everyone block", html="x")
        SidebarBlock.objects.create(title="VIP block", html="x").groups.add(vips)
        both = SidebarBlock.objects.create(title="Both block", html="x")
        both.groups.add(members, vips)
        titles = lambda: [b.title for b in SidebarBlock.visible_to(self.user)]  # noqa: E731

        self.user = None
        self.assertEqual(titles(), ["Both block", "Everyone block"][1:])
        self.user = User.objects.create_user("al", "al@example.com", "x", primary_group=members)
        self.assertEqual(titles(), ["Both block", "Everyone block"])
        self.user = User.objects.create_user("vi", "vi@example.com", "x", primary_group=vips)
        self.assertEqual(titles(), ["Both block", "Everyone block", "VIP block"])
        self.user = User.objects.create_superuser("boss", "b@example.com", "x")
        self.assertEqual(len(titles()), 3)

        self.client.force_login(User.objects.get(username="al"))
        self.assertNotIn("VIP block", self.client.get("/").content.decode())

    def test_only_superusers_edit_blocks(self):
        staff = User.objects.create_user("mod", "m@example.com", "x", is_staff=True)
        from django.contrib.auth.models import Permission

        staff.user_permissions.set(Permission.objects.filter(codename__endswith="sidebarblock"))
        self.client.force_login(staff)
        self.assertEqual(self.client.get("/admin/pages/sidebarblock/add/").status_code, 403)


class FaviconTests(TestCase):
    def test_default_icon_without_upload(self):
        self.assertContains(self.client.get("/"), 'href="/static/img/favicon.svg"')
        self.assertRedirects(self.client.get("/favicon.ico"), "/static/img/favicon.svg",
                             fetch_redirect_response=False)

    def test_uploaded_icon_used_and_only_one_active(self):
        import tempfile

        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.pages.models import Favicon

        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            first = Favicon.objects.create(icon=SimpleUploadedFile("old.png", b"x"))
            second = Favicon.objects.create(icon=SimpleUploadedFile("site.ico", b"x"))
            first.refresh_from_db()
            self.assertFalse(first.is_active)
            html = self.client.get("/").content.decode()
            self.assertIn(f'href="{second.url}" type="image/x-icon"', html)
            self.assertIn("/media/favicons/site", html)
            self.assertNotIn("img/favicon.svg", html)
            self.assertRedirects(self.client.get("/favicon.ico"), second.url,
                                 fetch_redirect_response=False)

    def test_admin_upload_rejects_other_files(self):
        import tempfile

        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.pages.models import Favicon

        admin = User.objects.create_superuser("boss", "b@x.com", "pw")
        self.client.force_login(admin)
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            response = self.client.post("/admin/pages/favicon/add/", {
                "icon": SimpleUploadedFile("evil.html", b"<script>"), "is_active": "on",
            })
            self.assertEqual(response.status_code, 200)
            self.assertFalse(Favicon.objects.exists())
            self.client.post("/admin/pages/favicon/add/", {
                "icon": SimpleUploadedFile("site.ico", b"x"), "is_active": "on",
            })
            self.assertTrue(Favicon.objects.get().icon.name.startswith("favicons/site"))
            self.assertContains(self.client.get("/admin/pages/favicon/"), 'width="32"')
