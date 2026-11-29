import json

from django.test import TestCase

from apps.accounts.models import MemberGroup, User
from apps.forums.models import Forum, ForumPermission, Post, PostReaction, Reaction, Topic


class ReactionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        members = MemberGroup.objects.create(name="Members")
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        cls.forum = Forum.objects.create(name="Chat")
        cls.staff = Forum.objects.create(name="Staff")
        for group in (members, guests):
            ForumPermission.objects.create(forum=cls.forum, group=group)
        cls.alice = User.objects.create_user("alice", "a@example.com", "pw", primary_group=members)
        cls.bob = User.objects.create_user("bob", "b@example.com", "pw", primary_group=members)
        cls.topic = Topic.objects.create(forum=cls.forum, title="Jokes", author=cls.alice)
        cls.post = Post.objects.create(topic=cls.topic, author=cls.alice, is_first_post=True, content="<p>joke</p>")
        staff_topic = Topic.objects.create(forum=cls.staff, title="Secret", author=cls.alice)
        cls.staff_post = Post.objects.create(topic=staff_topic, author=cls.alice, content="<p>s</p>")
        cls.like = Reaction.objects.get(name="Like")
        cls.haha = Reaction.objects.get(name="Haha")

    def react(self, reaction, post=None, **headers):
        return self.client.post(f"/post/{(post or self.post).pk}/react/", {"reaction": reaction.pk}, **headers)

    def test_defaults_exist(self):
        self.assertEqual(list(Reaction.objects.values_list("name", flat=True)),
                         ["Like", "Haha", "Thanks", "Confused", "Sad", "Dislike"])
        self.assertTrue(self.haha.is_laugh)
        self.assertEqual(self.haha.image_url, "/static/noto/1f602.png")

    def test_react_change_and_take_back(self):
        self.client.force_login(self.bob)
        self.assertRedirects(self.react(self.like), self.post.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(PostReaction.objects.get().reaction, self.like)
        self.react(self.haha)
        self.assertEqual(PostReaction.objects.get().reaction, self.haha)
        self.react(self.haha)
        self.assertFalse(PostReaction.objects.exists())

    def test_fetch_returns_updated_bar(self):
        self.client.force_login(self.bob)
        response = self.react(self.haha, HTTP_X_REQUESTED_WITH="fetch")
        html = response.content.decode()
        self.assertIn(f'id="reactions-{self.post.pk}"', html)
        self.assertIn("Haha: bob", html)
        self.assertIn("Change reaction", html)

    def test_who_may_react(self):
        self.assertEqual(self.react(self.like).status_code, 302)  # guest: sent to sign in
        self.assertFalse(PostReaction.objects.exists())
        self.client.force_login(self.alice)
        self.assertEqual(self.react(self.like).status_code, 403)  # own post
        self.client.force_login(self.bob)
        self.assertEqual(self.react(self.like, post=self.staff_post).status_code, 404)  # can't read it
        Reaction.objects.filter(pk=self.like.pk).update(is_active=False)
        self.assertEqual(self.react(self.like).status_code, 404)  # switched off

    def test_topic_page_shows_counts_and_picker(self):
        PostReaction.objects.create(post=self.post, user=self.bob, reaction=self.haha)
        page = self.client.get(self.topic.get_absolute_url()).content.decode()
        self.assertIn("Haha: bob", page)
        self.assertNotIn("react-picker", page)  # guests can't react
        carol = User.objects.create_user("carol", "c@example.com", "pw", primary_group=self.bob.primary_group)
        self.client.force_login(carol)
        page = self.client.get(self.topic.get_absolute_url()).content.decode()
        self.assertIn("react-picker", page)


class MissedReactionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        members = MemberGroup.objects.create(name="Members")
        forum = Forum.objects.create(name="Chat")
        ForumPermission.objects.create(forum=forum, group=members)
        cls.alice = User.objects.create_user("alice", "a@example.com", "pw", primary_group=members)
        cls.bob = User.objects.create_user("bob", "b@example.com", "pw", primary_group=members)
        topic = Topic.objects.create(forum=forum, title="Jokes", author=cls.alice)
        cls.post = Post.objects.create(topic=topic, author=cls.alice, is_first_post=True, content="<p>joke</p>")
        cls.haha = Reaction.objects.get(name="Haha")

    def missed_on_page(self):
        self.client.force_login(self.alice)
        html = self.client.get("/").content.decode()
        start = html.index('id="missed-reactions"')
        return json.loads(html[html.index(">", start) + 1:html.index("</script>", start)])

    def test_reactions_while_away_pop_up_once_on_next_visit(self):
        self.assertEqual(self.missed_on_page(), {"items": [], "more": 0, "mentions": [], "more_mentions": 0, "messages": [], "more_messages": 0})  # first visit: no replay
        PostReaction.objects.create(post=self.post, user=self.bob, reaction=self.haha)
        missed = self.missed_on_page()
        self.assertEqual(len(missed["items"]), 1)
        self.assertEqual(missed["items"][0]["username"], "bob")
        self.assertEqual(missed["items"][0]["reaction"], "Haha")
        self.assertEqual(self.missed_on_page(), {"items": [], "more": 0, "mentions": [], "more_mentions": 0, "messages": [], "more_messages": 0})  # shown once

    def test_too_many_are_summed_up(self):
        self.missed_on_page()
        for i in range(6):
            other = User.objects.create_user(f"u{i}", f"u{i}@example.com", "pw")
            PostReaction.objects.create(post=self.post, user=other, reaction=self.haha)
        missed = self.missed_on_page()
        self.assertEqual(len(missed["items"]), 4)
        self.assertEqual(missed["more"], 2)
        self.assertEqual(missed["items"][-1]["username"], "u5")  # newest last
