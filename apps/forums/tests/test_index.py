from django.test import TestCase, override_settings

from apps.accounts.models import MemberGroup, User
from apps.forums.models import Forum, ForumPermission
from apps.forums import services


class IndexTests(TestCase):
    def setUp(self):
        members = MemberGroup.objects.create(name="Members")
        category = Forum.objects.create(name="General", is_category=True)
        self.forum = Forum.objects.create(name="Chit Chat", parent=category)
        for forum in (category, self.forum):
            ForumPermission.objects.create(forum=forum, group=members, can_start_topics=True, can_reply=True)
        self.alice = User.objects.create_user("alice", "a@example.com", "x", primary_group=members)
        services.create_topic(self.forum, self.alice, "Hello there", "<p>Hi</p>")

    def test_index_shows_last_post_stats_and_online_member(self):
        self.client.force_login(self.alice)
        response = self.client.get("/")
        self.assertContains(response, "Hello there")  # last post in the forum row
        self.assertContains(response, "Forum statistics")
        self.alice.refresh_from_db()
        self.assertIsNotNone(self.alice.last_activity)  # set by the middleware
        self.assertContains(response, "Who's online")

    @override_settings(SITE_LOGO="site/logo.png", MEDIA_URL="/media/")
    def test_logo_replaces_site_name(self):
        response = self.client.get("/")
        self.assertContains(response, 'src="/media/site/logo.png"')


class ChatEmoticonTests(TestCase):
    def test_emoticons_reach_the_chatbox(self):
        from apps.chat.models import Emoticon

        Emoticon.objects.create(code=":)", image="ipb/emoticons/smile.png")
        user = User.objects.create_user("bob", "b@example.com", "x")
        self.client.force_login(user)
        html = self.client.get("/").content.decode()
        self.assertIn('id="chat-emoticons"', html)
        self.assertIn("ipb/emoticons/smile.png", html)
        self.assertIn("chat-smiley-toggle", html)

    def test_emoticon_panel_remembers_open_or_closed(self):
        from apps.chat.models import Emoticon

        Emoticon.objects.create(code=":)", image="ipb/emoticons/smile.png")
        user = User.objects.create_user("bob", "b@example.com", "x")
        self.client.force_login(user)
        html = self.client.get("/").content.decode()
        self.assertIn('class="chat-smileys" hidden', html)
        self.assertIn('aria-expanded="false"', html)
        self.client.cookies["chat_smileys"] = "open"
        html = self.client.get("/").content.decode()
        self.assertIn('class="chat-smileys">', html)
        self.assertIn('aria-expanded="true"', html)
