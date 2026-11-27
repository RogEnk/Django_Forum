from django.test import TestCase

from apps.accounts.models import MemberGroup, User
from apps.forums.models import Forum, ForumPermission, Post, Topic


class PostingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.members = MemberGroup.objects.create(name="Members")
        cls.readers = MemberGroup.objects.create(name="Readers")
        cls.mods = MemberGroup.objects.create(name="Mods", is_moderator=True)
        cls.forum = Forum.objects.create(name="Chat")
        ForumPermission.objects.create(forum=cls.forum, group=cls.members, can_start_topics=True, can_reply=True)
        ForumPermission.objects.create(forum=cls.forum, group=cls.readers)
        ForumPermission.objects.create(forum=cls.forum, group=cls.mods, can_reply=True)
        cls.alice = User.objects.create_user("alice", "a@example.com", "x", primary_group=cls.members)
        cls.bob = User.objects.create_user("bob", "b@example.com", "x", primary_group=cls.members)
        cls.reader = User.objects.create_user("reader", "r@example.com", "x", primary_group=cls.readers)
        cls.mod = User.objects.create_user("mod", "m@example.com", "x", primary_group=cls.mods)

    def start_topic(self):
        self.client.force_login(self.alice)
        return self.client.post(f"/forum/{self.forum.pk}/new-topic/", {
            "title": "First topic", "content": "<p>Hello <script>bad()</script>world</p>",
        })

    def test_start_topic_updates_counters_and_sanitises(self):
        response = self.start_topic()
        topic = Topic.objects.get()
        self.assertRedirects(response, topic.get_absolute_url())
        post = topic.posts.get()
        self.assertTrue(post.is_first_post)
        self.assertEqual(post.content, "<p>Hello world</p>")
        self.forum.refresh_from_db()
        self.assertEqual((self.forum.topic_count, self.forum.post_count), (1, 1))
        self.assertEqual(self.forum.last_post, post)
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.post_count, 1)

    def test_reply_updates_counters_and_redirects_to_post(self):
        self.start_topic()
        topic = Topic.objects.get()
        self.client.force_login(self.bob)
        response = self.client.post(f"/topic/{topic.pk}/reply/", {"content": "<p>Hi back</p>"})
        reply = Post.objects.latest("pk")
        self.assertRedirects(response, reply.get_absolute_url(), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reply.get_absolute_url()),
                             f"{topic.get_absolute_url()}?page=1#post-{reply.pk}",
                             fetch_redirect_response=False)
        topic.refresh_from_db()
        self.assertEqual(topic.reply_count, 1)
        self.forum.refresh_from_db()
        self.assertEqual(self.forum.post_count, 2)

    def test_empty_reply_rejected(self):
        self.start_topic()
        topic = Topic.objects.get()
        response = self.client.post(f"/topic/{topic.pk}/reply/", {"content": "<p><br></p>"})
        self.assertContains(response, "Please write a message")
        self.assertEqual(Post.objects.count(), 1)

    def test_permissions_enforced(self):
        self.start_topic()
        topic = Topic.objects.get()
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(f"/forum/{self.forum.pk}/new-topic/").status_code, 403)
        self.assertEqual(self.client.post(f"/topic/{topic.pk}/reply/", {"content": "x"}).status_code, 403)
        self.assertNotContains(self.client.get(topic.get_absolute_url()), "Post reply")
        self.client.logout()
        response = self.client.get(f"/topic/{topic.pk}/reply/")
        self.assertEqual(response.status_code, 302)

    def test_locked_topic_blocks_members_but_not_moderators(self):
        self.start_topic()
        topic = Topic.objects.get()
        Topic.objects.filter(pk=topic.pk).update(is_locked=True)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(f"/topic/{topic.pk}/reply/", {"content": "x"}).status_code, 403)
        self.client.force_login(self.mod)
        self.client.post(f"/topic/{topic.pk}/reply/", {"content": "<p>mod note</p>"})
        self.assertEqual(Post.objects.count(), 2)

    def test_edit_own_post_only_and_title_change(self):
        self.start_topic()
        post = Post.objects.get()
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(f"/post/{post.pk}/edit/").status_code, 403)
        self.client.force_login(self.alice)
        self.client.post(f"/post/{post.pk}/edit/", {"title": "Renamed", "content": "<p>new</p>"})
        post.refresh_from_db()
        self.assertEqual(post.content, "<p>new</p>")
        self.assertEqual(post.edited_by_name, "alice")
        self.assertEqual(post.topic.title, "Renamed")

    def test_topic_page_shows_reply_box_and_counts_views(self):
        self.start_topic()
        topic = Topic.objects.get()
        response = self.client.get(topic.get_absolute_url())
        self.assertContains(response, "Post reply")
        self.assertContains(response, "Edit")
        topic.refresh_from_db()
        self.assertEqual(topic.view_count, 1)
