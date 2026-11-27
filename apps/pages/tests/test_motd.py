import datetime

from django.test import TestCase

from apps.accounts.models import MemberGroup, User
from apps.forums.models import Forum, ForumPermission, Post, Topic
from apps.importer.importer import Importer
from apps.pages import motd
from apps.pages.models import MotdQuote, SidebarBlock


class ExcerptTests(TestCase):
    def test_drops_quotes_and_tags(self):
        html = ('<blockquote data-ipsquote=""><blockquote><p>older</p></blockquote><p>quoted</p></blockquote>'
                "<p>My <b>reply</b> &amp; more</p><p>Second line</p>")
        self.assertEqual(motd.excerpt(html), "My reply & more\nSecond line")

    def test_shortens_long_text(self):
        text = motd.excerpt("<p>" + "word " * 200 + "</p>", limit=50)
        self.assertLessEqual(len(text), 50)
        self.assertTrue(text.endswith("…"))


class MotdTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        cls.mods = MemberGroup.objects.create(name="Mods", is_moderator=True)
        cls.open = Forum.objects.create(name="Chat")
        cls.staff = Forum.objects.create(name="Staff")
        ForumPermission.objects.create(forum=cls.open, group=guests)
        cls.alice = User.objects.create(username="alice")
        topic = Topic.objects.create(forum=cls.open, title="Jokes", author=cls.alice)
        cls.joke = Post.objects.create(topic=topic, author=cls.alice, is_first_post=True,
                                       content="<p>Why did the pilot cross the road?</p>")
        cls.lol1 = Post.objects.create(topic=topic, author_name="bob", content="<p>lol</p>")
        cls.lol2 = Post.objects.create(
            topic=topic, author_name="carol",
            content='<blockquote data-ipsquote-contentcommentid="%d"><p>Why</p></blockquote><p>hahaha</p>' % cls.joke.pk,
        )
        secret = Topic.objects.create(forum=cls.staff, title="Staff", author=cls.alice)
        cls.secret = Post.objects.create(topic=secret, author=cls.alice, is_first_post=True, content="<p>s</p>")
        SidebarBlock.objects.create(title="Message of the day", kind=SidebarBlock.MOTD)

    def test_laughs_counted_from_replies(self):
        laughs = Importer(source=None, log=lambda *_: None).motd_laughs_from_replies()
        # One reply follows the joke, the other quotes it.
        self.assertEqual(laughs[self.joke.pk], 2)

    def test_quote_is_stable_for_the_day_and_respects_permissions(self):
        MotdQuote.objects.create(text="Visible", post=self.joke)
        MotdQuote.objects.create(text="Staff only", post=self.secret)
        MotdQuote.objects.create(text="Switched off", is_active=False)
        day = datetime.date(2026, 12, 1)
        from django.contrib.auth.models import AnonymousUser

        guest = AnonymousUser()
        self.assertEqual([motd.quote_for(guest, day + datetime.timedelta(d)).text for d in range(5)], ["Visible"] * 5)
        boss = User.objects.create_superuser("boss", "b@example.com", "pw")
        seen = {motd.quote_for(boss, day + datetime.timedelta(d)).text for d in range(30)}
        self.assertEqual(seen, {"Visible", "Staff only"})
        self.assertEqual(motd.quote_for(boss, day).pk, motd.quote_for(boss, day).pk)

    def test_sidebar_block_shows_quote(self):
        MotdQuote.objects.create(text="Why did the pilot\ncross the road?", author_name="alice", post=self.joke)
        page = self.client.get("/").content.decode()
        self.assertIn("Why did the pilot<br>cross the road?", page)
        self.assertIn("— alice", page)
        self.assertIn("in context", page)

    def test_moderator_adds_post_to_motd(self):
        mod = User.objects.create_user("mod", "m@example.com", "pw")
        self.client.force_login(mod)
        url = f"/post/{self.joke.pk}/motd/"
        self.assertEqual(self.client.post(url).status_code, 403)  # not a moderator yet
        mod.is_staff = True
        mod.is_superuser = True
        mod.save()
        response = self.client.post(url)
        quote = MotdQuote.objects.get(post=self.joke)
        self.assertRedirects(response, f"/admin/pages/motdquote/{quote.pk}/change/", fetch_redirect_response=False)
        self.assertEqual(quote.text, "Why did the pilot cross the road?")
        self.client.post(url)
        self.assertEqual(MotdQuote.objects.filter(post=self.joke).count(), 1)


class RefreshTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        SidebarBlock.objects.create(title="Message of the day", kind=SidebarBlock.MOTD)
        cls.one = MotdQuote.objects.create(text="First one")
        cls.two = MotdQuote.objects.create(text="Second one")

    def test_button_and_endpoint_need_permission(self):
        self.assertNotIn("motd-refresh", self.client.get("/").content.decode())
        self.assertEqual(self.client.get("/motd/another/").status_code, 403)

    def test_permitted_group_gets_another_quote(self):
        MemberGroup.objects.filter(pk=self.guests.pk).update(can_refresh_motd=True)
        self.assertIn("motd-refresh", self.client.get("/").content.decode())
        for _ in range(5):
            html = self.client.get(f"/motd/another/?not={self.one.pk}").content.decode()
            self.assertIn("Second one", html)
            self.assertIn("motd-refresh", html)
        MotdQuote.objects.filter(pk=self.two.pk).update(is_active=False)
        self.assertEqual(self.client.get(f"/motd/another/?not={self.one.pk}").status_code, 204)
