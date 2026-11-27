from django.test import TestCase

from apps.accounts.models import MemberGroup, User
from apps.forums import services
from apps.forums.models import Forum, ForumPermission, Post, Topic


class ModerationSearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        members = MemberGroup.objects.create(name="Members")
        mods = MemberGroup.objects.create(name="Mods", is_moderator=True)
        cls.forum = Forum.objects.create(name="Chat")
        cls.other = Forum.objects.create(name="Archive")
        cls.secret = Forum.objects.create(name="Secret")
        for forum in (cls.forum, cls.other):
            ForumPermission.objects.create(forum=forum, group=guests)
            ForumPermission.objects.create(forum=forum, group=members, can_reply=True, can_start_topics=True)
            ForumPermission.objects.create(forum=forum, group=mods, can_reply=True)
        cls.alice = User.objects.create_user("alice", "a@x.com", "x", primary_group=members)
        cls.mod = User.objects.create_user("mod", "m@x.com", "x", primary_group=mods)

    def setUp(self):
        self.topic = services.create_topic(self.forum, self.alice, "Gardening tips", "<p>Plant tomatoes early</p>")
        self.reply = services.create_reply(self.topic, self.alice, "<p>Water the cucumbers daily</p>")
        services.create_topic(self.secret, self.alice, "Secret tomatoes", "<p>hidden tomatoes</p>")

    def act(self, url, **data):
        self.client.force_login(self.mod)
        return self.client.post(url, data)

    def test_members_cannot_moderate(self):
        self.client.force_login(self.alice)
        response = self.client.post(f"/topic/{self.topic.pk}/moderate/", {"action": "lock"})
        self.assertEqual(response.status_code, 403)

    def test_pin_lock_hide(self):
        for action in ("pin", "lock", "hide"):
            self.act(f"/topic/{self.topic.pk}/moderate/", action=action)
        self.topic.refresh_from_db()
        self.assertTrue(self.topic.is_pinned and self.topic.is_locked and self.topic.is_hidden)
        self.forum.refresh_from_db()
        self.assertEqual(self.forum.topic_count, 0)
        self.client.logout()
        self.assertEqual(self.client.get(self.topic.get_absolute_url()).status_code, 404)

    def test_move_updates_both_forums(self):
        self.act(f"/topic/{self.topic.pk}/moderate/", action="move", forum=self.other.pk)
        self.topic.refresh_from_db()
        self.assertEqual(self.topic.forum, self.other)
        self.forum.refresh_from_db(); self.other.refresh_from_db()
        self.assertEqual((self.forum.topic_count, self.other.topic_count, self.other.post_count), (0, 1, 2))

    def test_delete_topic(self):
        response = self.act(f"/topic/{self.topic.pk}/moderate/", action="delete")
        self.assertRedirects(response, self.forum.get_absolute_url())
        self.assertFalse(Topic.objects.filter(pk=self.topic.pk).exists())

    def test_hide_and_delete_post(self):
        self.act(f"/post/{self.reply.pk}/moderate/", action="hide")
        self.topic.refresh_from_db()
        self.assertEqual(self.topic.reply_count, 0)
        page = self.client.get(self.topic.get_absolute_url())
        self.assertContains(page, "cucumbers")  # moderators still see it
        self.client.logout()
        self.assertNotContains(self.client.get(self.topic.get_absolute_url()), "cucumbers")
        self.act(f"/post/{self.reply.pk}/moderate/", action="delete")
        self.assertFalse(Post.objects.filter(pk=self.reply.pk).exists())

    def test_first_post_cannot_be_removed_alone(self):
        first = self.topic.posts.get(is_first_post=True)
        self.act(f"/post/{first.pk}/moderate/", action="delete")
        self.assertTrue(Post.objects.filter(pk=first.pk).exists())

    def test_search_content_and_titles_respects_permissions(self):
        response = self.client.get("/search/", {"q": "cucumbers"})
        self.assertContains(response, "1 result")
        response = self.client.get("/search/", {"q": "gardening"})
        self.assertContains(response, "Gardening tips")
        response = self.client.get("/search/", {"q": "tomatoes"})
        self.assertContains(response, "1 result")  # the secret forum's topic is excluded
        self.assertNotContains(response, "Secret tomatoes")

    def test_search_empty_query(self):
        self.assertNotContains(self.client.get("/search/"), "result")
