import datetime
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import MemberGroup, User
from apps.daily import services
from apps.daily.models import JOKE, QUOTE, DailyItem, DailyPick, DailyPost
from apps.forums.models import Forum, Topic
from apps.pages.models import SidebarBlock

DAY = datetime.date(2026, 12, 1)


class CollectionTests(TestCase):
    def test_migration_loads_the_bundled_collection(self):
        self.assertGreater(DailyItem.objects.filter(kind=JOKE, source="bundled").count(), 100)
        self.assertGreater(DailyItem.objects.filter(kind=QUOTE, source="bundled").count(), 90)
        joke = DailyItem.objects.get(source="bundled", source_id="joke-1")
        self.assertTrue(joke.punchline)
        self.assertTrue(DailyItem.objects.get(source="bundled", source_id="quote-1").author)

    def test_load_bundled_only_adds_missing_ones(self):
        self.assertEqual(services.load_bundled(), 0)
        DailyItem.objects.filter(source_id__in=["joke-1", "quote-2"]).delete()
        self.assertEqual(services.load_bundled(), 2)

    def test_import_lines(self):
        added, skipped = services.import_lines(JOKE, "Why? | Because.\n\nJust a one-liner\nWhy? | again\n")
        self.assertEqual((added, skipped), (2, 1))
        self.assertEqual(DailyItem.objects.get(text="Why?").punchline, "Because.")
        self.assertEqual(DailyItem.objects.get(text="Just a one-liner").punchline, "")
        services.import_lines(QUOTE, "Be brief. | Someone")
        self.assertEqual(DailyItem.objects.get(text="Be brief.").author, "Someone")

    def test_fetch_dad_jokes_pages_and_skips_known_ones(self):
        pages = {
            1: {"results": [{"id": "a1", "joke": "Joke  one"}, {"id": "a2", "joke": "Joke two"}], "total_pages": 2},
            2: {"results": [{"id": "a3", "joke": "Joke three"}], "total_pages": 2},
        }
        urls = []

        def get(url):
            urls.append(url)
            return pages[int(url.rsplit("=", 1)[1])]

        self.assertEqual(services.fetch_dad_jokes(get), 3)
        self.assertEqual(len(urls), 2)
        self.assertTrue(DailyItem.objects.filter(source="icanhazdadjoke", source_id="a1", text="Joke one").exists())
        self.assertEqual(services.fetch_dad_jokes(get), 0)


class PickTests(TestCase):
    def setUp(self):
        DailyItem.objects.all().delete()
        self.items = [DailyItem.objects.create(kind=JOKE, text=f"Joke {n}") for n in range(5)]

    def test_same_all_day_and_no_repeats_until_all_shown(self):
        first = services.pick_for(JOKE, DAY)
        self.assertEqual(services.pick_for(JOKE, DAY), first)
        DailyItem.objects.create(kind=JOKE, text="Added later")  # doesn't change today's
        self.assertEqual(services.pick_for(JOKE, DAY), first)
        week = [services.pick_for(JOKE, DAY + datetime.timedelta(d)).text for d in range(6)]
        self.assertEqual(len(set(week)), 6)
        self.assertEqual(DailyPick.objects.count(), 6)

    def test_switched_off_pick_is_replaced(self):
        first = services.pick_for(JOKE, DAY)
        DailyItem.objects.filter(pk=first.pk).update(is_active=False)
        second = services.pick_for(JOKE, DAY)
        self.assertNotEqual(second, first)
        self.assertEqual(DailyPick.objects.get(day=DAY, kind=JOKE).item, second)

    def test_nothing_active(self):
        self.assertIsNone(services.pick_for(QUOTE, DAY))
        DailyItem.objects.update(is_active=False)
        self.assertIsNone(services.pick_for(JOKE, DAY))

    def test_post_html_escapes(self):
        item = DailyItem(kind=JOKE, text="<b>Why</b>", punchline="Because & so")
        self.assertEqual(services.post_html(item), "<p>&lt;b&gt;Why&lt;/b&gt;</p><p><strong>Because &amp; so</strong></p>")
        quote = DailyItem(kind=QUOTE, text="Hi", author="Me")
        self.assertEqual(services.post_html(quote), "<p><em>“Hi”</em></p><p>— Me</p>")


class PostingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.bot = User.objects.create(username="JokeBot")
        cls.forum = Forum.objects.create(name="Jokes")
        cls.topic = Topic.objects.create(forum=cls.forum, title="Daily quotes", author=cls.bot)
        cls.topic.posts.create(author=cls.bot, content="<p>Start</p>", is_first_post=True)

    def at(self, hour):
        return timezone.make_aware(datetime.datetime(2026, 12, 1, hour, 7))

    def test_new_topic_once_a_day_after_the_hour(self):
        rule = DailyPost.objects.create(kind=JOKE, forum=self.forum, poster=self.bot, hour=8)
        self.assertEqual(services.post_due(self.at(7)), [])
        [post] = services.post_due(self.at(8))
        self.assertEqual(post.topic.title, "Joke of the day: 1 Dec 2026")
        self.assertEqual(post.author, self.bot)
        self.assertEqual(post.content, services.post_html(services.pick_for(JOKE, DAY)))
        self.assertEqual(services.post_due(self.at(9)), [])
        rule.refresh_from_db()
        self.assertEqual((rule.last_posted_on, rule.last_post), (DAY, post))
        self.forum.refresh_from_db()
        self.assertEqual(self.forum.last_post, post)

    def test_reply_in_a_topic(self):
        DailyPost.objects.create(kind=QUOTE, where=DailyPost.REPLY, topic=self.topic, poster=self.bot, hour=0)
        [post] = services.post_due(self.at(0))
        self.assertEqual(post.topic, self.topic)
        self.topic.refresh_from_db()
        self.assertEqual(self.topic.reply_count, 1)

    def test_locked_topic_and_inactive_rules_are_skipped(self):
        DailyPost.objects.create(kind=QUOTE, forum=self.forum, poster=self.bot, hour=0, is_active=False)
        DailyPost.objects.create(kind=QUOTE, where=DailyPost.REPLY, topic=self.topic, poster=self.bot, hour=0)
        Topic.objects.filter(pk=self.topic.pk).update(is_locked=True)
        self.assertEqual(services.post_due(self.at(12)), [])

    def test_clean_needs_a_place_and_poster(self):
        from django.core.exceptions import ValidationError

        category = Forum.objects.create(name="Cat", is_category=True)
        for rule in (DailyPost(kind=JOKE), DailyPost(kind=JOKE, forum=category, poster=self.bot),
                     DailyPost(kind=JOKE, where=DailyPost.REPLY, poster=self.bot)):
            with self.assertRaises(ValidationError):
                rule.clean()
        DailyPost(kind=JOKE, forum=self.forum, poster=self.bot).clean()


class SidebarTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        DailyItem.objects.all().delete()
        cls.joke = DailyItem.objects.create(kind=JOKE, text="Why did the pilot cross the road?", punchline="To get to the other side.")
        cls.other = DailyItem.objects.create(kind=JOKE, text="Second joke")
        SidebarBlock.objects.create(title="Joke of the day", kind=SidebarBlock.JOKE_OF_DAY)
        SidebarBlock.objects.create(title="Quote of the day", kind=SidebarBlock.QUOTE_OF_DAY)

    def test_block_shows_todays_joke_and_hides_empty_quote_block(self):
        page = self.client.get("/").content.decode()
        today = services.pick_for(JOKE)
        self.assertIn(today.text, page)
        self.assertIn("Joke of the day", page)
        self.assertNotIn("Quote of the day", page)  # nothing active to show
        self.assertNotIn("motd-refresh", page)

    def test_punchline_is_hidden_behind_tell_me(self):
        DailyItem.objects.filter(pk=self.other.pk).update(is_active=False)
        page = self.client.get("/").content.decode()
        self.assertIn('<details class="daily-punchline"><summary>Tell me</summary><p>To get to the other side.</p></details>', page)

    def test_another_needs_refresh_permission(self):
        url = f"/daily/joke/another/?not={self.joke.pk}"
        self.assertEqual(self.client.get(url).status_code, 403)
        MemberGroup.objects.filter(pk=self.guests.pk).update(can_refresh_motd=True)
        self.assertIn("motd-refresh", self.client.get("/").content.decode())
        for _ in range(3):
            self.assertIn("Second joke", self.client.get(url).content.decode())
        self.assertEqual(self.client.get("/daily/poem/another/").status_code, 404)


class AdminTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("boss", "b@example.com", "pw"))

    def test_changelist_import_and_fill(self):
        page = self.client.get("/admin/daily/dailyitem/").content.decode()
        self.assertIn("Today", page)
        self.assertIn("Copy dad jokes from icanhazdadjoke.com", page)
        self.assertEqual(self.client.get("/admin/daily/dailyitem/import/").status_code, 200)
        response = self.client.post("/admin/daily/dailyitem/import/", {"kind": JOKE, "lines": "Brand new? | Yes."})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(DailyItem.objects.filter(text="Brand new?", punchline="Yes.").exists())
        DailyItem.objects.filter(source_id="joke-3").delete()
        self.client.post("/admin/daily/dailyitem/fill/", {"what": "bundled"})
        self.assertTrue(DailyItem.objects.filter(source_id="joke-3").exists())
        with mock.patch("apps.daily.services.fetch_dad_jokes", return_value=7):
            response = self.client.post("/admin/daily/dailyitem/fill/", {"what": "icanhazdadjoke"}, follow=True)
        self.assertContains(response, "Added 7 jokes from icanhazdadjoke.com")

    def test_daily_post_admin_and_post_now(self):
        bot = User.objects.create(username="JokeBot")
        forum = Forum.objects.create(name="Jokes")
        self.assertEqual(self.client.get("/admin/daily/dailypost/add/").status_code, 200)
        rule = DailyPost.objects.create(kind=JOKE, forum=forum, poster=bot)
        self.client.post("/admin/daily/dailypost/", {"action": "post_now", "_selected_action": [rule.pk]})
        self.assertEqual(Topic.objects.filter(forum=forum).count(), 1)
        self.assertEqual(self.client.get(f"/admin/daily/dailypost/{rule.pk}/change/").status_code, 200)
