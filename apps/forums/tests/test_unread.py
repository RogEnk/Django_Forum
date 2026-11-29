from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import MemberGroup, User
from apps.forums import services, unread
from apps.forums.models import Forum, ForumPermission, ForumRead, Topic, TopicRead
from apps.forums.views import POSTS_PER_PAGE


class UnreadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        members = MemberGroup.objects.create(name="Members", is_default=True)
        cls.category = Forum.objects.create(name="General", is_category=True)
        cls.forum = Forum.objects.create(name="Chat", parent=cls.category)
        cls.sub = Forum.objects.create(name="Off topic", parent=cls.forum)
        cls.staff = Forum.objects.create(name="Staff", parent=cls.category)
        for forum in (cls.category, cls.forum, cls.sub):
            ForumPermission.objects.create(forum=forum, group=members, can_reply=True, can_start_topics=True)
        long_ago = timezone.now() - timedelta(days=400)
        cls.author = User.objects.create(username="alice", date_joined=long_ago, primary_group=members)
        cls.reader = User.objects.create(username="bob", date_joined=long_ago, primary_group=members)

    def setUp(self):
        self.topic = services.create_topic(self.forum, self.author, "Hello", "<p>first</p>")
        self.client.force_login(self.reader)

    def tracker(self):
        return unread.Tracker(User.objects.get(pk=self.reader.pk))

    def test_new_topic_is_unread_until_opened(self):
        self.assertTrue(self.tracker().is_unread(Topic.objects.get(pk=self.topic.pk)))
        response = self.client.get(self.forum.get_absolute_url())
        self.assertContains(response, "?view=getnewpost")
        self.client.get(self.topic.get_absolute_url())
        self.assertFalse(self.tracker().is_unread(Topic.objects.get(pk=self.topic.pk)))
        services.create_reply(self.topic, self.author, "<p>more</p>")
        self.assertTrue(self.tracker().is_unread(Topic.objects.get(pk=self.topic.pk)))

    def test_jump_to_first_unread_post(self):
        self.client.get(self.topic.get_absolute_url())
        replies = [services.create_reply(self.topic, self.author, f"<p>{i}</p>") for i in range(POSTS_PER_PAGE + 2)]
        response = self.client.get(self.topic.get_absolute_url() + "?view=getnewpost")
        self.assertRedirects(response, f"{self.topic.get_absolute_url()}?page=1#post-{replies[0].pk}",
                             fetch_redirect_response=False)
        # Reading page 1 only marks the posts on it read.
        self.client.get(self.topic.get_absolute_url())
        response = self.client.get(self.topic.get_absolute_url() + "?do=getNewComment")
        first_on_page_2 = replies[POSTS_PER_PAGE - 1]
        self.assertRedirects(response, f"{self.topic.get_absolute_url()}?page=2#post-{first_on_page_2.pk}",
                             fetch_redirect_response=False)

    def test_everything_read_jumps_to_last_post(self):
        reply = services.create_reply(self.topic, self.author, "<p>last</p>")
        self.client.get(self.topic.get_absolute_url())
        response = self.client.get(self.topic.get_absolute_url() + "?view=getnewpost")
        self.assertRedirects(response, f"{self.topic.get_absolute_url()}?page=1#post-{reply.pk}",
                             fetch_redirect_response=False)

    def test_forum_index_and_unread_content(self):
        sub_topic = services.create_topic(self.sub, self.author, "Down below", "<p>x</p>")
        tracker = self.tracker()
        self.assertEqual(tracker.unread_forum_ids([self.forum.pk, self.sub.pk]),
                         {self.forum.pk, self.sub.pk, self.category.pk})
        response = self.client.get(reverse("forums:unread"))
        self.assertContains(response, "2 unread topics")
        self.assertContains(response, "Down below")
        # The unread page doesn't list forums the member can't read.
        services.create_topic(self.staff, self.author, "Secret", "<p>x</p>")
        self.assertNotContains(self.client.get(reverse("forums:unread")), "Secret")
        self.client.get(sub_topic.get_absolute_url())
        self.assertEqual(self.tracker().unread_forum_ids([self.forum.pk, self.sub.pk]),
                         {self.forum.pk, self.category.pk})

    def test_mark_forum_read_covers_subforums(self):
        services.create_topic(self.sub, self.author, "Down below", "<p>x</p>")
        self.client.get(self.topic.get_absolute_url())
        self.assertEqual(TopicRead.objects.filter(user=self.reader).count(), 1)
        self.client.post(reverse("forums:mark_read"), {"forum": self.forum.pk})
        self.assertEqual(self.tracker().unread_forum_ids([self.forum.pk, self.sub.pk]), set())
        self.assertEqual(ForumRead.objects.filter(user=self.reader).count(), 2)
        self.assertEqual(TopicRead.objects.filter(user=self.reader).count(), 0)  # covered by the forum marker

    def test_mark_all_read(self):
        self.client.post(reverse("forums:mark_read"), {"next": "unread"})
        self.assertContains(self.client.get(reverse("forums:unread")), "all caught up")
        services.create_reply(self.topic, self.author, "<p>new</p>")
        self.assertContains(self.client.get(reverse("forums:unread")), "1 unread topic")

    def test_old_posts_and_posts_before_joining_count_as_read(self):
        old = timezone.now() - timedelta(days=60)
        Topic.objects.filter(pk=self.topic.pk).update(last_post_at=old)
        self.assertFalse(self.tracker().is_unread(Topic.objects.get(pk=self.topic.pk)))
        with override_settings(UNREAD_DAYS=90):
            self.assertTrue(self.tracker().is_unread(Topic.objects.get(pk=self.topic.pk)))
            newcomer = User.objects.create(username="carol")
            self.assertFalse(unread.Tracker(newcomer).is_unread(Topic.objects.get(pk=self.topic.pk)))

    def test_prune_removes_markers_outside_the_window(self):
        TopicRead.objects.create(user=self.reader, topic=self.topic, read_at=timezone.now() - timedelta(days=45))
        ForumRead.objects.create(user=self.reader, forum=self.forum, read_at=timezone.now() - timedelta(days=45))
        ForumRead.objects.create(user=self.reader, forum=None, read_at=timezone.now() - timedelta(days=45))
        self.assertEqual(unread.prune(), 2)
        self.assertEqual(ForumRead.objects.filter(forum=None).count(), 1)

    def test_guests_see_no_markers(self):
        self.client.logout()
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        ForumPermission.objects.create(forum=self.forum, group=guests)
        response = self.client.get(self.forum.get_absolute_url())
        self.assertNotContains(response, "getnewpost")
        self.assertNotContains(response, "Mark forum read")
        self.assertEqual(self.client.get(reverse("forums:unread")).status_code, 302)
