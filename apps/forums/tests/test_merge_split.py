from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import MemberGroup, User
from apps.forums import merging, quotes, services, unread
from apps.forums.models import Forum, ForumPermission, Mention, Post, Topic, TopicRead, TopicSubscription


class MergeSplitTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        members = MemberGroup.objects.create(name="Members", is_default=True)
        mods = MemberGroup.objects.create(name="Mods", is_moderator=True)
        cls.forum = Forum.objects.create(name="Chat")
        cls.other = Forum.objects.create(name="Archive")
        cls.category = Forum.objects.create(name="General", is_category=True)
        for forum in (cls.forum, cls.other):
            ForumPermission.objects.create(forum=forum, group=members, can_reply=True, can_start_topics=True)
            ForumPermission.objects.create(forum=forum, group=mods, can_reply=True)
        long_ago = timezone.now() - timedelta(days=400)
        cls.alice = User.objects.create(username="alice", date_joined=long_ago, primary_group=members)
        cls.bob = User.objects.create(username="bob", date_joined=long_ago, primary_group=members)
        cls.mod = User.objects.create(username="mod", date_joined=long_ago, primary_group=mods)

    def setUp(self):
        # Two topics whose posts interleave in time: A at hours 1, 3, 5 and B at 2, 4.
        self.start = timezone.now() - timedelta(days=2)
        self.a = services.create_topic(self.forum, self.alice, "Topic A", "<p>a1</p>")
        self.a_posts = [self.a.posts.get()] + [services.create_reply(self.a, self.bob, f"<p>a{i}</p>") for i in (2, 3)]
        self.b = services.create_topic(self.other, self.bob, "Topic B", "<p>b1</p>")
        self.b_posts = [self.b.posts.get(), services.create_reply(self.b, self.alice, "<p>b2</p>")]
        for post, hour in zip(self.a_posts, (1, 3, 5)):
            self.at(post, hour)
        for post, hour in zip(self.b_posts, (2, 4)):
            self.at(post, hour)
        for topic in (self.a, self.b):
            topic.created_at = topic.posts.earliest("created_at").created_at
            topic.save()
            services.recount_topic(topic)
            services.recount_forum(topic.forum)
        self.a.refresh_from_db(); self.b.refresh_from_db()

    def at(self, post, hour):
        post.created_at = self.start + timedelta(hours=hour)
        post.save(update_fields=["created_at"])

    def hour(self, hour):
        return self.start + timedelta(hours=hour)

    def as_mod(self):
        self.client.force_login(self.mod)

    # Merging

    def test_merge_moves_posts_in_date_order_and_fixes_counts(self):
        merging.merge_topics(self.a, self.b)
        self.assertFalse(Topic.objects.filter(pk=self.a.pk).exists())
        b = Topic.objects.get(pk=self.b.pk)
        posts = list(b.posts.order_by("created_at"))
        self.assertEqual([p.content for p in posts], ["<p>a1</p>", "<p>b1</p>", "<p>a2</p>", "<p>b2</p>", "<p>a3</p>"])
        self.assertEqual([p.is_first_post for p in posts], [True, False, False, False, False])
        self.assertEqual((b.reply_count, b.last_post_at, b.created_at, b.author), (4, self.hour(5), self.hour(1), self.alice))
        self.assertEqual(b.title, "Topic B")
        self.forum.refresh_from_db(); self.other.refresh_from_db()
        self.assertEqual((self.forum.topic_count, self.forum.post_count, self.forum.last_post), (0, 0, None))
        self.assertEqual((self.other.topic_count, self.other.post_count, self.other.last_post), (1, 5, self.a_posts[2]))

    def test_merge_view_keeps_chosen_title_and_old_links_redirect(self):
        self.as_mod()
        response = self.client.post(f"/topic/{self.a.pk}/merge/",
                                    {"target": f"https://example.com{self.b.get_absolute_url()}?page=2", "title": "this"})
        self.assertRedirects(response, Topic.objects.get(pk=self.b.pk).get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(Topic.objects.get(pk=self.b.pk).title, "Topic A")
        # The old topic's address, and IPB-style links to its posts, still work.
        old = f"/topic/{self.a.pk}-topic-a/"
        response = self.client.get(old)
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response["Location"].startswith(f"/topic/{self.b.pk}-"))
        response = self.client.get(old + f"?do=findComment&comment={self.a_posts[2].pk}", follow=True)
        self.assertEqual(response.redirect_chain[-1][0].split("#")[1], f"post-{self.a_posts[2].pk}")
        # A topic merged into one that is merged again still leads to the end.
        c = services.create_topic(self.forum, self.alice, "Topic C", "<p>c</p>")
        merging.merge_topics(Topic.objects.get(pk=self.b.pk), c)
        self.assertTrue(self.client.get(old)["Location"].startswith(f"/topic/{c.pk}-"))
        self.assertEqual(merging.find_topic(str(self.a.pk)), c)

    def test_merge_carries_followers(self):
        TopicSubscription.objects.create(user=self.alice, topic=self.a, frequency="daily")
        TopicSubscription.objects.create(user=self.bob, topic=self.a)
        TopicSubscription.objects.create(user=self.bob, topic=self.b, frequency="weekly")
        merging.merge_topics(self.a, self.b)
        subs = dict(TopicSubscription.objects.filter(topic=self.b).values_list("user__username", "frequency"))
        self.assertEqual(subs, {"alice": "daily", "bob": "weekly"})

    def test_merge_view_errors(self):
        self.as_mod()
        response = self.client.post(f"/topic/{self.a.pk}/merge/", {"target": "nonsense"})
        self.assertContains(response, "Couldn&#x27;t find that topic")
        response = self.client.post(f"/topic/{self.a.pk}/merge/", {"target": str(self.a.pk)})
        self.assertContains(response, "Pick a different topic")
        self.assertTrue(Topic.objects.filter(pk=self.a.pk).exists())

    def test_members_cannot_merge_or_move(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(f"/topic/{self.a.pk}/merge/").status_code, 403)
        self.assertEqual(self.client.post(f"/topic/{self.a.pk}/merge/", {"target": self.b.pk}).status_code, 403)
        response = self.client.post(f"/topic/{self.a.pk}/move-posts/",
                                    {"posts": self.a_posts[1].pk, "mode": "new", "title": "x", "confirm": "1"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Topic.objects.count(), 2)

    # Splitting and moving posts

    def test_split_into_new_topic(self):
        self.as_mod()
        ids = f"{self.a_posts[1].pk},{self.a_posts[2].pk}"
        response = self.client.post(f"/topic/{self.a.pk}/move-posts/", {"posts": ids, "mode": "new"})
        self.assertContains(response, "Split them into a new topic")
        response = self.client.post(f"/topic/{self.a.pk}/move-posts/", {
            "posts": ids, "mode": "new", "title": "Spun off", "forum": self.other.pk, "confirm": "1",
        })
        new = Topic.objects.get(title="Spun off")
        self.assertRedirects(response, new.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual((new.forum, new.author, new.created_at, new.last_post_at, new.reply_count),
                         (self.other, self.bob, self.hour(3), self.hour(5), 1))
        self.assertTrue(Post.objects.get(pk=self.a_posts[1].pk).is_first_post)
        a = Topic.objects.get(pk=self.a.pk)
        self.assertEqual((a.reply_count, a.last_post_at), (0, self.hour(1)))
        self.forum.refresh_from_db(); self.other.refresh_from_db()
        self.assertEqual((self.forum.topic_count, self.forum.post_count), (1, 1))
        self.assertEqual((self.other.topic_count, self.other.post_count, self.other.last_post), (2, 4, self.a_posts[2]))

    def test_split_needs_title_and_a_post_left_behind(self):
        self.as_mod()
        response = self.client.post(f"/topic/{self.a.pk}/move-posts/", {
            "posts": self.a_posts[1].pk, "mode": "new", "title": " ", "forum": self.forum.pk, "confirm": "1"})
        self.assertContains(response, "Give the new topic a title")
        response = self.client.post(f"/topic/{self.a.pk}/move-posts/", {
            "posts": self.a_posts[1].pk, "mode": "new", "title": "x", "forum": self.category.pk, "confirm": "1"})
        self.assertContains(response, "Pick a forum")
        with self.assertRaisesMessage(ValueError, "Leave at least one post"):
            merging.move_posts(self.a, [p.pk for p in self.a_posts], title="All", forum=self.forum)
        self.assertEqual(Topic.objects.count(), 2)

    def test_splitting_off_the_first_post_gives_the_topic_a_new_one(self):
        new = merging.move_posts(self.a, [self.a_posts[0].pk], title="Opening", forum=self.forum)
        a = Topic.objects.get(pk=self.a.pk)
        self.assertEqual((a.author, a.created_at, a.reply_count), (self.bob, self.hour(3), 1))
        self.assertTrue(Post.objects.get(pk=self.a_posts[1].pk).is_first_post)
        self.assertEqual(new.posts.get().pk, self.a_posts[0].pk)

    def test_move_posts_into_existing_topic(self):
        self.as_mod()
        self.client.post(f"/topic/{self.a.pk}/move-posts/", {
            "posts": [self.a_posts[2].pk], "mode": "existing", "target": self.b.get_absolute_url(), "confirm": "1"})
        b = Topic.objects.get(pk=self.b.pk)
        self.assertEqual((b.reply_count, b.last_post_at), (2, self.hour(5)))
        self.assertEqual(Topic.objects.get(pk=self.a.pk).reply_count, 1)
        # The mention pop-up and quote links made before the move still find the post.
        old_link = self.a_posts[2].get_absolute_url()
        response = self.client.get(old_link, follow=True)
        self.assertIn(f"/topic/{self.b.pk}-", response.redirect_chain[-1][0])
        self.assertIn(f"#post-{self.a_posts[2].pk}", response.redirect_chain[-1][0])
        self.assertRedirects(self.client.get(f"/post/{self.a_posts[2].pk}/"),
                             Post.objects.get(pk=self.a_posts[2].pk).get_absolute_url(), fetch_redirect_response=False)

    def test_moving_every_post_merges(self):
        target = merging.move_posts(self.a, [p.pk for p in self.a_posts], target=self.b)
        self.assertEqual(target, self.b)
        self.assertFalse(Topic.objects.filter(pk=self.a.pk).exists())
        self.assertEqual(Topic.objects.get(pk=self.b.pk).reply_count, 4)

    def test_hidden_posts_stay_hidden_and_old_links_respect_permissions(self):
        services.moderate_post(self.a_posts[2], "hide")
        merging.move_posts(self.a, [self.a_posts[2].pk], target=self.b)
        self.assertTrue(Post.objects.get(pk=self.a_posts[2].pk).is_hidden)
        self.assertEqual(Topic.objects.get(pk=self.b.pk).reply_count, 1)
        self.client.force_login(self.alice)
        response = self.client.get(self.a.get_absolute_url() + f"?comment={self.a_posts[2].pk}")
        self.assertEqual(response.status_code, 200)  # stays on the old topic, no hint of where it went

    # Read markers

    def tracker(self, user):
        return unread.Tracker(User.objects.get(pk=user.pk))

    def test_fully_read_posts_stay_read_after_merge(self):
        for topic in (self.a, self.b):
            TopicRead.objects.create(user=self.bob, topic=topic, read_at=topic.last_post_at)
        merging.merge_topics(self.a, self.b)
        self.assertFalse(self.tracker(self.bob).is_unread(Topic.objects.get(pk=self.b.pk)))

    def test_unread_posts_stay_unread_after_merge(self):
        # Bob read all of A but only B's first post (hour 2); B's hour 4 reply is unread.
        TopicRead.objects.create(user=self.bob, topic=self.a, read_at=self.hour(5))
        TopicRead.objects.create(user=self.bob, topic=self.b, read_at=self.hour(2))
        merging.merge_topics(self.a, self.b)
        tracker = self.tracker(self.bob)
        b = Topic.objects.get(pk=self.b.pk)
        self.assertTrue(tracker.is_unread(b))
        # A marker is one point in time, so the jump lands at or before B's unread reply, never after it.
        first = unread.first_unread_post(tracker, b, b.posts.all())
        self.assertLessEqual(first.created_at, self.hour(4))

    def test_split_keeps_read_state(self):
        TopicRead.objects.create(user=self.bob, topic=self.a, read_at=self.hour(5))
        TopicRead.objects.create(user=self.alice, topic=self.a, read_at=self.hour(3))
        new = merging.move_posts(self.a, [self.a_posts[1].pk, self.a_posts[2].pk], title="Split", forum=self.forum)
        self.assertFalse(self.tracker(self.bob).is_unread(new))
        alice = self.tracker(self.alice)
        self.assertTrue(alice.is_unread(new))
        self.assertEqual(unread.first_unread_post(alice, new, new.posts.all()).pk, self.a_posts[2].pk)

    def test_quotes_of_moved_posts_link_to_the_post(self):
        data = quotes.quote_data(self.a_posts[2])
        merging.move_posts(self.a, [self.a_posts[2].pk], title="Split", forum=self.forum)
        self.assertEqual(data["contentcommentid"], self.a_posts[2].pk)  # links are /post/<id>/, which follow it

    def test_mentions_follow_through_merge(self):
        mention = Mention.objects.create(user=self.alice, by_name="bob", post=self.a_posts[1], where="Topic A",
                                         url=self.a_posts[1].get_absolute_url())
        merging.merge_topics(self.a, self.b)
        self.client.force_login(self.alice)
        response = self.client.get(mention.url, follow=True)
        self.assertIn(f"#post-{self.a_posts[1].pk}", response.redirect_chain[-1][0])
