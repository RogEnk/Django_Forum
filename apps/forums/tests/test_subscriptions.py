from datetime import datetime, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import MemberGroup, User
from apps.forums import subscriptions
from apps.forums.models import Forum, ForumPermission, Post, Topic, TopicSubscription

CHICAGO = ZoneInfo("America/Chicago")


def at(*args):
    return datetime(*args, tzinfo=CHICAGO)


@override_settings(SITE_URL="https://example.com", TOPIC_EMAILS="all", TIME_ZONE="America/Chicago",
                   DIGEST_HOUR=7, DIGEST_WEEKDAY=0)
class SubscriptionTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.members = MemberGroup.objects.create(name="Members")
        cls.vips = MemberGroup.objects.create(name="VIP")
        cls.forum = Forum.objects.create(name="Chat")
        cls.vip_forum = Forum.objects.create(name="VIP Lounge")
        ForumPermission.objects.create(forum=cls.forum, group=cls.members, can_start_topics=True, can_reply=True)
        ForumPermission.objects.create(forum=cls.vip_forum, group=cls.vips, can_reply=True)
        cls.alice = User.objects.create_user("alice", "a@example.com", "x", primary_group=cls.members)
        cls.bob = User.objects.create_user("bob", "b@example.com", "x", primary_group=cls.members)
        cls.carol = User.objects.create_user("carol", "c@example.com", "x", primary_group=cls.members)
        cls.topic = Topic.objects.create(forum=cls.forum, title="Flight plans & <maps>", author=cls.alice)
        Post.objects.create(topic=cls.topic, author=cls.alice, is_first_post=True, content="<p>Start</p>",
                            created_at=at(2026, 1, 1))
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        ForumPermission.objects.create(forum=cls.forum, group=guests)

    def reply(self, user, text="<p>Wheels up at 9</p>"):
        self.client.force_login(user)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f"/topic/{self.topic.pk}/reply/", {"content": text})
        self.assertEqual(response.status_code, 302)
        return Post.objects.latest("pk")

    def visit(self, user):
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.topic.get_absolute_url()).status_code, 200)


class FollowViewTests(SubscriptionTestBase):
    def test_follow_change_and_unfollow(self):
        self.client.force_login(self.bob)
        page = self.client.get(self.topic.get_absolute_url())
        self.assertContains(page, ">Follow</button>")
        self.client.post(f"/topic/{self.topic.pk}/follow/", {"frequency": "daily", "action": "follow"})
        sub = TopicSubscription.objects.get(user=self.bob, topic=self.topic)
        self.assertEqual(sub.frequency, "daily")
        page = self.client.get(self.topic.get_absolute_url())
        self.assertContains(page, '<option value="daily" selected>')
        self.assertContains(page, ">Unfollow</button>")

        self.client.post(f"/topic/{self.topic.pk}/follow/", {"frequency": "weekly", "action": "change"})
        sub.refresh_from_db()
        self.assertEqual(sub.frequency, "weekly")
        self.assertIsNotNone(sub.last_sent_at)  # the digest starts from now

        followed = self.client.get("/followed/")
        self.assertContains(followed, "Flight plans &amp; &lt;maps&gt;")

        response = self.client.post(f"/topic/{self.topic.pk}/follow/", {"action": "unfollow", "next": "followed"})
        self.assertRedirects(response, "/followed/")
        self.assertFalse(TopicSubscription.objects.exists())

    def test_unfollow_all_on_followed_page(self):
        other = Topic.objects.create(forum=self.forum, title="Other", author=self.alice)
        subscriptions.follow(self.bob, self.topic, "daily")
        subscriptions.follow(self.bob, other, "immediate")
        subscriptions.follow(self.carol, other, "weekly")
        self.client.force_login(self.bob)
        self.assertContains(self.client.get("/followed/"), "Unfollow all topics")
        response = self.client.post("/followed/", {"action": "unfollow_all"})
        self.assertRedirects(response, "/followed/")
        self.assertEqual(list(TopicSubscription.objects.values_list("user__username", flat=True)), ["carol"])

    def test_cannot_follow_unreadable_topic(self):
        vip_topic = Topic.objects.create(forum=self.vip_forum, title="Secret", author=self.alice)
        self.client.force_login(self.bob)
        response = self.client.post(f"/topic/{vip_topic.pk}/follow/", {"frequency": "immediate"})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(TopicSubscription.objects.exists())

    def test_guests_see_no_follow_button(self):
        self.assertNotContains(self.client.get(self.topic.get_absolute_url()), "follow-form")
        self.assertEqual(self.client.get("/followed/").status_code, 302)


class ImmediateEmailTests(SubscriptionTestBase):
    def test_reply_emails_followers_once_until_they_visit(self):
        subscriptions.follow(self.bob, self.topic, "immediate")
        subscriptions.follow(self.alice, self.topic, "immediate")
        subscriptions.follow(self.carol, self.topic, "daily")

        post = self.reply(self.alice, "<blockquote><p>quoted</p></blockquote><p>Wheels up &amp; away</p>")
        self.assertEqual(len(mail.outbox), 1)  # not alice (she wrote it), not carol (digest)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["b@example.com"])
        self.assertEqual(message.subject, "[Forums] New reply: Flight plans & <maps>")
        self.assertIn("alice replied to \"Flight plans & <maps>\" in Chat", message.body)
        self.assertIn("Wheels up & away", message.body)
        self.assertNotIn("quoted", message.body)
        self.assertIn(f"https://example.com/topic/{self.topic.pk}-{self.topic.slug}/?comment={post.pk}", message.body)
        self.assertIn("https://example.com/unsubscribe/", message.extra_headers["List-Unsubscribe"])

        # No more for bob until he has been back to read it (alice gets her first).
        self.reply(self.carol)
        self.assertEqual([m.to for m in mail.outbox[1:]], [["a@example.com"]])
        self.visit(self.bob)
        self.reply(self.carol)
        self.assertEqual([m.to for m in mail.outbox[2:]], [["b@example.com"]])

    def test_no_email_without_permission_or_email(self):
        subscriptions.follow(self.bob, self.topic, "immediate")
        self.bob.primary_group = self.vips
        self.bob.save()
        self.reply(self.alice)
        self.assertEqual(mail.outbox, [])

        subscriptions.follow(self.carol, self.topic, "immediate")
        self.carol.email = ""
        self.carol.save()
        self.reply(self.alice)
        self.assertEqual(mail.outbox, [])

    @override_settings(TOPIC_EMAILS="staff")
    def test_staff_only_mode(self):
        subscriptions.follow(self.bob, self.topic, "immediate")
        subscriptions.follow(self.carol, self.topic, "immediate")
        User.objects.filter(pk=self.carol.pk).update(is_staff=True)
        self.reply(self.alice)
        self.assertEqual([m.to for m in mail.outbox], [["c@example.com"]])

    @override_settings(TOPIC_EMAILS="off")
    def test_off(self):
        subscriptions.follow(self.bob, self.topic, "immediate")
        self.reply(self.alice)
        self.assertEqual(mail.outbox, [])

    @override_settings(EMAIL_BACKEND="apps.forums.tests.test_subscriptions.BrokenBackend")
    def test_mail_failure_does_not_break_posting(self):
        subscriptions.follow(self.bob, self.topic, "immediate")
        with self.assertLogs("apps.forums.subscriptions", "ERROR"):
            self.reply(self.alice)
        self.assertIsNone(TopicSubscription.objects.get(user=self.bob).last_sent_at)


class BrokenBackend:
    def __init__(self, *args, **kwargs):
        pass

    def send_messages(self, messages):
        raise OSError("mail server down")


class UnsubscribeTests(SubscriptionTestBase):
    def test_link_unfollows_without_signing_in(self):
        sub = subscriptions.follow(self.bob, self.topic, "immediate")
        url = f"/unsubscribe/{subscriptions.unsubscribe_token(sub)}/"
        page = self.client.get(url)
        self.assertContains(page, "Stop following")
        self.assertTrue(TopicSubscription.objects.exists())  # a GET (link scanner) changes nothing
        self.assertContains(self.client.post(url), "stopped following this topic")
        self.assertFalse(TopicSubscription.objects.exists())
        self.assertContains(self.client.get(url), "stopped following")

    def test_unfollow_all(self):
        subscriptions.follow(self.bob, self.topic, "daily")
        other = Topic.objects.create(forum=self.forum, title="Other", author=self.alice)
        subscriptions.follow(self.bob, other, "weekly")
        subscriptions.follow(self.carol, other, "weekly")
        self.client.post(f"/unsubscribe/{subscriptions.unsubscribe_all_token(self.bob)}/")
        self.assertEqual(list(TopicSubscription.objects.values_list("user__username", flat=True)), ["carol"])

    def test_tampered_link(self):
        sub = subscriptions.follow(self.bob, self.topic, "immediate")
        token = subscriptions.unsubscribe_token(sub)
        self.assertEqual(self.client.post(f"/unsubscribe/{token[:-2]}xx/").status_code, 404)
        self.assertTrue(TopicSubscription.objects.exists())


class DigestTests(SubscriptionTestBase):
    def post_at(self, when, author, text):
        return Post.objects.create(topic=self.topic, author=author, content=f"<p>{text}</p>", created_at=when)

    def test_due_times(self):
        self.assertEqual(subscriptions.last_digest_time("daily", at(2026, 12, 2, 6, 59)), at(2026, 12, 1, 7))
        self.assertEqual(subscriptions.last_digest_time("daily", at(2026, 12, 2, 7, 0)), at(2026, 12, 2, 7))
        # Wednesday 2 December: the last Monday 7 AM was 30 November.
        self.assertEqual(subscriptions.last_digest_time("weekly", at(2026, 12, 2, 12)), at(2026, 11, 30, 7))
        self.assertEqual(subscriptions.last_digest_time("weekly", at(2026, 11, 30, 6)), at(2026, 11, 23, 7))

    def test_daily_digest(self):
        TopicSubscription.objects.create(user=self.bob, topic=self.topic, frequency="daily",
                                         created_at=at(2026, 12, 1, 8), last_sent_at=at(2026, 12, 1, 8))
        TopicSubscription.objects.create(user=self.carol, topic=self.topic, frequency="daily",
                                         created_at=at(2026, 12, 1, 8), last_sent_at=at(2026, 12, 1, 8))
        self.post_at(at(2026, 12, 1, 7), self.alice, "before")
        self.post_at(at(2026, 12, 1, 9), self.alice, "Gear down")
        self.post_at(at(2026, 12, 1, 10), self.bob, "my own")
        hidden = self.post_at(at(2026, 12, 1, 11), self.alice, "hidden one")
        hidden.is_hidden = True
        hidden.save()

        self.assertEqual(subscriptions.send_digests("daily", at(2026, 12, 2, 6, 30)), 0)  # not yet
        self.assertEqual(subscriptions.send_digests("daily", at(2026, 12, 2, 7, 5)), 2)
        by_user = {m.to[0]: m for m in mail.outbox}
        bob = by_user["b@example.com"]
        self.assertEqual(bob.subject, "[Forums] Daily digest: 1 new reply in topics you follow")
        self.assertIn("Gear down", bob.body)
        self.assertNotIn("before", bob.body)
        self.assertNotIn("my own", bob.body)
        self.assertNotIn("hidden one", bob.body)
        self.assertIn("2 new replies", by_user["c@example.com"].body)

        # Run again in the same hour, or an hour later: nothing more is due.
        mail.outbox.clear()
        self.assertEqual(subscriptions.send_digests("daily", at(2026, 12, 2, 8, 5)), 0)
        self.post_at(at(2026, 12, 2, 9), self.alice, "Next day")
        self.assertEqual(subscriptions.send_digests("daily", at(2026, 12, 2, 20)), 0)
        self.assertEqual(subscriptions.send_digests("daily", at(2026, 12, 3, 7)), 2)
        self.assertIn("Next day", mail.outbox[0].body)
        self.assertNotIn("Gear down", mail.outbox[0].body)

    def test_nothing_new_sends_nothing(self):
        TopicSubscription.objects.create(user=self.bob, topic=self.topic, frequency="weekly",
                                         created_at=at(2026, 11, 20), last_sent_at=at(2026, 11, 23, 7))
        self.assertEqual(subscriptions.send_digests("weekly", at(2026, 11, 30, 7, 5)), 0)
        self.assertEqual(TopicSubscription.objects.get().last_sent_at, at(2026, 11, 30, 7, 5))

    def test_long_topics_are_shortened(self):
        TopicSubscription.objects.create(user=self.bob, topic=self.topic, frequency="weekly",
                                         created_at=at(2026, 11, 20), last_sent_at=at(2026, 11, 23, 7))
        for i in range(8):
            self.post_at(at(2026, 11, 25, 10 + i), self.alice, f"reply {i}")
        subscriptions.send_digests("weekly", at(2026, 11, 30, 7, 5))
        body = mail.outbox[0].body
        self.assertIn("8 new replies", body)
        self.assertIn("reply 4", body)
        self.assertNotIn("reply 5", body)
        self.assertIn("...and 3 more.", body)

    def test_member_who_lost_access_is_skipped_but_caught_up(self):
        TopicSubscription.objects.create(user=self.bob, topic=self.topic, frequency="daily",
                                         created_at=at(2026, 12, 1), last_sent_at=at(2026, 12, 1, 7))
        self.post_at(at(2026, 12, 1, 9), self.alice, "secret")
        self.bob.primary_group = self.vips
        self.bob.save()
        self.assertEqual(subscriptions.send_digests("daily", at(2026, 12, 2, 7)), 0)
        self.assertEqual(TopicSubscription.objects.get().last_sent_at, at(2026, 12, 2, 7))

    def test_command(self):
        sub = subscriptions.follow(self.bob, self.topic, "daily")
        TopicSubscription.objects.filter(pk=sub.pk).update(created_at=timezone.now() - timedelta(days=3))
        self.post_at(timezone.now() - timedelta(days=2), self.alice, "Hello")
        out = StringIO()
        call_command("send_topic_digests", stdout=out)
        self.assertIn("daily digests: sent 1 email(s)", out.getvalue())
        self.assertIn("weekly digests: none due", out.getvalue())
        self.assertEqual(len(mail.outbox), 1)
